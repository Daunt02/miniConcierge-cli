"""Permanent regression tests for revocation integrity (AC-5 slice).

Defect (pre-fix): set_active_key_version retired the outgoing current
version by direct state assignment, silently overwriting REVOKED with
RETIRED. A revoked-while-current key could then be re-activated and
sign new payloads. Reproduced end-to-end 2026-12-18 (AC-5 receipt
1ecc8299). These tests pin the repaired semantics permanently:

- AC-1: revoke current V -> activate W -> V remains REVOKED.
- AC-2: re-activating revoked V raises.
- AC-3: normal rotation over an ACTIVE version still retires it.
- AC-4: pre-revocation signatures still verify after revocation/repair.
- AC-5 (post-fix form): the full pre-fix exploit sequence fails.
- Q-2 (refined, ruling 2026-12-18): a revoked current version keeps
  the current pointer (public resolution preserved, C6 invariant);
  private material is withheld and signing fails closed.
"""

import os

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from mini_concierge.cli.core import key_lifecycle as kl
from mini_concierge.cli.core.key_model import KeyState


def _pems():
    key = Ed25519PrivateKey.generate()
    priv = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    pub = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return priv, pub


@pytest.fixture()
def keystore(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _register_pair():
    pv, pubv = _pems()
    pw, pubw = _pems()
    kl.register_versioned_keypair("t", "t-v1", pv, pubv)
    kl.register_versioned_keypair("t", "t-v2", pw, pubw)
    kl.set_active_key_version("t-v1")
    return pv, pubv, pw, pubw


def test_ac1_revoked_current_survives_activation_of_other(keystore):
    _register_pair()
    kl.revoke_key_version("t-v1", reason="test")
    kl.set_active_key_version("t-v2")
    reg = kl.load_registry()
    assert reg.get_version("t-v1").state == KeyState.REVOKED
    assert reg.get_current_version().version_id == "t-v2"


def test_ac2_reactivating_revoked_raises(keystore):
    _register_pair()
    kl.revoke_key_version("t-v1", reason="test")
    kl.set_active_key_version("t-v2")
    with pytest.raises(ValueError):
        kl.set_active_key_version("t-v1")


def test_ac3_normal_rotation_retires_active(keystore):
    _register_pair()
    kl.set_active_key_version("t-v2")
    reg = kl.load_registry()
    assert reg.get_version("t-v1").state == KeyState.RETIRED
    assert reg.get_version("t-v2").state == KeyState.ACTIVE
    priv_path, _ = kl.get_current_key_paths()
    assert priv_path is not None and "t-v2" in str(priv_path)


def test_ac4_historical_signature_still_verifies(keystore):
    pv, pubv, _, _ = _register_pair()
    priv = serialization.load_pem_private_key(pv, password=None)
    sig = priv.sign(b"historical-payload")
    kl.revoke_key_version("t-v1", reason="test")
    kl.set_active_key_version("t-v2")
    pub = serialization.load_pem_public_key(pubv)
    pub.verify(sig, b"historical-payload")  # raises on failure


def test_ac5_exploit_sequence_fails_post_fix(keystore):
    _register_pair()
    kl.revoke_key_version("t-v1", reason="test")
    kl.set_active_key_version("t-v2")
    with pytest.raises(ValueError):
        kl.set_active_key_version("t-v1")
    priv_path, _ = kl.get_current_key_paths()
    assert priv_path is not None and "t-v2" in str(priv_path)
    assert kl.get_current_version_id() == "t-v2"


def test_q2_revoked_current_keeps_pointer_but_no_private(keystore):
    """Q-2 refined (ruling 2026-12-18): the current pointer is retained
    for a revoked current version so public resolution for historical
    verification is preserved (C6 invariant); private material is
    withheld and signing fails closed with a REVOKED error."""
    from mini_concierge.cli.core.crypto import sign_payload_with_version

    _register_pair()
    kl.revoke_key_version("t-v1", reason="test")
    reg = kl.load_registry()
    assert reg.get_current_version().version_id == "t-v1"
    priv, pub = kl.get_current_key_paths()
    assert priv is None
    assert pub is not None and pub.exists()
    with pytest.raises(ValueError, match="REVOKED"):
        sign_payload_with_version(b"payload")


def test_key_lifecycle_transition_matrix(keystore):
    """ACTIVE->RETIRED->ACTIVE is legal; REVOKED is terminal from every path."""
    _register_pair()
    kl.set_active_key_version("t-v2")  # v1 ACTIVE -> RETIRED
    kl.set_active_key_version("t-v1")  # v1 RETIRED -> ACTIVE (legal)
    reg = kl.load_registry()
    assert reg.get_version("t-v1").state == KeyState.ACTIVE
    kl.revoke_key_version("t-v1", reason="test")
    with pytest.raises(ValueError):
        kl.retire_key_version("t-v1")  # cannot un-revoke via retire
    with pytest.raises(ValueError):
        kl.set_active_key_version("t-v1")  # cannot un-revoke via activate
