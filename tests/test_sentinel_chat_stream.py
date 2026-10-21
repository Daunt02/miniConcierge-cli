"""
Focused tests for the SENTINEL lightweight chat telemetry stream.

Covers: forward-only stage order, event emission through the existing
telemetry sink, honest token-usage reporting ("unknown", never estimated),
bounded payloads, non-blocking behavior, and the `civ chat` integration.
"""
import pytest
from typer.testing import CliRunner

from mini_concierge.sentinel.chat_stream import (
    EVENT_TYPE,
    STAGES,
    UNKNOWN,
    SentinelChatStream,
    extract_usage,
)
from mini_concierge.cli.main import app

runner = CliRunner()


def _capture_sink():
    events = []

    def sink(event_type, payload):
        events.append((event_type, payload))

    return events, sink


def test_stage_order_is_forward_only():
    events, sink = _capture_sink()
    stream = SentinelChatStream(run_id="chat-test", sink=sink, display=False)

    assert stream.transition("OBSERVE") is True
    assert stream.transition("EXPLAIN") is True
    # duplicate and backward transitions are ignored, never raise
    assert stream.transition("EXPLAIN") is False
    assert stream.transition("OBSERVE") is False
    assert stream.transition("GOVERN") is True
    assert stream.transition("VERIFY") is True
    assert stream.transition("TRUST") is True
    # unknown stage names are ignored
    assert stream.transition("HALLUCINATE") is False

    assert stream.summary()["stages"] == list(STAGES)
    assert len(events) == 5


def test_transition_emits_event_with_run_id_and_receipt():
    events, sink = _capture_sink()
    stream = SentinelChatStream(run_id="chat-abc123", sink=sink, display=False)

    stream.transition("OBSERVE", detail="intent received")
    stream.transition("EXPLAIN")
    stream.transition("GOVERN")
    stream.transition("VERIFY")
    stream.transition("TRUST", receipt="deadbeef")

    assert len(events) == 5
    for event_type, payload in events:
        assert event_type == EVENT_TYPE
        assert payload["run_id"] == "chat-abc123"
    first = events[0][1]
    assert first["stage"] == "OBSERVE"
    assert first["prev_stage"] is None
    last = events[-1][1]
    assert last["stage"] == "TRUST"
    assert last["prev_stage"] == "VERIFY"
    assert last["receipt"] == "deadbeef"


def test_usage_unknown_when_provider_exposes_nothing():
    assert extract_usage(None) == {
        "prompt_tokens": UNKNOWN,
        "completion_tokens": UNKNOWN,
        "total_tokens": UNKNOWN,
    }
    assert extract_usage({})["total_tokens"] == UNKNOWN
    # miniSLM local query shape: {items, meta} with no usage block
    assert extract_usage({"items": [], "meta": {"count": 0}})["total_tokens"] == UNKNOWN

    events, sink = _capture_sink()
    stream = SentinelChatStream(sink=sink, display=False)
    stream.record_usage({"items": [], "meta": {"count": 0}})
    assert "unknown" in stream.usage_line()


def test_usage_recorded_when_provider_exposes_it():
    # OpenAI-style
    usage = extract_usage({"usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}})
    assert usage == {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    # Anthropic-style aliases
    usage = extract_usage({"usage": {"input_tokens": 7, "output_tokens": 3}})
    assert usage["prompt_tokens"] == 7
    assert usage["completion_tokens"] == 3
    assert usage["total_tokens"] == UNKNOWN


def test_never_estimates_usage():
    # Non-standard / estimated fields must NOT be picked up.
    usage = extract_usage({"usage": {"tokens_approx": 100, "estimated_total": 200}})
    assert usage["total_tokens"] == UNKNOWN
    usage = extract_usage({"usage": {"total_tokens": "many"}})
    assert usage["total_tokens"] == UNKNOWN
    usage = extract_usage({"usage": {"total_tokens": -5}})
    assert usage["total_tokens"] == UNKNOWN


def test_sink_failure_does_not_break_stream():
    def bad_sink(event_type, payload):
        raise RuntimeError("disk on fire")

    stream = SentinelChatStream(sink=bad_sink, display=False)
    # must not raise; the transition still advances
    assert stream.transition("OBSERVE", detail="x") is True
    assert stream.summary()["stages"] == ["OBSERVE"]


def test_detail_is_truncated_and_bounded():
    events, sink = _capture_sink()
    stream = SentinelChatStream(sink=sink, display=False)
    stream.transition("OBSERVE", detail="x" * 1000)
    assert len(events[0][1]["detail"]) <= 240


def test_token_budget_displayed_when_configured():
    events, sink = _capture_sink()
    stream = SentinelChatStream(token_budget=1000, sink=sink, display=False)
    stream.record_usage({"usage": {"total_tokens": 120}})
    assert stream.usage_line() == "tokens: 120 · budget: 1000"
    assert events == []  # nothing emitted until a transition


def test_cli_chat_emits_sentinel_transitions(monkeypatch):
    """End-to-end: `civ chat` displays the SENTINEL stage transitions it
    actually traverses.

    MUSE-COMPLETION-001: the legacy CheckpointGate honestly reports
    GATES_INCOMPLETE (C2-C4 not evaluated), so the run refuses at GOVERN
    (exit 1) and never reaches VERIFY/TRUST. The test pins the transitions
    that fire -- OBSERVE, EXPLAIN, GOVERN -- plus the honest refusal, not a
    fabricated full traversal.
    """
    events, sink = _capture_sink()
    monkeypatch.setattr(
        "mini_concierge.sentinel.chat_stream._default_sink", sink
    )

    result = runner.invoke(app, ["civ", "chat", "⊙ pack_publish ⊙ ledger_verify"])
    assert result.exit_code == 1, result.output
    assert "GATES_INCOMPLETE" in result.output
    for stage in ("OBSERVE", "EXPLAIN", "GOVERN"):
        assert stage in result.stdout
    # The refusal happens at GOVERN, before any usage is recorded: the
    # usage line must not be fabricated for a run that never executed.
    assert "tokens:" not in result.stdout
    assert [p["stage"] for _, p in events] == ["OBSERVE", "EXPLAIN", "GOVERN"]
