from __future__ import annotations

import hashlib
import hmac
import logging
import platform
import re
import os
import stat
from pathlib import Path
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.hazmat.primitives import serialization
from mini_concierge.cli.core.exceptions import IntegrityError
from mini_concierge.cli.core.key_lifecycle import _KEYSTORE_GUARD, _keystore_override
import json

_log = logging.getLogger(__name__)

# Key registry location.
#
# The keystore is rooted at ``.miniconcierge/`` *relative to the process
# working directory* unless overridden. This CWD-relative default is
# historical (the keystore was designed to live beside the repository it
# serves); it is preserved for compatibility but is now explicit and
# configurable:
#
# - Set the ``MINICONCIERGE_KEYSTORE`` environment variable to redirect the
#   keystore base directory (it will contain ``keys/`` and ``keys.json``).
# - ``register_keypair(..., base_dir=...)`` redirects a single call.
#
# Every function that writes key material resolves the location through
# :func:`resolve_keystore_base` and logs the resolved directory, so the
# filesystem side effect is observable instead of implicit.
KEYSTORE_DIR = Path('.miniconcierge') / 'keys'
KEYSTORE_FILE = Path('.miniconcierge') / 'keys.json'

#: Environment variable that overrides the keystore base directory.
KEYSTORE_ENV_VAR = 'MINICONCIERGE_KEYSTORE'


def resolve_keystore_base() -> Path:
    """Return the keystore base directory (contains ``keys/`` and ``keys.json``).

    Precedence: ``MINICONCIERGE_KEYSTORE`` environment override first, then
    the ``KEYSTORE_DIR`` module constant (so test fixtures and explicit
    configuration that patch the constant keep working; the base is the
    parent of ``KEYSTORE_DIR``), which defaults to the historical
    CWD-relative ``.miniconcierge/`` directory.
    """
    override = _keystore_override()
    if override:
        return Path(override)
    return KEYSTORE_DIR.parent


def _keystore_paths(base: Path | None = None) -> tuple[Path, Path]:
    """Return ``(keystore_dir, keystore_registry_file)``.

    Precedence: explicit ``base`` argument, ``MINICONCIERGE_KEYSTORE``
    environment override, then the ``KEYSTORE_DIR``/``KEYSTORE_FILE``
    module constants (patchable by tests and configuration).
    """
    if base is not None:
        return base / 'keys', base / 'keys.json'
    override = _keystore_override()
    if override:
        root = Path(override)
        return root / 'keys', root / 'keys.json'
    return KEYSTORE_DIR, KEYSTORE_FILE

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


def _ensure_keystore(base: Path | None = None) -> tuple[Path, Path]:
    """Create the keystore directory and restrict its permissions to owner-only.

    The location is resolved via :func:`resolve_keystore_base` (honoring
    ``MINICONCIERGE_KEYSTORE``) or taken from ``base`` when given, and is
    logged so the filesystem side effect is explicit. Returns
    ``(keystore_dir, keystore_registry_file)``.
    """
    keystore_dir, keystore_file = _keystore_paths(base)
    keystore_dir.mkdir(parents=True, exist_ok=True)
    # Restrict directory and registry file to owner read/write/execute only
    if platform.system() != "Windows":
        keystore_dir.chmod(0o700)
    elif os.environ.get("MINICONCIERGE_TEST_MODE") != "1":
        import subprocess
        username = os.environ.get("USERNAME", "")
        if username:
            subprocess.run(
                ["icacls", str(keystore_dir), "/inheritance:r",
                 "/grant:r", f"{username}:(OI)(CI)F"],
                check=False, capture_output=True,
            )
    if not keystore_file.exists():
        keystore_file.write_text(json.dumps({"current": None, "keys": {}}), encoding='utf-8')
    if platform.system() != "Windows":
        keystore_file.chmod(0o600)
    _log.info("keystore ensured at %s", keystore_dir.parent)
    return keystore_dir, keystore_file


def register_keypair(key_id: str, private_pem: bytes, public_pem: bytes, base_dir: Path | None = None) -> Path:
    """Registers a keypair in the keystore under `key_id` and writes files to disk.

    This is a thin adapter over the versioned :mod:`key_lifecycle` registry --
    the single registry that :func:`sign_payload` / :func:`verify_payload`
    read. Registering here therefore makes the key immediately usable for
    signing (previously the legacy ``keys`` dict was written but never read
    by the signing path).

    When ``base_dir`` is provided it is used as the keystore base directory
    (containing ``keys/`` and ``keys.json``); otherwise the location resolved
    by :func:`resolve_keystore_base` is used.

    Returns the version directory where keys were written.
    """
    from mini_concierge.cli.core import key_lifecycle as kl

    # Temporarily redirect the keystore base for this single call via the
    # documented environment override. The guard is held for the entire
    # window so no concurrent thread can observe a half-redirected base;
    # the previous value is always restored (even on exception).
    with _KEYSTORE_GUARD:
        prev_override = os.environ.get(KEYSTORE_ENV_VAR)
        if base_dir is not None:
            os.environ[KEYSTORE_ENV_VAR] = str(base_dir)
        try:
            existing = [v.version_id for v in kl.list_key_versions(key_id)]
            n = 1
            version_id = f"{key_id}-v{n}"
            while version_id in existing:
                n += 1
                version_id = f"{key_id}-v{n}"
            version_dir = kl.register_versioned_keypair(
                key_id, version_id, private_pem, public_pem,
                rotation_reason="registered via crypto.register_keypair",
            )
            kl.set_active_key_version(version_id)
            return version_dir
        finally:
            if base_dir is not None:
                if prev_override is None:
                    os.environ.pop(KEYSTORE_ENV_VAR, None)
                else:
                    os.environ[KEYSTORE_ENV_VAR] = prev_override


def set_current_key(key_id: str) -> None:
    """Marks `key_id` as the current signing key.

    Activates the latest version registered for `key_id` in the versioned
    registry (the registry :func:`sign_payload` reads).
    """
    from mini_concierge.cli.core import key_lifecycle as kl

    versions = kl.list_key_versions(key_id)
    if not versions:
        raise FileNotFoundError(f"Key id {key_id} not found in keystore")
    # Prefer an already-ACTIVE version; otherwise activate the latest.
    target = None
    for v in reversed(versions):
        if v.state.value == "ACTIVE":
            target = v
            break
    if target is None:
        target = versions[-1]
        kl.set_active_key_version(target.version_id)
    _log.info("current key set to %s (%s)", key_id, target.version_id)


def get_current_key_id() -> str | None:
    from mini_concierge.cli.core.key_lifecycle import get_current_key_id as _get_current_key_id
    return _get_current_key_id()


def get_key_paths(key_id: str | None = None) -> tuple[Path | None, Path | None]:
    from mini_concierge.cli.core.key_lifecycle import get_current_key_paths, get_version_paths, get_current_version_id, load_registry
    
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
    
    # Fallback to latest version
    return get_version_paths(versions[-1].version_id)


def get_all_keys() -> dict:
    """Return the keystore keys mapping (key_id -> {private, public})."""
    from mini_concierge.cli.core.key_lifecycle import load_registry, get_version_paths
    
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
            # No active version, use latest
            if versions:
                v = versions[-1]
                priv, pub = get_version_paths(v.version_id)
                if priv and pub:
                    result[key_id] = {'private': str(priv), 'public': str(pub)}
    return result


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

    # 1. Check environment overrides first
    env_priv = os.environ.get("MINICONCIERGE_PRIVATE_KEY_PEM") or os.environ.get("MINICONCIERGE_PRIVATE_KEY")
    if env_priv:
        if env_priv.strip().startswith("-----BEGIN"):
            private_key = serialization.load_pem_private_key(env_priv.encode("utf-8"), password=passphrase_bytes)
        elif os.path.exists(env_priv):
            with open(env_priv, "rb") as f:
                private_key = serialization.load_pem_private_key(f.read(), password=passphrase_bytes)

    # 2. Check explicit key_path or keystore paths if not loaded via env
    if not private_key:
        resolved_key_path = key_path
        if not resolved_key_path:
            priv, _pub = get_key_paths()
            resolved_key_path = str(priv) if priv else None

        if not resolved_key_path or not os.path.exists(resolved_key_path):
            raise FileNotFoundError(
                "No signing key is registered for miniConcierge. "
                "Generate a keypair first with `python -m cli.main keygen generate <key_id>`."
            )

        with open(resolved_key_path, "rb") as f:
            private_key = serialization.load_pem_private_key(f.read(), password=passphrase_bytes)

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
    )
    
    # Determine which key version to use
    if not version_id:
        version_id = get_current_version_id()
        if not version_id:
            raise FileNotFoundError(
                "No active key version. Generate a keypair first with "
                "`python -m cli.main keygen generate --key-id <id>`."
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
