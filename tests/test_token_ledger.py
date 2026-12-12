"""Deterministic tests for the SENTINEL token metric machine.

Hermetic: every test runs against an isolated tmp_path store. Fixed
timestamps make every assertion deterministic. No network, no keys, no
provider — synthetic fixtures are labeled SYNTHETIC and never merged into
actual runtime totals.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from mini_concierge.cli.core import token_ledger as T

NOW = datetime(2026, 9, 25, 12, 0, 0, tzinfo=timezone.utc)


def _ts(dt: datetime) -> str:
    return dt.isoformat()


def _receipt(
    total: float,
    *,
    at: datetime = NOW,
    source: str = T.PROVIDER_REPORTED,
    mission_id: str = "M-1",
    run_id: str = "R-1",
    operation_id: str = "OP-1",
    **kw,
):
    return T.new_usage_receipt(
        timestamp=_ts(at),
        measurement_source=source,
        mission_id=mission_id,
        run_id=run_id,
        operation_id=operation_id,
        total_tokens=total,
        **kw,
    )


def _store_with(tmp_path, receipts=(), budget_total=T.DEFAULT_BUDGET_TOTAL):
    store = tmp_path / "store"
    T.init_budget(store, budget_total=budget_total)
    for r in receipts:
        T.append_usage(store, r)
    return store


# ---------------------------------------------------------------------------
# Budget configuration
# ---------------------------------------------------------------------------


def test_budget_source_is_user_configured(tmp_path):
    store = tmp_path / "store"
    config = T.init_budget(store)
    assert config["budget_total"] == 5_000_000_000
    assert config["budget_source"] == T.USER_CONFIGURED
    assert config["budget_source"] != T.PROVIDER_REPORTED
    alloc = config["allocations"]
    assert alloc["execution"]["tokens"] == 3_500_000_000
    assert alloc["verification"]["tokens"] == 750_000_000
    assert alloc["research"]["tokens"] == 500_000_000
    assert alloc["emergency"]["tokens"] == 250_000_000
    # idempotent: second init returns the same configuration artifact
    assert T.init_budget(store)["budget_id"] == config["budget_id"]


def test_zero_usage_empty_state_is_honest(tmp_path):
    store = _store_with(tmp_path)
    view = T.ledger_view(store, now=NOW)
    assert view["budget_total"] == 5_000_000_000
    assert view["budget_source"] == T.USER_CONFIGURED
    assert view["consumed"] is None
    assert view["remaining"] is None
    assert view["utilization"] is None
    assert view["burn_rate_tokens_per_second"] is None
    assert view["projected_exhaustion"] is None
    assert view["projection_status"] == "UNAVAILABLE"
    assert view["governance"] == "UNEVALUATED"
    assert view["governance_decision"] == "CONTINUE"
    assert view["measurement_status"] == "NO_USAGE_RECEIPTS"
    # The configuration artifact itself is lineage-complete; replay inputs
    # (budget + empty usage log) are all present.
    assert view["lineage_complete"] is True
    assert view["replayable"] is True


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


def test_single_usage_receipt(tmp_path):
    store = _store_with(tmp_path, [_receipt(1_000_000)])
    view = T.ledger_view(store, now=NOW)
    assert view["consumed"] == 1_000_000
    assert view["remaining"] == 5_000_000_000 - 1_000_000
    assert view["utilization"] == pytest.approx(1_000_000 / 5_000_000_000)


def test_multiple_receipts_and_mission_split(tmp_path):
    receipts = [
        _receipt(100_000, mission_id="M-A", operation_id="OP-A"),
        _receipt(200_000, mission_id="M-A", operation_id="OP-B"),
        _receipt(500_000, mission_id="M-B", operation_id="OP-C"),
    ]
    store = _store_with(tmp_path, receipts)
    agg = T.aggregate(store, now=NOW)
    assert agg["consumed"] == 800_000
    assert agg["missions"]["M-A"]["consumed"] == 300_000
    assert agg["missions"]["M-B"]["consumed"] == 500_000
    assert agg["missions"]["M-A"]["receipts"] == 2


def test_estimate_never_promoted_to_actual(tmp_path):
    receipts = [
        _receipt(1_000_000, source=T.LOCAL_ESTIMATE),
        _receipt(500_000, source=T.PROVIDER_REPORTED),
    ]
    store = _store_with(tmp_path, receipts)
    view = T.ledger_view(store, now=NOW)
    assert view["consumed"] == 500_000  # actuals only
    assert view["consumed_estimated"] == 1_000_000
    assert view["remaining"] == 5_000_000_000 - 500_000


def test_unknown_source_not_counted_as_actual(tmp_path):
    store = _store_with(tmp_path, [_receipt(999, source=T.UNKNOWN)])
    view = T.ledger_view(store, now=NOW)
    assert view["consumed"] is None
    trust = T.trust_view(store, now=NOW)
    assert trust["measurement_integrity"] == "NON_ACTUAL"
    assert trust["source_quality"] == "LOW"


def test_failed_mission_accounting(tmp_path):
    receipts = [
        _receipt(400_000, mission_id="M-F", status="failed"),
        _receipt(600_000, mission_id="M-F", status="ok"),
    ]
    store = _store_with(tmp_path, receipts)
    agg = T.aggregate(store, now=NOW)
    assert agg["consumed"] == 1_000_000
    assert agg["missions"]["M-F"]["failed_consumed"] == 400_000


def test_append_is_idempotent_on_usage_id(tmp_path):
    store = _store_with(tmp_path)
    r = _receipt(123)
    T.append_usage(store, r)
    T.append_usage(store, r)
    assert len(T.read_usage(store)) == 1


def test_invalid_source_rejected_not_silently_accepted(tmp_path):
    with pytest.raises(ValueError):
        T.new_usage_receipt(measurement_source="PROVIDER")


# ---------------------------------------------------------------------------
# Synthetic fixture (the 1.8M deterministic case)
# ---------------------------------------------------------------------------


def _fixture_receipts():
    return [
        _receipt(100_000, source=T.SYNTHETIC, operation_id="FIX-1"),
        _receipt(200_000, source=T.SYNTHETIC, operation_id="FIX-2"),
        _receipt(500_000, source=T.SYNTHETIC, operation_id="FIX-3"),
        _receipt(1_000_000, source=T.SYNTHETIC, operation_id="FIX-4"),
    ]


def test_synthetic_fixture_math(tmp_path):
    store = _store_with(tmp_path)
    budget = T.load_budget(store)
    agg = T.aggregate_fixture(budget, _fixture_receipts(), now=NOW)
    assert agg["fixture_consumed"] == 1_800_000
    assert agg["fixture_remaining"] == 4_998_200_000
    assert agg["fixture_utilization"] == pytest.approx(0.00036)
    assert round(agg["fixture_utilization"] * 100, 3) == 0.036


def test_synthetic_never_mixed_into_actuals(tmp_path):
    store = _store_with(tmp_path, _fixture_receipts())
    view = T.ledger_view(store, now=NOW)
    # Synthetic excluded from the runtime ledger by default...
    assert view["consumed"] is None
    assert view["measurement_status"] == "NO_USAGE_RECEIPTS"
    # ...but visible when explicitly requested.
    synth = T.read_usage(store, include_synthetic=True)
    assert len(synth) == 4


# ---------------------------------------------------------------------------
# Velocity / projection
# ---------------------------------------------------------------------------


def test_velocities(tmp_path):
    receipts = [
        _receipt(1_000, at=NOW - timedelta(minutes=30)),   # hourly + daily + 7d + 30d
        _receipt(2_000, at=NOW - timedelta(hours=12)),     # daily + 7d + 30d
        _receipt(4_000, at=NOW - timedelta(days=3)),       # 7d + 30d
        _receipt(8_000, at=NOW - timedelta(days=20)),      # 30d only
        _receipt(16_000, at=NOW - timedelta(days=60)),     # outside all windows
    ]
    store = _store_with(tmp_path, receipts)
    agg = T.aggregate(store, now=NOW)
    v = agg["velocity"]
    assert v["tokens_per_hour"] == 1_000
    assert v["tokens_per_day"] == 3_000
    assert v["tokens_per_7d"] == 7_000
    assert v["tokens_per_30d"] == 15_000
    assert agg["consumed"] == 31_000  # windows don't affect the total


def test_projection_available(tmp_path):
    store = tmp_path / "store"
    config = T.init_budget(store)
    config["measurement_start"] = _ts(NOW - timedelta(days=10))
    (store / ".miniconcierge" / "tokens" / "budget.json").write_text(
        json.dumps(config, sort_keys=True)
    )
    T.append_usage(store, _receipt(1_000_000_000, at=NOW - timedelta(days=1)))
    view = T.ledger_view(store, now=NOW)
    # 1e9 tokens / 10 days -> 40 days of runway from NOW
    assert view["burn_rate_tokens_per_second"] == pytest.approx(1e9 / 864000)
    assert view["projection_status"] == "AVAILABLE"
    assert view["projected_exhaustion"] == (NOW + timedelta(days=40)).date().isoformat()


def test_projection_unavailable_without_history(tmp_path):
    store = _store_with(tmp_path)
    view = T.ledger_view(store, now=NOW)
    assert view["projected_exhaustion"] is None
    assert view["projection_status"] == "UNAVAILABLE"


# ---------------------------------------------------------------------------
# Governance thresholds
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "utilization,expected_state,expected_decision",
    [
        (0.10, "NORMAL", "CONTINUE"),
        (0.50, "INFO", "CONTINUE"),
        (0.70, "WATCH", "CONTINUE"),
        (0.80, "WARNING", "WARN"),
        (0.90, "CRITICAL", "THROTTLE"),
        (0.95, "RESERVE", "REQUIRE_AUTHORIZATION"),
        (1.00, "EXHAUSTION", "HALT"),
    ],
)
def test_governance_thresholds(tmp_path, utilization, expected_state, expected_decision):
    consumed = int(5_000_000_000 * utilization)
    store = _store_with(tmp_path, [_receipt(consumed)])
    view = T.ledger_view(store, now=NOW)
    assert view["governance"] == expected_state
    assert view["governance_decision"] == expected_decision


def test_governance_is_advisory_only(tmp_path):
    store = _store_with(tmp_path, [_receipt(5_000_000_000)])
    budget = T.load_budget(store)
    gov = T.govern(T.aggregate(store, now=NOW), budget, now=NOW)
    assert gov["decision"] == "HALT"
    assert gov["enforcement"] == "ADVISORY_ONLY"


# ---------------------------------------------------------------------------
# Velocity anomaly + runaway detectors
# ---------------------------------------------------------------------------


def _budget_with_baseline(store, baseline_per_day):
    config = T.load_budget(store)
    config["velocity_anomaly"]["baseline_tokens_per_day"] = baseline_per_day
    (store / ".miniconcierge" / "tokens" / "budget.json").write_text(
        json.dumps(config, sort_keys=True)
    )
    return config


@pytest.mark.parametrize(
    "observed,expected",
    [(1_000, "NORMAL"), (3_000, "ELEVATED"), (6_000, "ANOMALOUS"), (12_000, "RUNAWAY")],
)
def test_velocity_anomaly_states(tmp_path, observed, expected):
    store = _store_with(tmp_path)
    config = _budget_with_baseline(store, 1_000)
    T.append_usage(store, _receipt(observed, at=NOW - timedelta(hours=1)))
    gov = T.govern(T.aggregate(store, now=NOW), config, now=NOW)
    assert gov["velocity_state"] == expected


def test_velocity_unevaluated_without_baseline(tmp_path):
    store = _store_with(tmp_path, [_receipt(10_000)])
    gov = T.govern(T.aggregate(store, now=NOW), T.load_budget(store), now=NOW)
    assert gov["velocity_state"] == "UNEVALUATED"
    assert gov["velocity_ratio"] is None


def _anomaly_fields(a):
    for field in (
        "anomaly_id",
        "detection_rule",
        "observed_value",
        "threshold",
        "timestamp",
        "mission_id",
        "run_id",
        "recommended_governance_action",
    ):
        assert field in a, f"missing {field}"


def test_runaway_repeated_identical_calls(tmp_path):
    receipts = [
        _receipt(100, at=NOW - timedelta(minutes=i), operation_id="OP-LOOP")
        for i in range(10)
    ]
    store = _store_with(tmp_path, receipts)
    anomalies = T.detect_anomalies(
        T.read_usage(store), T.load_budget(store), now=NOW
    )
    hits = [a for a in anomalies if a["detection_rule"] == "repeated_identical_calls"]
    assert len(hits) == 1
    assert hits[0]["observed_value"] == 10
    assert hits[0]["recommended_governance_action"] == "THROTTLE"
    _anomaly_fields(hits[0])


def test_runaway_rapid_retry_loops(tmp_path):
    receipts = [
        _receipt(100, at=NOW - timedelta(minutes=i), retry_of=f"USE-{i}")
        for i in range(5)
    ]
    store = _store_with(tmp_path, receipts)
    anomalies = T.detect_anomalies(
        T.read_usage(store), T.load_budget(store), now=NOW
    )
    hits = [a for a in anomalies if a["detection_rule"] == "rapid_retry_loops"]
    assert len(hits) == 1
    _anomaly_fields(hits[0])


def test_runaway_context_growth(tmp_path):
    r = _receipt(
        1_000,
        initial_context_tokens=1_000,
        current_context_tokens=12_000,  # ratio 12 >= 10
    )
    store = _store_with(tmp_path, [r])
    anomalies = T.detect_anomalies(
        T.read_usage(store), T.load_budget(store), now=NOW
    )
    hits = [a for a in anomalies if a["detection_rule"] == "unbounded_context_growth"]
    assert len(hits) == 1
    assert hits[0]["observed_value"] == pytest.approx(12.0)
    _anomaly_fields(hits[0])


def test_runaway_failed_run_accumulation(tmp_path):
    receipts = [
        _receipt(500_000, status="failed", mission_id="M-X"),
        _receipt(500_000, status="ok", mission_id="M-X"),
    ]
    store = _store_with(tmp_path, receipts)
    anomalies = T.detect_anomalies(
        T.read_usage(store), T.load_budget(store), now=NOW
    )
    hits = [a for a in anomalies if a["detection_rule"] == "failed_run_token_accumulation"]
    assert len(hits) == 1
    assert hits[0]["observed_value"] == pytest.approx(0.5)
    _anomaly_fields(hits[0])


def test_no_anomalies_on_healthy_usage(tmp_path):
    receipts = [
        _receipt(1_000, at=NOW - timedelta(hours=i + 1), operation_id=f"OP-{i}")
        for i in range(3)
    ]
    store = _store_with(tmp_path, receipts)
    anomalies = T.detect_anomalies(
        T.read_usage(store), T.load_budget(store), now=NOW
    )
    assert anomalies == []


# ---------------------------------------------------------------------------
# Context inflation classification
# ---------------------------------------------------------------------------


def test_context_breakdown_unavailable_by_default(tmp_path):
    r = _receipt(100, initial_context_tokens=1_000, current_context_tokens=1_500)
    metrics = T.context_metrics([r])
    key = "M-1/R-1"
    assert metrics[key]["context_growth"] == 500
    assert metrics[key]["context_growth_ratio"] == pytest.approx(1.5)
    assert metrics[key]["productive_context"] == "UNAVAILABLE"
    assert metrics[key]["tool_output_context"] == "UNAVAILABLE"


def test_context_breakdown_used_when_present(tmp_path):
    r = _receipt(
        100,
        initial_context_tokens=1_000,
        current_context_tokens=1_500,
        context_breakdown={"productive_context": 400, "tool_output_context": 100},
    )
    metrics = T.context_metrics([r])
    assert metrics["M-1/R-1"]["productive_context"] == 400
    assert metrics["M-1/R-1"]["duplicated_context"] is None  # absent, not invented


# ---------------------------------------------------------------------------
# Receipts: generation, lineage, replay, corruption
# ---------------------------------------------------------------------------


def test_receipt_generation_and_lineage(tmp_path):
    receipts = [_receipt(100_000), _receipt(200_000, mission_id="M-2")]
    store = _store_with(tmp_path, receipts)
    receipt = T.build_receipt(store, mission_id="M-1", now=NOW)
    assert receipt["receipt_id"].startswith("TRC-")
    assert receipt["calculation_version"] == T.CALCULATION_VERSION
    assert receipt["budget_snapshot"]["budget_source"] == T.USER_CONFIGURED
    assert receipt["consumption_snapshot"]["consumed"] == 300_000
    assert len(receipt["source_receipts"]) == 2
    assert receipt["integrity_hash"]
    # Signature state depends on key availability in the environment; either
    # outcome is honest as long as it is labeled.
    assert receipt["signature_status"] in ("SIGNED", "UNSIGNED_NO_KEY")
    if receipt["signature_status"] == "SIGNED":
        assert receipt["signature"]
    else:
        assert receipt["signature"] is None
    verification = T.verify_receipt(receipt)
    assert verification["hash_ok"] is True
    assert verification["lineage_complete"] is True
    if receipt["signature_status"] == "SIGNED":
        assert verification["signature_ok"] is True


def test_replay_is_deterministic(tmp_path):
    store = _store_with(tmp_path, [_receipt(100_000), _receipt(200_000)])
    first = T.build_receipt(store, now=NOW)
    # Same pinned inputs -> identical integrity hash (only timestamp differs).
    second = T.build_receipt(store, now=NOW)
    assert first["integrity_hash"] == second["integrity_hash"]
    result = T.replay(store, first)
    assert result["match"] is True
    assert result["calculation_version_match"] is True


def test_replay_detects_tampering(tmp_path):
    store = _store_with(tmp_path, [_receipt(100_000)])
    receipt = T.build_receipt(store, now=NOW)
    tampered = json.loads(json.dumps(receipt))
    tampered["consumption_snapshot"]["consumed"] = 999_999_999
    verification = T.verify_receipt(tampered)
    assert verification["hash_ok"] is False
    assert verification["lineage_complete"] is False


def test_replay_fails_when_source_receipt_missing(tmp_path):
    store = _store_with(tmp_path, [_receipt(100_000)])
    receipt = T.build_receipt(store, now=NOW)
    # Delete the underlying usage log: replay must fail honestly.
    (store / ".miniconcierge" / "tokens" / "usage.jsonl").write_text("")
    result = T.replay(store, receipt)
    assert result["match"] is False
    assert result["reason"] == "SOURCE_RECEIPTS_MISSING"


def test_trust_view_empty_state(tmp_path):
    store = _store_with(tmp_path)
    trust = T.trust_view(store, now=NOW)
    assert trust["measurement_integrity"] == "NO_DATA"
    assert trust["source_quality"] == "NO_DATA"
    assert trust["projection_confidence"] == "UNAVAILABLE"
    assert trust["governance_state"] == "UNEVALUATED"
    assert trust["lineage_complete"] is True
    assert trust["replayable"] is True
