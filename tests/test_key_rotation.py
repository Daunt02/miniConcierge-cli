from pathlib import Path
import json

from mini_concierge.cli.core.crypto import generate_keypair, register_keypair, set_current_key, get_current_key_id, sign_payload, verify_payload, get_key_paths


def test_key_rotation_and_sign_verify(tmp_path: Path):
    # Generate a keypair and register
    priv, pub = generate_keypair()
    key_id = "testkey1"
    key_dir = register_keypair(key_id, priv, pub)

    # Set as current
    set_current_key(key_id)
    assert get_current_key_id() == key_id

    # Ensure registry paths available
    ppriv, ppub = get_key_paths()
    assert ppriv is not None and ppub is not None

    # Sign and verify using registry (no explicit key paths)
    payload = b"hello-crypto"
    sig = sign_payload(payload)
    assert verify_payload(payload, sig) is True
