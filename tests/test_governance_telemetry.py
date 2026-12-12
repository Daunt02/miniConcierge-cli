"""Deterministic tests for SENTINEL governance telemetry (MISSION 08).

Hermetic: every test runs against an isolated tmp_path store. Fixed
timestamps make every assertion deterministic. No network, no keys, no
provider. Synthetic fixtures are labeled SYNTHETIC and are excluded from
real totals by default.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from mini_concierge.cli.core import governance_telemetry as G
from mini_concierge.cli.core import token_ledger as T

NOW = datetime(2026, 10, 12, 12, 0, 0, tzinfo=timezone.utc)


def _ts(dt: datetime) -> str:
    return dt.isoformat()


def _corr(n: int = 1, trace: str = "TRACE-1"):
    return {
        "mission_id": f"M-{n}",
        "execution_id": f"EXE-{n}",
        "lease_id": f"LEASE-{n}",
        "receipt_id": f"RCPT-{n}",
        "trace_id": trace,
    }


def _event(event_type, *, at=NOW, source=T.RUNTIME_REPORTED, metrics=None, n=1, trace="TRACE-1"):
    return G.new_event(
        **_corr(n, trace),
        event_type=event_type,
        timestamp=_ts(at),
        source=source,
        metrics=metrics or {},
    )


def _store(tmp_path, events=()):
    store = tmp_path / "store"
    for ev in events:
        G.append_event(store, ev)
    return store


# ---------------------------------------------------------------------------
# Envelope validation
# ---------------------------------------------------------------------------


def test_envelope_requires_all_correlation_fields():
    with pytest.raises(ValueError, match="missing required correlation"):
        G.new_event(
            mission_id="M-1",
            execution_id=None,
            lease_id="L",
            receipt_id="R",
            trace_id="T",
            event_type="mission.admitted",
        )
    with pytest.raises(ValueError, match="missing required correlation"):
        G.new_event(
            mission_id="M-1",
            execution_id="",
            lease_id="L",
            receipt_id="R",
            trace_id="T",
            event_type="mission.admitted",
        )


def test_envelope_rejects_unknown_event_type():
    with pytest.raises(ValueError, match="unknown event_type"):
        G.new_event(**_corr(), event_type="mission.teleported")


def test_envelope_rejects_unknown_source():
    with pytest.raises(ValueError, match="unknown source"):
        G.new_event(**_corr(), event_type="mission.admitted", source="CLAUDE_WROTE_IT")


def test_event_id_is_content_derived_and_deterministic():
    e1 = _event("mission.admitted")
    e2 = _event("mission.admitted")
    assert e1["event_id"] == e2["event_id"]
    assert e1["event_id"].startswith("EVT-")
    # any content change changes the id
    e3 = _event("mission.admitted", metrics={"admission_latency_s": 1.5})
    assert e3["event_id"] != e1["event_id"]
    e4 = _event("mission.admitted", at=NOW + timedelta(seconds=1))
    assert e4["event_id"] != e1["event_id"]


def test_all_families_present_in_vocabulary():
    for family, members in (
        ("MISSION", G.MISSION_TYPES),
        ("AUTHORITY", G.AUTHORITY_TYPES),
        ("SAFETY", G.SAFETY_TYPES),
        ("INTEGRITY", G.INTEGRITY_TYPES),
        ("SYSTEM", G.SYSTEM_TYPES),
    ):
        assert members, family
    # every spec-listed type has a family
    for t in (
        "mission.admitted", "mission.queued", "mission.execution_started",
        "mission.execution_finished", "mission.retry", "mission.dependency_depth",
        "authority.checked", "authority.auth_required", "authority.deny",
        "authority.escalate", "authority.failure",
        "safety.fatal", "safety.breaker_state", "safety.quarantine",
        "integrity.receipt_failure", "integrity.ledger_inconsistency",
        "integrity.replay_divergence", "integrity.duplicate_execution",
        "system.sample",
    ):
        assert t in G.FAMILY_OF, t


# ---------------------------------------------------------------------------
# Append / chain / tamper evidence
# ---------------------------------------------------------------------------


def test_append_enforces_content_derived_event_id(tmp_path):
    store = _store(tmp_path)
    ev = _event("mission.admitted")
    ev["event_id"] = "EVT-forged"
    with pytest.raises(ValueError, match="event_id mismatch"):
        G.append_event(store, ev)


def test_chain_verifies_and_detects_tamper(tmp_path):
    store = _store(
        tmp_path,
        [
            _event("mission.admitted"),
            _event("mission.execution_started", at=NOW + timedelta(seconds=5)),
        ],
    )
    ok = G.verify_chain(store)
    assert ok == {"ok": True, "events_checked": 2, "first_bad_index": None,
                  "first_bad_event_id": None}
    # tamper with the first stored line's metrics
    path = G._ensure_layout(store)["events"]
    lines = path.read_text(encoding="utf-8").splitlines()
    first = json.loads(lines[0])
    first["metrics"] = {"forged": True}
    lines[0] = json.dumps(first, sort_keys=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    bad = G.verify_chain(store)
    assert bad["ok"] is False
    assert bad["first_bad_index"] == 0


def test_duplicate_event_ids_detected_by_construction(tmp_path):
    ev = _event("mission.admitted")
    store = _store(tmp_path, [ev, ev])  # identical event ingested twice
    dups = G.find_duplicate_event_ids(store)
    assert dups == {ev["event_id"]: 2}


def test_synthetic_excluded_from_reads_by_default(tmp_path):
    real = _event("mission.admitted", source=T.RUNTIME_REPORTED)
    synth = _event("mission.admitted", source=T.SYNTHETIC, n=2)
    store = _store(tmp_path, [real, synth])
    assert len(G.read_events(store)) == 1
    assert len(G.read_events(store, include_synthetic=True)) == 2


# ---------------------------------------------------------------------------
# Aggregation per family
# ---------------------------------------------------------------------------


def _mission_events():
    return [
        _event("mission.admitted", metrics={"admission_latency_s": 0.5}),
        _event("mission.queued", metrics={"queue_latency_s": 2.0}),
        _event("mission.dependency_depth", metrics={"dependency_depth": 3}),
        _event("mission.execution_started"),
        _event("mission.retry", at=NOW + timedelta(seconds=10),
               metrics={"retry_of": "EXE-1"}),
        _event("mission.execution_finished", at=NOW + timedelta(seconds=60),
               metrics={"execution_latency_s": 55.0, "terminal_state": "SUCCEEDED"}),
    ]


def test_aggregate_mission_family(tmp_path):
    store = _store(tmp_path, _mission_events())
    agg = G.gov_aggregates(store)["MISSION"]
    assert agg["missions_tracked"] == 1
    assert agg["retries_total"] == 1
    assert agg["terminal_states"] == {"SUCCEEDED": 1}
    assert agg["admission_latency_s"] == {"count": 1, "min": 0.5, "max": 0.5, "mean": 0.5}
    assert agg["execution_latency_s"]["mean"] == 55.0
    assert agg["queue_latency_s"]["mean"] == 2.0
    assert agg["max_dependency_depth"] == 3
    assert agg["missions"]["M-1"]["terminal_state"] == "SUCCEEDED"


def test_aggregate_authority_family(tmp_path):
    events = [
        _event("authority.checked", metrics={"authority_level": "LEVEL_1", "lease_usage_s": 10.0}),
        _event("authority.auth_required", metrics={"authority_level": "LEVEL_2"}),
        _event("authority.deny", metrics={"authority_level": "LEVEL_3"}),
        _event("authority.escalate", metrics={"authority_level": "LEVEL_2"}),
        _event("authority.failure", metrics={"authority_level": "LEVEL_2", "reason": "lease expired"}),
    ]
    store = _store(tmp_path, events)
    agg = G.gov_aggregates(store)["AUTHORITY"]
    assert agg["checked"] == 1
    assert agg["auth_required"] == 1
    assert agg["deny"] == 1
    assert agg["escalate"] == 1
    assert agg["failure"] == 1
    assert agg["authority_levels"] == {"LEVEL_1": 1, "LEVEL_2": 3, "LEVEL_3": 1}
    assert agg["lease_usage_s_total"] == 10.0
    assert agg["authority_failures"] == [
        {"mission_id": "M-1", "execution_id": "EXE-1", "reason": "lease expired"}
    ]


def test_aggregate_safety_family(tmp_path):
    events = [
        _event("safety.fatal", metrics={"fatal_reason": "OOM_KILL"}),
        _event("safety.fatal", metrics={"fatal_reason": "OOM_KILL"}),
        _event("safety.breaker_state", metrics={"breaker_state": "OPEN"}),
        _event("safety.breaker_state", metrics={"breaker_state": "CLOSED"}),
        _event("safety.quarantine", metrics={"quarantine_count": 2}),
    ]
    store = _store(tmp_path, events)
    agg = G.gov_aggregates(store)["SAFETY"]
    assert agg["fatal_count"] == 2
    assert agg["fatal_reasons"] == {"OOM_KILL": 2}
    assert agg["breaker_state_observations"] == {"OPEN": 1, "CLOSED": 1}
    assert agg["quarantine_count"] == 2


def test_aggregate_integrity_family(tmp_path):
    events = [
        _event("integrity.receipt_failure", metrics={"detail": "hash mismatch"}),
        _event("integrity.ledger_inconsistency", metrics={"detail": "gap in sequence"}),
        _event("integrity.replay_divergence", metrics={"detail": "metric mismatch"}),
        _event("integrity.duplicate_execution", metrics={"detail": "same event_id twice"}),
    ]
    store = _store(tmp_path, events)
    agg = G.gov_aggregates(store)["INTEGRITY"]
    assert agg["receipt_failures"] == 1
    assert agg["ledger_inconsistencies"] == 1
    assert agg["replay_divergences"] == 1
    assert agg["duplicate_execution_attempts"] == 1
    assert len(agg["details"]) == 4


def test_aggregate_system_null_semantics(tmp_path):
    # sample with only CPU observed; memory/latency/failures never observed
    events = [
        _event("system.sample", metrics={"cpu_pct": 12.5}),
        _event("system.sample", metrics={"cpu_pct": 37.5, "memory_bytes": 1024}),
        _event("system.sample", metrics={}),  # observed nothing
    ]
    store = _store(tmp_path, events)
    agg = G.gov_aggregates(store)["SYSTEM"]
    assert agg["system_samples"] == 3
    cpu = agg["fields"]["cpu_pct"]
    assert cpu == {"observed_samples": 2, "min": 12.5, "max": 37.5, "mean": 25.0}
    mem = agg["fields"]["memory_bytes"]
    assert mem["observed_samples"] == 1
    assert mem["mean"] == 1024.0
    # unobserved fields are null, never zero
    for f in ("provider_latency_s", "external_failures"):
        assert agg["fields"][f] == {
            "observed_samples": 0, "min": None, "max": None, "mean": None}
    assert set(agg["unobserved_fields"]) == {"provider_latency_s", "external_failures"}


def test_aggregate_empty_store_is_valid(tmp_path):
    store = _store(tmp_path)
    agg = G.gov_aggregates(store)
    assert agg["event_count"] == 0
    assert agg["MISSION"]["missions_tracked"] == 0
    assert agg["AUTHORITY"]["deny"] == 0
    assert agg["SAFETY"]["fatal_count"] == 0
    assert agg["INTEGRITY"]["receipt_failures"] == 0
    assert agg["SYSTEM"]["system_samples"] == 0


def test_trace_scoped_aggregation(tmp_path):
    store = _store(
        tmp_path,
        [
            _event("mission.admitted", trace="TRACE-1"),
            _event("mission.admitted", n=2, trace="TRACE-2"),
        ],
    )
    assert G.gov_aggregates(store, trace_id="TRACE-1")["event_count"] == 1
    assert G.gov_aggregates(store, trace_id="TRACE-2")["event_count"] == 1
    assert G.gov_aggregates(store)["event_count"] == 2


# ---------------------------------------------------------------------------
# Reconstruction + completion gate
# ---------------------------------------------------------------------------


def _full_synthetic_run(trace: str, synthetic: bool = True):
    src = T.SYNTHETIC if synthetic else T.RUNTIME_REPORTED
    t = NOW
    events = []
    for n in (1, 2):
        events += [
            _event("mission.admitted", n=n, trace=trace, at=t, source=src,
                   metrics={"admission_latency_s": 0.2 * n}),
            _event("mission.queued", n=n, trace=trace, at=t + timedelta(seconds=1), source=src,
                   metrics={"queue_latency_s": 1.0}),
            _event("mission.dependency_depth", n=n, trace=trace, at=t + timedelta(seconds=2), source=src,
                   metrics={"dependency_depth": n}),
            _event("authority.checked", n=n, trace=trace, at=t + timedelta(seconds=3), source=src,
                   metrics={"authority_level": "LEVEL_1", "lease_usage_s": 5.0 * n}),
            _event("authority.auth_required", n=n, trace=trace, at=t + timedelta(seconds=4), source=src,
                   metrics={"authority_level": "LEVEL_2"}),
            _event("mission.execution_started", n=n, trace=trace, at=t + timedelta(seconds=5), source=src),
            _event("safety.breaker_state", n=n, trace=trace, at=t + timedelta(seconds=6), source=src,
                   metrics={"breaker_state": "CLOSED"}),
            _event("system.sample", n=n, trace=trace, at=t + timedelta(seconds=7), source=src,
                   metrics={"cpu_pct": 10.0 * n, "memory_bytes": 512.0 * n}),
            _event("mission.execution_finished", n=n, trace=trace, at=t + timedelta(seconds=65), source=src,
                   metrics={"execution_latency_s": 60.0, "terminal_state": "SUCCEEDED"}),
        ]
    # one integrity event on mission 2
    events.append(
        _event("integrity.replay_divergence", n=2, trace=trace,
               at=t + timedelta(seconds=70), source=src,
               metrics={"detail": "SYNTHETIC fixture divergence"})
    )
    return events


def test_full_synthetic_run_reconstruction_passes_gate(tmp_path):
    """The 08 completion gate: a complete autonomous run reconstructed
    from the telemetry store alone — no application source code read."""
    trace = "TRACE-SYNTH-08"
    store = _store(tmp_path, _full_synthetic_run(trace))
    report = G.reconstruct_run(store, trace, include_synthetic=True)
    assert report["event_count"] == 19
    assert report["synthetic_only"] is True
    assert set(report["missions"]) == {"M-1", "M-2"}
    m1 = report["missions"]["M-1"]
    types = [t["event_type"] for t in m1["timeline"]]
    assert types == [
        "mission.admitted",
        "mission.queued",
        "mission.dependency_depth",
        "authority.checked",
        "authority.auth_required",
        "mission.execution_started",
        "safety.breaker_state",
        "system.sample",
        "mission.execution_finished",
    ]
    # timeline is chronological
    stamps = [t["timestamp"] for t in m1["timeline"]]
    assert stamps == sorted(stamps)
    # terminal state recovered per mission
    for mid in ("M-1", "M-2"):
        terminal = next(
            t["metrics"]["terminal_state"]
            for t in reversed(report["missions"][mid]["timeline"])
            if t["event_type"] == "mission.execution_finished"
        )
        assert terminal == "SUCCEEDED"
    # authority decisions and safety events attributed per mission
    assert len(report["missions"]["M-1"]["authority_decisions"]) == 2
    assert len(report["missions"]["M-1"]["safety_events"]) == 1
    assert len(report["missions"]["M-2"]["integrity_events"]) == 1
    # correlation carried through
    assert m1["execution_ids"] == ["EXE-1"]
    assert m1["lease_ids"] == ["LEASE-1"]
    assert m1["receipt_ids"] == ["RCPT-1"]
    # gate
    assert report["reconstruction_gaps"] == []
    assert report["chain_verification"]["ok"] is True
    assert report["completion_gate"]["passed"] is True
    assert report["completion_gate"]["reasons"] == []


def test_reconstruction_gate_fails_on_incomplete_run(tmp_path):
    # mission admitted but never finished -> gate fails with a named reason
    store = _store(tmp_path, [_event("mission.admitted", source=T.SYNTHETIC)])
    report = G.reconstruct_run(store, "TRACE-1", include_synthetic=True)
    assert report["completion_gate"]["passed"] is False
    assert any("missing mission.execution_finished" in r
               for r in report["completion_gate"]["reasons"])


def test_reconstruction_gate_fails_on_empty_trace(tmp_path):
    store = _store(tmp_path)
    report = G.reconstruct_run(store, "TRACE-NOTHING", include_synthetic=True)
    assert report["completion_gate"]["passed"] is False
    assert report["completion_gate"]["reasons"] == ["no events for trace TRACE-NOTHING"]


def test_reconstruction_summary_is_human_readable(tmp_path):
    store = _store(tmp_path, _full_synthetic_run("TRACE-SUM"))
    report = G.reconstruct_run(store, "TRACE-SUM", include_synthetic=True)
    text = G.reconstruction_summary(report)
    assert "Completion gate     PASSED" in text
    assert "Mission M-1" in text
    assert "terminal=SUCCEEDED" in text


def test_reconstruction_excludes_synthetic_by_default(tmp_path):
    store = _store(tmp_path, _full_synthetic_run("TRACE-X"))
    report = G.reconstruct_run(store, "TRACE-X")  # default: no synthetic
    assert report["event_count"] == 0
    assert report["completion_gate"]["passed"] is False
