from pathlib import Path
import json

from mini_concierge.cli.core.crypto import generate_keypair, sign_payload, verify_payload
from mini_concierge.cli.core.key_lifecycle import (
    register_versioned_keypair,
    set_active_key_version,
    get_current_key_id,
    get_current_key_paths,
    KEYSTORE_REGISTRY_FILE,
)


def test_key_rotation_and_sign_verify(tmp_path: Path, monkeypatch):
    # Use isolated keystore
    keystore = tmp_path / "keystore_test.json"
    monkeypatch.setattr("mini_concierge.cli.core.key_lifecycle.KEYSTORE_REGISTRY_FILE", keystore)
    
    # Generate a keypair and register using new versioned API
    priv, pub = generate_keypair()
    key_id = "testkey1"
    version_id = "testkey1-v1"
    register_versioned_keypair(key_id, version_id, priv, pub, rotation_reason=None)

    # Set as current
    set_active_key_version(version_id)
    assert get_current_key_id() == key_id

    # Ensure registry paths available
    ppriv, ppub = get_current_key_paths()
    assert ppriv is not None and ppub is not None

    # Sign and verify using registry (no explicit key paths)
    payload = b"hello-crypto"
    sig = sign_payload(payload)
    assert verify_payload(payload, sig) is True
