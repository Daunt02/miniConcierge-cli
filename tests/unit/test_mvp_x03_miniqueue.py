"""Expansion X03 / miniQueue consolidation tests.

Covers: R-2 claim-path atomic revalidation (live-ledger fresh admit at
claim + authorize time), slice-2 brief items 1 (ExecutionHandoff), 2
(scope-envelope), 3 (receipt-chain linkage), 4 (failure receipt +
heartbeat-loss sweep + fork requeue), 5 (retry idempotency registry),
6 (miniMuse actor boundary), 7 (ledger transition replay, transition-level),
and the Q4 producer-contract boundary (unchanged).
"""

from datetime import datetime, timedelta, timezone

import pytest

from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.mvp.grants import GrantLedger, issue_grant
from mini_concierge.mvp.miniqueue import (
    AuthorizationRecord,
    GateViolation,
    MiniQueue,
    QueueEntry,
    SentinelViolation,
    intake_packet,
    propose,
)


def _utcnow():
    return datetime.now(timezone.utc)


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


def _grant(ledger, priv, *, scope="M-1:s1", capability="test.noop",
           not_after=None, grant_id=None):
    now = _utcnow()
    g = issue_grant(
        principal="alice", capability=capability, scope=scope,
        not_before=(now - timedelta(minutes=5)).isoformat(),
        not_after=(not_after or (now + timedelta(hours=1))).isoformat(),
        issuer="op", grant_id=grant_id, private_key_pem=priv,
    )
    ledger.add(g)
    return g


def _record(grant, *, scope=None, expires_at=None):
    return AuthorizationRecord(
        record_id=grant.grant_id, granted_by="miniGovern",
        granted_at=_utcnow().isoformat(),
        scope=scope if scope is not None else grant.scope,
        expires_at=expires_at if expires_at is not None else grant.not_after,
        source=f"grant:{grant.grant_id} admission:ADM-1",
    )


def _entry(mission="M-1", slice_id="s1", **kw):
    args = dict(
        mission_id=mission, slice_id=slice_id, title="work",
        scope_bounded=f"{mission}:{slice_id}", verification_named="check",
        capability="test.noop", payload={},
    )
    args.update(kw)
    return QueueEntry(**args)


def _setup(tmp_path, *, grant_kw=None):
    """Queue + ledger + live grant + record. Returns (q, ledger, grant, record, priv, pub)."""
    priv, pub = _keys()
    ledger = GrantLedger(tmp_path / "grants.jsonl")
    grant = _grant(ledger, priv, **(grant_kw or {}))
    record = _record(grant)
    q = MiniQueue(tmp_path / "q")
    return q, ledger, grant, record, priv, pub


def _authorized(q, entry, record, *, ledger=None, priv=None, pub=None):
    q.enqueue(entry)
    q.stage_for_authorization(entry.entry_id, actor="t")
    q.authorize_entry(entry.entry_id, record, actor="t",
                      grant_ledger=ledger, grant_public_key_pem=pub,
                      signer_key_pem=priv)
    return q


def _claimed(q, entry, record, *, ledger=None, priv=None, pub=None):
    _authorized(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    claimed = q.claim_next("holder", record, grant_ledger=ledger,
                           grant_public_key_pem=pub, signer_key_pem=priv)
    assert claimed is not None
    return claimed


def _handoff(q, entry, record, *, ledger=None, priv=None, pub=None):
    return q.issue_handoff(entry.entry_id, "holder", record,
                           grant_ledger=ledger, grant_public_key_pem=pub,
                           signer_key_pem=priv)


# ---- R-2: claim-path atomic revalidation ----

def test_r2_claim_live_grant_succeeds(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    _authorized(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    claimed = q.claim_next("holder", record, grant_ledger=ledger,
                           grant_public_key_pem=pub, signer_key_pem=priv)
    assert claimed is not None and claimed.state == "CLAIMED"


def test_r2_claim_revoked_grant_refused_and_blocked(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    _authorized(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    ledger.revoke(grant.grant_id, "compromised", "op", private_key_pem=priv)
    with pytest.raises(SentinelViolation) as exc:
        q.claim_next("holder", record, grant_ledger=ledger,
                     grant_public_key_pem=pub, signer_key_pem=priv)
    assert exc.value.predicate == "PRED_REVOKED_AUTHORIZATION"
    assert q.get(entry.entry_id).state == "BLOCKED"
    # Dead-grant entry is no longer claimable.
    assert q.claim_next("holder", record, grant_ledger=ledger,
                        grant_public_key_pem=pub, signer_key_pem=priv) is None


def test_r2_claim_expired_grant_refused_and_blocked(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    _authorized(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    future = _utcnow() + timedelta(hours=2)
    with pytest.raises(SentinelViolation) as exc:
        q.claim_next("holder", record, now=future, grant_ledger=ledger,
                     grant_public_key_pem=pub, signer_key_pem=priv)
    assert exc.value.predicate == "PRED_EXPIRED_AUTHORIZATION"
    assert q.get(entry.entry_id).state == "BLOCKED"


def test_r2_forged_record_caught_by_live_ledger(tmp_path):
    """The record says the grant is valid for 24h; the live grant expired
    in 1h. The record-only check would pass — the live ledger must win."""
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    _authorized(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    forged = _record(grant, expires_at=(_utcnow() + timedelta(hours=24)).isoformat())
    future = _utcnow() + timedelta(hours=2)
    with pytest.raises(SentinelViolation) as exc:
        q.claim_next("holder", forged, now=future, grant_ledger=ledger,
                     grant_public_key_pem=pub, signer_key_pem=priv)
    assert exc.value.predicate == "PRED_EXPIRED_AUTHORIZATION"
    assert q.get(entry.entry_id).state == "BLOCKED"


def test_r2_authorize_with_dead_grant_refused(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    q.enqueue(entry)
    q.stage_for_authorization(entry.entry_id, actor="t")
    ledger.revoke(grant.grant_id, "compromised", "op", private_key_pem=priv)
    with pytest.raises(SentinelViolation) as exc:
        q.authorize_entry(entry.entry_id, record, actor="t",
                          grant_ledger=ledger, grant_public_key_pem=pub,
                          signer_key_pem=priv)
    assert exc.value.predicate == "PRED_REVOKED_AUTHORIZATION"
    assert q.get(entry.entry_id).state == "BLOCKED"


def test_r2_without_ledger_legacy_behavior_preserved(tmp_path):
    """No ledger provided: the record-only validation path still works
    (existing callers unaffected)."""
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    q.enqueue(entry)
    q.stage_for_authorization(entry.entry_id, actor="t")
    q.authorize_entry(entry.entry_id, record, actor="t")
    claimed = q.claim_next("holder", record)
    assert claimed is not None and claimed.state == "CLAIMED"


# ---- Slice-2 #1: ExecutionHandoff ----

def test_handoff_positive_path(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    _claimed(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    handoff = _handoff(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    assert handoff["entry_id"] == entry.entry_id
    assert handoff["authorization_ref"] == grant.grant_id
    assert handoff["scope_envelope"] == "M-1:s1"
    q.begin_execution(entry.entry_id, handoff, "holder")
    assert q.get(entry.entry_id).state == "EXECUTING"


def test_handoff_wrong_entry_refused(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    e1 = _entry(slice_id="s1")
    _claimed(q, e1, record, ledger=ledger, priv=priv, pub=pub)
    h1 = _handoff(q, e1, record, ledger=ledger, priv=priv, pub=pub)
    # Second entry, same grant cannot be claimed (record bound to e1's slice
    # via scope) — so present h1 for a different CLAIMED entry instead:
    # craft the mismatch by presenting h1 against an entry with no handoff.
    e2 = _entry(slice_id="s2")
    grant2 = _grant(ledger, priv, scope="M-1:s2", grant_id="GRANT-2")
    rec2 = _record(grant2)
    _claimed(q, e2, rec2, ledger=ledger, priv=priv, pub=pub)
    with pytest.raises(SentinelViolation) as exc:
        q.begin_execution(e2.entry_id, h1, "holder")
    assert exc.value.predicate == "PRED_INVALID_HANDOFF"
    assert q.get(e2.entry_id).state == "CLAIMED"


def test_handoff_expired_refused(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    _claimed(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    handoff = _handoff(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    future = _utcnow() + timedelta(hours=2)
    with pytest.raises(SentinelViolation) as exc:
        q.begin_execution(entry.entry_id, handoff, "holder", now=future)
    assert exc.value.predicate == "PRED_EXPIRED_AUTHORIZATION"
    assert q.get(entry.entry_id).state == "CLAIMED"


def test_handoff_scope_drift_refused(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    _claimed(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    handoff = _handoff(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    # The entry drifts outside the envelope after handoff issuance.
    q.get(entry.entry_id).slice_id = "other-slice"
    with pytest.raises(SentinelViolation) as exc:
        q.begin_execution(entry.entry_id, handoff, "holder")
    assert exc.value.predicate == "PRED_SCOPE_DRIFT"


def test_handoff_duplicate_refused(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    _claimed(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    _handoff(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    with pytest.raises(SentinelViolation) as exc:
        q.issue_handoff(entry.entry_id, "holder", record,
                        grant_ledger=ledger, grant_public_key_pem=pub,
                        signer_key_pem=priv)
    assert exc.value.predicate == "PRED_DUPLICATE_HANDOFF"


def test_handoff_registry_persists(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    _claimed(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    _handoff(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    q2 = MiniQueue(tmp_path / "q")
    with pytest.raises(SentinelViolation) as exc:
        q2.issue_handoff(entry.entry_id, "holder", record,
                         grant_ledger=ledger, grant_public_key_pem=pub,
                         signer_key_pem=priv)
    assert exc.value.predicate == "PRED_DUPLICATE_HANDOFF"


# ---- Slice-2 #3: receipt-chain linkage ----

def _to_verified(q, entry, record, *, ledger=None, priv=None, pub=None):
    _claimed(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    handoff = _handoff(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    q.begin_execution(entry.entry_id, handoff, "holder")
    q.complete_entry(entry.entry_id, "holder", attestation="done")
    q.verify_entry(entry.entry_id, "verifier", verification="v1")
    return handoff


def test_receipt_chain_positive(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    handoff = _to_verified(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    receipt = {"receipt_id": "RCPT-1", "handoff_id": handoff["handoff_id"],
               "grant_id": grant.grant_id, "holder": "holder"}
    q.receipt_entry(entry.entry_id, "verifier", receipt_ref="RCPT-1", receipt=receipt)
    assert q.get(entry.entry_id).state == "RECEIPTED"


def test_receipt_chain_broken_refused(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    handoff = _to_verified(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    bad = {"receipt_id": "RCPT-1", "handoff_id": "HO-WRONG",
           "grant_id": grant.grant_id, "holder": "holder"}
    with pytest.raises(SentinelViolation) as exc:
        q.receipt_entry(entry.entry_id, "verifier", receipt_ref="RCPT-1", receipt=bad)
    assert exc.value.predicate == "PRED_RECEIPT_CHAIN_BROKEN"
    assert q.get(entry.entry_id).state == "VERIFIED"


def test_receipt_without_doc_refused_when_handoff_exists(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    _to_verified(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    with pytest.raises(GateViolation):
        q.receipt_entry(entry.entry_id, "verifier", receipt_ref="RCPT-1")


# ---- Slice-2 #4: failure / expiry return ----

def test_executing_fail_requires_failure_receipt(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    _claimed(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    handoff = _handoff(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    q.begin_execution(entry.entry_id, handoff, "holder")
    with pytest.raises(GateViolation):
        q.fail_entry(entry.entry_id, "holder", reason="boom")
    assert q.get(entry.entry_id).state == "EXECUTING"
    q.fail_entry(entry.entry_id, "holder", reason="boom",
                 failure_receipt="FAIL-RCPT-1")
    assert q.get(entry.entry_id).state == "FAILED"


def test_heartbeat_loss_sweep_blocks_executing(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    _claimed(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    handoff = _handoff(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    q.begin_execution(entry.entry_id, handoff, "holder")
    future = _utcnow() + timedelta(hours=2)
    blocked = q.expire_handoffs_sweep(now=future)
    assert blocked == [entry.entry_id]
    assert q.get(entry.entry_id).state == "BLOCKED"


def test_requeue_failed_forks_with_new_grant(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    _authorized(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    q.fail_entry(entry.entry_id, "holder", reason="boom")
    assert q.get(entry.entry_id).state == "FAILED"
    grant2 = _grant(ledger, priv, scope="M-1:s1", grant_id="GRANT-2")
    rec2 = _record(grant2)
    fork = q.requeue_failed(entry.entry_id, rec2, "holder",
                            grant_ledger=ledger, grant_public_key_pem=pub,
                            signer_key_pem=priv)
    assert fork.entry_id != entry.entry_id
    assert fork.forked_from == entry.entry_id
    assert fork.state == "AUTHORIZED"
    assert fork.authorization_ref == "GRANT-2"
    assert q.get(entry.entry_id).state == "FAILED"  # original preserved


# ---- Slice-2 #6: miniMuse actor boundary ----

def test_minimuse_cannot_authorize_claim_execute_or_handoff(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    q.enqueue(entry)
    q.stage_for_authorization(entry.entry_id, actor="t")
    with pytest.raises(SentinelViolation) as exc:
        q.authorize_entry(entry.entry_id, record, actor="miniMuse")
    assert exc.value.predicate == "PRED_INTAKE_AUTHORITY_ESCALATION"
    # Honest authorize, then miniMuse claim refused.
    q.authorize_entry(entry.entry_id, record, actor="t")
    with pytest.raises(SentinelViolation) as exc:
        q.claim_next("miniMuse", record)
    assert exc.value.predicate == "PRED_INTAKE_AUTHORITY_ESCALATION"
    # Honest claim, then miniMuse handoff/execute refused.
    q.claim_next("holder", record)
    with pytest.raises(SentinelViolation) as exc:
        q.issue_handoff(entry.entry_id, "miniMuse", record)
    assert exc.value.predicate == "PRED_INTAKE_AUTHORITY_ESCALATION"
    handoff = q.issue_handoff(entry.entry_id, "holder", record)
    with pytest.raises(SentinelViolation) as exc:
        q.begin_execution(entry.entry_id, handoff, "miniMuse")
    assert exc.value.predicate == "PRED_INTAKE_AUTHORITY_ESCALATION"


def test_minimuse_intake_still_works(tmp_path):
    entry = intake_packet("M-9", "consideration")
    assert entry.state == "DISCOVERED"
    propose(entry)  # default actor miniMuse: propose is allowed
    assert entry.state == "PROPOSED"


# ---- Slice-2 #7: ledger transition replay (transition-level) ----

def test_replay_agreement(tmp_path):
    q, ledger, grant, record, priv, pub = _setup(tmp_path)
    entry = _entry()
    handoff = _to_verified(q, entry, record, ledger=ledger, priv=priv, pub=pub)
    receipt = {"receipt_id": "RCPT-1", "handoff_id": handoff["handoff_id"],
               "grant_id": grant.grant_id, "holder": "holder"}
    q.receipt_entry(entry.entry_id, "verifier", receipt_ref="RCPT-1", receipt=receipt)
    q2 = MiniQueue(tmp_path / "q")
    assert q2.verify_replay_agreement()["agreement"] is True
    replay = q2.replay_transitions()
    assert replay[entry.entry_id]["state"] == "RECEIPTED"
    assert q2.verify_ledger_chain() is True


# ---- Q4 producer contract unchanged ----

def test_q4_producer_dict_loads_unchanged(tmp_path):
    q4 = {"mission_id": "M-Q4", "slice_id": "s1", "title": "from miniClarify",
          "state": "DISCOVERED", "authorization_ref": None}
    entry = QueueEntry.from_dict(q4)
    assert entry.state == "DISCOVERED"
    assert entry.authorization_ref is None
    assert entry.handoff is None and entry.forked_from is None
    q = MiniQueue(tmp_path / "q")
    q.enqueue(entry, actor="miniClarify")
    assert q.get(entry.entry_id).state == "DISCOVERED"
