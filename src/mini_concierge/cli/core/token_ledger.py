"""SENTINEL token metric machine — governed token-budget/telemetry substrate.

Thin, deterministic layer over the existing miniConcierge substrate. It adds
no new governance authority, no new signing protocol, and no new state
machine:

- the budget is a *configuration artifact* (``budget.json``), not telemetry;
- usage receipts are append-only dicts in ``usage.jsonl``;
- metric receipts are canonical hashed envelopes, optionally Ed25519-signed
  with the existing ``core.crypto`` protocol;
- replay is a pure re-computation over pinned inputs.

Source taxonomy — never promoted silently::

    USER_CONFIGURED    the budget itself (configuration, not telemetry)
    PROVIDER_REPORTED  counts reported by a provider API / provider receipt
    RUNTIME_REPORTED   counts reported by a runtime adapter
    LOCAL_ESTIMATE     locally estimated counts (never treated as actual)
    SYNTHETIC          deterministic test fixtures (never mixed into actuals)
    UNKNOWN            no source information

Epistemic rules (mandatory):

- ``None`` means unavailable (no evidence). ``0`` means measured zero.
- ``consumed`` aggregates ACTUAL sources only
  (PROVIDER_REPORTED, RUNTIME_REPORTED). Estimates are reported separately
  as ``consumed_estimated``; synthetic fixtures as ``synthetic_consumed``.
- A receipt's ``integrity_hash`` covers the canonical content core. Excluded
  from the hash: ``timestamp`` (the documented time-dependent field),
  ``receipt_id`` (envelope identity, unique per build), and the
  ``signature``/``signature_status`` trust-anchor annotations. The evaluation
  instant is pinned in ``input_window.to`` so replay is deterministic.

Durable layout under ``<store_dir>/.miniconcierge/tokens/``::

    budget.json        configuration artifact (lineage-complete in itself)
    usage.jsonl        append-only usage receipts
    receipts/          metric receipts, one JSON file per receipt_id
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from mini_concierge.cli.core import lifecycle as L
from mini_concierge.cli.core.crypto import sign_payload, verify_payload

CALCULATION_VERSION = "token-ledger/v1"

DEFAULT_BUDGET_TOTAL = 5_000_000_000

# ---------------------------------------------------------------------------
# Source taxonomy
# ---------------------------------------------------------------------------

USER_CONFIGURED = "USER_CONFIGURED"
PROVIDER_REPORTED = "PROVIDER_REPORTED"
RUNTIME_REPORTED = "RUNTIME_REPORTED"
LOCAL_ESTIMATE = "LOCAL_ESTIMATE"
SYNTHETIC = "SYNTHETIC"
UNKNOWN = "UNKNOWN"

SOURCES = frozenset(
    {
        USER_CONFIGURED,
        PROVIDER_REPORTED,
        RUNTIME_REPORTED,
        LOCAL_ESTIMATE,
        SYNTHETIC,
        UNKNOWN,
    }
)

# Sources that count as ACTUAL consumption. Everything else is reported
# separately and never promoted.
ACTUAL_SOURCES = frozenset({PROVIDER_REPORTED, RUNTIME_REPORTED})

# ---------------------------------------------------------------------------
# Defaults (governance configuration, not assumptions about provider billing)
# ---------------------------------------------------------------------------

DEFAULT_ALLOCATIONS = {
    "execution": 0.70,      # 3_500_000_000
    "verification": 0.15,   #   750_000_000
    "research": 0.10,       #   500_000_000
    "emergency": 0.05,      #   250_000_000
}

# Utilization thresholds -> budget state. Inspectable; configurable per budget.
DEFAULT_THRESHOLDS = {
    "info": 0.50,
    "watch": 0.70,
    "warning": 0.80,
    "critical": 0.90,
    "reserve": 0.95,
    "exhaustion": 1.00,
}

DEFAULT_VELOCITY_ANOMALY = {
    "baseline_tokens_per_day": None,  # null = unevaluated; never invented
    "elevated_ratio": 2.0,
    "anomalous_ratio": 5.0,
    "runaway_ratio": 10.0,
}

DEFAULT_RUNAWAY_RULES = {
    # rule name -> {threshold, window_seconds, ...}; all inspectable.
    "repeated_identical_calls": {"threshold": 10, "window_seconds": 3600},
    "rapid_retry_loops": {"threshold": 5, "window_seconds": 600},
    "unbounded_context_growth": {"context_growth_ratio_threshold": 10.0},
    "failed_run_accumulation": {"failed_share_threshold": 0.25},
    "recursive_mission_expansion": {"max_mission_depth": 5},
}

TOKEN_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cached_input_tokens",
    "reasoning_tokens",
    "tool_tokens",
)

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_ts(value: Any) -> Optional[datetime]:
    if not isinstance(value, str):
        return None
    try:
        text = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _coerce_now(now: Any = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if isinstance(now, datetime):
        return now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    parsed = _parse_ts(now)
    if parsed is None:
        raise ValueError(f"unparseable now value: {now!r}")
    return parsed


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


# ---------------------------------------------------------------------------
# Durable layout
# ---------------------------------------------------------------------------


def _tokens_dir(store_dir: str | Path) -> Path:
    return Path(store_dir) / ".miniconcierge" / "tokens"


def _ensure_layout(store_dir: str | Path) -> Dict[str, Path]:
    base = _tokens_dir(store_dir)
    receipts = base / "receipts"
    receipts.mkdir(parents=True, exist_ok=True)
    usage_path = base / "usage.jsonl"
    usage_path.touch(exist_ok=True)
    return {
        "base": base,
        "budget": base / "budget.json",
        "usage": usage_path,
        "receipts": receipts,
    }


# ---------------------------------------------------------------------------
# TokenBudget — configuration artifact
# ---------------------------------------------------------------------------


def default_budget_config(
    budget_total: int = DEFAULT_BUDGET_TOTAL,
    budget_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build the canonical budget configuration.

    ``budget_source`` is USER_CONFIGURED: the figure is operator configuration,
    never a provider-reported balance.
    """
    return {
        "budget_id": budget_id or f"BUDGET-{L.mint_ulid()}",
        "budget_total": budget_total,
        "budget_source": USER_CONFIGURED,
        "allocations": {
            name: {
                "share": share,
                "tokens": int(budget_total * share),
            }
            for name, share in DEFAULT_ALLOCATIONS.items()
        },
        "thresholds": dict(DEFAULT_THRESHOLDS),
        "velocity_anomaly": dict(DEFAULT_VELOCITY_ANOMALY),
        "runaway_rules": {
            name: dict(rule) for name, rule in DEFAULT_RUNAWAY_RULES.items()
        },
        "measurement_start": _utcnow(),
        "calculation_version": CALCULATION_VERSION,
    }


def init_budget(
    store_dir: str | Path,
    budget_total: int = DEFAULT_BUDGET_TOTAL,
    force: bool = False,
) -> Dict[str, Any]:
    """Write ``budget.json`` unless one already exists (idempotent).

    ``force=True`` replaces the existing configuration and records the
    replacement as a new configuration artifact (new budget_id).
    """
    paths = _ensure_layout(store_dir)
    if paths["budget"].is_file() and not force:
        return json.loads(paths["budget"].read_text(encoding="utf-8"))
    config = default_budget_config(budget_total=budget_total)
    paths["budget"].write_text(
        json.dumps(config, indent=2, sort_keys=True), encoding="utf-8"
    )
    return config


def load_budget(store_dir: str | Path) -> Optional[Dict[str, Any]]:
    paths = _ensure_layout(store_dir)
    if not paths["budget"].is_file():
        return None
    return json.loads(paths["budget"].read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# TokenUsage — append-only usage receipts
# ---------------------------------------------------------------------------

REQUIRED_USAGE_FIELDS = ("timestamp", "measurement_source")


def new_usage_receipt(
    *,
    timestamp: Optional[str] = None,
    measurement_source: str = UNKNOWN,
    mission_id: Optional[str] = None,
    run_id: Optional[str] = None,
    operation_id: Optional[str] = None,
    model: Optional[str] = None,
    provider: Optional[str] = None,
    request_id: Optional[str] = None,
    status: str = "ok",
    retry_of: Optional[str] = None,
    parent_mission_id: Optional[str] = None,
    mission_depth: Optional[int] = None,
    initial_context_tokens: Optional[float] = None,
    current_context_tokens: Optional[float] = None,
    context_breakdown: Optional[Dict[str, Any]] = None,
    measurement_confidence: Optional[str] = None,
    **token_fields: Any,
) -> Dict[str, Any]:
    """Build a validated usage receipt dict.

    ``total_tokens`` is computed from components when absent. Sources are
    validated against the taxonomy; anything else raises instead of being
    silently accepted.
    """
    if measurement_source not in SOURCES:
        raise ValueError(f"unknown measurement_source: {measurement_source!r}")

    tokens: Dict[str, Optional[float]] = {
        field: _num(token_fields.get(field)) for field in TOKEN_FIELDS
    }
    total = _num(token_fields.get("total_tokens"))
    if total is None:
        components = [v for v in tokens.values() if v is not None]
        total = sum(components) if components else None
    tokens["total_tokens"] = total

    receipt: Dict[str, Any] = {
        "usage_id": f"USE-{L.mint_ulid()}",
        "timestamp": timestamp or _utcnow(),
        "measurement_source": measurement_source,
        "mission_id": mission_id,
        "run_id": run_id,
        "operation_id": operation_id,
        "model": model,
        "provider": provider,
        "request_id": request_id,
        "status": status,
        "retry_of": retry_of,
        "parent_mission_id": parent_mission_id,
        "mission_depth": mission_depth,
        "initial_context_tokens": _num(initial_context_tokens),
        "current_context_tokens": _num(current_context_tokens),
        "context_breakdown": context_breakdown,
        "measurement_confidence": measurement_confidence
        or _default_confidence(measurement_source),
        **tokens,
    }
    return receipt


def _default_confidence(source: str) -> str:
    return {
        PROVIDER_REPORTED: "HIGH",
        RUNTIME_REPORTED: "HIGH",
        LOCAL_ESTIMATE: "MEDIUM",
        UNKNOWN: "LOW",
        SYNTHETIC: "N/A (test fixture)",
        USER_CONFIGURED: "N/A (configuration)",
    }[source]


def append_usage(store_dir: str | Path, receipt: Dict[str, Any]) -> Dict[str, Any]:
    """Append a usage receipt. Idempotent on ``usage_id``."""
    paths = _ensure_layout(store_dir)
    for field in REQUIRED_USAGE_FIELDS:
        if not receipt.get(field):
            raise ValueError(f"usage receipt missing required field: {field}")
    if receipt.get("measurement_source") not in SOURCES:
        raise ValueError(
            f"unknown measurement_source: {receipt.get('measurement_source')!r}"
        )
    existing_ids = {
        json.loads(line).get("usage_id")
        for line in paths["usage"].read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    if receipt.get("usage_id") in existing_ids:
        return receipt
    with paths["usage"].open("a", encoding="utf-8") as f:
        f.write(json.dumps(receipt, sort_keys=True) + "\n")
    return receipt


def read_usage(
    store_dir: str | Path,
    *,
    sources: Optional[List[str]] = None,
    include_synthetic: bool = False,
    mission_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Read usage receipts, newest last. Synthetic excluded by default."""
    paths = _ensure_layout(store_dir)
    receipts: List[Dict[str, Any]] = []
    for line in paths["usage"].read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        receipts.append(json.loads(line))
    if not include_synthetic:
        receipts = [r for r in receipts if r.get("measurement_source") != SYNTHETIC]
    if sources is not None:
        wanted = set(sources)
        receipts = [r for r in receipts if r.get("measurement_source") in wanted]
    if mission_id is not None:
        receipts = [r for r in receipts if r.get("mission_id") == mission_id]
    return receipts


# ---------------------------------------------------------------------------
# EXPLAIN — aggregation, velocity, projection (pure over pinned inputs)
# ---------------------------------------------------------------------------


def _actual(receipts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        r
        for r in receipts
        if r.get("measurement_source") in ACTUAL_SOURCES
        and _num(r.get("total_tokens")) is not None
    ]


def _in_window(
    receipts: List[Dict[str, Any]], now: datetime, seconds: float
) -> List[Dict[str, Any]]:
    cutoff = now - timedelta(seconds=seconds)
    out = []
    for r in receipts:
        ts = _parse_ts(r.get("timestamp"))
        if ts is not None and cutoff <= ts <= now:
            out.append(r)
    return out


def _aggregate(
    budget: Optional[Dict[str, Any]],
    receipts: List[Dict[str, Any]],
    now: datetime,
) -> Dict[str, Any]:
    """Pure aggregation. ``receipts`` must already exclude synthetic unless
    the caller explicitly wants fixture math (see ``aggregate_fixture``)."""
    actual = _actual(receipts)
    estimates = [
        r
        for r in receipts
        if r.get("measurement_source") == LOCAL_ESTIMATE
        and _num(r.get("total_tokens")) is not None
    ]
    synthetic = [
        r
        for r in receipts
        if r.get("measurement_source") == SYNTHETIC
        and _num(r.get("total_tokens")) is not None
    ]

    consumed = sum(r["total_tokens"] for r in actual) if actual else None
    consumed_estimated = sum(r["total_tokens"] for r in estimates) or None
    if estimates and consumed_estimated == 0:
        consumed_estimated = 0.0
    synthetic_consumed = sum(r["total_tokens"] for r in synthetic) or None
    if synthetic and synthetic_consumed == 0:
        synthetic_consumed = 0.0

    budget_total = _num((budget or {}).get("budget_total"))
    remaining = None
    utilization = None
    if consumed is not None and budget_total:
        remaining = budget_total - consumed
        utilization = consumed / budget_total

    def window_sum(seconds: float) -> Optional[float]:
        windowed = _in_window(actual, now, seconds)
        if not windowed:
            return None
        return sum(r["total_tokens"] for r in windowed)

    hourly = window_sum(3600)
    daily = window_sum(86400)
    velocity_7d = window_sum(7 * 86400)
    velocity_30d = window_sum(30 * 86400)

    burn_rate = None
    measurement_start = _parse_ts((budget or {}).get("measurement_start"))
    if consumed is not None and measurement_start is not None:
        elapsed = (now - measurement_start).total_seconds()
        if elapsed > 0:
            burn_rate = consumed / elapsed  # tokens per second

    projection = None
    projection_status = "UNAVAILABLE"
    if remaining is not None and remaining <= 0:
        projection_status = "EXHAUSTED"
    elif (
        burn_rate is not None
        and burn_rate > 0
        and remaining is not None
        and remaining > 0
    ):
        exhaustion = now + timedelta(seconds=remaining / burn_rate)
        projection = exhaustion.date().isoformat()
        projection_status = "AVAILABLE"

    missions: Dict[str, Dict[str, Any]] = {}
    for r in receipts:
        mid = r.get("mission_id") or "UNATTRIBUTED"
        entry = missions.setdefault(
            mid,
            {
                "receipts": 0,
                "consumed": 0.0,
                "estimated": 0.0,
                "synthetic": 0.0,
                "failed_consumed": 0.0,
                "has_actual": False,
            },
        )
        total = _num(r.get("total_tokens")) or 0.0
        entry["receipts"] += 1
        src = r.get("measurement_source")
        if src in ACTUAL_SOURCES:
            entry["consumed"] += total
            entry["has_actual"] = True
            if r.get("status") == "failed":
                entry["failed_consumed"] += total
        elif src == LOCAL_ESTIMATE:
            entry["estimated"] += total
        elif src == SYNTHETIC:
            entry["synthetic"] += total

    return {
        "evaluated_at": now.isoformat(),
        "budget_total": budget_total,
        "budget_source": (budget or {}).get("budget_source"),
        "consumed": consumed,
        "consumed_estimated": consumed_estimated,
        "synthetic_consumed": synthetic_consumed,
        "remaining": remaining,
        "utilization": utilization,
        "velocity": {
            "tokens_per_hour": hourly,
            "tokens_per_day": daily,
            "tokens_per_7d": velocity_7d,
            "tokens_per_30d": velocity_30d,
        },
        "burn_rate_tokens_per_second": burn_rate,
        "projected_exhaustion": projection,
        "projection_status": projection_status,
        "missions": missions,
        "receipt_count": len(receipts),
        "actual_receipt_count": len(actual),
    }


def aggregate(store_dir: str | Path, *, now: Any = None) -> Dict[str, Any]:
    """EXPLAIN over the store: budget.json + usage.jsonl (synthetic excluded)."""
    moment = _coerce_now(now)
    return _aggregate(load_budget(store_dir), read_usage(store_dir), moment)


def aggregate_fixture(
    budget: Dict[str, Any],
    receipts: List[Dict[str, Any]],
    *,
    now: Any = None,
) -> Dict[str, Any]:
    """EXPLAIN over an explicit receipt set, synthetic included.

    Used for deterministic fixture validation. The result is labeled by its
    inputs; callers must never merge it into actual runtime totals.
    """
    moment = _coerce_now(now)
    agg = _aggregate(budget, receipts, moment)
    # For fixtures, the "consumed" under test is the synthetic total.
    synth = [r for r in receipts if r.get("measurement_source") == SYNTHETIC]
    if synth:
        agg["fixture_consumed"] = sum(_num(r.get("total_tokens")) or 0.0 for r in synth)
        total = _num(budget.get("budget_total"))
        if total:
            agg["fixture_remaining"] = total - agg["fixture_consumed"]
            agg["fixture_utilization"] = agg["fixture_consumed"] / total
    agg["fixture"] = True
    return agg


# ---------------------------------------------------------------------------
# Context-inflation metrics (pure)
# ---------------------------------------------------------------------------

CONTEXT_CLASSES = (
    "productive_context",
    "duplicated_context",
    "repeated_context",
    "tool_output_context",
    "historical_context",
)


def context_metrics(receipts: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Per (mission, run) context growth. Breakdown classes are UNAVAILABLE
    unless the receipt carries an explicit ``context_breakdown``."""
    out: Dict[str, Any] = {}
    for r in receipts:
        initial = _num(r.get("initial_context_tokens"))
        current = _num(r.get("current_context_tokens"))
        if initial is None or current is None:
            continue
        key = f"{r.get('mission_id') or 'UNATTRIBUTED'}/{r.get('run_id') or 'NO_RUN'}"
        growth = current - initial
        ratio = (current / initial) if initial > 0 else None
        breakdown = r.get("context_breakdown")
        classes = (
            {name: breakdown.get(name) for name in CONTEXT_CLASSES}
            if isinstance(breakdown, dict)
            else {name: "UNAVAILABLE" for name in CONTEXT_CLASSES}
        )
        out[key] = {
            "initial_context_tokens": initial,
            "current_context_tokens": current,
            "context_growth": growth,
            "context_growth_ratio": ratio,
            **classes,
        }
    return out


# ---------------------------------------------------------------------------
# GOVERN — thresholds, velocity anomaly, runaway detectors (pure)
# ---------------------------------------------------------------------------


def _budget_state(utilization: Optional[float], thresholds: Dict[str, float]) -> str:
    if utilization is None:
        return "UNEVALUATED"
    if utilization >= thresholds["exhaustion"]:
        return "EXHAUSTION"
    if utilization >= thresholds["reserve"]:
        return "RESERVE"
    if utilization >= thresholds["critical"]:
        return "CRITICAL"
    if utilization >= thresholds["warning"]:
        return "WARNING"
    if utilization >= thresholds["watch"]:
        return "WATCH"
    if utilization >= thresholds["info"]:
        return "INFO"
    return "NORMAL"


def _velocity_state(
    observed_per_day: Optional[float], anomaly_cfg: Dict[str, Any]
) -> Dict[str, Any]:
    baseline = _num(anomaly_cfg.get("baseline_tokens_per_day"))
    if observed_per_day is None or baseline is None or baseline <= 0:
        return {
            "state": "UNEVALUATED",
            "expected_velocity": baseline,
            "observed_velocity": observed_per_day,
            "velocity_ratio": None,
        }
    ratio = observed_per_day / baseline
    if ratio >= anomaly_cfg.get("runaway_ratio", 10.0):
        state = "RUNAWAY"
    elif ratio >= anomaly_cfg.get("anomalous_ratio", 5.0):
        state = "ANOMALOUS"
    elif ratio >= anomaly_cfg.get("elevated_ratio", 2.0):
        state = "ELEVATED"
    else:
        state = "NORMAL"
    return {
        "state": state,
        "expected_velocity": baseline,
        "observed_velocity": observed_per_day,
        "velocity_ratio": ratio,
    }


def detect_anomalies(
    receipts: List[Dict[str, Any]],
    budget: Dict[str, Any],
    *,
    now: Any = None,
) -> List[Dict[str, Any]]:
    """Inspectable runaway detectors. Every rule, threshold, and finding is
    explicit — no hidden heuristics. Pure function over pinned inputs."""
    moment = _coerce_now(now)
    rules = (budget or {}).get("runaway_rules", {}) or {}
    anomalies: List[Dict[str, Any]] = []

    def emit(
        rule: str,
        observed: Any,
        threshold: Any,
        mission_id: Optional[str],
        run_id: Optional[str],
        action: str,
    ) -> None:
        # Deterministic ID: derived from content so replay over pinned inputs
        # reproduces the identical anomaly set (and therefore the identical
        # receipt hash). Timestamp is pinned by the caller's ``now``.
        stamp = moment.isoformat()
        fingerprint = _sha256_hex(
            _canonical(
                {
                    "rule": rule,
                    "observed": observed,
                    "threshold": threshold,
                    "timestamp": stamp,
                    "mission_id": mission_id,
                    "run_id": run_id,
                    "action": action,
                }
            )
        )[:16].upper()
        anomalies.append(
            {
                "anomaly_id": f"ANOM-{fingerprint}",
                "detection_rule": rule,
                "observed_value": observed,
                "threshold": threshold,
                "timestamp": stamp,
                "mission_id": mission_id,
                "run_id": run_id,
                "recommended_governance_action": action,
            }
        )

    actual = _actual(receipts)

    # 1. repeated identical calls: same operation_id N times inside the window.
    cfg = rules.get("repeated_identical_calls", {})
    n = int(cfg.get("threshold", 10))
    window = float(cfg.get("window_seconds", 3600))
    recent = _in_window(actual, moment, window)
    by_op: Dict[str, List[Dict[str, Any]]] = {}
    for r in recent:
        if r.get("operation_id"):
            by_op.setdefault(r["operation_id"], []).append(r)
    for op_id, group in by_op.items():
        if len(group) >= n:
            emit(
                "repeated_identical_calls",
                len(group),
                n,
                group[0].get("mission_id"),
                group[0].get("run_id"),
                "THROTTLE",
            )

    # 2. rapid retry loops: receipts chained via retry_of inside the window.
    cfg = rules.get("rapid_retry_loops", {})
    n = int(cfg.get("threshold", 5))
    window = float(cfg.get("window_seconds", 600))
    retries = [r for r in _in_window(actual, moment, window) if r.get("retry_of")]
    if len(retries) >= n:
        emit(
            "rapid_retry_loops",
            len(retries),
            n,
            retries[0].get("mission_id"),
            retries[0].get("run_id"),
            "THROTTLE",
        )

    # 3. unbounded context growth.
    cfg = rules.get("unbounded_context_growth", {})
    ratio_t = float(cfg.get("context_growth_ratio_threshold", 10.0))
    for key, m in context_metrics(actual).items():
        ratio = m.get("context_growth_ratio")
        if ratio is not None and ratio >= ratio_t:
            mid, _, rid = key.partition("/")
            emit(
                "unbounded_context_growth",
                ratio,
                ratio_t,
                mid if mid != "UNATTRIBUTED" else None,
                rid if rid != "NO_RUN" else None,
                "WARN",
            )

    # 4. abnormally high token velocity vs configured baseline.
    anomaly_cfg = (budget or {}).get("velocity_anomaly", {}) or {}
    baseline = _num(anomaly_cfg.get("baseline_tokens_per_day"))
    runaway_ratio = float(anomaly_cfg.get("runaway_ratio", 10.0))
    if baseline and baseline > 0:
        day = _in_window(actual, moment, 86400)
        observed = sum(_num(r.get("total_tokens")) or 0.0 for r in day)
        if day and observed / baseline >= runaway_ratio:
            emit(
                "abnormally_high_token_velocity",
                observed / baseline,
                runaway_ratio,
                None,
                None,
                "REQUIRE_AUTHORIZATION",
            )

    # 5. failed-run token accumulation.
    cfg = rules.get("failed_run_accumulation", {})
    share_t = float(cfg.get("failed_share_threshold", 0.25))
    failed_total = sum(
        _num(r.get("total_tokens")) or 0.0
        for r in actual
        if r.get("status") == "failed"
    )
    consumed_total = sum(_num(r.get("total_tokens")) or 0.0 for r in actual)
    if consumed_total > 0 and failed_total / consumed_total >= share_t:
        emit(
            "failed_run_token_accumulation",
            failed_total / consumed_total,
            share_t,
            None,
            None,
            "WARN",
        )

    # 6. recursive mission expansion.
    cfg = rules.get("recursive_mission_expansion", {})
    max_depth = int(cfg.get("max_mission_depth", 5))
    for r in actual:
        depth = r.get("mission_depth")
        if isinstance(depth, int) and depth > max_depth:
            emit(
                "recursive_mission_expansion",
                depth,
                max_depth,
                r.get("mission_id"),
                r.get("run_id"),
                "REQUIRE_AUTHORIZATION",
            )

    return anomalies


_DECISION_RANK = {
    "CONTINUE": 0,
    "WARN": 1,
    "THROTTLE": 2,
    "REQUIRE_AUTHORIZATION": 3,
    "HALT": 4,
}


def govern(
    agg: Dict[str, Any],
    budget: Optional[Dict[str, Any]],
    *,
    now: Any = None,
) -> Dict[str, Any]:
    """GOVERN stage. Emits advisory decisions only — nothing here terminates
    an operation; enforcement belongs to the existing governance substrate."""
    budget = budget or {}
    thresholds = budget.get("thresholds") or dict(DEFAULT_THRESHOLDS)
    anomaly_cfg = budget.get("velocity_anomaly") or dict(DEFAULT_VELOCITY_ANOMALY)

    budget_state = _budget_state(agg.get("utilization"), thresholds)
    velocity = _velocity_state(
        agg.get("velocity", {}).get("tokens_per_day"), anomaly_cfg
    )

    budget_decision = {
        "EXHAUSTION": "HALT",
        "RESERVE": "REQUIRE_AUTHORIZATION",
        "CRITICAL": "THROTTLE",
        "WARNING": "WARN",
    }.get(budget_state, "CONTINUE")
    velocity_decision = {
        "RUNAWAY": "REQUIRE_AUTHORIZATION",
        "ANOMALOUS": "WARN",
    }.get(velocity["state"], "CONTINUE")

    candidates = [budget_decision, velocity_decision]
    decision = max(candidates, key=lambda d: _DECISION_RANK[d])

    return {
        "budget_state": budget_state,
        "velocity_state": velocity["state"],
        "expected_velocity": velocity["expected_velocity"],
        "observed_velocity": velocity["observed_velocity"],
        "velocity_ratio": velocity["velocity_ratio"],
        "decision": decision,
        "decision_basis": {
            "budget_decision": budget_decision,
            "velocity_decision": velocity_decision,
        },
        "thresholds": thresholds,
        "enforcement": "ADVISORY_ONLY",
    }


# ---------------------------------------------------------------------------
# VERIFY — canonical metric receipt + replay
# ---------------------------------------------------------------------------

# Fields excluded from integrity_hash. ``timestamp`` is the documented
# time-dependent field; ``receipt_id`` is envelope identity (two receipts
# built from identical pinned inputs are content-identical even though each
# envelope carries a unique id); ``integrity_hash`` is excluded from its own
# computation (a checksum never covers its own storage slot);
# ``signature``/``signature_status`` annotate the trust anchor rather than
# the measured content.
_NON_HASHED_FIELDS = (
    "receipt_id",
    "timestamp",
    "integrity_hash",
    "signature",
    "signature_status",
)


def _receipt_core(receipt: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in receipt.items() if k not in _NON_HASHED_FIELDS}


def _receipt_hash(receipt: Dict[str, Any]) -> str:
    return _sha256_hex(_canonical(_receipt_core(receipt)))


def build_receipt(
    store_dir: str | Path,
    *,
    mission_id: Optional[str] = None,
    run_id: Optional[str] = None,
    now: Any = None,
) -> Dict[str, Any]:
    """Build, hash, optionally sign, and persist the canonical metric receipt.

    The receipt answers: "why does the system believe this number?"
    """
    paths = _ensure_layout(store_dir)
    moment = _coerce_now(now)
    budget = load_budget(store_dir)
    receipts = read_usage(store_dir)

    agg = _aggregate(budget, receipts, moment)
    gov = govern(agg, budget, now=moment)
    anomalies = detect_anomalies(receipts, budget or {}, now=moment)

    source_receipts = [
        {
            "usage_id": r.get("usage_id"),
            "sha256": _sha256_hex(_canonical(r)),
            "measurement_source": r.get("measurement_source"),
        }
        for r in receipts
    ]
    earliest = None
    for r in receipts:
        ts = _parse_ts(r.get("timestamp"))
        if ts is not None and (earliest is None or ts < earliest):
            earliest = ts

    receipt: Dict[str, Any] = {
        "receipt_id": f"TRC-{L.mint_ulid()}",
        "mission_id": mission_id,
        "run_id": run_id,
        "timestamp": moment.isoformat(),
        "input_window": {
            "from": earliest.isoformat()
            if earliest
            else (budget or {}).get("measurement_start"),
            "to": moment.isoformat(),
        },
        "source_receipts": source_receipts,
        "calculation_version": CALCULATION_VERSION,
        "budget_snapshot": budget,
        "consumption_snapshot": {
            "consumed": agg["consumed"],
            "consumed_estimated": agg["consumed_estimated"],
            "synthetic_consumed": agg["synthetic_consumed"],
            "remaining": agg["remaining"],
            "utilization": agg["utilization"],
            "receipt_count": agg["receipt_count"],
            "actual_receipt_count": agg["actual_receipt_count"],
        },
        "velocity_snapshot": agg["velocity"],
        "projection_snapshot": {
            "projected_exhaustion": agg["projected_exhaustion"],
            "projection_status": agg["projection_status"],
            "burn_rate_tokens_per_second": agg["burn_rate_tokens_per_second"],
        },
        "governance_snapshot": {
            **gov,
            "anomalies": anomalies,
        },
        "context_snapshot": context_metrics(receipts),
        "missions_snapshot": agg["missions"],
    }
    receipt["integrity_hash"] = _receipt_hash(receipt)

    # Optional trust anchor: existing Ed25519 protocol. Unsigned is an honest
    # state, never a silent failure.
    try:
        signature = sign_payload(_canonical(_receipt_core(receipt)))
        receipt["signature"] = signature
        receipt["signature_status"] = "SIGNED"
    except Exception:
        receipt["signature"] = None
        receipt["signature_status"] = "UNSIGNED_NO_KEY"

    out_path = paths["receipts"] / f"{receipt['receipt_id']}.json"
    out_path.write_text(
        json.dumps(receipt, indent=2, sort_keys=True), encoding="utf-8"
    )
    return receipt


def verify_receipt(receipt: Dict[str, Any]) -> Dict[str, Any]:
    """Verify hash integrity and, when present, the Ed25519 signature."""
    expected = receipt.get("integrity_hash")
    recomputed = _receipt_hash(receipt)
    hash_ok = expected == recomputed
    sig_ok: Optional[bool] = None
    if receipt.get("signature"):
        try:
            sig_ok = bool(
                verify_payload(
                    _canonical(_receipt_core(receipt)), receipt["signature"]
                )
            )
        except Exception:
            sig_ok = False
    return {
        "receipt_id": receipt.get("receipt_id"),
        "hash_ok": hash_ok,
        "expected_hash": expected,
        "recomputed_hash": recomputed,
        "signature_present": receipt.get("signature") is not None,
        "signature_status": receipt.get("signature_status"),
        "signature_ok": sig_ok,
        "lineage_complete": hash_ok,
    }


def replay(
    store_dir: str | Path, receipt: Dict[str, Any]
) -> Dict[str, Any]:
    """Deterministic replay: re-run the receipt's pinned inputs through the
    same calculation version and compare integrity hashes.

    Pinned inputs: budget_snapshot, exact source_receipt set, and the
    evaluation instant (input_window.to). The only documented
    time-dependent field is the receipt's own ``timestamp``.
    """
    budget = receipt.get("budget_snapshot")
    wanted = {s.get("usage_id") for s in receipt.get("source_receipts", [])}
    receipts = [
        r for r in read_usage(store_dir, include_synthetic=True) if r.get("usage_id") in wanted
    ]
    if len(receipts) != len(wanted):
        return {
            "match": False,
            "reason": "SOURCE_RECEIPTS_MISSING",
            "expected": len(wanted),
            "found": len(receipts),
        }
    moment = _coerce_now(receipt["input_window"]["to"])
    agg = _aggregate(budget, receipts, moment)
    gov = govern(agg, budget, now=moment)
    anomalies = detect_anomalies(receipts, budget or {}, now=moment)

    rebuilt = {
        "receipt_id": receipt.get("receipt_id"),
        "mission_id": receipt.get("mission_id"),
        "run_id": receipt.get("run_id"),
        "input_window": receipt.get("input_window"),
        "source_receipts": receipt.get("source_receipts"),
        "calculation_version": receipt.get("calculation_version"),
        "budget_snapshot": budget,
        "consumption_snapshot": {
            "consumed": agg["consumed"],
            "consumed_estimated": agg["consumed_estimated"],
            "synthetic_consumed": agg["synthetic_consumed"],
            "remaining": agg["remaining"],
            "utilization": agg["utilization"],
            "receipt_count": agg["receipt_count"],
            "actual_receipt_count": agg["actual_receipt_count"],
        },
        "velocity_snapshot": agg["velocity"],
        "projection_snapshot": {
            "projected_exhaustion": agg["projected_exhaustion"],
            "projection_status": agg["projection_status"],
            "burn_rate_tokens_per_second": agg["burn_rate_tokens_per_second"],
        },
        "governance_snapshot": {**gov, "anomalies": anomalies},
        "context_snapshot": context_metrics(receipts),
        "missions_snapshot": agg["missions"],
    }
    # Anomaly IDs are content-derived (see detect_anomalies.emit), so the
    # recomputed governance snapshot is bit-identical given pinned inputs.
    expected_hash = receipt.get("integrity_hash")
    recomputed_hash = _receipt_hash({**rebuilt, "timestamp": receipt.get("timestamp")})
    version_ok = (
        receipt.get("calculation_version") == CALCULATION_VERSION
        and (budget or {}).get("calculation_version", CALCULATION_VERSION)
        == CALCULATION_VERSION
    )
    return {
        "match": expected_hash == recomputed_hash and version_ok,
        "expected_hash": expected_hash,
        "recomputed_hash": recomputed_hash,
        "calculation_version_match": version_ok,
        "receipt_id": receipt.get("receipt_id"),
    }


# ---------------------------------------------------------------------------
# TRUST — compact trust state (pure)
# ---------------------------------------------------------------------------


def trust_view(
    store_dir: str | Path,
    *,
    receipt: Optional[Dict[str, Any]] = None,
    replay_result: Optional[Dict[str, Any]] = None,
    now: Any = None,
) -> Dict[str, Any]:
    """Compact trust state with deterministic bases for every claim."""
    moment = _coerce_now(now)
    budget = load_budget(store_dir)
    receipts = read_usage(store_dir, include_synthetic=True)
    actual = _actual(receipts)

    if not receipts:
        measurement, quality = "NO_DATA", "NO_DATA"
    elif all(r.get("measurement_source") in ACTUAL_SOURCES for r in receipts):
        measurement, quality = "ACTUAL", "HIGH"
    elif any(r.get("measurement_source") in ACTUAL_SOURCES for r in receipts):
        measurement, quality = "MIXED", "MEDIUM"
    else:
        measurement, quality = "NON_ACTUAL", "LOW"

    agg = _aggregate(budget, [r for r in receipts if r.get("measurement_source") != SYNTHETIC], moment)
    if agg["projection_status"] == "AVAILABLE":
        span_days = None
        stamps = sorted(
            ts for ts in (_parse_ts(r.get("timestamp")) for r in actual) if ts
        )
        if stamps:
            span_days = (stamps[-1] - stamps[0]).total_seconds() / 86400
        projection_confidence = (
            "MEDIUM" if span_days is not None and span_days >= 7 else "LOW"
        )
    else:
        projection_confidence = "UNAVAILABLE"

    gov = govern(agg, budget, now=moment)

    if receipt is not None:
        verification = verify_receipt(receipt)
        lineage_complete = bool(verification["lineage_complete"])
    else:
        # Configuration artifact lineage: the budget file itself is complete
        # iff it exists and parses.
        lineage_complete = budget is not None

    if replay_result is not None:
        replayable = bool(replay_result.get("match"))
    else:
        # Replayable iff every input needed for replay is present.
        wanted = {s.get("usage_id") for s in (receipt or {}).get("source_receipts", [])}
        have = {r.get("usage_id") for r in receipts}
        replayable = budget is not None and wanted.issubset(have)

    return {
        "measurement_integrity": measurement,
        "source_quality": quality,
        "projection_confidence": projection_confidence,
        "governance_state": gov["budget_state"],
        "governance_decision": gov["decision"],
        "lineage_complete": lineage_complete,
        "replayable": replayable,
    }


# ---------------------------------------------------------------------------
# Machine-readable ledger view (canonical §10 shape)
# ---------------------------------------------------------------------------


def ledger_view(store_dir: str | Path, *, now: Any = None) -> Dict[str, Any]:
    """Canonical machine representation. null == unavailable, 0 == measured."""
    moment = _coerce_now(now)
    budget = load_budget(store_dir)
    agg = aggregate(store_dir, now=moment)
    gov = govern(agg, budget, now=moment)
    trust = trust_view(store_dir, now=moment)
    return {
        "budget_total": agg["budget_total"],
        "budget_source": agg["budget_source"],
        "consumed": agg["consumed"],
        "consumed_estimated": agg["consumed_estimated"],
        "remaining": agg["remaining"],
        "utilization": agg["utilization"],
        "burn_rate_tokens_per_second": agg["burn_rate_tokens_per_second"],
        "velocity": agg["velocity"],
        "projected_exhaustion": agg["projected_exhaustion"],
        "projection_status": agg["projection_status"],
        "governance": gov["budget_state"],
        "governance_decision": gov["decision"],
        "velocity_state": gov["velocity_state"],
        "measurement_status": "NO_USAGE_RECEIPTS"
        if agg["receipt_count"] == 0
        else "RECEIPTS_PRESENT",
        "lineage_complete": trust["lineage_complete"],
        "replayable": trust["replayable"],
        "evaluated_at": moment.isoformat(),
        "calculation_version": CALCULATION_VERSION,
    }
