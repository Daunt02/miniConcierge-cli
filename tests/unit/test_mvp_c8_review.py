"""Mission 02 / C8 tests: backend review/close (CLI deferred)."""

import json

import pytest

from mini_concierge.cli.core.crypto import generate_keypair, verify_payload
from mini_concierge.mvp.mission import MissionState, MissionStore, create_mission
from mini_concierge.mvp.review import close_mission, get_review


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


def _verified_mission(tmp_path):
    store = MissionStore(tmp_path / "m.jsonl")
    rec = create_mission(store, title="t", scope="s",
                         success_criteria=["c"], operator="op")
    for state in (MissionState.PLANNED, MissionState.AUTHORIZED,
                  MissionState.EXECUTING, MissionState.VERIFIED):
        rec = store.transition(rec.mission_id, state, "op", reason="x")
    rec.refs["verification_ref"] = "VER-1"
    rec.refs["grant_refs"] = ["GRANT-1"]
    store.put(rec)
    return store, rec


def test_get_review_structure(tmp_path):
    store, rec = _verified_mission(tmp_path)
    review = get_review(rec.mission_id, store)
    assert review["mission_id"] == rec.mission_id
    assert review["state"] == "VERIFIED"
    assert review["outcome"] == "verified (ref: VER-1)"
    assert review["provenance"]["grant_refs"] == ["GRANT-1"]
    assert review["failures"] == []
    assert review["remaining_work"] == ["review and close"]


def test_get_review_failed_mission(tmp_path):
    store = MissionStore(tmp_path / "m.jsonl")
    rec = create_mission(store, title="t", scope="s",
                         success_criteria=["c"], operator="op")
    store.transition(rec.mission_id, MissionState.FAILED, "op", reason="boom")
    review = get_review(rec.mission_id, store)
    assert review["outcome"] == "failed: boom"
    assert len(review["failures"]) == 1


def test_close_requires_verified(tmp_path):
    store = MissionStore(tmp_path / "m.jsonl")
    rec = create_mission(store, title="t", scope="s",
                         success_criteria=["c"], operator="op")
    priv, _ = _keys()
    with pytest.raises(ValueError):
        close_mission(rec.mission_id, "op", store, private_key_pem=priv)


def test_close_mission_operator_signed(tmp_path):
    priv, pub = _keys()
    store, rec = _verified_mission(tmp_path)
    closed = close_mission(rec.mission_id, "op", store, private_key_pem=priv)
    assert closed.state == MissionState.CLOSED
    receipt = closed.refs["close_receipt"]
    assert receipt["operator"] == "op"
    assert receipt["signature"]
    canonical = json.dumps(
        {k: v for k, v in receipt.items() if k != "signature"},
        sort_keys=True, separators=(",", ":"),
    ).encode()
    import os
    os.environ["MINICONCIERGE_PUBLIC_KEY_PEM"] = pub
    try:
        assert verify_payload(canonical, receipt["signature"]) is True
    finally:
        del os.environ["MINICONCIERGE_PUBLIC_KEY_PEM"]
    # persisted
    assert MissionStore(tmp_path / "m.jsonl").get(rec.mission_id).state == MissionState.CLOSED


def test_review_unknown_mission(tmp_path):
    store = MissionStore(tmp_path / "m.jsonl")
    with pytest.raises(KeyError):
        get_review("NOPE", store)
