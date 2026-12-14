from __future__ import annotations

import hashlib
import json
import logging
import os
import platform
import re
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from mini_concierge.cli.core.exceptions import IntegrityError

_log = logging.getLogger(__name__)

# Key registry location under repo
KEYSTORE_DIR = Path('.miniconcierge') / 'keys'
KEYSTORE_FILE = Path('.miniconcierge') / 'keys.json'

# TOML keys that must never appear in cleartext outputs
_REDACT_PATTERNS = re.compile(
    r'^(api_key|secret|password|token|private_key|api_secret|access_key|secret_key)$',
    re.IGNORECASE,
)

# Pattern matches assignment lines like:  api_key = "abc123"
_SENSITIVE_KEY_RE = re.compile(
    r'^(\s*(?:api_key|key|token|secret|password|api_secret|access_key|secret_key|auth)\s*=\s*)(.+)$',
    re.IGNORECASE | re.MULTILINE,
)


def generate_geometry_hash(directory_path: str) -> str:
    """
    Computes a recursive 'geometry poetry' hash of a directory.
    This acts as the deterministic fingerprint for a TUBz WORM capsule.
    """
    path = Path(directory_path)
    if not path.is_dir():
        raise IntegrityError(f"Path {directory_path} is not a directory.")

    # We use SHA-256 for deterministic geometric hashing
    hasher = hashlib.sha256()

    # Sort files to ensure deterministic hashing order
    for filepath in sorted(path.rglob('*')):
        if filepath.is_file():
            # Hash the relative file path to capture geometric structure
            rel_path = filepath.relative_to(path).as_posix()
            hasher.update(rel_path.encode('utf-8'))

            # Hash the file content
            with open(filepath, 'rb') as f:
                for chunk in iter(lambda: f.read(4096), b""):
                    hasher.update(chunk)

    return hasher.hexdigest()


def generate_keypair(passphrase: bytes | None = None) -> tuple[bytes, bytes]:
    """Generates an Ed25519 private/public keypair in PEM format.

    Args:
        passphrase: If provided, the private key PEM is encrypted with
            ``BestAvailableEncryption``. Pass ``None`` only for testing or
            CI environments where the env-var delivery model is used instead.
    """
    private_key = ed25519.Ed25519PrivateKey.generate()
    encryption: serialization.KeySerializationEncryption = (
        serialization.BestAvailableEncryption(passphrase)
        if passphrase
        else serialization.NoEncryption()
    )
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=encryption,
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return private_pem, public_pem


def _ensure_keystore() -> None:
    """Create the keystore directory and restrict its permissions to owner-only."""
    KEYSTORE_DIR.mkdir(parents=True, exist_ok=True)
    # Restrict directory and registry file to owner read/write/execute only
    if platform.system() != "Windows":
        KEYSTORE_DIR.chmod(0o700)
    elif os.environ.get("MINICONCIERGE_TEST_MODE") != "1":
        import subprocess
        username = os.environ.get("USERNAME", "")
        if username:
            subprocess.run(
                ["icacls", str(KEYSTORE_DIR), "/inheritance:r",
                 "/grant:r", f"{username}:(OI)(CI)F"],
                check=False, capture_output=True,
            )
    if not KEYSTORE_FILE.exists():
        KEYSTORE_FILE.write_text(json.dumps({"current": None, "keys": {}}), encoding='utf-8')
    if platform.system() != "Windows":
        KEYSTORE_FILE.chmod(0o600)


def register_keypair(key_id: str, private_pem: bytes, public_pem: bytes, base_dir: Path | None = None) -> Path:
    """Registers a keypair in the keystore under `key_id` and writes files to disk.

    Bridged to the versioned registry (D-003 C6): registration creates a new
    ACTIVE key version (`<key_id>-v<n>`) via the versioned lifecycle, so the
    signing resolver (which reads only `key_families` + dict `current`) can
    find the key. Re-registering an existing `key_id` rotates: the prior
    ACTIVE version is RETIRED and its material preserved. The legacy `keys`
    map is kept as a path mirror of the versioned entry.

    Returns the version directory where keys were written.
    """
    _ensure_keystore()

    from mini_concierge.cli.core.key_lifecycle import (
        load_registry,
        register_versioned_keypair,
    )

    registry = load_registry()
    existing = registry.get_versions_for_key_id(key_id)
    n = len(existing) + 1
    while registry.get_version(f"{key_id}-v{n}") is not None:
        n += 1
    version_id = f"{key_id}-v{n}"

    version_dir = register_versioned_keypair(
        key_id=key_id,
        version_id=version_id,
        private_pem=private_pem,
        public_pem=public_pem,
        rotation_reason="legacy-registration-bridge" if existing else None,
    )

    # Legacy mirror: keep the pre-versioning `keys` map pointing at the
    # versioned material so legacy readers keep resolving paths.
    priv_path = version_dir / 'private.pem'
    pub_path = version_dir / 'public.pem'
    data = json.loads(KEYSTORE_FILE.read_text(encoding='utf-8'))
    data.setdefault('keys', {})
    data['keys'][key_id] = {
        'private': str(priv_path.as_posix()),
        'public': str(pub_path.as_posix())
    }
    KEYSTORE_FILE.write_text(json.dumps(data), encoding='utf-8')
    return version_dir


def set_current_key(key_id: str) -> None:
    """Make `key_id` the current signing key.

    Bridged to the versioned registry (D-003 C6): activates the key's ACTIVE
    version (or latest non-REVOKED version) via the versioned lifecycle,
    which writes the dict `current` the signing resolver reads. A REVOKED
    version is never activated; a legacy-only entry (no versioned record)
    fails closed with a re-registration remedy instead of writing a
    bare-string `current` the resolver cannot use.
    """
    _ensure_keystore()

    from mini_concierge.cli.core.key_lifecycle import (
        load_registry,
        set_active_key_version,
    )
    from mini_concierge.cli.core.key_model import KeyState

    registry = load_registry()
    versions = registry.get_versions_for_key_id(key_id)
    if versions:
        target = None
        for version in reversed(versions):
            if version.state == KeyState.ACTIVE:
                target = version
                break
        if target is None:
            for version in reversed(versions):
                if version.state != KeyState.REVOKED:
                    target = version
                    break
        if target is None:
            raise FileNotFoundError(
                f"Key id {key_id} has no usable (non-revoked) version in keystore"
            )
        set_active_key_version(target.version_id)
        return

    data = json.loads(KEYSTORE_FILE.read_text(encoding='utf-8'))
    data.setdefault('keys', {})
    if key_id in data['keys']:
        raise FileNotFoundError(
            f"Key id {key_id} is registered only in the legacy keystore schema "
            "and is not signable; re-register the keypair to migrate it into "
            "the versioned registry"
        )
    raise FileNotFoundError(f"Key id {key_id} not found in keystore")


def get_current_key_id() -> str | None:
    from mini_concierge.cli.core.key_lifecycle import get_current_key_id as _get_current_key_id
    return _get_current_key_id()


def get_key_paths(key_id: str | None = None) -> tuple[Path | None, Path | None]:
    from mini_concierge.cli.core.key_lifecycle import (
        get_current_key_paths,
        get_version_paths,
        load_registry,
    )

    if key_id is None:
        return get_current_key_paths()

    # If key_id is provided, find the active version for that key_id
    registry = load_registry()
    versions = registry.get_versions_for_key_id(key_id)
    if not versions:
        return None, None

    # Find the ACTIVE version
    for v in reversed(versions):
        if v.state.value == "ACTIVE":
            return get_version_paths(v.version_id)

    # No ACTIVE version: never hand out non-ACTIVE private material
    # (C6 hardening). Public resolution is preserved for verification.
    _priv, pub = get_version_paths(versions[-1].version_id)
    return None, pub


def get_all_keys() -> dict:
    """Return the keystore keys mapping (key_id -> {private, public})."""
    from mini_concierge.cli.core.key_lifecycle import get_version_paths, load_registry

    registry = load_registry()
    result = {}
    for key_id, versions in registry.key_families.items():
        # Get the active version
        for v in reversed(versions):
            if v.state.value == "ACTIVE":
                priv, pub = get_version_paths(v.version_id)
                if priv and pub:
                    result[key_id] = {'private': str(priv), 'public': str(pub)}
                break
        else:
            # No active version: expose the public half only — non-ACTIVE
            # private material is never handed out (C6 hardening).
            if versions:
                v = versions[-1]
                _priv, pub = get_version_paths(v.version_id)
                if pub:
                    result[key_id] = {'private': None, 'public': str(pub)}
    return result


def _enforce_registry_revocation(
    pem_bytes: bytes | None, candidate_path: str | None
) -> None:
    """Fail closed when operator-supplied material is registry-known and
    its version is not ACTIVE (C6 hardening, R-1a).

    Read-only: parses the registry JSON directly and never creates
    keystore state. A positive match is by resolved path under
    ``KEYSTORE_DIR/<key_id>/<version_id>/private.pem`` or by SHA-256 of
    the PEM bytes against the stored private-key hash. No match (or an
    absent/unreadable registry) means operator-provisioned external
    material, which proceeds exactly as before.
    """
    try:
        from mini_concierge.cli.core import key_lifecycle as _kl

        registry_file = _kl.KEYSTORE_REGISTRY_FILE
        if not registry_file.exists():
            return
        data = json.loads(registry_file.read_text(encoding='utf-8'))
        pem_hash = hashlib.sha256(pem_bytes).hexdigest() if pem_bytes else None
        resolved_candidate = (
            Path(candidate_path).resolve() if candidate_path else None
        )
        for key_id, versions in data.get('key_families', {}).items():
            for version in versions:
                version_id = version.get('version_id')
                matched = False
                if resolved_candidate is not None:
                    expected = (
                        _kl.KEYSTORE_DIR / key_id / str(version_id) / 'private.pem'
                    ).resolve()
                    matched = resolved_candidate == expected
                if not matched and pem_hash is not None:
                    matched = pem_hash == version.get('private_key_hash')
                if matched:
                    state = version.get('state')
                    if state != 'ACTIVE':
                        raise ValueError(
                            f"Key version {version_id} is {state}; "
                            "non-ACTIVE keys must not sign. "
                            "Register a new keypair before signing."
                        )
                    return
    except ValueError:
        raise
    except Exception:
        # Unreadable registry: no positive match can be established;
        # registry-mediated paths remain guarded elsewhere.
        return


def sign_payload(payload_bytes: bytes, secret: str | None = None, key_path: str | None = None) -> str:
    """
    Signs a payload using Ed25519.

    Behavior
    -------
    - Preferred path: use a registered Ed25519 key from the environment overrides,
      local keystore, or an explicit `key_path` if one is provided.
    - No insecure HMAC fallback is allowed. Callers must have a registered key
      before signing. Use `cli.commands.keygen` to generate and register one.
    - `secret` is accepted only for backward compatibility with the current
      signature; it is NOT used for signing.
    """
    passphrase_str = os.environ.get("MINICONCIERGE_KEY_PASSPHRASE")
    passphrase_bytes = passphrase_str.encode("utf-8") if passphrase_str else None

    private_key = None
    operator_pem: bytes | None = None
    operator_path: str | None = None

    # 1. Check environment overrides first
    env_priv = os.environ.get("MINICONCIERGE_PRIVATE_KEY_PEM") or os.environ.get("MINICONCIERGE_PRIVATE_KEY")
    if env_priv:
        if env_priv.strip().startswith("-----BEGIN"):
            operator_pem = env_priv.encode("utf-8")
            private_key = serialization.load_pem_private_key(operator_pem, password=passphrase_bytes)
        elif os.path.exists(env_priv):
            operator_path = env_priv
            with open(env_priv, "rb") as f:
                operator_pem = f.read()
            private_key = serialization.load_pem_private_key(operator_pem, password=passphrase_bytes)

    # 2. Check explicit key_path or keystore paths if not loaded via env
    if not private_key:
        resolved_key_path = key_path
        if not resolved_key_path:
            # Fail closed if the registry's current version is REVOKED:
            # revocation must stop new signatures on the registry path
            # (D-003 C6 bridge contract, revocation clause). Verification
            # is unaffected; historical signatures remain verifiable.
            from mini_concierge.cli.core.key_lifecycle import load_registry
            from mini_concierge.cli.core.key_model import KeyState

            current_version = load_registry().get_current_version()
            if current_version is not None and current_version.state == KeyState.REVOKED:
                raise FileNotFoundError(
                    "The current signing key version is REVOKED. "
                    "Register a new keypair before signing."
                )
            priv, _pub = get_key_paths()
            resolved_key_path = str(priv) if priv else None

        if not resolved_key_path or not os.path.exists(resolved_key_path):
            raise FileNotFoundError(
                "No signing key is registered for miniConcierge. "
                "Generate a keypair first with `python -m cli.main keygen generate <key_id>`."
            )

        with open(resolved_key_path, "rb") as f:
            key_bytes = f.read()
        if key_path:
            operator_pem = key_bytes
            operator_path = resolved_key_path
        private_key = serialization.load_pem_private_key(key_bytes, password=passphrase_bytes)

    # Operator-supplied material (env PEM or explicit key_path) that
    # positively matches a non-ACTIVE registry version must not sign
    # (C6 hardening, R-1a). Registry-resolved material is guarded by
    # the resolver gating above.
    if operator_pem is not None or operator_path is not None:
        _enforce_registry_revocation(operator_pem, operator_path)

    if isinstance(private_key, ed25519.Ed25519PrivateKey):
        signature = private_key.sign(payload_bytes)
        return signature.hex()

    raise TypeError("Registered private key is not Ed25519. miniConcierge requires Ed25519.")


def verify_payload(
    payload_bytes: bytes,
    signature_hex: str,
    public_key_path: str | None = None,
    secret: str | None = None,
) -> bool:
    """
    Verifies a payload signature using Ed25519.

    Behavior
    -------
    - Preferred path: use the public key paired from the environment overrides,
      registered private key, or an explicit `public_key_path`.
    - No insecure HMAC fallback is allowed.
    """
    public_key = None

    # 1. Check environment overrides first
    env_pub = os.environ.get("MINICONCIERGE_PUBLIC_KEY_PEM") or os.environ.get("MINICONCIERGE_PUBLIC_KEY")
    if env_pub:
        if env_pub.strip().startswith("-----BEGIN"):
            try:
                public_key = serialization.load_pem_public_key(env_pub.encode("utf-8"))
            except Exception:
                pass
        elif os.path.exists(env_pub):
            try:
                with open(env_pub, "rb") as f:
                    public_key = serialization.load_pem_public_key(f.read())
            except Exception:
                pass

    # 2. Check explicit path or keystore paths if not loaded via env
    if not public_key:
        resolved_pub_path = public_key_path
        if not resolved_pub_path:
            _priv, pub = get_key_paths()
            resolved_pub_path = str(pub) if pub else None

        if not resolved_pub_path or not os.path.exists(resolved_pub_path):
            raise FileNotFoundError(
                "No verification key is registered for miniConcierge. "
                "Generate a keypair first with `python -m cli.main keygen generate <key_id>`."
            )

        try:
            with open(resolved_pub_path, "rb") as f:
                public_key = serialization.load_pem_public_key(f.read())
        except OSError as exc:
            _log.warning("verify_payload: key file unreadable — %s", exc)
            raise

    try:
        if isinstance(public_key, ed25519.Ed25519PublicKey):
            public_key.verify(bytes.fromhex(signature_hex), payload_bytes)
            return True
        raise TypeError("Registered public key is not Ed25519.")
    except InvalidSignature:
        return False  # legitimate cryptographic mismatch — not an error
    except (ValueError, TypeError) as exc:
        _log.debug("verify_payload: bad input — %s", exc)
        return False


def verify_signature(
    payload_bytes: bytes,
    signature_hex: str,
    secret: str | None = None,
    public_key_path: str | None = None,
) -> bool:
    """Verifies a signature via Ed25519-backed verify_payload."""
    return verify_payload(payload_bytes, signature_hex, public_key_path=public_key_path, secret=secret)


# ============================================================================
# P0-5: VERSIONED SIGNING AND VERIFICATION (IMMUTABLE KEY LINEAGE)
# ============================================================================


def sign_payload_with_version(
    payload_bytes: bytes,
    version_id: str | None = None,
    secret: str | None = None,
    key_path: str | None = None,
) -> dict[str, str]:
    """Sign a payload and return signature record with version information.
    
    This is the P0-5 versioned signature function that records which key
    version was used. Enables historical signature verification after rotation.
    
    Returns a dict with:
    {
        "signature": "hex_signature",
        "key_version": "production-v1",
        "algorithm": "sha256+ed25519-v1",
        "signed_at": "ISO8601_timestamp",
        "signed_content_hash": "sha256_hash_of_payload"
    }
    """
    from datetime import datetime, timezone

    from mini_concierge.cli.core.key_lifecycle import (
        get_current_version_id,
        get_version_paths,
        load_registry,
    )
    from mini_concierge.cli.core.key_model import KeyState

    # Determine which key version to use
    if not version_id:
        version_id = get_current_version_id()
        if not version_id:
            raise FileNotFoundError(
                "No active key version. Generate a keypair first with "
                "`python -m cli.main keygen generate --key-id <id>`."
            )

    # Choke-point state gate (C6 hardening): only ACTIVE versions sign.
    # Unknown versions keep the fail-closed FileNotFoundError below.
    version = load_registry().get_version(version_id)
    if version is not None and version.state != KeyState.ACTIVE:
        raise ValueError(
            f"Key version {version_id} is {version.state.value}; "
            "non-ACTIVE keys must not sign. "
            "Register a new keypair before signing."
        )

    # Get the private key for this version
    priv_path, _pub_path = get_version_paths(version_id)
    if not priv_path:
        raise FileNotFoundError(f"Key version {version_id} not found")

    # Sign the payload
    signature_hex = sign_payload(payload_bytes, secret=secret, key_path=str(priv_path))

    # Compute content hash
    content_hash = hashlib.sha256(payload_bytes).hexdigest()

    # Return versioned signature record
    return {
        "signature": signature_hex,
        "key_version": version_id,
        "algorithm": "sha256+ed25519-v1",
        "signed_at": datetime.now(timezone.utc).isoformat(),
        "signed_content_hash": content_hash,
    }


def verify_payload_with_version(
    payload_bytes: bytes,
    signature_hex: str,
    key_version: str,
    public_key_path: str | None = None,
    secret: str | None = None,
) -> bool:
    """Verify a signature using a specific key version.
    
    This enables historical signature verification. You can verify a signature
    made with production-v1 even after rotating to production-v2 and beyond.
    
    Args:
        payload_bytes: The original payload
        signature_hex: The signature in hex format
        key_version: The specific version to verify against (e.g. 'production-v1')
        public_key_path: Optional override path (if not using registry)
        secret: Optional secret (for backward compatibility)
    
    Returns:
        True if signature is valid, False otherwise
    """
    from mini_concierge.cli.core.key_lifecycle import get_version_paths

    # First try to resolve from registry
    if not public_key_path:
        _priv_path, pub_path = get_version_paths(key_version)
        public_key_path = str(pub_path) if pub_path else None

    if not public_key_path:
        _log.warning(f"Key version {key_version} not found in registry")
        return False

    return verify_payload(
        payload_bytes,
        signature_hex,
        public_key_path=public_key_path,
        secret=secret,
    )


def redact_config(toml_str: str) -> str:
    """Replace values of sensitive keys in a TOML-formatted string with
    ``[REDACTED]``.

    Keys matched (case-insensitive): ``api_key``, ``key``, ``token``,
    ``secret``, ``password``, ``api_secret``, ``access_key``, ``secret_key``,
    ``auth``.

    Example::

        api_key = "abc123"  →  api_key = [REDACTED]
    """
    return _SENSITIVE_KEY_RE.sub(r'\1[REDACTED]', toml_str)
