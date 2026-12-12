"""The §5 production trigger: every decision-table row is a test,
including the edge equalities (011 proposal §5, criterion 6/11).

Kappa control: frame tokens == topic tokens gives Relevance 1.0, so
kappa = 75 * activity / v_t. activity 0.95 at v 10 -> kappa 7.125
(gate fires); activity 0.01 at v 33 -> kappa ~0.023 (gate fails).
"""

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
from mini_concierge.kairos import kappa as kappa_mod
from mini_concierge.kairos.reflex import evaluate_decision

from conftest import TOPIC_TOKENS

CONFIG = ReflexConfig(env={})
TOPIC_VECTOR = kappa_mod.superposition(TOPIC_TOKENS)


def frame(v_t, v_prev, stress, activity):
    return TelemetryFrame(
        v_t=v_t, v_prev=v_prev, stress=stress, activity=activity, tokens=TOPIC_TOKENS
    )


def decision(v_t, v_prev, stress, activity):
    return evaluate_decision(frame(v_t, v_prev, stress, activity), v_prev, TOPIC_VECTOR, CONFIG)


# --- decision table rows ---------------------------------------------------

@pytest.mark.parametrize(
    "v_t,v_prev,stress,activity,expected_fired",
    [
        # kappa gate NO (kappa ~0.023), velocity yes, stress yes -> no fire
        (5.0, 33.0, 0.9, 0.0015, False),
        # kappa gate NO, velocity no, stress no -> no fire
        (33.0, 33.0, 0.2, 0.01, False),
        # kappa gate YES, velocity NO, stress yes -> no fire
        (33.0, 33.0, 0.9, 0.95, False),
        # kappa gate YES, velocity yes, stress NO -> no fire
        (5.0, 33.0, 0.2, 0.2, False),
        # all three legs -> fire
        (5.0, 33.0, 0.9, 0.2, True),
        # kappa gate YES, velocity NO, stress NO -> no fire
        (33.0, 33.0, 0.2, 0.95, False),
    ],
)
def test_decision_table_rows(v_t, v_prev, stress, activity, expected_fired):
    d = decision(v_t, v_prev, stress, activity)
    assert d.fired is expected_fired


def test_decision_table_legs_reported():
    d = decision(33.0, 33.0, 0.2, 0.95)
    assert (d.gate_ok, d.velocity_ok, d.stress_ok) == (True, False, False)
    assert d.fired is False
    d = decision(5.0, 33.0, 0.9, 0.2)
    assert (d.gate_ok, d.velocity_ok, d.stress_ok) == (True, True, True)
    assert d.fired is True


# --- edge equalities ---------------------------------------------------------

def test_edge_stress_exactly_at_bound_fires_leg():
    assert decision(5.0, 33.0, 0.85, 0.2).stress_ok is True
    assert decision(5.0, 33.0, 0.85, 0.2).fired is True


def test_edge_stress_just_below_bound_fails_leg():
    assert decision(5.0, 33.0, 0.8499, 0.2).stress_ok is False
    assert decision(5.0, 33.0, 0.8499, 0.2).fired is False


def test_edge_velocity_exactly_at_floor_fires_leg():
    assert decision(5.0, 33.0, 0.9, 0.2).velocity_ok is True


def test_edge_drop_exactly_80_percent_fires_leg():
    # v_prev 50 -> v 10: drop exactly 0.80, v above the floor.
    d = decision(10.0, 50.0, 0.9, 0.95)
    assert d.velocity_ok is True
    assert d.fired is True


def test_edge_drop_just_under_80_percent_fails_leg():
    d = decision(10.001, 50.0, 0.9, 0.95)
    assert d.velocity_ok is False
    assert d.fired is False


def test_edge_first_frame_velocity_semantics():
    # No v_prev: the leg is (v <= 5.0) only.
    assert decision(10.0, None, 0.9, 0.95).velocity_ok is False
    assert decision(5.0, None, 0.9, 0.2).velocity_ok is True
    assert decision(10.0, None, 0.9, 0.95).fired is False


def test_edge_kappa_exactly_at_threshold_does_not_fire():
    # kappa = 75 * a / v with Relevance 1.0; choose a so kappa == 0.56
    # is not float-exact, so pin the gate via the computed value:
    # threshold set to the frame's exact kappa -> gate fails.
    f = frame(5.0, 33.0, 0.9, 0.2)
    exact_kappa, _ = kappa_mod.kappa_for_frame(f.activity, f.v_t, f.tokens, TOPIC_VECTOR)
    config = ReflexConfig(kappa_threshold=exact_kappa, env={})
    d = evaluate_decision(f, f.v_prev, TOPIC_VECTOR, config)
    assert d.kappa == exact_kappa
    assert d.gate_ok is False
    assert d.fired is False


# --- invalid frames -----------------------------------------------------------

@pytest.mark.parametrize(
    "bad_frame,reason_part",
    [
        (frame(-1.0, 33.0, 0.9, 0.2), "v_t"),
        (frame(float("nan"), 33.0, 0.9, 0.2), "v_t"),
        (frame(float("inf"), 33.0, 0.9, 0.2), "v_t"),
        (frame(5.0, -3.0, 0.9, 0.2), "v_prev"),
        (frame(5.0, 33.0, 1.5, 0.2), "stress"),
        (frame(5.0, 33.0, -0.1, 0.2), "stress"),
        (frame(5.0, 33.0, float("nan"), 0.2), "stress"),
        (frame(5.0, 33.0, 0.9, 1.5), "activity"),
        (frame(5.0, 33.0, 0.9, -0.1), "activity"),
        (TelemetryFrame(v_t=5.0, v_prev=33.0, stress=0.9, activity=0.2, tokens=()), "zero tokens"),
    ],
)
def test_invalid_frames_recorded_and_loop_continues(tmp_path, bad_frame, reason_part):
    good = frame(5.0, 33.0, 0.9, 0.2)
    loop = ReflexLoop(
        CONFIG,
        topic_tokens=TOPIC_TOKENS,
        sink=JsonlEvidenceSink(tmp_path / "evidence.jsonl"),
        budget_ms=200.0,  # semantics test; budget pinned by T-C-9/T-C-10
    )
    summary = loop.run(ScriptedFeeder([bad_frame, good]), DeterministicTestInvoker())
    assert summary.ticks == 2
    first, second = summary.records
    assert first.outcome == Outcome.INVALID_FRAME.value
    assert reason_part in first.reason
    assert first.kappa is None
    assert second.outcome == Outcome.REFLEX.value


def test_invalid_frame_does_not_advance_tracked_velocity(tmp_path):
    # Frame 1: v=50 (tracked). Frame 2: invalid (v=-1). Frame 3:
    # v=10 without v_prev -> drop measured against 50 (exactly 80%).
    f1 = TelemetryFrame(v_t=50.0, stress=0.2, activity=0.95, tokens=TOPIC_TOKENS)
    bad = TelemetryFrame(v_t=-1.0, stress=0.9, activity=0.2, tokens=TOPIC_TOKENS)
    f3 = TelemetryFrame(v_t=10.0, stress=0.9, activity=0.95, tokens=TOPIC_TOKENS)
    loop = ReflexLoop(
        CONFIG,
        topic_tokens=TOPIC_TOKENS,
        sink=JsonlEvidenceSink(tmp_path / "evidence.jsonl"),
        budget_ms=200.0,  # semantics test; budget pinned by T-C-9/T-C-10
    )
    summary = loop.run(ScriptedFeeder([f1, bad, f3]), DeterministicTestInvoker())
    assert [r.outcome for r in summary.records] == [
        Outcome.SILENCE.value,
        Outcome.INVALID_FRAME.value,
        Outcome.REFLEX.value,
    ]
    assert summary.records[2].v_prev == 50.0


# --- bundle construction -------------------------------------------------------

def test_reflex_bundle_shape(tmp_path):
    invoker = DeterministicTestInvoker(actions=1, latency_ms=0.0)
    loop = ReflexLoop(
        CONFIG,
        topic_tokens=TOPIC_TOKENS,
        sink=JsonlEvidenceSink(tmp_path / "evidence.jsonl"),
        budget_ms=200.0,  # semantics test; budget pinned by T-C-9/T-C-10
    )
    loop.run(ScriptedFeeder([frame(5.0, 33.0, 0.9, 0.2)]), invoker)
    assert len(invoker.calls) == 1
    bundle = invoker.calls[0]
    assert bundle.id == "kairos.reflex.v1.0.0"
    assert bundle.pi == {"timeout_ms": 12, "max_tokens": 1, "temperature": 0.1}
    # P_sys verbatim, including the source's trailing space after "loop."
    assert bundle.p_sys.startswith(
        "You are the conversational reflex engine (miniSLM). "
        "You operate within a strict 20ms loop. \n"
    )
    assert "5: MACRO_HANDOFF" in bundle.p_sys
    assert "- If User Velocity drops to ZERO and Stress is HIGH: Output 3 or 4." in bundle.p_sys
    telemetry = bundle.s_hdc["telemetry"]
    assert telemetry["velocity"] == 5.0
    assert telemetry["stress_tensor_norm"] == 0.9
    assert telemetry["current_discourse_state"] == "USER_PAUSED_MID_THOUGHT"
    assert "velocity_bits_per_tick" not in telemetry
    assert bundle.s_hdc["semantic_buffer_last_5_words"] == " ".join(TOPIC_TOKENS[-5:])
    assert bundle.m["legs"] == {"kappa_gate": True, "velocity": True, "stress": True}
    assert bundle.m["threshold"] == 0.56
    assert bundle.m["threshold_source"] == "adopted default, 010 delivery acceptance"


def test_discourse_state_speaking_when_legs_do_not_hold():
    from mini_concierge.kairos.reflex import build_reflex_bundle

    f = frame(33.0, 33.0, 0.2, 0.95)
    d = evaluate_decision(f, f.v_prev, TOPIC_VECTOR, CONFIG)
    bundle = build_reflex_bundle(f, f.v_prev, d, CONFIG, tick=0)
    assert bundle.s_hdc["telemetry"]["current_discourse_state"] == "USER_SPEAKING"


# --- config surface drives the trigger -----------------------------------------

def test_env_override_changes_trigger(tmp_path):
    # stress 0.6 fails the default 0.85 leg but passes an env-lowered leg.
    f = frame(5.0, 33.0, 0.6, 0.2)
    default_loop = ReflexLoop(
        CONFIG, topic_tokens=TOPIC_TOKENS,
        sink=JsonlEvidenceSink(tmp_path / "a.jsonl"),
        budget_ms=200.0,
    )
    s1 = default_loop.run(ScriptedFeeder([f]), DeterministicTestInvoker())
    assert s1.records[0].outcome == Outcome.SILENCE.value

    lowered = ReflexConfig(env={"KAIROS_REFLEX_STRESS_MIN": "0.5"})
    loop2 = ReflexLoop(
        lowered, topic_tokens=TOPIC_TOKENS,
        sink=JsonlEvidenceSink(tmp_path / "b.jsonl"),
        budget_ms=200.0,
    )
    s2 = loop2.run(ScriptedFeeder([f]), DeterministicTestInvoker())
    assert s2.records[0].outcome == Outcome.REFLEX.value
    assert s2.records[0].stress_min == 0.5
