"""Mission 02 / C6 tests: idempotency enforcement + crash recovery.

Covers the §6 scenario list at the backend level: duplicate delivery does
not duplicate protected side effects; process crashes fail-safe interrupted
work (never silently resumed).
"""

from datetime import datetime, timedelta, timezone

from mini_concierge.cli.core.crypto import generate_keypair, verify_payload
from mini_concierge.mvp.idempotency import (
    IdempotencyStore,
    duplicate_rejection_receipt,
)
from mini_concierge.mvp.miniqueue import MiniQueue, QueueEntry
from mini_concierge.mvp.mission import MissionState, MissionStore, create_mission
from mini_concierge.mvp.recovery import recovery_scan


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


def test_first_delivery_records_duplicate_rejected(tmp_path):
    store = IdempotencyStore(tmp_path / "idem.json")
    assert store.check_and_record("k-1", effect="INVOKE") is True
    assert store.check_and_record("k-1", effect="INVOKE") is False
    assert store.check_and_record("k-2", effect="INVOKE") is True


def test_empty_key_rejected(tmp_path):
    import pytest
    store = IdempotencyStore(tmp_path / "idem.json")
    with pytest.raises(ValueError):
        store.check_and_record("", effect="INVOKE")


def test_duplicate_receipt_signed_and_verifiable(tmp_path):
    priv, pub = _keys()
    receipt = duplicate_rejection_receipt("k-1", "INVOKE", signer_key_pem=priv)
    assert receipt["decision"] == "REJECTED"
    assert receipt["idempotency_key"] == "k-1"
    import json
    import os
    canonical = json.dumps(
        {k: v for k, v in receipt.items() if k != "signature"},
        sort_keys=True, separators=(",", ":"),
    ).encode()
    os.environ["MINICONCIERGE_PUBLIC_KEY_PEM"] = pub
    try:
        assert verify_payload(canonical, receipt["signature"]) is True
    finally:
        del os.environ["MINICONCIERGE_PUBLIC_KEY_PEM"]


def test_idempotency_survives_restart(tmp_path):
    path = tmp_path / "idem.json"
    s1 = IdempotencyStore(path)
    assert s1.check_and_record("k-9", effect="INVOKE") is True
    s2 = IdempotencyStore(path)  # simulated restart
    assert s2.check_and_record("k-9", effect="INVOKE") is False


def _running_queue(tmp_path):
    from mini_concierge.mvp.miniqueue import AuthorizationRecord
    q = MiniQueue(tmp_path / "q")
    entry = QueueEntry(mission_id="M-1", slice_id="s1", title="w",
                       scope_bounded="M-1:s1", verification_named="v",
                       capability="test.noop", payload={})
    q.enqueue(entry)
    q.stage_for_authorization(entry.entry_id, actor="t")
    now = datetime.now(timezone.utc)
    rec = AuthorizationRecord(
        record_id="G-1", granted_by="miniGovern", granted_at=now.isoformat(),
        scope="M-1:s1", expires_at=(now + timedelta(hours=1)).isoformat(),
        source="grant:G-1",
    )
    q.authorize_entry(entry.entry_id, rec, actor="t")
    q.claim_next("holder", rec)
    q.transition(entry.entry_id, "EXECUTING", "holder", reason="go")
    return q, entry


def test_recovery_scan_fails_interrupted_execution(tmp_path):
    q, entry = _running_queue(tmp_path)
    store = MissionStore(tmp_path / "m.jsonl")
    rec = create_mission(store, title="t", scope="s",
                         success_criteria=["c"], operator="op")
    store.transition(rec.mission_id, MissionState.PLANNED, "op", reason="x")
    store.transition(rec.mission_id, MissionState.AUTHORIZED, "op", reason="x")
    store.transition(rec.mission_id, MissionState.EXECUTING, "op", reason="x")
    report = recovery_scan(store, q)
    assert report["missions_interrupted"] == [rec.mission_id]
    assert report["queue"]["interrupted_failed"] == [entry.entry_id]
    assert store.get(rec.mission_id).state == MissionState.FAILED
    assert q.get(entry.entry_id).state == "FAILED"
    assert report["queue"]["ledger_chain_ok"] is True


def test_recovery_scan_leaves_terminal_alone(tmp_path):
    q, _ = _running_queue(tmp_path)
    store = MissionStore(tmp_path / "m.jsonl")
    rec = create_mission(store, title="t", scope="s",
                         success_criteria=["c"], operator="op")
    report = recovery_scan(store, q)
    assert report["missions_interrupted"] == []
    assert store.get(rec.mission_id).state == MissionState.CREATED
