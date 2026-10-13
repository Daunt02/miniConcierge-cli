"""X02 miniMission consolidation tests: provenance adoption + lifecycle guards."""

from __future__ import annotations

from mini_concierge.mvp import mission as M
from mini_concierge.mvp.mission import (
    MissionState,
    MissionStore,
    TRANSITIONS,
    create_mission,
    mission_provenance,
)


def test_provenance_keys_present():
    prov = mission_provenance()
    assert set(prov) == {"miniconcierge_version", "repository_commit"}
    assert all(isinstance(v, str) and v for v in prov.values())


def test_provenance_honest_fallback_outside_repo(tmp_path):
    prov = mission_provenance(package_file=tmp_path)
    assert prov == {
        "miniconcierge_version": "unknown",
        "repository_commit": "unknown",
    }


def test_provenance_never_raises_on_bad_path():
    prov = mission_provenance(package_file="/nonexistent-x02")
    assert prov["miniconcierge_version"] == "unknown"
    assert prov["repository_commit"] == "unknown"


def test_provenance_commit_is_full_sha_when_available():
    prov = mission_provenance()
    if prov["repository_commit"] != "unknown":
        assert len(prov["repository_commit"]) == 40
        int(prov["repository_commit"], 16)  # valid hex


def test_single_canonical_lifecycle_enum():
    # X02 acceptance: one MissionState enum owns the MVP mission lifecycle.
    assert {s.value for s in MissionState} == {
        "CREATED", "PLANNED", "AUTHORIZED", "EXECUTING",
        "VERIFIED", "CLOSED", "FAILED", "CANCELLED",
    }
    assert TRANSITIONS[MissionState.VERIFIED] == frozenset(
        {MissionState.CLOSED, MissionState.FAILED}
    )


def test_store_refs_and_history_round_trip(tmp_path):
    store = MissionStore(tmp_path / "missions.jsonl")
    rec = create_mission(
        store, title="t", scope="s", success_criteria=["c"], operator="op"
    )
    rec.refs["grant_refs"] = ["g-1"]
    rec.refs["receipt_refs"] = ["r-1"]
    store.put(rec)
    loaded = store.get(rec.mission_id)
    assert loaded.refs["grant_refs"] == ["g-1"]
    assert loaded.refs["receipt_refs"] == ["r-1"]
    assert loaded.history == rec.history
    assert loaded.state == MissionState.CREATED
