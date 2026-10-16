"""Mission 02 / C5a tests: durable miniQueue — selection, claim, expiry, recovery.

Covers the §5 evidence type for miniQueue: concurrency and expiry tests.
"""

import threading
from datetime import datetime, timedelta, timezone

import pytest

from mini_concierge.mvp.miniqueue import (
    AuthorizationRecord,
    GateViolation,
    MiniQueue,
    QueueEntry,
    SentinelViolation,
    select_eligible,
)


def _utcnow():
    return datetime.now(timezone.utc)


def _record(scope, grant_id="GRANT-1", minutes=60):
    now = _utcnow()
    return AuthorizationRecord(
        record_id=grant_id,
        granted_by="miniGovern",
        granted_at=now.isoformat(),
        scope=scope,
        expires_at=(now + timedelta(minutes=minutes)).isoformat(),
        source="grant:GRANT-1 admission:ADM-1",
    )


def _entry(mission="M-1", slice_id="s1", **kw):
    args = dict(
        mission_id=mission, slice_id=slice_id, title="work",
        scope_bounded=f"{mission}:{slice_id}", verification_named="check",
        capability="test.noop", payload={},
    )
    args.update(kw)
    return QueueEntry(**args)


def _authorized_queue(tmp_path, entry, record):
    q = MiniQueue(tmp_path / "q")
    q.enqueue(entry)
    q.stage_for_authorization(entry.entry_id, actor="t")
    q.authorize_entry(entry.entry_id, record, actor="t")
    return q


def test_full_lifecycle_to_receipted(tmp_path):
    entry = _entry()
    record = _record("M-1:s1")
    q = _authorized_queue(tmp_path, entry, record)
    claimed = q.claim_next("holder", record)
    assert claimed is not None and claimed.entry_id == entry.entry_id
    q.transition(entry.entry_id, "EXECUTING", "holder", reason="go")
    q.complete_entry(entry.entry_id, "holder", attestation="done")
    q.verify_entry(entry.entry_id, "verifier", verification="v1")
    q.receipt_entry(entry.entry_id, "verifier", receipt_ref="RCPT-1")
    assert q.get(entry.entry_id).state == "RECEIPTED"
    assert q.verify_ledger_chain() is True


def test_enqueue_requires_discovered(tmp_path):
    q = MiniQueue(tmp_path / "q")
    entry = _entry()
    entry.state = "QUEUED"
    with pytest.raises(GateViolation):
        q.enqueue(entry)


def test_authorize_requires_valid_record(tmp_path):
    entry = _entry()
    q = MiniQueue(tmp_path / "q")
    q.enqueue(entry)
    q.stage_for_authorization(entry.entry_id, actor="t")
    bad = _record("M-1:other-slice")  # scope drift
    with pytest.raises(SentinelViolation):
        q.authorize_entry(entry.entry_id, bad, actor="t")


def test_expiry_aware_selection_order(tmp_path):
    now = _utcnow()
    q = MiniQueue(tmp_path / "q")
    def mk(eid, exp, prio, deps=None):
        return _entry(
            mission="M-1", slice_id=eid,
            expires_at=(now + timedelta(minutes=exp)).isoformat() if exp else None,
            priority=prio, dependencies=deps or [],
        )
    a = mk("a", exp=5, prio=1.0)    # earliest deadline, low priority
    b = mk("b", exp=60, prio=9.0)   # later deadline, high priority
    c = mk("c", exp=None, prio=5.0)  # no deadline
    d = mk("d", exp=-5, prio=9.0)   # already expired -> excluded
    e = mk("e", exp=10, prio=9.0, deps=["missing-dep"])  # unreceipted dep -> excluded
    records = {}
    for entry in (a, b, c, d, e):
        rec = _record(f"M-1:{entry.slice_id}", grant_id=f"G-{entry.slice_id}")
        records[entry.entry_id] = rec
        q.enqueue(entry)
        q.stage_for_authorization(entry.entry_id, actor="t")
        if entry.slice_id != "d":
            q.authorize_entry(entry.entry_id, rec, actor="t")
    # d stays READY (expired before authorization is fine to leave); authorize it too
    # then check selection excludes it
    ordered = select_eligible(q.entries(), now=now, lookup=lambda eid: None)
    assert [x.slice_id for x in ordered] == ["a", "b", "c"]


def test_expire_work_items_marks_failed(tmp_path):
    now = _utcnow()
    entry = _entry(expires_at=(now - timedelta(minutes=1)).isoformat())
    q = MiniQueue(tmp_path / "q")
    q.enqueue(entry)
    q.stage_for_authorization(entry.entry_id, actor="t")
    expired = q.expire_work_items(now=now)
    assert expired == [entry.entry_id]
    assert q.get(entry.entry_id).state == "FAILED"


def test_lease_expiry_returns_to_queued(tmp_path):
    entry = _entry()
    record = _record("M-1:s1")
    q = _authorized_queue(tmp_path, entry, record)
    q.claim_next("holder", record, lease_seconds=1)
    assert q.get(entry.entry_id).state == "CLAIMED"
    future = _utcnow() + timedelta(hours=5)
    expired = q.expire_leases_sweep(now=future)
    assert expired == [entry.entry_id]
    assert q.get(entry.entry_id).state == "QUEUED"
    assert q.get(entry.entry_id).claim is None


def test_recovery_scan_fails_interrupted(tmp_path):
    entry = _entry()
    record = _record("M-1:s1")
    q = _authorized_queue(tmp_path, entry, record)
    q.claim_next("holder", record)
    q.transition(entry.entry_id, "EXECUTING", "holder", reason="go")
    report = q.recovery_scan()
    assert report["interrupted_failed"] == [entry.entry_id]
    assert q.get(entry.entry_id).state == "FAILED"
    assert report["ledger_chain_ok"] is True


def test_concurrent_claim_single_winner(tmp_path):
    entry = _entry()
    record = _record("M-1:s1")
    q = _authorized_queue(tmp_path, entry, record)
    winners = []
    lock = threading.Lock()

    def race():
        got = q.claim_next("holder", record)
        if got is not None:
            with lock:
                winners.append(got.entry_id)

    threads = [threading.Thread(target=race) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert winners == [entry.entry_id]


def test_persistence_round_trip(tmp_path):
    entry = _entry(capability="test.echo", payload={"k": "v"})
    record = _record("M-1:s1")
    _authorized_queue(tmp_path, entry, record)
    q2 = MiniQueue(tmp_path / "q")
    e2 = q2.get(entry.entry_id)
    assert e2.state == "AUTHORIZED"
    assert e2.capability == "test.echo"
    assert e2.payload == {"k": "v"}
    assert q2.verify_ledger_chain() is True


def test_envelope_fields_default_and_load(tmp_path):
    entry = _entry()  # no explicit envelope
    assert entry.capability == "test.noop"
    assert entry.payload == {}
    assert entry.expires_at is None
    # legacy dict without envelope fields loads unchanged
    legacy = {"entry_id": "x", "mission_id": "M-1", "state": "DISCOVERED"}
    e2 = QueueEntry.from_dict(legacy)
    assert e2.capability is None and e2.payload == {}
