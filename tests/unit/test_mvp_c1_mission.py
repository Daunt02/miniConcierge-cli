"""Mission 02 / C1 tests: mission record schema, lifecycle, durable store."""


import pytest
from pydantic import ValidationError

from mini_concierge.mvp.mission import (
    TERMINAL_STATES,
    TRANSITIONS,
    InvalidMissionTransition,
    MissionRecord,
    MissionState,
    MissionStore,
    create_mission,
    mission_json_schema,
    new_mission_id,
)


def _make_store(tmp_path):
    return MissionStore(tmp_path / "missions.jsonl")


def _create(store, **kw):
    args = dict(
        title="t",
        scope="bounded test scope",
        success_criteria=["criterion one"],
        operator="op",
    )
    args.update(kw)
    return create_mission(store, **args)


def test_schema_requires_explicit_success_criteria():
    with pytest.raises(ValidationError):
        MissionRecord(
            mission_id="M-1", title="t", scope="s",
            success_criteria=[], operator="op",
        )


def test_mission_id_must_be_safe():
    with pytest.raises(ValidationError):
        MissionRecord(
            mission_id="bad id with spaces!", title="t", scope="s",
            success_criteria=["c"], operator="op",
        )


def test_json_schema_exported():
    schema = mission_json_schema()
    assert schema["type"] == "object"
    assert "mission_id" in schema["properties"]
    assert "success_criteria" in schema["properties"]


def test_new_mission_id_unique():
    assert new_mission_id() != new_mission_id()


def test_create_intake(tmp_path):
    store = _make_store(tmp_path)
    rec = _create(store)
    assert rec.state == MissionState.CREATED
    assert store.get(rec.mission_id).mission_id == rec.mission_id


def test_duplicate_mission_id_rejected(tmp_path):
    store = _make_store(tmp_path)
    _create(store, mission_id="DUP-1")
    with pytest.raises(ValueError):
        _create(store, mission_id="DUP-1")


def test_full_lifecycle_transitions(tmp_path):
    store = _make_store(tmp_path)
    rec = _create(store)
    for to_state in (
        MissionState.PLANNED, MissionState.AUTHORIZED,
        MissionState.EXECUTING, MissionState.VERIFIED, MissionState.CLOSED,
    ):
        rec = store.transition(rec.mission_id, to_state, "op", reason="test")
    assert rec.state == MissionState.CLOSED
    assert len(rec.history) >= 5


def test_illegal_transition_rejected(tmp_path):
    store = _make_store(tmp_path)
    rec = _create(store)
    with pytest.raises(InvalidMissionTransition):
        store.transition(rec.mission_id, MissionState.EXECUTING, "op")


def test_failed_requires_reason(tmp_path):
    store = _make_store(tmp_path)
    rec = _create(store)
    with pytest.raises(InvalidMissionTransition):
        store.transition(rec.mission_id, MissionState.FAILED, "op")
    rec = store.transition(rec.mission_id, MissionState.FAILED, "op", reason="boom")
    assert rec.state == MissionState.FAILED


def test_terminal_states_have_no_outgoing():
    for s in TERMINAL_STATES:
        assert TRANSITIONS[s] == frozenset()


def test_store_round_trip_persists(tmp_path):
    store = _make_store(tmp_path)
    rec = _create(store)
    store.transition(rec.mission_id, MissionState.PLANNED, "op", reason="x")
    store2 = MissionStore(tmp_path / "missions.jsonl")
    rec2 = store2.get(rec.mission_id)
    assert rec2.state == MissionState.PLANNED
    assert len(rec2.history) == len(store.get(rec.mission_id).history)


def test_unknown_mission_raises_keyerror(tmp_path):
    store = _make_store(tmp_path)
    with pytest.raises(KeyError):
        store.get("NOPE")
