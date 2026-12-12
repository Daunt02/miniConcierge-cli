"""T-C-8 evidence tests: every tick records kappa, the threshold in
force (+ source), the legs, and the outcome, in a form a later
replay can read; the replay demonstration reconstructs every
outcome exactly through BOTH sinks (JSONL and DurableRegistry, the
latter read back through the existing as_of_state / replay()
machinery unchanged). Also: evidence write failure stops the loop
loudly (D-011-8).
"""

from pathlib import Path

import pytest

from mini_concierge.kairos import (
    DeterministicTestInvoker,
    EvidenceWriteError,
    JsonlEvidenceSink,
    Outcome,
    ReflexConfig,
    ReflexLoop,
    RegistryEvidenceSink,
    ScriptedFeeder,
    TelemetryFrame,
    read_jsonl_evidence,
    reconstruct_outcomes,
    records_from_registry_state,
)

from conftest import TOPIC_TOKENS

CONFIG = ReflexConfig(env={})


def fired_frame():
    return TelemetryFrame(v_t=5.0, v_prev=33.0, stress=0.9, activity=0.2, tokens=TOPIC_TOKENS)


def quiet_frame():
    return TelemetryFrame(v_t=33.0, v_prev=33.0, stress=0.2, activity=0.95, tokens=TOPIC_TOKENS)


def mixed_frames():
    """SILENCE, REFLEX, INVALID_FRAME, FALLBACK_SILENCE, MACRO_HANDOFF."""
    invalid = {"delta_s": 0.5, "delta_t_ms": 40.0}
    return [quiet_frame(), fired_frame(), invalid, fired_frame(), fired_frame()]


def mixed_invoker():
    # tick1 (first fired): action 1 fast. tick3: late (fallback).
    # tick4: action 5 fast (macro handoff, stops the loop).
    return DeterministicTestInvoker(
        actions=[1, 1, 5], latency_ms=[1.0, 25.0, 1.0]
    )


def assert_reconstruction(records):
    reconstructed = reconstruct_outcomes(records)
    assert len(reconstructed) == len(records)
    for (tick, outcome), record in zip(reconstructed, records):
        assert tick == record.tick
        assert outcome.value == record.outcome, (
            f"tick {tick}: reconstructed {outcome.value} != "
            f"recorded {record.outcome}"
        )


def test_tc8_jsonl_replay_reconstructs_every_outcome(tmp_path, stepping_clock):
    path = tmp_path / "evidence.jsonl"
    sink = JsonlEvidenceSink(path)
    # A generous budget keeps the outcome sequence deterministic on a
    # loaded VM (scheduling outliers of 27-66 ms were measured in
    # 010); the replay property is budget-independent — the 20 ms
    # budget behavior is pinned by T-C-9/T-C-10. The tick-3 fallback
    # is policy-driven (latency 25 ms > Pi timeout 12 ms).
    loop = ReflexLoop(
        CONFIG, topic_tokens=TOPIC_TOKENS, sink=sink, clock=stepping_clock,
        budget_ms=200.0,
    )
    summary = loop.run(ScriptedFeeder(mixed_frames()), mixed_invoker(), run_id="tc8-jsonl")
    sink.close()

    expected = [
        Outcome.SILENCE.value,
        Outcome.REFLEX.value,
        Outcome.INVALID_FRAME.value,
        Outcome.FALLBACK_SILENCE.value,
        Outcome.MACRO_HANDOFF.value,
    ]
    assert [r.outcome for r in summary.records] == expected

    replayed = read_jsonl_evidence(path)
    assert len(replayed) == len(expected)
    assert_reconstruction(replayed)


def test_tc8_jsonl_replay_backchannel_fallback(tmp_path, stepping_clock):
    path = tmp_path / "evidence.jsonl"
    sink = JsonlEvidenceSink(path)
    loop = ReflexLoop(
        CONFIG,
        topic_tokens=TOPIC_TOKENS,
        sink=sink,
        clock=stepping_clock,
        cached_backchannel="Mm-hmm",
        budget_ms=200.0,
    )
    invoker = DeterministicTestInvoker(actions=1, latency_ms=25.0)
    summary = loop.run(ScriptedFeeder([fired_frame()]), invoker, run_id="tc8-bc")
    sink.close()
    assert summary.records[0].outcome == Outcome.FALLBACK_BACKCHANNEL.value
    assert_reconstruction(read_jsonl_evidence(path))


def test_tc8_registry_replay_via_as_of_state_and_replay(tmp_path, stepping_clock):
    from miniHDC.registry import DurableRegistry
    from miniHDC.replay import replay as replay_evidence
    from mini_concierge.cli.core.hdc import ChronologicalLedger

    registry = DurableRegistry(tmp_path / "kairos.db")
    ledger = ChronologicalLedger(ledger_path=str(tmp_path / "hdc_ledger.json"))
    loop = ReflexLoop(
        CONFIG,
        topic_tokens=TOPIC_TOKENS,
        sink=RegistryEvidenceSink(registry),
        clock=stepping_clock,
        budget_ms=200.0,
    )
    summary = loop.run(ScriptedFeeder(mixed_frames()), mixed_invoker(), run_id="tc8-reg")
    assert summary.ticks == 5

    # Read back through as_of_state (existing machinery, unchanged).
    as_of = registry.as_of_state("kairos", "2100-01-01T00:00:00+00:00")
    assert as_of["unreconstructable"] == []
    records = records_from_registry_state(as_of["state"])
    assert len(records) == 5
    assert_reconstruction(records)

    # Read back through replay() (existing machinery, unchanged).
    verdict = replay_evidence(registry, ledger, at="2100-01-01T00:00:00+00:00")
    assert verdict["chain_valid"] is True
    assert verdict["records_reconstructed"] >= 5
    replayed = records_from_registry_state(verdict["state"])
    assert len(replayed) == 5
    assert_reconstruction(replayed)
    registry.close()


def test_tc8_evidence_records_threshold_and_source(tmp_path, stepping_clock):
    path = tmp_path / "evidence.jsonl"
    sink = JsonlEvidenceSink(path)
    config = ReflexConfig(env={"KAIROS_REFLEX_KAPPA_THRESHOLD": "0.7"})
    loop = ReflexLoop(config, topic_tokens=TOPIC_TOKENS, sink=sink, clock=stepping_clock)
    loop.run(ScriptedFeeder([quiet_frame()]), DeterministicTestInvoker(), run_id="tc8-src")
    sink.close()
    (record,) = read_jsonl_evidence(path)
    assert record.threshold == 0.7
    assert record.threshold_source == "env:KAIROS_REFLEX_KAPPA_THRESHOLD"
    assert record.kappa is not None
    assert record.gate_ok is not None
    assert record.units_basis.startswith("trace v_t units")


def test_evidence_write_failure_stops_loop_loudly(tmp_path):
    path = tmp_path / "evidence.jsonl"
    inner = JsonlEvidenceSink(path)

    class FailingSink:
        def __init__(self):
            self.writes = 0

        def write(self, record):
            self.writes += 1
            if self.writes == 2:
                raise EvidenceWriteError("simulated write failure")
            inner.write(record)

    loop = ReflexLoop(CONFIG, topic_tokens=TOPIC_TOKENS, sink=FailingSink())
    with pytest.raises(EvidenceWriteError):
        loop.run(
            ScriptedFeeder([quiet_frame(), quiet_frame(), quiet_frame()]),
            DeterministicTestInvoker(),
            run_id="fail-loud",
        )
    inner.close()
    # The first record landed; the loop stopped at the failure.
    assert len(read_jsonl_evidence(path)) == 1


def test_topic_change_recorded_and_replayable(tmp_path, stepping_clock):
    path = tmp_path / "evidence.jsonl"
    sink = JsonlEvidenceSink(path)
    loop = ReflexLoop(CONFIG, topic_tokens=TOPIC_TOKENS, sink=sink, clock=stepping_clock)
    other_topic = ("ticket", "outage", "refund", "escalation")
    frame_b = TelemetryFrame(
        v_t=5.0, v_prev=33.0, stress=0.9, activity=0.2,
        tokens=other_topic, topic_tokens=other_topic,
    )
    summary = loop.run(
        ScriptedFeeder([fired_frame(), frame_b]),
        DeterministicTestInvoker(actions=1, latency_ms=0.0),
        run_id="topic-change",
    )
    sink.close()
    assert summary.records[0].topic_tokens == list(TOPIC_TOKENS)
    assert summary.records[1].topic_tokens == list(other_topic)
    assert_reconstruction(read_jsonl_evidence(path))
