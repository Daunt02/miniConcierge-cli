"""MS-MEGA-001-S3: negative regression tests for governance_verify.

Fail-closed enforcement at the Muse-membrane crossing
(S2-03: NO VERIFIED GOVERNANCE -> NO EXECUTION).

Every negative case must demonstrate rejection with a documented
failure_code. A non-fail-closed result is a DEFECT — never weaken the test
to pass (binding failure rule, AUTH EVENT 3).
"""

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from mini_concierge.cli.core.governance_verify import (
    GOVERNANCE_AUTHORITY_ID,
    canonical_decision_bytes,
    fingerprint_of_pem,
    verify_decision,
)
from mini_concierge.muse_adapter import GovernanceReference, _v8_verify_authority


def _keypair():
    priv = Ed25519PrivateKey.generate()
    pub_pem = priv.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return priv, pub_pem


def _keyring(*pub_pems):
    return {fingerprint_of_pem(p): p for p in pub_pems}


def _decision(**overrides):
    d = {
        "run_id": "run-s3-1",
        "decision": "ALLOW",
        "requested_effect_ceiling": "READ",
        "granted_effect_ceiling": "READ",
        "policy_id": "pol-s3",
        "gates": [],
        "civ_preflight_ref": "civ-s3",
        "decided_at": "2026-10-15T21:00:00+00:00",
        "decider": GOVERNANCE_AUTHORITY_ID,
    }
    d.update(overrides)
    return d


def _signed(decision, priv):
    payload = canonical_decision_bytes(decision)
    return dict(decision, signature=priv.sign(payload).hex())


def test_valid_decision_verifies():
    """Positive control: the harness itself is sound."""
    priv, pub = _keypair()
    result = verify_decision(
        _signed(_decision(), priv),
        expected_run_id="run-s3-1",
        pinned_keys=_keyring(pub),
    )
    assert result.ok is True
    assert result.failure_code is None


def test_bad_signature_rejected():
    """Corrupted signature bytes fail closed."""
    priv, pub = _keypair()
    bad = _signed(_decision(), priv)
    bad["signature"] = "ff" * 64  # 64 bytes, but not a valid signature
    result = verify_decision(
        bad, expected_run_id="run-s3-1", pinned_keys=_keyring(pub)
    )
    assert result.ok is False
    assert result.failure_code == "BAD_SIGNATURE"


def test_wrong_pinned_key_rejected():
    """A valid signature from an UNPINNED key fails closed."""
    priv_a, pub_a = _keypair()
    _, pub_b = _keypair()
    signed_by_a = _signed(_decision(), priv_a)
    result = verify_decision(
        signed_by_a,
        expected_run_id="run-s3-1",
        pinned_keys=_keyring(pub_b),  # only B pinned; A signed
    )
    assert result.ok is False
    assert result.failure_code == "BAD_SIGNATURE"


def test_tampered_decision_bytes_rejected():
    """Altering a signed field after signing fails closed."""
    priv, pub = _keypair()
    tampered = _signed(_decision(), priv)
    tampered["granted_effect_ceiling"] = "WRITE"  # post-signing alteration
    result = verify_decision(
        tampered, expected_run_id="run-s3-1", pinned_keys=_keyring(pub)
    )
    assert result.ok is False
    assert result.failure_code == "BAD_SIGNATURE"


def test_empty_keyring_fails_closed():
    """No pinned keys: verification cannot succeed against an unpinned key."""
    priv, _pub = _keypair()
    result = verify_decision(
        _signed(_decision(), priv),
        expected_run_id="run-s3-1",
        pinned_keys={},
    )
    assert result.ok is False
    assert result.failure_code == "NO_PINNED_KEYS"


def test_claimed_fingerprint_mismatch_rejected():
    """A claimed fingerprint naming a different key than the verifying key
    fails closed (consistency hint contradiction)."""
    priv_a, pub_a = _keypair()
    _, pub_b = _keypair()
    result = verify_decision(
        _signed(_decision(), priv_a),
        expected_run_id="run-s3-1",
        claimed_key_fingerprint=fingerprint_of_pem(pub_b),
        pinned_keys=_keyring(pub_a, pub_b),
    )
    assert result.ok is False
    assert result.failure_code == "KEY_FINGERPRINT_MISMATCH"


def test_membrane_bypass_without_decision_fails_closed():
    """Executor entry without membrane verification: a verdict carrying no
    embedded signed GovernanceDecision must fail the V8 gate."""
    outcomes = []

    def v(rule, ok, detail=""):
        outcomes.append((rule, ok, detail))
        return ok

    ref = GovernanceReference(decision_id="d-1", decision_hash="h-1")
    failure = _v8_verify_authority(
        {},  # verdict with no embedded decision
        ref,
        expected_run_id="run-s3-1",
        expected_ceiling="READ",
        expected_policy_id=None,
        authority_keyring={},
        v=v,
    )
    assert failure is not None
    assert "fail closed" in failure
    assert any(rule == "V8-authoritative" and not ok for rule, ok, _ in outcomes)


def test_grant_presented_at_membrane_rejected():
    """Wrong seam: a backend Grant credential presented to the membrane
    verifier is not a GovernanceDecision and fails closed."""
    priv, pub = _keypair()
    grant_shaped = {
        "grant_id": "GRANT-x",
        "principal": "alice",
        "capability": "test.noop",
        "scope": "M-1:s1",
        "not_before": "2026-10-15T20:00:00+00:00",
        "not_after": "2026-10-15T23:00:00+00:00",
        "issuer": "op",
        "signature": priv.sign(b"grant-payload").hex(),
    }
    result = verify_decision(
        grant_shaped, expected_run_id="run-s3-1", pinned_keys=_keyring(pub)
    )
    assert result.ok is False
    assert result.failure_code == "PAYLOAD_NOT_CANONICAL"
