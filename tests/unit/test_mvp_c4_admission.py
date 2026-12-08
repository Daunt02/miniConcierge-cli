"""Mission 02 / C4 tests: admission-time validation.

Allow path plus every deny path: unknown grant, forged signature, not-yet-
valid, expired, revoked, capability mismatch, scope mismatch. Every record
(allow or deny) is backend-signed.
"""

from datetime import datetime, timedelta, timezone

from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.mvp.admission import (
    AdmissionDecision,
    admit,
    verify_admission_signature,
)
from mini_concierge.mvp.grants import GrantLedger, issue_grant


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


def _ctx(tmp_path, **kw):
    """Build (ledger, grant, priv, pub) with a valid grant."""
    priv, pub = _keys()
    now = datetime.now(timezone.utc)
    nb = (now - timedelta(minutes=5)).isoformat()
    na = (now + timedelta(hours=1)).isoformat()
    args = dict(
        principal="alice", capability="test.noop", scope="M-1:s1",
        not_before=nb, not_after=na, issuer="op", private_key_pem=priv,
    )
    args.update(kw)
    grant = issue_grant(**args)
    ledger = GrantLedger(tmp_path / "grants.jsonl")
    ledger.add(grant)
    return ledger, grant, priv, pub


def _admit_ok(ledger, grant, priv, pub, **kw):
    args = dict(
        grant_public_key_pem=pub, signer_key_pem=priv,
    )
    args.update(kw)
    return admit(grant.grant_id, grant.capability, grant.scope, ledger, **args)


def test_admit_allow(tmp_path):
    ledger, grant, priv, pub = _ctx(tmp_path)
    rec = _admit_ok(ledger, grant, priv, pub)
    assert rec.decision == AdmissionDecision.ALLOW
    assert rec.reason is None
    assert verify_admission_signature(rec, pub) is True


def test_admit_unknown_grant_denies(tmp_path):
    ledger, grant, priv, pub = _ctx(tmp_path)
    rec = admit("GRANT-nope", "test.noop", "M-1:s1", ledger,
                grant_public_key_pem=pub, signer_key_pem=priv)
    assert rec.decision == AdmissionDecision.DENY
    assert "unknown grant" in rec.reason
    assert verify_admission_signature(rec, pub) is True


def test_admit_forged_signature_denies(tmp_path):
    ledger, grant, priv, pub = _ctx(tmp_path)
    grant.signature = "00" * 64  # forge
    rec = _admit_ok(ledger, grant, priv, pub)
    assert rec.decision == AdmissionDecision.DENY
    assert "signature invalid" in rec.reason


def test_admit_not_yet_valid_denies(tmp_path):
    priv, pub = _keys()
    now = datetime.now(timezone.utc)
    grant = issue_grant(
        principal="alice", capability="test.noop", scope="M-1:s1",
        not_before=(now + timedelta(hours=1)).isoformat(),
        not_after=(now + timedelta(hours=2)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
    ledger = GrantLedger(tmp_path / "g.jsonl")
    ledger.add(grant)
    rec = _admit_ok(ledger, grant, priv, pub)
    assert rec.decision == AdmissionDecision.DENY
    assert "not yet valid" in rec.reason


def test_admit_expired_denies(tmp_path):
    priv, pub = _keys()
    now = datetime.now(timezone.utc)
    grant = issue_grant(
        principal="alice", capability="test.noop", scope="M-1:s1",
        not_before=(now - timedelta(hours=2)).isoformat(),
        not_after=(now - timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
    ledger = GrantLedger(tmp_path / "g.jsonl")
    ledger.add(grant)
    rec = _admit_ok(ledger, grant, priv, pub)
    assert rec.decision == AdmissionDecision.DENY
    assert "expired" in rec.reason


def test_admit_revoked_denies(tmp_path):
    ledger, grant, priv, pub = _ctx(tmp_path)
    ledger.revoke(grant.grant_id, "compromised", "op", private_key_pem=priv)
    rec = _admit_ok(ledger, grant, priv, pub)
    assert rec.decision == AdmissionDecision.DENY
    assert "revoked" in rec.reason


def test_admit_capability_mismatch_denies(tmp_path):
    ledger, grant, priv, pub = _ctx(tmp_path)
    rec = admit(grant.grant_id, "test.echo", grant.scope, ledger,
                grant_public_key_pem=pub, signer_key_pem=priv)
    assert rec.decision == AdmissionDecision.DENY
    assert "capability mismatch" in rec.reason


def test_admit_scope_mismatch_denies(tmp_path):
    ledger, grant, priv, pub = _ctx(tmp_path)
    rec = admit(grant.grant_id, grant.capability, "M-1:other", ledger,
                grant_public_key_pem=pub, signer_key_pem=priv)
    assert rec.decision == AdmissionDecision.DENY
    assert "scope mismatch" in rec.reason


def test_deny_record_is_signed_error_receipt(tmp_path):
    ledger, grant, priv, pub = _ctx(tmp_path)
    rec = admit(grant.grant_id, "wrong.cap", grant.scope, ledger,
                grant_public_key_pem=pub, signer_key_pem=priv)
    assert rec.decision == AdmissionDecision.DENY
    assert rec.signature
    assert verify_admission_signature(rec, pub) is True
