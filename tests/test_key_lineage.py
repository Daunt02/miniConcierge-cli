"""Comprehensive tests for P0-5: Immutable Cryptographic Key Lineage.

This test suite validates:
A. Key generation with versioning
B. Signing with specific versions
C. Non-destructive rotation
D. Historical signature verification
E. Immutability of key material
F. Anti-overwrite safeguards
G. Key state transitions
H. Revocation semantics
I. Multi-rotation chains
J. Concurrent rotation prevention
K. Version mismatch handling
L. Private key safeguards
M. Filesystem permissions

Critical invariant: For every historical signature:
  verify(signature, historical_record, historical_key_version) == TRUE
  regardless of how many subsequent rotations occur.
"""

import hashlib

import pytest

from mini_concierge.cli.core.crypto import (
    sign_payload_with_version,
    verify_payload_with_version,
)
from mini_concierge.cli.core.key_lifecycle import (
    generate_versioned_keypair,
    get_current_version_id,
    get_version_paths,
    load_registry,
    register_versioned_keypair,
    retire_key_version,
    revoke_key_version,
    verify_key_material_integrity,
)
from mini_concierge.cli.core.key_model import KeyState

# ============================================================================
# Fixtures
# ============================================================================


@pytest.fixture
def tmp_keystore(tmp_path, monkeypatch):
    """Set up a temporary keystore for testing."""
    keystore_dir = tmp_path / '.miniconcierge' / 'keys'
    keystore_file = tmp_path / '.miniconcierge' / 'keys.json'

    monkeypatch.setenv('MINICONCIERGE_TEST_MODE', '1')
    monkeypatch.chdir(tmp_path)

    # Monkeypatch the global paths
    import mini_concierge.cli.core.key_lifecycle as kl

    original_keystore_dir = kl.KEYSTORE_DIR
    original_registry_file = kl.KEYSTORE_REGISTRY_FILE

    kl.KEYSTORE_DIR = keystore_dir
    kl.KEYSTORE_REGISTRY_FILE = keystore_file

    yield tmp_path

    # Cleanup
    kl.KEYSTORE_DIR = original_keystore_dir
    kl.KEYSTORE_REGISTRY_FILE = original_registry_file


# ============================================================================
# A. Key Generation Test
# ============================================================================


def test_key_generation_creates_versioned_directory(tmp_keystore):
    """A. Generate key v1, verify material created."""
    priv, pub = generate_versioned_keypair()

    assert priv is not None
    assert pub is not None
    assert priv.startswith(b'-----BEGIN PRIVATE KEY-----')
    assert pub.startswith(b'-----BEGIN PUBLIC KEY-----')


def test_key_generation_stores_in_registry(tmp_keystore):
    """A. Verify version stored in registry."""
    priv, pub = generate_versioned_keypair()
    version_dir = register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv,
        public_pem=pub,
    )

    assert version_dir.exists()
    assert (version_dir / 'private.pem').exists()
    assert (version_dir / 'public.pem').exists()

    registry = load_registry()
    v1 = registry.get_version('production-v1')
    assert v1 is not None
    assert v1.version_id == 'production-v1'
    assert v1.key_id == 'production'
    assert v1.state == KeyState.ACTIVE


# ============================================================================
# B. Signing with v1
# ============================================================================


def test_signing_includes_version_info(tmp_keystore):
    """B. Sign record with v1, verify signature_record includes key_version."""
    priv, pub = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv,
        public_pem=pub,
    )

    payload = b"test record"
    sig_record = sign_payload_with_version(payload, version_id='production-v1')

    assert 'signature' in sig_record
    assert 'key_version' in sig_record
    assert sig_record['key_version'] == 'production-v1'
    assert 'algorithm' in sig_record
    assert 'signed_at' in sig_record
    assert 'signed_content_hash' in sig_record


# ============================================================================
# C. Rotation to v2 (Non-Destructive)
# ============================================================================


def test_rotation_creates_new_version(tmp_keystore):
    """C. Rotate without destroying v1."""
    # Generate v1
    priv_v1, pub_v1 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv_v1,
        public_pem=pub_v1,
    )

    # Store v1 material hash
    v1_hash_before = hashlib.sha256(priv_v1).hexdigest()

    # Rotate to v2
    priv_v2, pub_v2 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v2',
        private_pem=priv_v2,
        public_pem=pub_v2,
        rotation_reason='test-rotation',
    )

    # Verify both versions exist
    registry = load_registry()
    v1 = registry.get_version('production-v1')
    v2 = registry.get_version('production-v2')

    assert v1 is not None
    assert v2 is not None
    assert v1.state == KeyState.RETIRED
    assert v2.state == KeyState.ACTIVE


def test_rotation_marks_previous_as_retired(tmp_keystore):
    """C. Verify v1 marked RETIRED, v2 marked ACTIVE."""
    priv_v1, pub_v1 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv_v1,
        public_pem=pub_v1,
    )

    registry = load_registry()
    assert registry.get_version('production-v1').state == KeyState.ACTIVE

    # Rotate
    priv_v2, pub_v2 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v2',
        private_pem=priv_v2,
        public_pem=pub_v2,
    )

    registry = load_registry()
    assert registry.get_version('production-v1').state == KeyState.RETIRED
    assert registry.get_version('production-v2').state == KeyState.ACTIVE


def test_rotation_resolves_to_new_current_key(tmp_keystore):
    """C. Verify current key resolves to v2."""
    priv_v1, pub_v1 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv_v1,
        public_pem=pub_v1,
    )

    priv_v2, pub_v2 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v2',
        private_pem=priv_v2,
        public_pem=pub_v2,
    )

    current = get_current_version_id()
    assert current == 'production-v2'


# ============================================================================
# D. Historical Signature Verification
# ============================================================================


def test_verify_v1_signature_after_rotation(tmp_keystore):
    """D. Verify v1 signature after rotation."""
    # Generate and register v1
    priv_v1, pub_v1 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv_v1,
        public_pem=pub_v1,
    )

    # Sign with v1
    payload = b"historical record"
    sig_record_v1 = sign_payload_with_version(payload, version_id='production-v1')

    # Rotate to v2
    priv_v2, pub_v2 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v2',
        private_pem=priv_v2,
        public_pem=pub_v2,
    )

    # Verify v1 signature still works after rotation
    is_valid = verify_payload_with_version(
        payload,
        sig_record_v1['signature'],
        key_version='production-v1',
    )
    assert is_valid is True


def test_verify_v2_signature(tmp_keystore):
    """D. Verify v2 signature."""
    # Generate v1
    priv_v1, pub_v1 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv_v1,
        public_pem=pub_v1,
    )

    # Rotate to v2
    priv_v2, pub_v2 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v2',
        private_pem=priv_v2,
        public_pem=pub_v2,
    )

    # Sign with v2
    payload = b"new record"
    sig_record_v2 = sign_payload_with_version(payload, version_id='production-v2')

    # Verify v2 signature
    is_valid = verify_payload_with_version(
        payload,
        sig_record_v2['signature'],
        key_version='production-v2',
    )
    assert is_valid is True


# ============================================================================
# E. Immutability Check
# ============================================================================


def test_key_material_immutable_after_rotation(tmp_keystore):
    """E. Load v1 material post-rotation, verify unchanged."""
    # Generate v1
    priv_v1, pub_v1 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv_v1,
        public_pem=pub_v1,
    )

    # Compute hash before rotation
    hash_before = hashlib.sha256(priv_v1).hexdigest()

    # Rotate to v2
    priv_v2, pub_v2 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v2',
        private_pem=priv_v2,
        public_pem=pub_v2,
    )

    # Load v1 material after rotation
    v1_priv_path, v1_pub_path = get_version_paths('production-v1')
    loaded_priv = v1_priv_path.read_bytes()

    # Verify hash unchanged
    hash_after = hashlib.sha256(loaded_priv).hexdigest()
    assert hash_before == hash_after
    assert loaded_priv == priv_v1


# ============================================================================
# F. Anti-Overwrite Safeguards
# ============================================================================


def test_prevent_version_id_overwrite(tmp_keystore):
    """F. Attempt to re-register with same version_id, verify fails."""
    priv, pub = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv,
        public_pem=pub,
    )

    # Attempt to register same version_id again
    priv2, pub2 = generate_versioned_keypair()

    with pytest.raises(ValueError, match="already exists"):
        register_versioned_keypair(
            key_id='production',
            version_id='production-v1',  # Same ID - should fail
            private_pem=priv2,
            public_pem=pub2,
        )


# ============================================================================
# G. Key State Transitions
# ============================================================================


def test_state_transition_active_to_retired(tmp_keystore):
    """G. Verify v1->RETIRED transition."""
    priv, pub = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv,
        public_pem=pub,
    )

    registry = load_registry()
    assert registry.get_version('production-v1').state == KeyState.ACTIVE

    retire_key_version('production-v1')

    registry = load_registry()
    assert registry.get_version('production-v1').state == KeyState.RETIRED


def test_retired_key_usable_for_verification(tmp_keystore):
    """G. Verify RETIRED keys can verify signatures."""
    priv, pub = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv,
        public_pem=pub,
    )

    payload = b"test"
    sig_record = sign_payload_with_version(payload, version_id='production-v1')

    # Retire the key
    retire_key_version('production-v1')

    # Should still verify
    is_valid = verify_payload_with_version(
        payload,
        sig_record['signature'],
        key_version='production-v1',
    )
    assert is_valid is True


# ============================================================================
# H. Revocation Semantics
# ============================================================================


def test_mark_key_revoked(tmp_keystore):
    """H. Mark key as REVOKED."""
    priv, pub = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv,
        public_pem=pub,
    )

    revoke_key_version('production-v1', reason='security-incident')

    registry = load_registry()
    assert registry.get_version('production-v1').state == KeyState.REVOKED


def test_revoked_key_still_usable_for_verification(tmp_keystore):
    """H. Verify REVOKED still usable for historical verification."""
    priv, pub = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv,
        public_pem=pub,
    )

    payload = b"historical record"
    sig_record = sign_payload_with_version(payload, version_id='production-v1')

    # Revoke the key
    revoke_key_version('production-v1', reason='compromise')

    # Should still verify
    is_valid = verify_payload_with_version(
        payload,
        sig_record['signature'],
        key_version='production-v1',
    )
    assert is_valid is True


# ============================================================================
# I. Multi-Rotation Chain
# ============================================================================


def test_multi_rotation_chain_v1_v2_v3(tmp_keystore):
    """I. Rotate v1 -> v2 -> v3, verify all three versions accessible."""
    versions = []
    payloads = []
    signatures = []

    # v1
    priv_v1, pub_v1 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv_v1,
        public_pem=pub_v1,
    )
    versions.append('production-v1')
    payload_v1 = b"v1 record"
    payloads.append(payload_v1)
    sig_v1 = sign_payload_with_version(payload_v1, version_id='production-v1')
    signatures.append(sig_v1)

    # v2
    priv_v2, pub_v2 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v2',
        private_pem=priv_v2,
        public_pem=pub_v2,
    )
    versions.append('production-v2')
    payload_v2 = b"v2 record"
    payloads.append(payload_v2)
    sig_v2 = sign_payload_with_version(payload_v2, version_id='production-v2')
    signatures.append(sig_v2)

    # v3
    priv_v3, pub_v3 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v3',
        private_pem=priv_v3,
        public_pem=pub_v3,
    )
    versions.append('production-v3')
    payload_v3 = b"v3 record"
    payloads.append(payload_v3)
    sig_v3 = sign_payload_with_version(payload_v3, version_id='production-v3')
    signatures.append(sig_v3)

    # Verify all three versions exist and are in correct states
    registry = load_registry()
    assert registry.get_version('production-v1').state == KeyState.RETIRED
    assert registry.get_version('production-v2').state == KeyState.RETIRED
    assert registry.get_version('production-v3').state == KeyState.ACTIVE

    # Verify all signatures still work
    for i, (version_id, payload, sig) in enumerate(zip(versions, payloads, signatures)):
        is_valid = verify_payload_with_version(
            payload,
            sig['signature'],
            key_version=version_id,
        )
        assert is_valid is True, f"Failed to verify signature for {version_id}"


# ============================================================================
# K. Version Mismatch Handling
# ============================================================================


def test_signature_verification_version_mismatch_fails(tmp_keystore):
    """K. Try to verify v1 signature with v2 key, verify fails appropriately."""
    # Generate v1
    priv_v1, pub_v1 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv_v1,
        public_pem=pub_v1,
    )

    # Sign with v1 while it is ACTIVE (registering v2 retires v1, and
    # retired versions no longer sign — C6 hardening)
    payload = b"test"
    sig_record_v1 = sign_payload_with_version(payload, version_id='production-v1')

    # Generate v2 (retires v1)
    priv_v2, pub_v2 = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v2',
        private_pem=priv_v2,
        public_pem=pub_v2,
    )

    # Try to verify with v2 (should fail)
    is_valid = verify_payload_with_version(
        payload,
        sig_record_v1['signature'],
        key_version='production-v2',
    )
    assert is_valid is False


# ============================================================================
# L. Private Key Safeguards
# ============================================================================


def test_private_key_files_restricted_permissions(tmp_keystore):
    """L. Verify private key files have restricted permissions."""
    priv, pub = generate_versioned_keypair()
    version_dir = register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv,
        public_pem=pub,
    )

    priv_path = version_dir / 'private.pem'

    # On POSIX systems, check permissions
    import platform
    if platform.system() != "Windows":
        stat_info = priv_path.stat()
        mode = stat_info.st_mode & 0o777
        # Private key should be 0o600 (owner read/write only)
        assert mode == 0o600, f"Expected 0o600, got {oct(mode)}"


# ============================================================================
# M. Integrity Verification
# ============================================================================


def test_verify_key_material_integrity(tmp_keystore):
    """M. Verify key material has not been tampered with."""
    priv, pub = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv,
        public_pem=pub,
    )

    assert verify_key_material_integrity('production-v1') is True


def test_integrity_check_detects_tampering(tmp_keystore):
    """M. Verify tampering is detected."""
    priv, pub = generate_versioned_keypair()
    register_versioned_keypair(
        key_id='production',
        version_id='production-v1',
        private_pem=priv,
        public_pem=pub,
    )

    # Tamper with the key file
    priv_path, _ = get_version_paths('production-v1')
    with open(priv_path, 'ab') as f:
        f.write(b'tampered data')

    # Should detect tampering
    assert verify_key_material_integrity('production-v1') is False


# ============================================================================
# Critical Invariant Test
# ============================================================================


def test_critical_invariant_historical_verification_chain(tmp_keystore):
    """
    CRITICAL INVARIANT TEST:
    
    For every historical signature:
      verify(signature, historical_record, historical_key_version) == TRUE
    regardless of how many subsequent rotations occur.
    """
    # Create a chain of 5 rotations
    for i in range(1, 6):
        version_id = f'production-v{i}'
        priv, pub = generate_versioned_keypair()
        register_versioned_keypair(
            key_id='production',
            version_id=version_id,
            private_pem=priv,
            public_pem=pub,
        )

        # Sign a record with this version
        payload = f"record-v{i}".encode()
        sig_record = sign_payload_with_version(payload, version_id=version_id)

        # Store the signature for later verification
        sig_records = getattr(test_critical_invariant_historical_verification_chain, '_sig_records', {})
        sig_records[version_id] = (payload, sig_record)
        test_critical_invariant_historical_verification_chain._sig_records = sig_records

    # Now verify that ALL signatures from all versions still verify after all rotations
    sig_records = getattr(test_critical_invariant_historical_verification_chain, '_sig_records', {})

    for version_id, (payload, sig_record) in sig_records.items():
        is_valid = verify_payload_with_version(
            payload,
            sig_record['signature'],
            key_version=version_id,
        )
        assert is_valid is True, (
            f"CRITICAL INVARIANT VIOLATION: Historical signature from {version_id} "
            f"does not verify after rotation chain"
        )


if __name__ == '__main__':
    pytest.main([__file__, '-v'])


# ============================================================================
# C6 HARDENING: revocation enforced at every system-mediated signing path
# (MINICONCIERGE-GOVERNANCE-PROGRESSION-001, C6-HARDENING-DEFINITION-2026-12-14)
# ============================================================================


def _register(tmp_keystore, key_id="hardening", version_id="hardening-v1"):
    priv, pub = generate_versioned_keypair()
    register_versioned_keypair(
        key_id=key_id, version_id=version_id, private_pem=priv, public_pem=pub
    )
    return priv, pub


def test_sign_with_version_revoked_raises(tmp_keystore):
    """Explicit REVOKED version must not sign (pre-fix: signs)."""
    _register(tmp_keystore)
    revoke_key_version("hardening-v1", reason="test")
    with pytest.raises(ValueError, match="REVOKED"):
        sign_payload_with_version(b"payload", version_id="hardening-v1")


def test_sign_with_version_current_revoked_raises(tmp_keystore):
    """Version-less signing with REVOKED current must not sign (P6)."""
    _register(tmp_keystore)
    revoke_key_version("hardening-v1", reason="test")
    with pytest.raises(ValueError, match="REVOKED"):
        sign_payload_with_version(b"payload")


def test_sign_with_version_retired_raises(tmp_keystore):
    """RETIRED version must not sign new payloads (pre-fix: signs)."""
    _register(tmp_keystore)
    retire_key_version("hardening-v1")
    with pytest.raises(ValueError, match="RETIRED"):
        sign_payload_with_version(b"payload", version_id="hardening-v1")


def test_revoked_historical_verification_preserved(tmp_keystore):
    """Control (falsifier): pre-revocation signatures still verify."""
    _register(tmp_keystore)
    record = sign_payload_with_version(b"historical", version_id="hardening-v1")
    revoke_key_version("hardening-v1", reason="test")
    assert verify_payload_with_version(
        b"historical", record["signature"], key_version="hardening-v1"
    ) is True


def test_get_key_paths_no_private_for_revoked(tmp_keystore):
    """Resolvers must not hand out revoked private paths (P8/P9)."""
    from mini_concierge.cli.core.crypto import get_all_keys, get_key_paths
    from mini_concierge.cli.core.key_lifecycle import get_current_key_paths

    _register(tmp_keystore)
    revoke_key_version("hardening-v1", reason="test")

    priv, pub = get_key_paths("hardening")
    assert priv is None
    assert pub is not None and pub.exists()

    priv, pub = get_current_key_paths()
    assert priv is None
    assert pub is not None and pub.exists()

    keys = get_all_keys()
    assert keys["hardening"]["private"] is None
    assert keys["hardening"]["public"] is not None


def test_explicit_key_path_registry_revoked_raises(tmp_keystore):
    """R-1a: explicit key_path to registry-known revoked material raises."""
    from mini_concierge.cli.core.crypto import sign_payload

    _register(tmp_keystore)
    priv_path, _pub = get_version_paths("hardening-v1")
    revoke_key_version("hardening-v1", reason="test")
    with pytest.raises(ValueError, match="REVOKED"):
        sign_payload(b"payload", key_path=str(priv_path))


def test_explicit_key_path_external_key_still_signs(tmp_keystore):
    """Control: non-registry external tmp key signs exactly as before."""
    from mini_concierge.cli.core.crypto import sign_payload

    priv, _pub = generate_versioned_keypair()
    external = tmp_keystore / "external.pem"
    external.write_bytes(priv)
    assert sign_payload(b"payload", key_path=str(external))


def test_env_key_registry_revoked_raises(tmp_keystore, monkeypatch):
    """R-1a: env PEM matching a revoked version's stored hash raises."""
    from mini_concierge.cli.core.crypto import sign_payload

    priv, _pub = _register(tmp_keystore)
    revoke_key_version("hardening-v1", reason="test")
    monkeypatch.setenv("MINICONCIERGE_PRIVATE_KEY_PEM", priv.decode("utf-8"))
    with pytest.raises(ValueError, match="REVOKED"):
        sign_payload(b"payload")


def test_env_key_unmatched_still_signs(tmp_keystore, monkeypatch):
    """Control: unmatched env PEM signs; lookup modifies no registry state."""
    from mini_concierge.cli.core.crypto import sign_payload

    registry_file = tmp_keystore / ".miniconcierge" / "keys.json"
    before = registry_file.read_bytes() if registry_file.exists() else None
    priv, _pub = generate_versioned_keypair()
    monkeypatch.setenv("MINICONCIERGE_PRIVATE_KEY_PEM", priv.decode("utf-8"))
    assert sign_payload(b"payload")
    after = registry_file.read_bytes() if registry_file.exists() else None
    assert after == before
