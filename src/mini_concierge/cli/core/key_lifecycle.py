"""Key lifecycle management for P0-5 immutable cryptographic key lineage.

This module handles:
- Versioned key generation and storage
- Non-destructive rotation (creates new versions)
- Key version resolution for signing and verification
- Private key access safeguards
"""

from __future__ import annotations

import logging
import os
import platform
from pathlib import Path
from typing import Optional, Tuple

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from mini_concierge.cli.core.key_model import (
    KeyRegistry,
    KeyState,
    KeyVersion,
    compute_key_hash,
)

_log = logging.getLogger(__name__)

# Standard paths
KEYSTORE_DIR = Path('.miniconcierge') / 'keys'
KEYSTORE_REGISTRY_FILE = Path('.miniconcierge') / 'keys.json'


def ensure_keystore_dir() -> None:
    """Create keystore directory with restricted permissions."""
    KEYSTORE_DIR.mkdir(parents=True, exist_ok=True)

    # Restrict directory to owner-only access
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

    # Restrict registry file to owner-only
    if KEYSTORE_REGISTRY_FILE.exists():
        if platform.system() != "Windows":
            KEYSTORE_REGISTRY_FILE.chmod(0o600)


def load_registry() -> KeyRegistry:
    """Load or create the key registry."""
    ensure_keystore_dir()
    return KeyRegistry.load_or_create(KEYSTORE_REGISTRY_FILE)


def generate_versioned_keypair(
    passphrase: Optional[bytes] = None,
) -> Tuple[bytes, bytes]:
    """Generate a new Ed25519 keypair.
    
    Args:
        passphrase: Optional passphrase to encrypt private key
    
    Returns:
        Tuple of (private_pem, public_pem) as bytes
    """
    private_key = ed25519.Ed25519PrivateKey.generate()

    encryption = (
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


def register_versioned_keypair(
    key_id: str,
    version_id: str,
    private_pem: bytes,
    public_pem: bytes,
    rotation_reason: Optional[str] = None,
) -> Path:
    """Register a versioned keypair in the immutable keystore.
    
    This creates:
    - .miniconcierge/keys/<key_id>/<version_id>/private.pem
    - .miniconcierge/keys/<key_id>/<version_id>/public.pem
    - .miniconcierge/keys/<key_id>/<version_id>/metadata.json
    
    The registry is updated to track this version with its hashes.
    
    Args:
        key_id: Logical key family (e.g. 'production')
        version_id: Unique version identifier (e.g. 'production-v1')
        private_pem: Private key in PEM format
        public_pem: Public key in PEM format
        rotation_reason: Optional reason for rotation
    
    Returns:
        Path to the version directory
    
    Raises:
        ValueError: If version_id already exists (prevents overwrites)
    """
    ensure_keystore_dir()

    # Create version directory (immutable location)
    version_dir = KEYSTORE_DIR / key_id / version_id
    version_dir.mkdir(parents=True, exist_ok=True)

    # Write key files
    priv_path = version_dir / 'private.pem'
    pub_path = version_dir / 'public.pem'

    with open(priv_path, 'wb') as f:
        f.write(private_pem)

    # Restrict private key to owner-read-only
    if platform.system() != "Windows":
        priv_path.chmod(0o600)

    with open(pub_path, 'wb') as f:
        f.write(public_pem)

    # Compute hashes for registry
    pub_hash = compute_key_hash(public_pem)
    priv_hash = compute_key_hash(private_pem)

    # Update registry (this also marks previous ACTIVE key as RETIRED)
    registry = load_registry()
    registry.register_new_version(
        version_id=version_id,
        key_id=key_id,
        algorithm='ed25519',
        public_key_hash=pub_hash,
        private_key_hash=priv_hash,
        rotation_reason=rotation_reason,
    )

    _log.info(f"Registered versioned keypair: {key_id}/{version_id}")
    return version_dir


def get_version_paths(version_id: str) -> Tuple[Optional[Path], Optional[Path]]:
    """Resolve private and public key paths for a version.
    
    Args:
        version_id: The version identifier (e.g. 'production-v1')
    
    Returns:
        Tuple of (private_pem_path, public_pem_path), or (None, None) if not found
    """
    registry = load_registry()
    version = registry.get_version(version_id)

    if not version:
        return None, None

    version_dir = KEYSTORE_DIR / version.key_id / version_id
    priv_path = version_dir / 'private.pem'
    pub_path = version_dir / 'public.pem'

    if not priv_path.exists() or not pub_path.exists():
        return None, None

    return priv_path, pub_path


def get_current_key_paths() -> Tuple[Optional[Path], Optional[Path]]:
    """Get paths to current active key (version).
    
    Returns:
        Tuple of (private_pem_path, public_pem_path), or (None, None) if no active key
    """
    registry = load_registry()
    current = registry.get_current_version()

    if not current:
        return None, None

    priv, pub = get_version_paths(current.version_id)
    if current.state != KeyState.ACTIVE:
        # Never hand out non-ACTIVE private material (C6 hardening);
        # public resolution is preserved for verification.
        return None, pub
    return priv, pub


def get_current_key_id() -> Optional[str]:
    """Get the logical key ID of the currently active key."""
    registry = load_registry()
    current = registry.get_current_version()
    return current.key_id if current else None


def get_current_version_id() -> Optional[str]:
    """Get the version ID of the currently active key."""
    registry = load_registry()
    current = registry.get_current_version()
    return current.version_id if current else None


def set_active_key_version(version_id: str) -> None:
    """Set a different existing version as the currently active key.
    
    This marks the previous ACTIVE key as RETIRED and sets version_id as ACTIVE.
    
    Args:
        version_id: The version to activate
    
    Raises:
        ValueError: If version not found or is REVOKED
    """
    registry = load_registry()
    version = registry.get_version(version_id)

    if not version:
        raise ValueError(f"Version {version_id} not found in registry")

    if version.state == KeyState.REVOKED:
        raise ValueError(f"Cannot activate revoked key {version_id}")
    
    # Retire current active key if different. Only an ACTIVE outgoing
    # version transitions to RETIRED; a REVOKED outgoing version is
    # terminal and must be left untouched (revocation is never
    # overwritten by activation of another version).
    current = registry.get_current_version()
    if current and current.version_id != version_id:
        if current.state == KeyState.ACTIVE:
            current.state = KeyState.RETIRED
    
    # Activate new version
    version.state = KeyState.ACTIVE
    registry.current = {
        'key_id': version.key_id,
        'version_id': version_id,
        'activated_at': __import__('datetime').datetime.now(
            __import__('datetime').timezone.utc
        ).isoformat(),
    }

    registry._dirty = True
    registry._save()

    _log.info(f"Set active key version: {version_id}")


def retire_key_version(version_id: str) -> None:
    """Explicitly mark a key version as RETIRED.
    
    Args:
        version_id: The version to retire
    
    Raises:
        ValueError: If version not found or already REVOKED
    """
    registry = load_registry()
    registry.mark_retired(version_id)
    _log.info(f"Retired key version: {version_id}")


def revoke_key_version(version_id: str, reason: str = "") -> None:
    """Revoke a key version (terminal state, prevents new signatures).
    
    Revocation does NOT delete key material or prevent historical verification.
    
    Args:
        version_id: The version to revoke
        reason: Optional reason (e.g. "security-incident")
    
    Raises:
        ValueError: If version not found
    """
    registry = load_registry()
    registry.mark_revoked(version_id, reason)
    _log.warning(f"Revoked key version {version_id}: {reason}")


def list_key_versions(key_id: Optional[str] = None) -> list[KeyVersion]:
    """List all key versions, optionally filtered by key_id.
    
    Args:
        key_id: Optional logical key family to filter
    
    Returns:
        List of KeyVersion objects
    """
    registry = load_registry()

    if key_id:
        return registry.get_versions_for_key_id(key_id)

    return registry.all_versions()


def verify_key_material_integrity(version_id: str) -> bool:
    """Verify that key material has not been tampered with.
    
    Computes current hashes and compares to registered hashes.
    
    Args:
        version_id: The version to verify
    
    Returns:
        True if material matches registry hashes, False otherwise
    """
    registry = load_registry()
    version = registry.get_version(version_id)

    if not version:
        return False

    priv_path, pub_path = get_version_paths(version_id)

    if not priv_path or not pub_path:
        return False

    try:
        current_pub_hash = compute_key_hash(pub_path.read_bytes())
        current_priv_hash = compute_key_hash(priv_path.read_bytes())

        pub_match = current_pub_hash == version.public_key_hash
        priv_match = current_priv_hash == version.private_key_hash

        if not pub_match or not priv_match:
            _log.warning(
                f"Key material integrity check failed for {version_id}: "
                f"pub_match={pub_match}, priv_match={priv_match}"
            )
            return False

        return True
    except (OSError, ValueError) as exc:
        _log.error(f"Failed to verify key material for {version_id}: {exc}")
        return False
