"""
miniHDC TUBz Binary Format Engine (v1.0 / v2.36, v2 authenticated)
Provides binary serialization, snapshot deserialization, integrity checks
(SHA-256 payload checksum), and the MiniHDCStore vector registry.

TRUST BOUNDARY (MHTB-001 §1.3, §6.5; MINIHDC-HARDEN-006 G1):
- v1 is integrity-only: structure + payload hash, no authentication.
  The v1 writer emits sig_len = 0; a v1 read with any supplied trust set
  fails closed (TUBZ_UNTRUSTED). A v1 handle is always
  authenticated=False, integrity_only=True — even if the header's
  signature field is non-empty (a non-empty field in v1 is not a
  signature; has_signature alone never authenticates, C-G1-4).
- v2 is authenticated: the signature field carries a length-prefixed
  key_version + a 64-byte Ed25519 signature over the canonical 68-byte
  header prefix (which binds the payload via payload_hash). v2 REQUIRES
  a signature; v2 read with trusted_keys=None fails closed. Verification
  is against the caller-supplied trusted set, with the Ed25519 primitive
  directly (D-006-7: verify_payload_with_version() cannot consume an
  inline-PEM trust entry and is subject to env overrides and CWD-registry
  coupling, so the reader must not depend on it). REVOKED key versions
  never verify (D-006-8: the local key registry is consulted read-only
  when present; a version unknown to it is governed by the trusted set
  alone). The writer signs via sign_payload_with_version() (design G1).
"""

import hashlib
import json
import os
import struct
import tempfile
import threading
import uuid
from pathlib import Path
from typing import List, Dict, Tuple, Optional, Any, Sequence, Union

# Header Constants
TUBZ_MAGIC = b"MHTB"
TUBZ_VERSION = 1
TUBZ_VERSION_V2 = 2
TUBZ_VERSIONS = (1, 2)
HEADER_SIZE = 256
VECTOR_DIMENSION = 10240
U64_PER_VECTOR = 160  # 10240 / 64 bits = 160 u64 words
VECTOR_BYTES = 1280    # 160 * 8 bytes = 1280 bytes

# Spec §8 limits (MHTB-001, stated judgments, frozen per repair definition DQ-4)
MAX_VECTOR_COUNT = 65536
MAX_PAYLOAD_BYTES = 83886080   # 80 MiB
MAX_FILE_SIZE = 83886336       # HEADER_SIZE + MAX_VECTOR_COUNT * VECTOR_BYTES
MAX_SIG_LEN = 186              # HEADER_SIZE - 70-byte fixed prefix

# v2 signature field layout (design G1): 1-byte key_version length
# (max 32) + key_version UTF-8 + 64-byte Ed25519 signature. Max 97 bytes.
MAX_KEY_VERSION_LEN = 32
ED25519_SIG_LEN = 64
MAX_V2_SIG_FIELD_LEN = 1 + MAX_KEY_VERSION_LEN + ED25519_SIG_LEN  # 97

# CWD-relative key registry (same layout as key_lifecycle.KEYSTORE_DIR).
_KEYSTORE_REGISTRY_FILE = Path(".miniconcierge") / "keys.json"
_KEYSTORE_DIR = Path(".miniconcierge") / "keys"


class TubzIntegrityError(ValueError):
    """Coded integrity/trust failure (REC-12; modeled on B's TubzIntegrityError).

    A ValueError subclass, so callers catching ValueError keep working.
    ``code`` names the failure (TUBZ_HEADER_INVALID, TUBZ_VERSION_UNSUPPORTED,
    TUBZ_DIMENSION_INVALID, TUBZ_SIG_LEN_INVALID, TUBZ_SIG_INVALID,
    TUBZ_PADDING_INVALID, TUBZ_FILE_TOO_LARGE, TUBZ_COUNT_TOO_LARGE,
    TUBZ_LENGTH_MISMATCH, TUBZ_PAYLOAD_TRUNCATED, TUBZ_HASH_MISMATCH,
    TUBZ_UNTRUSTED); the message carries human-readable detail.
    """

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


# ---------------------------------------------------------------------------
# Key-registry read helpers (D-006-8)
#
# These read .miniconcierge/keys.json DIRECTLY and only if it exists. They
# never create the keystore directory or the registry file: a read path
# must not conjure key material into existence. A version unknown to the
# local registry returns None — the caller (trust set) governs it alone.
# ---------------------------------------------------------------------------

def _read_key_registry() -> Optional[Dict[str, Any]]:
    try:
        if not _KEYSTORE_REGISTRY_FILE.exists():
            return None
        with open(_KEYSTORE_REGISTRY_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _find_key_version(data: Optional[Dict[str, Any]], version_id: str) -> Optional[Dict[str, Any]]:
    if not data:
        return None
    families = data.get("key_families") or {}
    for key_id, versions in families.items():
        for entry in versions or []:
            if entry.get("version_id") == version_id:
                found = dict(entry)
                found.setdefault("key_id", key_id)
                return found
    return None


def key_version_state(version_id: str) -> Optional[str]:
    """State (ACTIVE/RETIRED/REVOKED) of a key version, or None if the
    local registry does not know it. Read-only; never creates state."""
    entry = _find_key_version(_read_key_registry(), version_id)
    if entry is None:
        return None
    return entry.get("state")


def key_version_key_id(version_id: str) -> Optional[str]:
    """Key family (tenant) id owning a key version, or None if unknown."""
    entry = _find_key_version(_read_key_registry(), version_id)
    if entry is None:
        return None
    return entry.get("key_id")


def key_version_public_pem(version_id: str) -> Optional[bytes]:
    """Public PEM bytes for a key version from the local keystore, or None."""
    entry = _find_key_version(_read_key_registry(), version_id)
    if entry is None:
        return None
    key_id = entry.get("key_id")
    if not key_id:
        return None
    pub_path = _KEYSTORE_DIR / key_id / version_id / "public.pem"
    try:
        if not pub_path.exists():
            return None
        return pub_path.read_bytes()
    except OSError:
        return None


def active_key_version_for_tenant(tenant: str) -> Optional[str]:
    """The ACTIVE key version of a tenant's key family, or None."""
    data = _read_key_registry()
    if not data:
        return None
    for entry in (data.get("key_families") or {}).get(tenant, []):
        if entry.get("state") == "ACTIVE":
            return entry.get("version_id")
    return None


def parse_signature_field(field: bytes) -> Tuple[str, bytes]:
    """Parse a v2 signature field into (key_version, signature_bytes).

    Layout: 1-byte key_version length (1..32), key_version UTF-8,
    64-byte Ed25519 signature; the field must be exactly that long.
    Anything else is malformed (TUBZ_SIG_INVALID).
    """
    if len(field) < 1 + 1 + ED25519_SIG_LEN:
        raise TubzIntegrityError(
            "TUBZ_SIG_INVALID",
            f"v2 signature field too short: {len(field)} bytes",
        )
    kv_len = field[0]
    if kv_len < 1 or kv_len > MAX_KEY_VERSION_LEN:
        raise TubzIntegrityError(
            "TUBZ_SIG_INVALID",
            f"v2 key_version length {kv_len} outside 1..{MAX_KEY_VERSION_LEN}",
        )
    if len(field) != 1 + kv_len + ED25519_SIG_LEN:
        raise TubzIntegrityError(
            "TUBZ_SIG_INVALID",
            f"v2 signature field length {len(field)} != 1 + {kv_len} + 64",
        )
    try:
        key_version = field[1 : 1 + kv_len].decode("utf-8")
    except UnicodeDecodeError:
        raise TubzIntegrityError(
            "TUBZ_SIG_INVALID", "v2 key_version is not valid UTF-8"
        )
    signature = field[1 + kv_len :]
    return key_version, signature


def build_signature_field(key_version: str, signature: bytes) -> bytes:
    """Assemble a v2 signature field from a key version + 64-byte sig."""
    kv_bytes = key_version.encode("utf-8")
    if not 1 <= len(kv_bytes) <= MAX_KEY_VERSION_LEN:
        raise TubzIntegrityError(
            "TUBZ_SIG_INVALID",
            f"key_version length {len(kv_bytes)} outside 1..{MAX_KEY_VERSION_LEN}",
        )
    if len(signature) != ED25519_SIG_LEN:
        raise TubzIntegrityError(
            "TUBZ_SIG_INVALID",
            f"Ed25519 signature must be {ED25519_SIG_LEN} bytes, got {len(signature)}",
        )
    return bytes([len(kv_bytes)]) + kv_bytes + signature


def canonical_prefix(
    version: int,
    bundle_uuid: uuid.UUID,
    tick: int,
    vector_count: int,
    vector_dim: int,
    payload_hash: bytes,
) -> bytes:
    """The canonical 68-byte header prefix the v2 signature covers.

    sig_len is excluded; payload_hash binds the payload. The writer
    never signs raw payload bytes (design G1).
    """
    return struct.pack(
        "<4sH16sQIH32s",
        TUBZ_MAGIC,
        version,
        bundle_uuid.bytes,
        tick,
        vector_count,
        vector_dim,
        payload_hash,
    )


class TubzHeader:
    """Fixed-size 256-byte header for binary .tubz files."""

    def __init__(
        self,
        bundle_uuid: uuid.UUID,
        tick: int,
        vector_count: int,
        payload_hash: bytes,
        version: int = TUBZ_VERSION,
        vector_dim: int = VECTOR_DIMENSION,
        signature: bytes = b"",
        key_version: Optional[str] = None,
        signature_bytes: bytes = b"",
    ):
        self.bundle_uuid = bundle_uuid
        self.tick = tick
        self.vector_count = vector_count
        self.payload_hash = payload_hash
        self.version = version
        self.vector_dim = vector_dim
        self.signature = signature
        # Structured v2 parse (None / b"" for v1): the key version named
        # by the signature field and the 64-byte Ed25519 signature.
        self.key_version = key_version
        self.signature_bytes = signature_bytes

    def pack(self) -> bytes:
        """Pack header attributes into a deterministic 256-byte header."""
        sig_bytes = self.signature or b""
        sig_len = len(sig_bytes)

        if sig_len > MAX_SIG_LEN:
            raise TubzIntegrityError(
                "TUBZ_SIG_LEN_INVALID",
                f"sig_len {sig_len} exceeds the 186-byte budget (R3.5)",
            )

        prefix_fmt = "<4sH16sQIH32sH"
        prefix = struct.pack(
            prefix_fmt,
            TUBZ_MAGIC,
            self.version,
            self.bundle_uuid.bytes,
            self.tick,
            self.vector_count,
            self.vector_dim,
            self.payload_hash,
            sig_len,
        )

        header_content = prefix + sig_bytes
        if len(header_content) > HEADER_SIZE:
            raise ValueError(f"Header size exceeded 256 bytes (current size: {len(header_content)})")

        padding = b"\x00" * (HEADER_SIZE - len(header_content))
        return header_content + padding

    @classmethod
    def unpack(cls, data: bytes) -> 'TubzHeader':
        """Unpack 256-byte header data and validate structure.

        Enforces, in R3.14 order: magic, version (R7.1, accepts {1, 2}),
        dimension (R3.4), sig_len bound (R3.5), zero padding (R3.8).
        For v2 the signature field is structurally parsed (malformed ->
        TUBZ_SIG_INVALID). Fails closed at the first violation; no header
        is returned on any failure.
        """
        if len(data) < HEADER_SIZE:
            raise TubzIntegrityError(
                "TUBZ_HEADER_INVALID", "Header buffer is smaller than 256 bytes"
            )

        magic, version, uuid_bytes, tick, vec_count, vec_dim, payload_hash, sig_len = struct.unpack_from(
            "<4sH16sQIH32sH", data, 0
        )

        if magic != TUBZ_MAGIC:
            raise TubzIntegrityError(
                "TUBZ_HEADER_INVALID", f"Invalid magic identifier {magic}"
            )

        if version not in TUBZ_VERSIONS:
            raise TubzIntegrityError(
                "TUBZ_VERSION_UNSUPPORTED",
                f"Unsupported version {version}; only versions 1 and 2 are valid (R7.1)",
            )

        if vec_dim != VECTOR_DIMENSION:
            raise TubzIntegrityError(
                "TUBZ_DIMENSION_INVALID",
                f"vector_dim {vec_dim} != {VECTOR_DIMENSION} (R3.4)",
            )

        if sig_len > MAX_SIG_LEN:
            raise TubzIntegrityError(
                "TUBZ_SIG_LEN_INVALID",
                f"sig_len {sig_len} exceeds the 186-byte budget (R3.5)",
            )

        offset = struct.calcsize("<4sH16sQIH32sH")
        if any(data[offset + sig_len:HEADER_SIZE]):
            raise TubzIntegrityError(
                "TUBZ_PADDING_INVALID", "Non-zero padding bytes in header (R3.8)"
            )

        bundle_uuid = uuid.UUID(bytes=uuid_bytes)
        signature = data[offset : offset + sig_len] if sig_len > 0 else b""

        key_version = None
        signature_bytes = b""
        if version == TUBZ_VERSION_V2:
            # v2 REQUIRES a signature field; a malformed field is a
            # structural failure, not an authentication failure.
            key_version, signature_bytes = parse_signature_field(signature)

        return cls(
            bundle_uuid=bundle_uuid,
            tick=tick,
            vector_count=vec_count,
            payload_hash=payload_hash,
            version=version,
            vector_dim=vec_dim,
            signature=signature,
            key_version=key_version,
            signature_bytes=signature_bytes,
        )


class TubzHandle:
    """Snapshot handle to a binary .tubz file.

    The handle serves the exact bytes that were verified at read time
    (R3.13 stable snapshot): the file is read fully into memory, the
    payload hash is verified against that snapshot, and get_vector()
    serves the snapshot — never a live file mapping. A later mutation
    of the file on disk cannot change what this handle serves.

    Trust markers: v1 reads are integrity-only (authenticated=False,
    integrity_only=True). A v2 read that verifies against the supplied
    trust set carries authenticated=True, integrity_only=False, plus
    key_version and signer (the key id / tenant).
    """

    def __init__(
        self,
        file_path: str,
        header: TubzHeader,
        snapshot: bytes,
        authenticated: bool = False,
        key_version: Optional[str] = None,
        signer: Optional[str] = None,
    ):
        self.file_path = file_path
        self.header = header
        self._snapshot = snapshot
        self.authenticated = authenticated
        self.integrity_only = not authenticated
        self.key_version = key_version
        self.signer = signer
        # No memory map or open file is retained (snapshot semantics, R3.13).
        # Kept as None for attribute compatibility with the former mmap handle.
        self.mm = None
        self._file_obj = None

    def get_vector(self, index: int) -> Tuple[int, ...]:
        """Fetch vector at 0-indexed position as a tuple of 160 u64 words."""
        if self._snapshot is None:
            raise ValueError("TUBZ_HANDLE_CLOSED: Handle has been closed")
        if index < 0 or index >= self.header.vector_count:
            raise IndexError(f"INDEX_OUT_OF_BOUNDS: Index {index} out of range (0-{self.header.vector_count - 1})")

        start_offset = HEADER_SIZE + (index * VECTOR_BYTES)
        end_offset = start_offset + VECTOR_BYTES

        slice_bytes = self._snapshot[start_offset:end_offset]
        return struct.unpack(f"<{U64_PER_VECTOR}Q", slice_bytes)

    def close(self) -> None:
        """Release the snapshot. The handle holds no OS resources."""
        self._snapshot = None


def _resolve_trusted_keys(trusted_keys) -> Dict[str, Dict[str, Any]]:
    """Normalize the trusted-keys argument to the design's mapping shape.

    Accepts a dict {key_version: {public_key_pem, tenant}} or a path to a
    TOML file of that shape. Anything else cannot name a key version and
    fails closed (TUBZ_UNTRUSTED).
    """
    if isinstance(trusted_keys, dict):
        return trusted_keys
    if isinstance(trusted_keys, (str, os.PathLike)):
        import tomllib

        try:
            with open(trusted_keys, "rb") as f:
                data = tomllib.load(f)
        except (OSError, ValueError) as exc:
            raise TubzIntegrityError(
                "TUBZ_UNTRUSTED", f"cannot load trusted-keys file {trusted_keys}: {exc}"
            )
        if not isinstance(data, dict):
            raise TubzIntegrityError(
                "TUBZ_UNTRUSTED", f"trusted-keys file {trusted_keys} is not a mapping"
            )
        return data
    raise TubzIntegrityError(
        "TUBZ_UNTRUSTED",
        "trusted_keys must be a mapping {key_version: {public_key_pem, tenant}} "
        "or a path to a TOML file of that shape",
    )


def _resolve_trust_entry_pem(entry: Any) -> Optional[bytes]:
    """Resolve a trust entry's public_key_pem to PEM bytes.

    The entry may be a dict {public_key_pem, tenant} or a bare PEM
    (str/bytes). public_key_pem may be inline PEM or a path to a PEM file.
    Returns None when the entry cannot be resolved.
    """
    pem_value = None
    if isinstance(entry, dict):
        pem_value = entry.get("public_key_pem")
    elif isinstance(entry, (str, bytes)):
        pem_value = entry
    if pem_value is None:
        return None
    if isinstance(pem_value, bytes):
        return pem_value
    if isinstance(pem_value, str):
        if pem_value.strip().startswith("-----BEGIN"):
            return pem_value.encode("utf-8")
        try:
            with open(pem_value, "rb") as f:
                return f.read()
        except OSError:
            return None
    return None


def _verify_ed25519(public_pem: bytes, signature: bytes, payload: bytes) -> bool:
    """Verify an Ed25519 signature with the primitive directly (D-006-7).

    Fail-closed: any load or verification failure returns False.
    """
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519

        public_key = serialization.load_pem_public_key(public_pem)
        if not isinstance(public_key, ed25519.Ed25519PublicKey):
            return False
        public_key.verify(signature, payload)
        return True
    except Exception:
        return False


def write_tubz(
    bundle_uuid: Union[str, uuid.UUID],
    tick: int,
    vectors: Sequence[Sequence[int]],
    out_path: str,
    private_key_pem: Optional[bytes] = None,
    key_version: Optional[str] = None,
) -> str:
    """
    Serializes vectors into a deterministic binary .tubz file.
    Each vector must be a sequence of 160 u64 integers.

    v1 (key_version=None): the writer emits sig_len = 0 (R3.10); this
    format has no signature mechanism, so no digest is written into the
    header "signature" field. ``private_key_pem`` is accepted for API
    compatibility and IGNORED — it cannot create a signature
    (MHTB-001 §5).

    v2 (key_version given): the writer signs the canonical 68-byte header
    prefix with that version via sign_payload_with_version() (design G1;
    the ``secret`` parameter is never passed, D-006-6) and emits a v2
    file whose signature field is the length-prefixed key_version + the
    64-byte Ed25519 signature. v2 REQUIRES a signature — there is no
    unsigned v2 file. Only ACTIVE keys sign: a version the local
    registry knows as RETIRED or REVOKED raises before anything is
    written; a version unknown to the local registry proceeds (the
    signer is governed by the keystore the writer resolves). A missing
    signing key raises before writing anything (no partial file).

    The write is atomic (R3.11): staged under a temporary name in the
    same directory, then atomically renamed into place, so no partial
    file ever appears at the destination.
    """
    if isinstance(bundle_uuid, str):
        bundle_uuid = uuid.UUID(bundle_uuid)

    vector_count = len(vectors)
    payload_buffer = bytearray()

    for vec in vectors:
        if len(vec) != U64_PER_VECTOR:
            raise ValueError(f"Vector length mismatch: expected {U64_PER_VECTOR} u64 words, got {len(vec)}")
        payload_buffer.extend(struct.pack(f"<{U64_PER_VECTOR}Q", *vec))

    payload_hash = hashlib.sha256(payload_buffer).digest()

    if key_version is None:
        # R3.10: no signature is emitted. private_key_pem is ignored (see docstring).
        header = TubzHeader(
            bundle_uuid=bundle_uuid,
            tick=tick,
            vector_count=vector_count,
            payload_hash=payload_hash,
            signature=b"",
        )
    else:
        # v2: only ACTIVE keys sign (design G1). The local registry is
        # consulted read-only; an unknown version proceeds (the writer's
        # keystore governs it).
        state = key_version_state(key_version)
        if state in ("RETIRED", "REVOKED"):
            raise ValueError(
                f"cannot sign with key version {key_version!r}: state is {state} "
                "(only ACTIVE keys sign)"
            )
        prefix = canonical_prefix(
            TUBZ_VERSION_V2, bundle_uuid, tick, vector_count,
            VECTOR_DIMENSION, payload_hash,
        )
        from mini_concierge.cli.core.crypto import sign_payload_with_version

        # D-006-6: the secret parameter is never passed and never used.
        record = sign_payload_with_version(prefix, version_id=key_version)
        signature = bytes.fromhex(record["signature"])
        field = build_signature_field(key_version, signature)
        header = TubzHeader(
            bundle_uuid=bundle_uuid,
            tick=tick,
            vector_count=vector_count,
            payload_hash=payload_hash,
            version=TUBZ_VERSION_V2,
            signature=field,
            key_version=key_version,
            signature_bytes=signature,
        )

    header_bytes = header.pack()

    dir_name = os.path.dirname(out_path)
    if dir_name:
        os.makedirs(dir_name, exist_ok=True)

    # R3.11 atomic write: stage in the same directory (same filesystem),
    # fsync, then atomically rename into place. The staging file carries
    # the same effective mode a plain open() would create (0666 & ~umask).
    _umask = os.umask(0)
    os.umask(_umask)
    tmp_fd, tmp_path = tempfile.mkstemp(dir=dir_name or ".", prefix=".tubz-tmp-")
    try:
        os.chmod(tmp_path, 0o666 & ~_umask)
        with os.fdopen(tmp_fd, "wb") as f:
            f.write(header_bytes)
            f.write(payload_buffer)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, out_path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise

    return out_path


def reseal_tubz(path: str, key_version: str, out_path: str) -> str:
    """Re-sign a v1 bundle with an operator-held key (D-005-7 reseal).

    Reads the v1 file (integrity-only), then writes the same vectors,
    uuid, and tick as a v2 file signed with ``key_version``. The input
    file is never modified in place; re-sealing an already-v2 file
    raises (there is nothing to upgrade — v2 is already authenticated).
    """
    handle = read_tubz(path)
    try:
        if handle.header.version != TUBZ_VERSION:
            raise ValueError(
                f"reseal requires a v1 file; {path} is version {handle.header.version}"
            )
        vectors = [list(handle.get_vector(i)) for i in range(handle.header.vector_count)]
        return write_tubz(
            bundle_uuid=handle.header.bundle_uuid,
            tick=handle.header.tick,
            vectors=vectors,
            out_path=out_path,
            key_version=key_version,
        )
    finally:
        handle.close()


def read_tubz(file_path: str, trusted_keys=None) -> TubzHandle:
    """
    Reads a .tubz file into a verified snapshot and returns a TubzHandle.

    v1 — INTEGRITY ONLY (MHTB-001 §1.3, §2.5): structure and the SHA-256
    payload checksum. The payload hash is a checksum, never authenticity
    evidence. The returned handle is marked untrusted
    (handle.authenticated is False, handle.integrity_only is True).
    Supplying ``trusted_keys`` — an empty list, a non-empty list, or any
    trust set — rejects a v1 read with TUBZ_UNTRUSTED (v1 behavior
    unchanged). Only ``trusted_keys=None`` performs the legacy
    integrity-only read.

    v2 — AUTHENTICATED (design G1): the signature field is verified
    against the supplied trust set (a mapping key_version ->
    {public_key_pem, tenant}, or a path to a TOML file of that shape).
    ``trusted_keys=None`` -> TUBZ_UNTRUSTED (v2 never does a legacy
    integrity-only read). Unknown key_version, REVOKED key, bad
    signature, or an unresolvable trust entry -> TUBZ_UNTRUSTED. A
    malformed signature field -> TUBZ_SIG_INVALID (raised at header
    parse). On success the handle carries authenticated=True,
    integrity_only=False, key_version, and signer (the key id / tenant).

    Check order (R3.14): size bounds -> magic -> version -> dimension ->
    sig_len -> padding -> vector-count bound -> exact length -> payload
    hash -> trust decision. The v1 integrity check runs before any
    signature logic, so a tampered payload is TUBZ_HASH_MISMATCH even
    on a v2 file. Fails closed at the first failure; no handle on any
    failure.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    # R3.14: size bounds first (R8.2 file-size limit, before any mapping/hashing).
    try:
        file_size = os.path.getsize(file_path)
    except OSError:
        raise FileNotFoundError(f"File not found: {file_path}")
    if file_size < HEADER_SIZE:
        raise TubzIntegrityError(
            "TUBZ_HEADER_INVALID", "File size is smaller than 256-byte header"
        )
    if file_size > MAX_FILE_SIZE:
        raise TubzIntegrityError(
            "TUBZ_FILE_TOO_LARGE",
            f"File size {file_size} exceeds MAX_FILE_SIZE {MAX_FILE_SIZE} (R8.2)",
        )

    with open(file_path, "rb") as f:
        header_bytes = f.read(HEADER_SIZE)
        if len(header_bytes) < HEADER_SIZE:
            raise TubzIntegrityError(
                "TUBZ_HEADER_INVALID", "File size is smaller than 256-byte header"
            )
        # unpack enforces magic -> version -> dimension -> sig_len -> padding.
        header = TubzHeader.unpack(header_bytes)

        # R8.1 vector-count bound, checked as soon as the header is known
        # and before any payload is read.
        if header.vector_count > MAX_VECTOR_COUNT:
            raise TubzIntegrityError(
                "TUBZ_COUNT_TOO_LARGE",
                f"vector_count {header.vector_count} exceeds MAX_VECTOR_COUNT {MAX_VECTOR_COUNT} (R8.1)",
            )

        expected_size = HEADER_SIZE + header.vector_count * VECTOR_BYTES
        if file_size != expected_size:
            if file_size < expected_size:
                raise TubzIntegrityError(
                    "TUBZ_PAYLOAD_TRUNCATED",
                    f"Expected {header.vector_count * VECTOR_BYTES} payload bytes, got {file_size - HEADER_SIZE}",
                )
            raise TubzIntegrityError(
                "TUBZ_LENGTH_MISMATCH",
                f"Expected {expected_size} bytes, got {file_size} (trailing bytes, R3.1)",
            )

        # R3.13 stable snapshot: read the whole file and verify the hash
        # against the snapshot; the handle serves the snapshot, never the
        # live file, so later on-disk mutation cannot change served bytes.
        f.seek(0)
        data = f.read()
        if len(data) != expected_size:
            raise TubzIntegrityError(
                "TUBZ_LENGTH_MISMATCH",
                f"File changed during read: expected {expected_size} bytes, got {len(data)}",
            )
        computed_hash = hashlib.sha256(data[HEADER_SIZE:]).digest()
        if computed_hash != header.payload_hash:
            raise TubzIntegrityError(
                "TUBZ_HASH_MISMATCH",
                f"Computed hash {computed_hash.hex()} != header hash {header.payload_hash.hex()}",
            )

    # Trust decision.
    if header.version == TUBZ_VERSION:
        # v1 behavior unchanged: any supplied trust set rejects the read.
        if trusted_keys is not None:
            raise TubzIntegrityError(
                "TUBZ_UNTRUSTED",
                "Authentication requested but v1 has no signature mechanism "
                "(App. A not adopted); the bundle is UNTRUSTED for all trust "
                "purposes (§6.5)",
            )
        return TubzHandle(file_path=file_path, header=header, snapshot=data)

    # v2: the trust set is mandatory and must verify the signature.
    if trusted_keys is None:
        raise TubzIntegrityError(
            "TUBZ_UNTRUSTED",
            "v2 bundle requires a trusted-keys set; trusted_keys=None "
            "never performs a legacy integrity-only read for v2",
        )
    trust = _resolve_trusted_keys(trusted_keys)
    key_version = header.key_version
    entry = trust.get(key_version) if key_version else None
    if entry is None:
        raise TubzIntegrityError(
            "TUBZ_UNTRUSTED",
            f"key_version {key_version!r} is not in the trusted set",
        )
    # REVOKED keys never verify (design G1; D-006-8). A version unknown
    # to the local registry is governed by the trusted set alone.
    if key_version_state(key_version) == "REVOKED":
        raise TubzIntegrityError(
            "TUBZ_UNTRUSTED",
            f"key_version {key_version!r} is REVOKED and never verifies",
        )
    public_pem = _resolve_trust_entry_pem(entry)
    if public_pem is None:
        raise TubzIntegrityError(
            "TUBZ_UNTRUSTED",
            f"cannot resolve a public key for key_version {key_version!r}",
        )
    prefix = canonical_prefix(
        TUBZ_VERSION_V2,
        header.bundle_uuid,
        header.tick,
        header.vector_count,
        header.vector_dim,
        header.payload_hash,
    )
    if not _verify_ed25519(public_pem, header.signature_bytes, prefix):
        raise TubzIntegrityError(
            "TUBZ_UNTRUSTED",
            f"Ed25519 signature verification failed for key_version {key_version!r}",
        )
    signer = None
    if isinstance(entry, dict):
        signer = entry.get("tenant")
    if not signer:
        signer = key_version_key_id(key_version) or key_version
    return TubzHandle(
        file_path=file_path,
        header=header,
        snapshot=data,
        authenticated=True,
        key_version=key_version,
        signer=signer,
    )


class MiniHDCStore:
    """Read-only handle cache over the durable registry (design G6).

    safe for concurrent reads; all writes go through the durable registry.
    The cache loads handles from the registry's ``bundles``
    table at startup (see load_from_registry), serves handles from
    memory under a real threading.Lock, and never owns durability:
    clear() clears only the cache, never the registry. A handle that
    was never registered has no place here — add_bundle() caches an
    already-registered handle; registration itself is the registry's
    job (DurableRegistry.seal_bundle / sweep_orphans).
    """

    _instance: Optional['MiniHDCStore'] = None
    _instance_lock = threading.Lock()

    def __init__(self):
        self._bundles: Dict[str, TubzHandle] = {}
        self._lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> 'MiniHDCStore':
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """Drop the singleton (tests only)."""
        with cls._instance_lock:
            cls._instance = None

    def load_from_registry(self, registry, trusted_keys=None) -> Dict[str, Any]:
        """Populate the cache from the durable registry's bundles table.

        v1 bundles load integrity-only; v2 bundles load against a trust
        set built from the local key registry for their recorded
        key_version (or the caller-supplied trusted_keys). A bundle whose
        file is missing or fails verification is skipped with a warning —
        the cache never fails a whole startup over one bad bundle; the
        registry row is retained and bundle_status() reports it.
        Returns {"loaded": n, "skipped": [uuids]}.
        """
        import logging

        log = logging.getLogger(__name__)
        loaded = 0
        skipped = []
        for row in registry.list_bundles():
            bundle_uuid = row["bundle_uuid"]
            file_path = row["file_path"]
            try:
                if not os.path.exists(file_path):
                    raise FileNotFoundError(f"bundle file missing: {file_path}")
                keys = trusted_keys
                if row.get("key_version") and keys is None:
                    pem = key_version_public_pem(row["key_version"])
                    if pem is None:
                        raise TubzIntegrityError(
                            "TUBZ_UNTRUSTED",
                            f"no local public key for {row['key_version']!r}",
                        )
                    keys = {
                        row["key_version"]: {
                            "public_key_pem": pem,
                            "tenant": row.get("tenant"),
                        }
                    }
                handle = read_tubz(file_path, trusted_keys=keys)
            except Exception as exc:
                log.warning(
                    "MiniHDCStore: skipping bundle %s (%s)", bundle_uuid, exc
                )
                skipped.append(bundle_uuid)
                continue
            self.add_bundle(bundle_uuid, handle)
            loaded += 1
        return {"loaded": loaded, "skipped": skipped}

    def add_bundle(self, uuid_str: str, handle: TubzHandle) -> None:
        """Cache an already-registered handle (not a registration)."""
        norm_uuid = str(uuid.UUID(uuid_str))
        with self._lock:
            self._bundles[norm_uuid] = handle

    def get_bundle(self, uuid_str: str) -> Optional[TubzHandle]:
        norm_uuid = str(uuid.UUID(uuid_str))
        with self._lock:
            return self._bundles.get(norm_uuid)

    def get_vector(self, uuid_str: str, index: int) -> Tuple[int, ...]:
        bundle = self.get_bundle(uuid_str)
        if not bundle:
            raise KeyError(f"TUBZ_NOT_LOADED: Bundle UUID {uuid_str} is not loaded in store")
        return bundle.get_vector(index)

    def list_bundles(self) -> List[Dict[str, Any]]:
        with self._lock:
            items = list(self._bundles.items())
        result = []
        for uuid_str, handle in items:
            try:
                file_size = os.path.getsize(handle.file_path)
            except OSError:
                file_size = -1
            result.append(
                {
                    "uuid": uuid_str,
                    "file_path": handle.file_path,
                    "vector_count": handle.header.vector_count,
                    "tick": handle.header.tick,
                    "dimension": handle.header.vector_dim,
                    "file_size": file_size,
                    "has_signature": len(handle.header.signature) > 0,
                    "authenticated": handle.authenticated,
                    "key_version": handle.key_version,
                    "signer": handle.signer,
                    "payload_hash": handle.header.payload_hash.hex(),
                }
            )
        return result

    def clear(self) -> None:
        """Clear only the cache. The durable registry is untouched."""
        with self._lock:
            handles = list(self._bundles.values())
            self._bundles.clear()
        for handle in handles:
            handle.close()
