"""SENTINEL governance telemetry — autonomous execution observability.

Additive extension of the token metric machine
(``mini_concierge.cli.core.token_ledger``). It shares the substrate
(store layout under ``<store>/.miniconcierge/``, the source taxonomy,
canonical-JSON hashing, hermetic/deterministic test discipline) and adds
no new governance authority, no network access, and no provider calls.

What it covers — the GOVERNANCE boundary of autonomous execution, as
specified in AUTONOMOUS-KERNEL-BUNDLE-001 MISSION 08:

    MISSION    admission / execution / queue latency, retries,
               terminal state, dependency depth
    AUTHORITY  authority level, lease usage, AUTH_REQUIRED / DENY /
               ESCALATE counts, authority failures
    SAFETY     fatal count, fatal reason, breaker state, quarantine count
    INTEGRITY  receipt failures, ledger inconsistencies, replay
               divergence, duplicate execution attempts
    SYSTEM     CPU, memory, provider latency, external failures —
               NULL when unobserved, never zeros

Correlation: every event carries ``mission_id``, ``execution_id``,
``lease_id``, ``receipt_id``, ``event_id`` and ``trace_id``. All six are
required. ``event_id`` is content-derived (sha256 over the canonical
correlation + type + timestamp + metrics), so identical events always
yield identical IDs — which makes duplicate execution attempts
detectable by construction.

Events are append-only JSONL with a hash chain (``prev_hash`` →
``integrity_hash``) for tamper evidence, mirroring the receipt-hashing
discipline of ``token_ledger``. Synthetic fixtures are labeled
``SYNTHETIC`` (source taxonomy shared with ``token_ledger``) and are
excluded from real totals by default.

Durable layout under ``<store_dir>/.miniconcierge/governance/``::

    events.jsonl       append-only governance telemetry events

The completion gate: ``reconstruct_run(store, trace_id)`` rebuilds a
complete autonomous run — per-mission timeline, authority decisions,
safety events, integrity verdicts — from the telemetry store alone.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from mini_concierge.cli.core import token_ledger as T

CALCULATION_VERSION = "gov-telemetry/v1"

# ---------------------------------------------------------------------------
# Correlation envelope
# ---------------------------------------------------------------------------

CORRELATION_FIELDS = (
    "mission_id",
    "execution_id",
    "lease_id",
    "receipt_id",
    "trace_id",
)
# event_id is derived, not supplied.

# ---------------------------------------------------------------------------
# Event-type vocabulary, by metric family (exactly the 08 spec)
# ---------------------------------------------------------------------------

MISSION_TYPES = frozenset(
    {
        "mission.admitted",
        "mission.queued",
        "mission.execution_started",
        "mission.execution_finished",
        "mission.retry",
        "mission.dependency_depth",
        # NATIVE-SESSION-TRACKING-001 (governance ruling 2026-10-17: APPROVE
        # all three types). Additive only; the 19 pre-existing types above
        # are untouched.
        "mission.decision",
    }
)

# NATIVE-SESSION-TRACKING-001 (governance ruling 2026-10-17: APPROVE all
# three types). New family for native session-tracking events. Additive
# only; unknown-type ValueError rejection is unchanged.
EXECUTION_TYPES = frozenset(
    {
        "execution.tool_call",
        "execution.file_observation",
    }
)

AUTHORITY_TYPES = frozenset(
    {
        "authority.checked",
        "authority.auth_required",
        "authority.deny",
        "authority.escalate",
        "authority.failure",
    }
)

SAFETY_TYPES = frozenset(
    {
        "safety.fatal",
        "safety.breaker_state",
        "safety.quarantine",
    }
)

INTEGRITY_TYPES = frozenset(
    {
        "integrity.receipt_failure",
        "integrity.ledger_inconsistency",
        "integrity.replay_divergence",
        "integrity.duplicate_execution",
    }
)

SYSTEM_TYPES = frozenset(
    {
        "system.sample",
    }
)

EVENT_TYPES = (
    MISSION_TYPES
    | AUTHORITY_TYPES
    | SAFETY_TYPES
    | INTEGRITY_TYPES
    | SYSTEM_TYPES
    | EXECUTION_TYPES
)

FAMILY_OF = {t: "MISSION" for t in MISSION_TYPES}
FAMILY_OF.update({t: "AUTHORITY" for t in AUTHORITY_TYPES})
FAMILY_OF.update({t: "SAFETY" for t in SAFETY_TYPES})
FAMILY_OF.update({t: "INTEGRITY" for t in INTEGRITY_TYPES})
FAMILY_OF.update({t: "SYSTEM" for t in SYSTEM_TYPES})
FAMILY_OF.update({t: "EXECUTION" for t in EXECUTION_TYPES})

TERMINAL_STATES = frozenset({"SUCCEEDED", "FAILED", "DENIED", "ABORTED", "QUARANTINED"})

BREAKER_STATES = frozenset({"CLOSED", "OPEN", "HALF_OPEN"})

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(obj: Any) -> bytes:
    """Canonical JSON bytes: sorted keys, no whitespace. Deterministic."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _num(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _metric_values_ok(metrics: Dict[str, Any]) -> bool:
    for v in metrics.values():
        if v is None or isinstance(v, (bool, int, float, str)):
            continue
        if isinstance(v, (list, dict)):
            continue
        return False
    return True


# ---------------------------------------------------------------------------
# Durable layout
# ---------------------------------------------------------------------------


def _gov_dir(store_dir: str | Path) -> Path:
    return Path(store_dir) / ".miniconcierge" / "governance"


def _ensure_layout(store_dir: str | Path) -> Dict[str, Path]:
    base = _gov_dir(store_dir)
    base.mkdir(parents=True, exist_ok=True)
    events_path = base / "events.jsonl"
    events_path.touch(exist_ok=True)
    return {"base": base, "events": events_path}


# ---------------------------------------------------------------------------
# Event envelope
# ---------------------------------------------------------------------------

REQUIRED_ENVELOPE = CORRELATION_FIELDS + ("event_id", "event_type", "timestamp", "source")


def derive_event_id(
    *,
    mission_id: str,
    execution_id: str,
    lease_id: str,
    receipt_id: str,
    trace_id: str,
    event_type: str,
    timestamp: str,
    metrics: Dict[str, Any],
) -> str:
    """Content-derived deterministic event ID.

    Identical correlation + type + timestamp + metrics always yields the
    same ID, so a re-ingested (duplicate) event is detectable by ID
    collision rather than by accident of storage order.
    """
    core = {
        "mission_id": mission_id,
        "execution_id": execution_id,
        "lease_id": lease_id,
        "receipt_id": receipt_id,
        "trace_id": trace_id,
        "event_type": event_type,
        "timestamp": timestamp,
        "metrics": metrics,
    }
    return "EVT-" + _sha256_hex(_canonical(core))[:24]


def new_event(
    *,
    mission_id: Optional[str] = None,
    execution_id: Optional[str] = None,
    lease_id: Optional[str] = None,
    receipt_id: Optional[str] = None,
    trace_id: Optional[str] = None,
    event_type: str,
    timestamp: Optional[str] = None,
    source: str = T.UNKNOWN,
    metrics: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a validated governance telemetry event.

    All six correlation fields are REQUIRED (non-empty strings).
    ``event_id`` is derived, never supplied. Unknown ``event_type``
    values and unknown ``source`` values raise instead of being
    silently accepted.
    """
    correlation = {
        "mission_id": mission_id,
        "execution_id": execution_id,
        "lease_id": lease_id,
        "receipt_id": receipt_id,
        "trace_id": trace_id,
    }
    missing = [k for k, v in correlation.items() if not isinstance(v, str) or not v]
    if missing:
        raise ValueError(f"missing required correlation fields: {missing}")
    if event_type not in EVENT_TYPES:
        raise ValueError(f"unknown event_type: {event_type!r}")
    if source not in T.SOURCES:
        raise ValueError(f"unknown source: {source!r}")
    metrics = dict(metrics or {})
    if not isinstance(metrics, dict):
        raise ValueError("metrics must be a mapping")
    if not _metric_values_ok(metrics):
        raise ValueError("metric values must be JSON scalars, lists, or dicts")
    ts = timestamp or _utcnow()
    event = {
        **correlation,
        "event_type": event_type,
        "timestamp": ts,
        "source": source,
        "metrics": metrics,
        "event_id": derive_event_id(
            mission_id=mission_id,
            execution_id=execution_id,
            lease_id=lease_id,
            receipt_id=receipt_id,
            trace_id=trace_id,
            event_type=event_type,
            timestamp=ts,
            metrics=metrics,
        ),
        "calculation_version": CALCULATION_VERSION,
    }
    return event


def _chain_hash(event_core: Dict[str, Any], prev_hash: str) -> str:
    """Tamper-evidence: integrity hash covers the full event content
    (correlation envelope, metrics, calculation version) plus the
    previous event's hash. ``integrity_hash`` is excluded from its own
    computation (documented)."""
    return _sha256_hex(_canonical({"prev_hash": prev_hash, **event_core}))


# Fields covered by the tamper-evident hash core.
CHAINED_FIELDS = REQUIRED_ENVELOPE + ("metrics", "calculation_version")


def append_event(store_dir: str | Path, event: Dict[str, Any]) -> Dict[str, Any]:
    """Append an event to the hash-chained JSONL log.

    Re-derives and enforces the content-derived ``event_id`` so a
    caller cannot smuggle in a colliding or foreign ID.
    """
    paths = _ensure_layout(store_dir)
    for field in REQUIRED_ENVELOPE:
        if field not in event:
            raise ValueError(f"event missing required field: {field}")
    if event["event_type"] not in EVENT_TYPES:
        raise ValueError(f"unknown event_type: {event['event_type']!r}")
    metrics = dict(event.get("metrics") or {})
    derived = derive_event_id(
        mission_id=event["mission_id"],
        execution_id=event["execution_id"],
        lease_id=event["lease_id"],
        receipt_id=event["receipt_id"],
        trace_id=event["trace_id"],
        event_type=event["event_type"],
        timestamp=event["timestamp"],
        metrics=metrics,
    )
    if event["event_id"] != derived:
        raise ValueError(
            "event_id mismatch: supplied id is not content-derived "
            f"(expected {derived}, got {event['event_id']})"
        )
    prev_hash = "GENESIS"
    with paths["events"].open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                prev_hash = json.loads(line)["integrity_hash"]
    stored = {
        k: event[k] for k in REQUIRED_ENVELOPE
    }
    stored["metrics"] = metrics
    stored["calculation_version"] = event.get("calculation_version", CALCULATION_VERSION)
    stored["prev_hash"] = prev_hash
    stored["integrity_hash"] = _chain_hash(
        {k: stored[k] for k in CHAINED_FIELDS}, prev_hash
    )
    with paths["events"].open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(stored, sort_keys=True) + "\n")
    return stored


def read_events(
    store_dir: str | Path,
    *,
    trace_id: Optional[str] = None,
    mission_id: Optional[str] = None,
    event_types: Optional[List[str]] = None,
    include_synthetic: bool = False,
) -> List[Dict[str, Any]]:
    """Read events in append order. SYNTHETIC fixtures are excluded from
    real totals unless ``include_synthetic=True``."""
    paths = _ensure_layout(store_dir)
    out: List[Dict[str, Any]] = []
    with paths["events"].open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            ev = json.loads(line)
            if not include_synthetic and ev.get("source") == T.SYNTHETIC:
                continue
            if trace_id is not None and ev.get("trace_id") != trace_id:
                continue
            if mission_id is not None and ev.get("mission_id") != mission_id:
                continue
            if event_types is not None and ev.get("event_type") not in event_types:
                continue
            out.append(ev)
    return out


def verify_chain(store_dir: str | Path) -> Dict[str, Any]:
    """Verify the hash chain: content integrity + append-order linkage."""
    events = read_events(store_dir, include_synthetic=True)
    prev = "GENESIS"
    for idx, ev in enumerate(events):
        core = {k: ev[k] for k in CHAINED_FIELDS}
        expected = _chain_hash(core, prev)
        if ev.get("prev_hash") != prev or ev.get("integrity_hash") != expected:
            return {
                "ok": False,
                "events_checked": idx,
                "first_bad_index": idx,
                "first_bad_event_id": ev.get("event_id"),
            }
        prev = ev["integrity_hash"]
    return {"ok": True, "events_checked": len(events), "first_bad_index": None,
            "first_bad_event_id": None}


def find_duplicate_event_ids(
    store_dir: str | Path, *, include_synthetic: bool = True
) -> Dict[str, int]:
    """event_id -> occurrence count for IDs seen more than once.

    Because event_id is content-derived, a count > 1 means the identical
    event was ingested more than once: a duplicate execution attempt
    detected by construction.
    """
    events = read_events(store_dir, include_synthetic=include_synthetic)
    counts: Dict[str, int] = {}
    for ev in events:
        eid = ev["event_id"]
        counts[eid] = counts.get(eid, 0) + 1
    return {eid: n for eid, n in counts.items() if n > 1}


# ---------------------------------------------------------------------------
# Aggregation — one view per metric family
# ---------------------------------------------------------------------------


def _latency_stats(values: List[float]) -> Dict[str, Optional[float]]:
    vals = sorted(values)
    if not vals:
        return {"count": 0, "min": None, "max": None, "mean": None}
    return {
        "count": len(vals),
        "min": vals[0],
        "max": vals[-1],
        "mean": sum(vals) / len(vals),
    }


def aggregate_mission(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_mission: Dict[str, List[Dict[str, Any]]] = {}
    for ev in events:
        if FAMILY_OF.get(ev["event_type"]) == "MISSION":
            by_mission.setdefault(ev["mission_id"], []).append(ev)

    missions: Dict[str, Any] = {}
    retries_total = 0
    terminal_states: Dict[str, int] = {}
    admission_lat: List[float] = []
    execution_lat: List[float] = []
    queue_lat: List[float] = []
    max_depth = 0
    for mid, evs in sorted(by_mission.items()):
        retries = sum(1 for e in evs if e["event_type"] == "mission.retry")
        retries_total += retries
        terminal = None
        for e in evs:
            if e["event_type"] == "mission.execution_finished":
                terminal = e["metrics"].get("terminal_state")
        if isinstance(terminal, str):
            terminal_states[terminal] = terminal_states.get(terminal, 0) + 1
        depth = 0
        for e in evs:
            m = e["metrics"]
            v = _num(m.get("admission_latency_s"))
            if v is not None:
                admission_lat.append(v)
            v = _num(m.get("execution_latency_s"))
            if v is not None:
                execution_lat.append(v)
            v = _num(m.get("queue_latency_s"))
            if v is not None:
                queue_lat.append(v)
            d = m.get("dependency_depth")
            if isinstance(d, int) and d > depth:
                depth = d
        max_depth = max(max_depth, depth)
        missions[mid] = {
            "event_count": len(evs),
            "retries": retries,
            "terminal_state": terminal,
            "dependency_depth": depth if depth else None,
        }
    return {
        "missions_tracked": len(by_mission),
        "missions": missions,
        "retries_total": retries_total,
        "terminal_states": terminal_states,
        "admission_latency_s": _latency_stats(admission_lat),
        "execution_latency_s": _latency_stats(execution_lat),
        "queue_latency_s": _latency_stats(queue_lat),
        "max_dependency_depth": max_depth if max_depth else None,
    }


def aggregate_authority(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    counts = {"auth_required": 0, "deny": 0, "escalate": 0, "failure": 0, "checked": 0}
    type_to_key = {
        "authority.auth_required": "auth_required",
        "authority.deny": "deny",
        "authority.escalate": "escalate",
        "authority.failure": "failure",
        "authority.checked": "checked",
    }
    levels: Dict[str, int] = {}
    failures: List[Dict[str, Any]] = []
    lease_usage_s = 0.0
    lease_samples = 0
    for ev in events:
        key = type_to_key.get(ev["event_type"])
        if key is None:
            continue
        counts[key] += 1
        lvl = ev["metrics"].get("authority_level")
        if isinstance(lvl, str):
            levels[lvl] = levels.get(lvl, 0) + 1
        u = _num(ev["metrics"].get("lease_usage_s"))
        if u is not None:
            lease_usage_s += u
            lease_samples += 1
        if key == "failure":
            failures.append(
                {
                    "mission_id": ev["mission_id"],
                    "execution_id": ev["execution_id"],
                    "reason": ev["metrics"].get("reason"),
                }
            )
    return {
        **counts,
        "authority_levels": levels,
        "lease_usage_s_total": lease_usage_s if lease_samples else None,
        "lease_usage_samples": lease_samples,
        "authority_failures": failures,
    }


def aggregate_safety(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    fatal_count = 0
    fatal_reasons: Dict[str, int] = {}
    quarantine_count = 0
    breaker_states: Dict[str, int] = {}
    for ev in events:
        t = ev["event_type"]
        m = ev["metrics"]
        if t == "safety.fatal":
            fatal_count += 1
            r = m.get("fatal_reason")
            if isinstance(r, str):
                fatal_reasons[r] = fatal_reasons.get(r, 0) + 1
        elif t == "safety.quarantine":
            q = _num(m.get("quarantine_count"))
            quarantine_count += int(q) if q is not None else 1
        elif t == "safety.breaker_state":
            s = m.get("breaker_state")
            if isinstance(s, str):
                breaker_states[s] = breaker_states.get(s, 0) + 1
    return {
        "fatal_count": fatal_count,
        "fatal_reasons": fatal_reasons,
        "quarantine_count": quarantine_count,
        "breaker_state_observations": breaker_states,
    }


def aggregate_integrity(
    events: List[Dict[str, Any]], duplicate_ids: Optional[Dict[str, int]] = None
) -> Dict[str, Any]:
    counts = {
        "receipt_failures": 0,
        "ledger_inconsistencies": 0,
        "replay_divergences": 0,
        "duplicate_execution_attempts": 0,
    }
    details: List[Dict[str, Any]] = []
    for ev in events:
        t = ev["event_type"]
        m = ev["metrics"]
        if t == "integrity.receipt_failure":
            counts["receipt_failures"] += 1
            details.append({"kind": "receipt_failure", **_event_ref(ev)})
        elif t == "integrity.ledger_inconsistency":
            counts["ledger_inconsistencies"] += 1
            details.append({"kind": "ledger_inconsistency", **_event_ref(ev)})
        elif t == "integrity.replay_divergence":
            counts["replay_divergences"] += 1
            details.append({"kind": "replay_divergence", **_event_ref(ev)})
        elif t == "integrity.duplicate_execution":
            counts["duplicate_execution_attempts"] += 1
            details.append({"kind": "duplicate_execution", **_event_ref(ev)})
    dup = duplicate_ids or {}
    return {
        **counts,
        "duplicate_event_ids": dup,
        "details": details,
    }


def _event_ref(ev: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "mission_id": ev["mission_id"],
        "execution_id": ev["execution_id"],
        "event_id": ev["event_id"],
        "detail": ev["metrics"].get("detail"),
    }


def aggregate_system(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """SYSTEM family with honest null semantics.

    Statistics are computed ONLY over observed (non-null) samples.
    Unobserved fields are reported as null with an ``unobserved_fields``
    list — never as zeros.
    """
    fields = ("cpu_pct", "memory_bytes", "provider_latency_s", "external_failures")
    observed: Dict[str, List[float]] = {f: [] for f in fields}
    samples = 0
    for ev in events:
        if ev["event_type"] != "system.sample":
            continue
        samples += 1
        for f in fields:
            v = _num(ev["metrics"].get(f))
            if v is not None:
                observed[f].append(v)
    stats = {}
    unobserved = []
    for f in fields:
        vals = observed[f]
        if not vals:
            stats[f] = {"observed_samples": 0, "min": None, "max": None, "mean": None}
            unobserved.append(f)
        else:
            stats[f] = {
                "observed_samples": len(vals),
                "min": min(vals),
                "max": max(vals),
                "mean": sum(vals) / len(vals),
            }
    return {
        "system_samples": samples,
        "fields": stats,
        "unobserved_fields": unobserved,
    }


def gov_aggregates(
    store_dir: str | Path,
    *,
    trace_id: Optional[str] = None,
    include_synthetic: bool = False,
) -> Dict[str, Any]:
    """Aggregate all five metric families over the stored events."""
    events = read_events(
        store_dir, trace_id=trace_id, include_synthetic=include_synthetic
    )
    duplicates = find_duplicate_event_ids(store_dir, include_synthetic=include_synthetic)
    if trace_id is not None:
        trace_events = {e["event_id"] for e in events}
        duplicates = {eid: n for eid, n in duplicates.items() if eid in trace_events}
    return {
        "calculation_version": CALCULATION_VERSION,
        "event_count": len(events),
        "trace_id": trace_id,
        "MISSION": aggregate_mission(events),
        "AUTHORITY": aggregate_authority(events),
        "SAFETY": aggregate_safety(events),
        "INTEGRITY": aggregate_integrity(events, duplicates),
        "SYSTEM": aggregate_system(events),
    }


# ---------------------------------------------------------------------------
# Reconstruction — the 08 completion gate
# ---------------------------------------------------------------------------


def reconstruct_run(
    store_dir: str | Path, trace_id: str, *, include_synthetic: bool = False
) -> Dict[str, Any]:
    """Rebuild a complete autonomous run from the telemetry store alone.

    Returns a per-mission timeline plus authority decisions, safety
    events, integrity verdicts, and a completion-gate verdict. The
    reconstruction never consults application source code — the store is
    the only input, which is exactly what the 08 completion gate
    requires.
    """
    events = read_events(
        store_dir, trace_id=trace_id, include_synthetic=include_synthetic
    )
    events_sorted = sorted(events, key=lambda e: (e["timestamp"], e["event_id"]))

    missions: Dict[str, Dict[str, Any]] = {}
    for ev in events_sorted:
        mid = ev["mission_id"]
        slot = missions.setdefault(
            mid,
            {
                "mission_id": mid,
                "execution_ids": [],
                "lease_ids": [],
                "receipt_ids": [],
                "timeline": [],
                "authority_decisions": [],
                "safety_events": [],
                "integrity_events": [],
            },
        )
        for key, bucket in (
            ("execution_id", "execution_ids"),
            ("lease_id", "lease_ids"),
            ("receipt_id", "receipt_ids"),
        ):
            if ev[key] not in slot[bucket]:
                slot[bucket].append(ev[key])
        slot["timeline"].append(
            {
                "timestamp": ev["timestamp"],
                "event_type": ev["event_type"],
                "event_id": ev["event_id"],
                "metrics": ev["metrics"],
            }
        )
        fam = FAMILY_OF.get(ev["event_type"])
        if fam == "AUTHORITY":
            slot["authority_decisions"].append(_decision_ref(ev))
        elif fam == "SAFETY":
            slot["safety_events"].append(_decision_ref(ev))
        elif fam == "INTEGRITY":
            slot["integrity_events"].append(_decision_ref(ev))

    gaps: List[Dict[str, Any]] = []
    for mid, slot in missions.items():
        types = [t["event_type"] for t in slot["timeline"]]
        if "mission.admitted" not in types:
            gaps.append({"mission_id": mid, "gap": "missing mission.admitted"})
        finished = [t for t in slot["timeline"]
                    if t["event_type"] == "mission.execution_finished"]
        if not finished:
            gaps.append({"mission_id": mid, "gap": "missing mission.execution_finished"})
        else:
            terminal = finished[-1]["metrics"].get("terminal_state")
            if terminal not in TERMINAL_STATES:
                gaps.append(
                    {
                        "mission_id": mid,
                        "gap": f"terminal state not in {sorted(TERMINAL_STATES)}: "
                               f"{terminal!r}",
                    }
                )
        starts = [t for t in slot["timeline"]
                  if t["event_type"] == "mission.execution_started"]
        if finished and not starts:
            gaps.append({"mission_id": mid, "gap": "finished without start"})

    chain = verify_chain(store_dir)
    synthetic_only = bool(events) and all(e["source"] == T.SYNTHETIC for e in events)

    gate_passed = bool(events) and not gaps and chain["ok"]
    return {
        "calculation_version": CALCULATION_VERSION,
        "trace_id": trace_id,
        "event_count": len(events),
        "missions": missions,
        "reconstruction_gaps": gaps,
        "chain_verification": chain,
        "synthetic_only": synthetic_only,
        "completion_gate": {
            "passed": gate_passed,
            "reasons": (
                []
                if gate_passed
                else [
                    *([f"no events for trace {trace_id}"] if not events else []),
                    *[f"{g['mission_id']}: {g['gap']}" for g in gaps],
                    *([] if chain["ok"] else ["event hash chain verification failed"]),
                ]
            ),
        },
    }


def _decision_ref(ev: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "timestamp": ev["timestamp"],
        "event_type": ev["event_type"],
        "execution_id": ev["execution_id"],
        "lease_id": ev["lease_id"],
        "metrics": ev["metrics"],
    }


def reconstruction_summary(report: Dict[str, Any]) -> str:
    """Human-readable one-page summary of a reconstruction report."""
    lines = [
        "GOVERNANCE TELEMETRY RECONSTRUCTION",
        "══════════════════════════════════════",
        f"Trace               {report['trace_id']}",
        f"Events              {report['event_count']}",
        f"Missions            {len(report['missions'])}",
        f"Chain               {'OK' if report['chain_verification']['ok'] else 'FAILED'}",
        f"Synthetic-only      {'YES' if report['synthetic_only'] else 'NO'}",
        f"Completion gate     {'PASSED' if report['completion_gate']['passed'] else 'FAILED'}",
        "",
    ]
    for mid, slot in sorted(report["missions"].items()):
        types = {}
        for t in slot["timeline"]:
            types[t["event_type"]] = types.get(t["event_type"], 0) + 1
        terminal = next(
            (
                t["metrics"].get("terminal_state")
                for t in reversed(slot["timeline"])
                if t["event_type"] == "mission.execution_finished"
            ),
            "UNKNOWN",
        )
        lines.append(f"Mission {mid}")
        lines.append(f"  executions  {len(slot['execution_ids'])} "
                     f"leases {len(slot['lease_ids'])} receipts {len(slot['receipt_ids'])}")
        lines.append(f"  events      {len(slot['timeline'])}  terminal={terminal}")
        lines.append(f"  authority   {len(slot['authority_decisions'])} decisions")
        lines.append(f"  safety      {len(slot['safety_events'])} events")
        lines.append(f"  integrity   {len(slot['integrity_events'])} events")
        lines.append(f"  event mix   " + ", ".join(f"{k}×{v}" for k, v in sorted(types.items())))
    if report["reconstruction_gaps"]:
        lines.append("")
        lines.append("GAPS")
        for g in report["reconstruction_gaps"]:
            lines.append(f"  - {g['mission_id']}: {g['gap']}")
    if not report["completion_gate"]["passed"]:
        lines.append("")
        lines.append("GATE REASONS")
        for r in report["completion_gate"]["reasons"]:
            lines.append(f"  - {r}")
    lines.append("══════════════════════════════════════")
    return "\n".join(lines)
