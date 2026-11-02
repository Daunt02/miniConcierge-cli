"""Mission 02 / C3 tests: grant schema, issuance, ledger, revocation.

Covers the §5 evidence type for miniGovern: negative authorization inputs
must fail closed.
"""

from datetime import datetime, timedelta, timezone

import pytest

from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.mvp.grants import (
    Grant,
    GrantLedger,
    canonical_grant_bytes,
    issue_grant,
    verify_grant_signature,
)


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


def _window():
    now = datetime.now(timezone.utc)
    return (now - timedelta(minutes=5)).isoformat(), (now + timedelta(hours=1)).isoformat()


def _issue(**kw):
    priv, pub = _keys()
    nb, na = _window()
    args = dict(
        principal="alice", capability="test.noop", scope="M-1:s1",
        not_before=nb, not_after=na, issuer="op",
        private_key_pem=priv,
    )
    args.update(kw)
    grant = issue_grant(**args)
    return grant, priv, pub


def test_issue_grant_ruled_v0_fields():
    grant, _, _ = _issue()
    for field in ("grant_id", "principal", "capability", "scope",
                  "not_before", "not_after", "issuer", "signature"):
        assert getattr(grant, field), field
    assert grant.signature != ""


def test_grant_signature_verifies():
    grant, _, pub = _issue()
    assert verify_grant_signature(grant, pub) is True


def test_tampered_grant_fails_signature():
    grant, _, pub = _issue()
    grant.scope = "M-1:other-slice"  # tamper after signing
    assert verify_grant_signature(grant, pub) is False


def test_wrong_key_fails_signature():
    grant, _, _ = _issue()
    _, other_pub = _keys()
    assert verify_grant_signature(grant, other_pub) is False


def test_canonical_bytes_stable():
    grant, _, _ = _issue()
    assert canonical_grant_bytes(grant) == canonical_grant_bytes(grant)


def test_ledger_round_trip(tmp_path):
    grant, _, _ = _issue()
    ledger = GrantLedger(tmp_path / "grants.jsonl")
    ledger.add(grant)
    assert ledger.get(grant.grant_id).grant_id == grant.grant_id
    ledger2 = GrantLedger(tmp_path / "grants.jsonl")
    assert ledger2.get(grant.grant_id).signature == grant.signature


def test_duplicate_grant_rejected(tmp_path):
    grant, _, _ = _issue()
    ledger = GrantLedger(tmp_path / "grants.jsonl")
    ledger.add(grant)
    with pytest.raises(ValueError):
        ledger.add(grant)


def test_revoke_and_is_revoked(tmp_path):
    grant, priv, pub = _issue()
    ledger = GrantLedger(tmp_path / "grants.jsonl")
    ledger.add(grant)
    assert ledger.is_revoked(grant.grant_id) is False
    rev = ledger.revoke(grant.grant_id, "no longer needed", "op", private_key_pem=priv)
    assert ledger.is_revoked(grant.grant_id) is True
    assert ledger.verify_revocation_signature(grant.grant_id, pub) is True
    with pytest.raises(ValueError):
        ledger.revoke(grant.grant_id, "again", "op", private_key_pem=priv)


def test_revoke_unknown_grant_rejected(tmp_path):
    ledger = GrantLedger(tmp_path / "grants.jsonl")
    with pytest.raises(KeyError):
        ledger.revoke("NOPE", "reason", "op")


def test_grant_ids_unique():
    g1, _, _ = _issue()
    g2, _, _ = _issue()
    assert g1.grant_id != g2.grant_id
