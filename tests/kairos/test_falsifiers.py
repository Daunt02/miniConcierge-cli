"""Falsifier tests T-C-1..T-C-10 (009 contract §7, adapted for the
adopted default in T-C-3 per 011 proposal §6).

Each test names the contract clause it pins. A failure is a contract
violation, not a test bug.
"""

import logging
import math
import re
from pathlib import Path

import pytest

from mini_concierge.kairos import (
    DeterministicTestInvoker,
    JsonlEvidenceSink,
    Outcome,
    ReflexConfig,
    ReflexLoop,
    ScriptedFeeder,
    TelemetryFrame,
)
from mini_concierge.kairos.reflex import ConfigError, kappa_gate

from conftest import REPO_ROOT, TOPIC_TOKENS

KAIROS_DIR = REPO_ROOT / "src" / "mini_concierge" / "kairos"


def make_frame(v_t=5.0, v_prev=33.0, stress=0.9, activity=0.2, tokens=None):
    """A frame whose legs all hold by default (kappa ~ 75*0.2/5 = 3.0
    with topic tokens as frame tokens -> Relevance 1.0)."""
    return TelemetryFrame(
        v_t=v_t,
        v_prev=v_prev,
        stress=stress,
        activity=activity,
        tokens=tuple(tokens) if tokens is not None else TOPIC_TOKENS,
    )


def make_loop(tmp_path, config=None, **kwargs):
    kwargs.setdefault("sink", JsonlEvidenceSink(tmp_path / "evidence.jsonl"))
    # Semantics tests run with a generous budget so outcomes are
    # deterministic on a loaded VM (scheduling outliers of 27-66 ms
    # were measured in 010). The 20 ms budget behavior itself is
    # pinned by T-C-9 (p95 on the corpus) and T-C-10 (forced
    # over-budget + policy-late invoker), which pass budget_ms
    # explicitly.
    kwargs.setdefault("budget_ms", 200.0)
    return ReflexLoop(config or ReflexConfig(env={}), topic_tokens=TOPIC_TOKENS, **kwargs)


# --- T-C-1 (name): exactly one definition -------------------------------

def test_tc1_exactly_one_definition():
    assignment = re.compile(r"^KAIROS_REFLEX_KAPPA_THRESHOLD\s*=", re.MULTILINE)
    hits = []
    for root in (REPO_ROOT / "src", REPO_ROOT / "miniHDC", REPO_ROOT / "telemetry"):
        for path in root.rglob("*.py"):
            if assignment.search(path.read_text(encoding="utf-8")):
                hits.append(path)
    assert hits == [KAIROS_DIR / "reflex.py"], (
        f"KAIROS_REFLEX_KAPPA_THRESHOLD must be defined exactly once, "
        f"in the reflex routing layer; found: {hits}"
    )


# --- T-C-2 (location): reflex routing layer, not SENTINEL/miniHDC ------

def test_tc2_location_reflex_routing_layer():
    import mini_concierge.kairos.reflex as reflex_mod

    assert Path(reflex_mod.__file__).resolve() == (KAIROS_DIR / "reflex.py").resolve()
    assert reflex_mod.KAIROS_REFLEX_KAPPA_THRESHOLD == 0.56
    for forbidden_root in (
        REPO_ROOT / "src" / "mini_concierge" / "sentinel",
        REPO_ROOT / "miniHDC",
    ):
        for path in forbidden_root.rglob("*.py"):
            assert "KAIROS_REFLEX_KAPPA_THRESHOLD" not in path.read_text(
                encoding="utf-8"
            ), f"constant leaked into forbidden file: {path}"


# --- T-C-3 (adopted default, fail loud) ---------------------------------

def test_tc3_adopted_default_no_override():
    config = ReflexConfig(env={})
    assert config.kappa_threshold.value == 0.56
    assert config.kappa_threshold.source == "adopted default, 010 delivery acceptance"
    assert config.velocity_drop_fraction.value == 0.80
    assert config.velocity_floor.value == 5.0
    assert config.stress_min.value == 0.85


def test_tc3_env_override():
    config = ReflexConfig(env={"KAIROS_REFLEX_KAPPA_THRESHOLD": "0.7"})
    assert config.kappa_threshold.value == 0.7
    assert config.kappa_threshold.source == "env:KAIROS_REFLEX_KAPPA_THRESHOLD"


@pytest.mark.parametrize("bad", ["abc", "nan", "NaN", "0", "-0.5", "inf", "-inf", ""])
def test_tc3_malformed_override_fails_loud(bad):
    with pytest.raises(ConfigError):
        ReflexConfig(env={"KAIROS_REFLEX_KAPPA_THRESHOLD": bad})


@pytest.mark.parametrize(
    "env",
    [
        {"KAIROS_REFLEX_VELOCITY_DROP_FRACTION": "1.5"},
        {"KAIROS_REFLEX_VELOCITY_DROP_FRACTION": "0"},
        {"KAIROS_REFLEX_VELOCITY_FLOOR": "-1"},
        {"KAIROS_REFLEX_STRESS_MIN": "1.2"},
        {"KAIROS_REFLEX_STRESS_MIN": "high"},
    ],
)
def test_tc3_malformed_leg_parameters_fail_loud(env):
    with pytest.raises(ConfigError):
        ReflexConfig(env=env)


def test_tc3_conflicting_surfaces_fail_loud():
    with pytest.raises(ConfigError):
        ReflexConfig(
            kappa_threshold=0.7,
            env={"KAIROS_REFLEX_KAPPA_THRESHOLD": "0.8"},
        )
    # Agreeing surfaces are fine; the explicit source is recorded.
    config = ReflexConfig(
        kappa_threshold=0.7, env={"KAIROS_REFLEX_KAPPA_THRESHOLD": "0.7"}
    )
    assert config.kappa_threshold.value == 0.7
    assert config.kappa_threshold.source == "explicit constructor value"


def test_tc3_never_silently_document_literals():
    # No construction path yields 0.8 / 0.95 / 0.75 unless configured.
    assert ReflexConfig(env={}).kappa_threshold.value not in (0.8, 0.95, 0.75)
    with pytest.raises(ConfigError):
        ReflexConfig(env={"KAIROS_REFLEX_KAPPA_THRESHOLD": "  "})


# --- T-C-4 (strict >) -----------------------------------------------------

def test_tc4_kappa_equal_to_threshold_does_not_fire():
    config = ReflexConfig(env={})
    assert kappa_gate(0.56, config) is False
    assert kappa_gate(math.nextafter(0.56, 1.0), config) is True
    assert kappa_gate(math.nextafter(0.56, 0.0), config) is False


def test_tc4_strict_greater_end_to_end(tmp_path):
    # Set the threshold to a frame's exact computed kappa: the tick
    # must yield SILENCE (strict >), proving the boundary end-to-end.
    from mini_concierge.kairos import kappa as kappa_mod

    frame = make_frame()
    topic_vector = kappa_mod.superposition(TOPIC_TOKENS)
    exact_kappa, _ = kappa_mod.kappa_for_frame(
        frame.activity, frame.v_t, frame.tokens, topic_vector
    )
    config = ReflexConfig(kappa_threshold=exact_kappa, env={})
    loop = make_loop(tmp_path, config=config)
    summary = loop.run(ScriptedFeeder([frame]), DeterministicTestInvoker())
    assert summary.records[0].outcome == Outcome.SILENCE.value
    assert summary.records[0].gate_ok is False
    assert summary.records[0].kappa == exact_kappa


# --- T-C-5 (EDFT kappa only) ----------------------------------------------

def test_tc5_sentinel_shaped_input_rejected(tmp_path):
    sentinel_shaped = {"delta_s": 0.5, "delta_t_ms": 40.0, "theta": 0.75}
    valid = make_frame()
    loop = make_loop(tmp_path)
    summary = loop.run(
        ScriptedFeeder([sentinel_shaped, valid]), DeterministicTestInvoker()
    )
    assert summary.ticks == 2
    first, second = summary.records
    assert first.outcome == Outcome.INVALID_FRAME.value
    assert "missing telemetry fields" in first.reason
    assert first.kappa is None
    # The loop continues: the next, valid frame evaluates normally.
    assert second.outcome == Outcome.REFLEX.value


def test_tc5_no_sentinel_imports():
    import_line = re.compile(r"^\s*(from|import)\s+.*sentinel", re.IGNORECASE)
    for path in KAIROS_DIR.glob("*.py"):
        for line in path.read_text(encoding="utf-8").splitlines():
            assert not import_line.match(line), (
                f"{path.name} imports a SENTINEL module: {line.strip()}"
            )


# --- T-C-6 (compound, not kappa-only) — full table in test_trigger_table --

def test_tc6_kappa_alone_does_not_fire(tmp_path):
    # Kappa far above threshold, velocity HIGH, stress LOW -> SILENCE.
    frame = make_frame(v_t=33.0, v_prev=33.0, stress=0.2, activity=0.95)
    loop = make_loop(tmp_path)
    summary = loop.run(ScriptedFeeder([frame]), DeterministicTestInvoker())
    record = summary.records[0]
    assert record.kappa > 0.56
    assert record.gate_ok is True
    assert record.velocity_ok is False
    assert record.stress_ok is False
    assert record.outcome == Outcome.SILENCE.value


# --- T-C-7 (single source, logged) -----------------------------------------

def test_tc7_effective_values_logged_at_construction(tmp_path, caplog):
    with caplog.at_level(logging.INFO, logger="mini_concierge.kairos"):
        make_loop(tmp_path)
    text = caplog.text
    assert "KAIROS_REFLEX_KAPPA_THRESHOLD=0.56" in text
    assert "adopted default, 010 delivery acceptance" in text
    assert "KAIROS_REFLEX_VELOCITY_DROP_FRACTION=0.8" in text
    assert "KAIROS_REFLEX_VELOCITY_FLOOR=5.0" in text
    assert "KAIROS_REFLEX_STRESS_MIN=0.85" in text


def test_tc7_env_source_logged(tmp_path, caplog):
    config = ReflexConfig(env={"KAIROS_REFLEX_KAPPA_THRESHOLD": "0.7"})
    with caplog.at_level(logging.INFO, logger="mini_concierge.kairos"):
        make_loop(tmp_path, config=config)
    assert "KAIROS_REFLEX_KAPPA_THRESHOLD=0.7 (env:KAIROS_REFLEX_KAPPA_THRESHOLD)" in caplog.text


# --- T-C-9 (budget) — pinned on the regression corpus in
# test_regression_corpus.py::test_tc9_budget_on_regression_corpus,
# where criterion 9 says the budget is measured (p95 over 720
# held-out ticks). A small-sample p95 here would be hostage to VM
# scheduling outliers (27-66 ms measured in 010) without adding
# evidence. ---


# --- T-C-10 (fallback, demonstrated) ---------------------------------------

def test_tc10a_over_budget_decision_falls_back(tmp_path):
    # A sub-microsecond budget forces every real decision over budget.
    loop = make_loop(tmp_path, budget_ms=1e-6)
    summary = loop.run(ScriptedFeeder([make_frame()]), DeterministicTestInvoker())
    record = summary.records[0]
    assert record.outcome == Outcome.FALLBACK_SILENCE.value
    assert record.fallback is True
    assert record.decision_elapsed_ms > record.budget_ms


def test_tc10a_over_budget_with_backchannel_configured(tmp_path):
    loop = make_loop(tmp_path, budget_ms=1e-6, cached_backchannel="Mm-hmm")
    summary = loop.run(ScriptedFeeder([make_frame()]), DeterministicTestInvoker())
    assert summary.records[0].outcome == Outcome.FALLBACK_BACKCHANNEL.value


def test_tc10a_over_budget_non_firing_decision_is_silence(tmp_path):
    # §5: a late non-firing decision yields Silence (the backchannel
    # clause conditions on the trigger firing); the overrun is
    # recorded in the timing evidence, not labeled a fallback.
    quiet = make_frame(v_t=33.0, v_prev=33.0, stress=0.2, activity=0.95)
    loop = make_loop(tmp_path, budget_ms=1e-6, cached_backchannel="Mm-hmm")
    summary = loop.run(ScriptedFeeder([quiet]), DeterministicTestInvoker())
    record = summary.records[0]
    assert record.outcome == Outcome.SILENCE.value
    assert record.fallback is False
    assert record.decision_elapsed_ms > record.budget_ms
    assert "over budget" in record.reason


def test_tc10b_late_invoker_falls_back(tmp_path):
    # Latency 25 ms exceeds the invoker's 12 ms policy timeout (Pi):
    # whichever binds first ends the invocation -> fallback.
    invoker = DeterministicTestInvoker(actions=1, latency_ms=25.0)
    loop = make_loop(tmp_path)
    quiet = make_frame(v_t=33.0, v_prev=33.0, stress=0.2, activity=0.95)
    summary = loop.run(ScriptedFeeder([quiet, make_frame()]), invoker)
    record = summary.records[1]
    assert record.outcome == Outcome.FALLBACK_SILENCE.value
    assert record.fallback is True
    assert record.invoker_yielded is False


def test_tc10b_invoker_past_hard_deadline_falls_back(tmp_path):
    # Latency 250 ms exceeds the loop's hard deadline (200 ms here):
    # the invoker is aborted at the deadline -> fallback.
    invoker = DeterministicTestInvoker(actions=1, latency_ms=250.0)
    loop = make_loop(tmp_path)
    quiet = make_frame(v_t=33.0, v_prev=33.0, stress=0.2, activity=0.95)
    summary = loop.run(ScriptedFeeder([quiet, make_frame()]), invoker)
    record = summary.records[1]
    assert record.outcome == Outcome.FALLBACK_SILENCE.value
    assert record.invoker_yielded is False
    assert record.elapsed_ms >= 200.0


def test_tc10b_late_invoker_with_backchannel(tmp_path):
    invoker = DeterministicTestInvoker(actions=1, latency_ms=25.0)
    loop = make_loop(tmp_path, cached_backchannel="Mm-hmm")
    quiet = make_frame(v_t=33.0, v_prev=33.0, stress=0.2, activity=0.95)
    summary = loop.run(ScriptedFeeder([quiet, make_frame()]), invoker)
    assert summary.records[1].outcome == Outcome.FALLBACK_BACKCHANNEL.value


def test_tc10c_invoker_inside_deadline_yields_action(tmp_path):
    invoker = DeterministicTestInvoker(actions=2, latency_ms=1.0)
    loop = make_loop(tmp_path)
    quiet = make_frame(v_t=33.0, v_prev=33.0, stress=0.2, activity=0.95)
    summary = loop.run(ScriptedFeeder([quiet, make_frame()]), invoker)
    record = summary.records[1]
    assert record.outcome == Outcome.REFLEX.value
    assert record.invoker_action == 2
    assert record.invoker_yielded is True


def test_tc10c_action5_macro_handoff_stops_loop(tmp_path):
    invoker = DeterministicTestInvoker(actions=[5, 1, 1], latency_ms=1.0)
    quiet = make_frame(v_t=33.0, v_prev=33.0, stress=0.2, activity=0.95)
    frames = [quiet, make_frame(), make_frame()]
    loop = make_loop(tmp_path)
    summary = loop.run(ScriptedFeeder(frames), invoker)
    # The quiet tick warms the token cache; the macro tick stops the
    # loop before the third frame is evaluated.
    assert summary.ticks == 2
    assert summary.stopped_reason == "macro-handoff"
    assert summary.records[1].outcome == Outcome.MACRO_HANDOFF.value
    assert summary.records[1].invoker_action == 5
