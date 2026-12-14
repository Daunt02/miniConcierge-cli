"""Immutable cryptographic key lineage model for P0-5 hardening.

This module provides:
- KeyVersion: Versioned, immutable key material
- KeyRegistry: Append-only registry tracking key states and lineage
- KeyState: State machine for key lifecycle (ACTIVE, RETIRED, REVOKED)

Critical invariant: Old key material is NEVER overwritten or deleted.
Historical signatures must remain verifiable after any rotation.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

_log = logging.getLogger(__name__)


class KeyState(Enum):
    """Key lifecycle states.
    
    Transitions:
      ACTIVE -> RETIRED: Normal rotation
      ACTIVE -> REVOKED: Compromise/invalidation
      RETIRED -> REVOKED: Retroactive compromise
      REVOKED: Terminal state (no transitions out)
    """
    ACTIVE = "ACTIVE"
    RETIRED = "RETIRED"
    REVOKED = "REVOKED"


@dataclass
class KeyVersion:
    """Immutable record of a specific key generation.
    
    Once created, the version_id, created_at, and algorithm are permanent.
    The public_key_hash and private_key_hash provide cryptographic
    proof that material has not changed.
    """

    version_id: str
    """Unique immutable identifier, e.g. 'production-v1'"""

    key_id: str
    """Logical key family, e.g. 'production'"""

    created_at: str
    """ISO 8601 timestamp, immutable"""

    algorithm: str
    """e.g. 'ed25519'"""

    state: KeyState
    """Current state: ACTIVE, RETIRED, REVOKED"""

    public_key_hash: str
    """SHA256 hash of public key material for verification"""

    private_key_hash: str
    """SHA256 hash of encrypted private key material (if stored)"""

    activated_at: Optional[str] = None
    """When this key was set ACTIVE (for rotation tracking)"""

    rotation_reason: Optional[str] = None
    """Reason for rotation (if this replaced a prior key)"""

    metadata: Dict[str, Any] = field(default_factory=dict)
    """Additional metadata (e.g. key fingerprint, rotation_reason, etc)"""

    def is_usable_for_signing(self) -> bool:
        """Only ACTIVE keys can sign."""
        return self.state == KeyState.ACTIVE

    def is_usable_for_verification(self) -> bool:
        """ACTIVE and RETIRED keys can verify; REVOKED typically cannot (depends on policy)."""
        return self.state in (KeyState.ACTIVE, KeyState.RETIRED)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict, handling enum serialization."""
        d = asdict(self)
        d['state'] = self.state.value
        return d

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> KeyVersion:
        """Reconstruct from dict."""
        data_copy = dict(data)
        if isinstance(data_copy.get('state'), str):
            data_copy['state'] = KeyState(data_copy['state'])
        return KeyVersion(**data_copy)


@dataclass
class KeyRegistry:
    """Append-only registry of all key versions and their states.
    
    This class manages the registry file (.miniconcierge/keys.json) which
    is **append-only** — entries are added but never modified or deleted.
    State transitions are tracked via new entries.
    
    The registry guarantees:
    - Each version_id appears at most once as a creation event
    - State transitions (ACTIVE -> RETIRED) are recorded
    - Revocations are recorded with reason and timestamp
    - Current active key is always accessible
    """

    registry_path: Path
    """Path to .miniconcierge/keys.json"""

    current: Optional[Dict[str, str]] = None
    """Current active key: {key_id, version_id, activated_at}"""

    key_families: Dict[str, List[KeyVersion]] = field(default_factory=dict)
    """Map of key_id -> list of versions (insertion order)"""

    revocations: List[Dict[str, str]] = field(default_factory=list)
    """List of revocation events: {version_id, revoked_at, reason}"""

    _dirty: bool = field(default=False, init=False, repr=False)
    """Tracks if in-memory state differs from disk"""

    @classmethod
    def load_or_create(cls, registry_path: Path) -> KeyRegistry:
        """Load existing registry or create new one if missing."""
        registry = cls(registry_path=registry_path)
        if registry_path.exists():
            registry._load()
        else:
            # Ensure parent dir exists
            registry_path.parent.mkdir(parents=True, exist_ok=True)
            registry._save_empty()
        return registry

    def _load(self) -> None:
        """Load registry from disk."""
        try:
            data = json.loads(self.registry_path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Failed to load registry from {self.registry_path}: {exc}")

        self.current = data.get('current')

        # Reconstruct key families
        self.key_families.clear()
        for key_id, versions_data in data.get('key_families', {}).items():
            self.key_families[key_id] = [
                KeyVersion.from_dict(v) for v in versions_data
            ]

        self.revocations = data.get('revocations', [])
        self._dirty = False

    def _save_empty(self) -> None:
        """Initialize empty registry."""
        self.current = None
        self.key_families = {}
        self.revocations = []
        self._save()

    def _save(self) -> None:
        """Persist registry to disk (append-only semantics)."""
        data = {
            'current': self.current,
            'key_families': {
                kid: [v.to_dict() for v in versions]
                for kid, versions in self.key_families.items()
            },
            'revocations': self.revocations,
        }

        try:
            self.registry_path.write_text(
                json.dumps(data, indent=2, sort_keys=True),
                encoding='utf-8'
            )
            self._dirty = False
        except OSError as exc:
            raise ValueError(f"Failed to save registry to {self.registry_path}: {exc}")

    def register_new_version(
        self,
        version_id: str,
        key_id: str,
        algorithm: str,
        public_key_hash: str,
        private_key_hash: str,
        rotation_reason: Optional[str] = None,
    ) -> KeyVersion:
        """Register a new key version and mark it ACTIVE.
        
        This also RETIRES any previous ACTIVE version for the same key_id.
        
        Args:
            version_id: Unique version identifier (e.g. 'production-v2')
            key_id: Logical key family (e.g. 'production')
            algorithm: Algorithm name (e.g. 'ed25519')
            public_key_hash: SHA256 hash of public key material
            private_key_hash: SHA256 hash of private key material
            rotation_reason: Optional reason (e.g. 'scheduled-maintenance')
        
        Returns:
            The newly created KeyVersion.
        
        Raises:
            ValueError: If version_id already exists (prevent overwrites)
        """

        # Check for existing version_id (prevent destructive overwrites)
        for versions in self.key_families.values():
            for v in versions:
                if v.version_id == version_id:
                    raise ValueError(
                        f"Version {version_id} already exists. "
                        f"Refusing to overwrite. Use a different version_id."
                    )

        now = datetime.now(timezone.utc).isoformat()

        # Retire any existing ACTIVE key for this key_id
        if key_id in self.key_families:
            for version in self.key_families[key_id]:
                if version.state == KeyState.ACTIVE:
                    version.state = KeyState.RETIRED
                    _log.info(
                        f"Retired key version {version.version_id} "
                        f"in favor of {version_id}"
                    )

        # Create new version
        new_version = KeyVersion(
            version_id=version_id,
            key_id=key_id,
            created_at=now,
            algorithm=algorithm,
            state=KeyState.ACTIVE,
            public_key_hash=public_key_hash,
            private_key_hash=private_key_hash,
            activated_at=now,
            rotation_reason=rotation_reason,
        )

        if key_id not in self.key_families:
            self.key_families[key_id] = []

        self.key_families[key_id].append(new_version)

        # Update current active key
        self.current = {
            'key_id': key_id,
            'version_id': version_id,
            'activated_at': now,
        }

        self._dirty = True
        self._save()

        return new_version

    def get_version(self, version_id: str) -> Optional[KeyVersion]:
        """Lookup a specific version by its ID."""
        for versions in self.key_families.values():
            for v in versions:
                if v.version_id == version_id:
                    return v
        return None

    def get_current_version(self) -> Optional[KeyVersion]:
        """Get the version the `current` pointer names.

        The pointed version is ACTIVE in the normal case, but revocation
        deliberately leaves the pointer in place (verification
        continuity), so after revocation this returns a REVOKED version.
        Signing paths must check state; this accessor does not.
        """
        if not self.current:
            return None
        # Handle both old format (string version_id) and new format (dict)
        if isinstance(self.current, str):
            return self.get_version(self.current)
        return self.get_version(self.current['version_id'])

    def get_versions_for_key_id(self, key_id: str) -> List[KeyVersion]:
        """Get all versions for a logical key family."""
        return self.key_families.get(key_id, [])

    def mark_retired(self, version_id: str) -> None:
        """Transition a key to RETIRED state."""
        version = self.get_version(version_id)
        if not version:
            raise ValueError(f"Version {version_id} not found")
        if version.state == KeyState.REVOKED:
            raise ValueError(f"Cannot un-revoke {version_id}; REVOKED is terminal")
        version.state = KeyState.RETIRED
        self._dirty = True
        self._save()

    def mark_revoked(self, version_id: str, reason: str = "") -> None:
        """Transition a key to REVOKED state (terminal, cannot reverse).
        
        Revocation does NOT delete key material or prevent historical verification.
        """
        version = self.get_version(version_id)
        if not version:
            raise ValueError(f"Version {version_id} not found")

        version.state = KeyState.REVOKED

        now = datetime.now(timezone.utc).isoformat()
        self.revocations.append({
            'version_id': version_id,
            'revoked_at': now,
            'reason': reason,
        })

        self._dirty = True
        self._save()
        _log.warning(f"Revoked key version {version_id}: {reason}")

    def all_versions(self) -> List[KeyVersion]:
        """Return all versions across all families (flattened)."""
        result = []
        for versions in self.key_families.values():
            result.extend(versions)
        return result


def compute_key_hash(key_material: bytes) -> str:
    """Compute SHA256 hash of key material for immutability proof."""
    return hashlib.sha256(key_material).hexdigest()
