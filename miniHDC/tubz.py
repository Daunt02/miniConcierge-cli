"""
miniHDC TUBz Binary Format Engine (v1.0 / v2.36)
Provides binary serialization, snapshot deserialization, integrity checks
(SHA-256 payload checksum), and the MiniHDCStore vector registry.

TRUST NOTE (MHTB-001 §1.3, §6.5): this format has NO signature mechanism.
The header "signature" field is a redundant payload checksum, not
authenticity evidence. Nothing in this module authenticates a bundle:
reads are integrity-only (structure + payload hash), and any request
for authentication fails closed. See read_tubz.
"""

import os
import struct
import tempfile
import uuid
import hashlib
from typing import List, Dict, Tuple, Optional, Any, Sequence, Union

# Header Constants
TUBZ_MAGIC = b"MHTB"
TUBZ_VERSION = 1
HEADER_SIZE = 256
VECTOR_DIMENSION = 10240
U64_PER_VECTOR = 160  # 10240 / 64 bits = 160 u64 words
VECTOR_BYTES = 1280    # 160 * 8 bytes = 1280 bytes

# Spec §8 limits (MHTB-001, stated judgments, frozen per repair definition DQ-4)
MAX_VECTOR_COUNT = 65536
MAX_PAYLOAD_BYTES = 83886080   # 80 MiB
MAX_FILE_SIZE = 83886336       # HEADER_SIZE + MAX_VECTOR_COUNT * VECTOR_BYTES
MAX_SIG_LEN = 186              # HEADER_SIZE - 70-byte fixed prefix


class TubzIntegrityError(ValueError):
    """Coded integrity/trust failure (REC-12; modeled on B's TubzIntegrityError).

    A ValueError subclass, so callers catching ValueError keep working.
    ``code`` names the failure (TUBZ_HEADER_INVALID, TUBZ_VERSION_UNSUPPORTED,
    TUBZ_DIMENSION_INVALID, TUBZ_SIG_LEN_INVALID, TUBZ_PADDING_INVALID,
    TUBZ_FILE_TOO_LARGE, TUBZ_COUNT_TOO_LARGE, TUBZ_LENGTH_MISMATCH,
    TUBZ_PAYLOAD_TRUNCATED, TUBZ_HASH_MISMATCH, TUBZ_UNTRUSTED); the
    message carries human-readable detail.
    """

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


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
    ):
        self.bundle_uuid = bundle_uuid
        self.tick = tick
        self.vector_count = vector_count
        self.payload_hash = payload_hash
        self.version = version
        self.vector_dim = vector_dim
        self.signature = signature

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

        Enforces, in R3.14 order: magic, version (R7.1), dimension (R3.4),
        sig_len bound (R3.5), zero padding (R3.8). Fails closed at the
        first violation; no header is returned on any failure.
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

        if version != TUBZ_VERSION:
            raise TubzIntegrityError(
                "TUBZ_VERSION_UNSUPPORTED",
                f"Unsupported version {version}; only version 1 is valid (R7.1)",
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

        return cls(
            bundle_uuid=bundle_uuid,
            tick=tick,
            vector_count=vec_count,
            payload_hash=payload_hash,
            version=version,
            vector_dim=vec_dim,
            signature=signature,
        )


class TubzHandle:
    """Snapshot handle to a binary .tubz file.

    The handle serves the exact bytes that were verified at read time
    (R3.13 stable snapshot): the file is read fully into memory, the
    payload hash is verified against that snapshot, and get_vector()
    serves the snapshot — never a live file mapping. A later mutation
    of the file on disk cannot change what this handle serves.
    """

    def __init__(self, file_path: str, header: TubzHeader, snapshot: bytes):
        self.file_path = file_path
        self.header = header
        self._snapshot = snapshot
        # Trust markers (MHTB-001 §6.5 / §2.5; repair W8): every read this
        # module performs is integrity-only. No bundle is ever authenticated
        # here — there is no signature mechanism to authenticate with.
        # Callers MUST NOT treat a handle as proof of authenticity or
        # trusted provenance.
        self.authenticated = False
        self.integrity_only = True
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


def write_tubz(
    bundle_uuid: Union[str, uuid.UUID],
    tick: int,
    vectors: Sequence[Sequence[int]],
    out_path: str,
    private_key_pem: Optional[bytes] = None,
) -> str:
    """
    Serializes vectors into a deterministic binary .tubz file.
    Each vector must be a sequence of 160 u64 integers.

    The writer emits sig_len = 0 (R3.10): this format has no signature
    mechanism, so no digest is written into the header "signature" field.
    ``private_key_pem`` is accepted for API compatibility and IGNORED —
    it cannot create a signature (MHTB-001 §5). The write is atomic
    (R3.11): staged under a temporary name in the same directory, then
    atomically renamed into place, so no partial file ever appears at
    the destination.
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

    # R3.10: no signature is emitted. private_key_pem is ignored (see docstring).
    header = TubzHeader(
        bundle_uuid=bundle_uuid,
        tick=tick,
        vector_count=vector_count,
        payload_hash=payload_hash,
        signature=b"",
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


def read_tubz(file_path: str, trusted_keys: Optional[List[bytes]] = None) -> TubzHandle:
    """
    Reads a .tubz file into a verified snapshot and returns a TubzHandle.

    INTEGRITY ONLY (MHTB-001 §1.3, §2.5): this reader verifies structure
    and the SHA-256 payload checksum. The payload hash is a checksum,
    never authenticity evidence. The returned handle is marked untrusted
    (handle.authenticated is False, handle.integrity_only is True);
    nothing here authenticates a bundle.

    AUTHENTICATION (MHTB-001 §6.5, fail-closed): if ``trusted_keys`` is
    supplied — an empty list or a non-empty list — the read is REJECTED.
    No native signature mechanism exists (App. A not adopted), so no
    bundle can authenticate; an empty root set is an explicit deny-all.
    Only ``trusted_keys=None`` (not supplied) performs the legacy
    integrity-only read.

    Check order (R3.14): size bounds -> magic -> version -> dimension ->
    sig_len -> padding -> vector-count bound -> exact length -> payload
    hash. Fails closed at the first failure; no handle on any failure.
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

    # Trust decision (§3.1): authentication was requested -> fail closed.
    # No native signature mechanism exists, so no bundle can authenticate.
    if trusted_keys is not None:
        raise TubzIntegrityError(
            "TUBZ_UNTRUSTED",
            "Authentication requested but no signature mechanism exists for MHTB "
            "bundles (App. A not adopted); the bundle is UNTRUSTED for all trust "
            "purposes (§6.5)",
        )

    return TubzHandle(file_path=file_path, header=header, snapshot=data)


class MiniHDCStore:
    """Thread-safe in-memory map from bundle UUIDs to active handles."""

    _instance: Optional['MiniHDCStore'] = None

    def __init__(self):
        self._bundles: Dict[str, TubzHandle] = {}

    @classmethod
    def get_instance(cls) -> 'MiniHDCStore':
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def add_bundle(self, uuid_str: str, handle: TubzHandle) -> None:
        norm_uuid = str(uuid.UUID(uuid_str))
        self._bundles[norm_uuid] = handle

    def get_bundle(self, uuid_str: str) -> Optional[TubzHandle]:
        norm_uuid = str(uuid.UUID(uuid_str))
        return self._bundles.get(norm_uuid)

    def get_vector(self, uuid_str: str, index: int) -> Tuple[int, ...]:
        bundle = self.get_bundle(uuid_str)
        if not bundle:
            raise KeyError(f"TUBZ_NOT_LOADED: Bundle UUID {uuid_str} is not loaded in store")
        return bundle.get_vector(index)

    def list_bundles(self) -> List[Dict[str, Any]]:
        result = []
        for uuid_str, handle in self._bundles.items():
            result.append(
                {
                    "uuid": uuid_str,
                    "file_path": handle.file_path,
                    "vector_count": handle.header.vector_count,
                    "tick": handle.header.tick,
                    "dimension": handle.header.vector_dim,
                    "file_size": os.path.getsize(handle.file_path),
                    "has_signature": len(handle.header.signature) > 0,
                    "payload_hash": handle.header.payload_hash.hex(),
                }
            )
        return result

    def clear(self) -> None:
        for handle in self._bundles.values():
            handle.close()
        self._bundles.clear()
