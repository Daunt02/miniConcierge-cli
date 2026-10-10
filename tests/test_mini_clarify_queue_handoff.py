"""MC-B3: miniClarify → miniQueue handoff adapter tests.

The adapter is pure: Resolution in → QueueEntry-conformant dict out (or None).
The miniQueue dataclass is imported READ-ONLY for conformance checks; the
adapter itself must never import miniQueue code or perform I/O.
"""
from __future__ import annotations

import json
import os
import sys

import pytest

from mini_muse import (
    ClarificationAnswer,
    ClarificationContext,
    MiniClarify,
    Resolution,
)
from mini_muse import telemetry as _telemetry
from mini_muse.boundaries import clarify_intake
from mini_muse.queue_handoff import handoff_to_queue
from mini_muse.selectors import render_selector
from mini_muse.speedmode import escalate_clarification

# Read-only import of the miniQueue dataclass for conformance checks.
sys.path.insert(0, os.path.expanduser("~/workspace/miniQueue/slice-1"))
from miniqueue.core import QueueEntry  # noqa: E402  (read-only; never modified)

_KERNEL = MiniClarify()

_ALLOWED_TELEMETRY_KEYS = frozenset({
    "mission_id", "stage", "request_id", "reason",
    "option_count", "mode", "resolved", "deferred",
})


@pytest.fixture()
def capture_sink():
    """Capture telemetry events; restore the default sink afterwards."""
    captured: list = []
    _telemetry.set_sink(lambda event_type, payload: captured.append((event_type, payload)))
    try:
        yield captured
    finally:
        _telemetry.set_sink(None)


def _authority_context(**over):
    kw = dict(mission_id="m-b3", stage="pre-execution", effect_requested=True)
    kw.update(over)
    return ClarificationContext(**kw)


def _deferred_resolution() -> Resolution:
    """AUTHORITY_BOUNDARY answered with DEFER → recorded, unresolved."""
    r = _KERNEL.inspect(_authority_context())
    assert r.request is not None
    defer = next(o for o in r.request.options if o.value == "DEFER")
    out = _KERNEL.answer(r, ClarificationAnswer(r.request.request_id, defer.option_id))
    assert out.request is not None and not out.resolved
    return out


def _unanswered_resolution() -> Resolution:
    """MISSING_REQUIRED_CONTEXT, never answered → request present, unresolved."""
    r = _KERNEL.inspect(ClarificationContext(
        mission_id="m-b3", stage="intake",
        required_fields=("SUPERSECRET_MARKER_XYZ",),
    ))
    assert r.request is not None and not r.resolved
    return r


def _resolved_resolution() -> Resolution:
    r = _KERNEL.inspect(ClarificationContext(mission_id="m-b3", stage="idle"))
    assert r.resolved and r.request is None
    return r


def _forged_resolution() -> Resolution:
    r = clarify_intake({"authorization_state": "AUTHORIZED"}, mission_id="m-b3")
    assert r.request is None and not r.resolved
    return r


def _malformed_decision_resolution() -> Resolution:
    r = escalate_clarification({"decision_id": "dangling"}, mission_id="m-b3")
    assert r.request is None and not r.resolved
    return r


def _auth_action_resolution() -> Resolution:
    decision = {
        "decision_id": "launch",
        "options": [
            {"option_id": "go", "label": "Go"},
            {"option_id": "stop", "label": "Stop"},
        ],
        "clarification_required": False,
        "authorization_action": True,
    }
    r = escalate_clarification(decision, mission_id="m-b3")
    assert r.request is None and not r.resolved
    return r


# --- eligibility -----------------------------------------------------------

def test_deferred_handoff_produces_discovered_dict(capture_sink):
    entry = handoff_to_queue(_deferred_resolution())
    assert isinstance(entry, dict)
    assert entry["state"] == "DISCOVERED"
    assert entry["mission_id"] == "m-b3"


def test_unanswered_handoff_produces_dict(capture_sink):
    entry = handoff_to_queue(_unanswered_resolution())
    assert isinstance(entry, dict)
    assert entry["state"] == "DISCOVERED"


def test_resolved_returns_none(capture_sink):
    assert handoff_to_queue(_resolved_resolution()) is None


@pytest.mark.parametrize("builder", [
    _forged_resolution,
    _malformed_decision_resolution,
    _auth_action_resolution,
], ids=["forged", "malformed", "authorization_action"])
def test_fail_closed_no_request_returns_none(capture_sink, builder):
    assert handoff_to_queue(builder()) is None


# --- QueueEntry conformance -------------------------------------------------

def test_from_dict_round_trip(capture_sink):
    entry = handoff_to_queue(_deferred_resolution())
    qe = QueueEntry.from_dict(entry)
    assert qe.state == "DISCOVERED"
    assert qe.mission_id == "m-b3"
    assert qe.authorization_ref is None
    assert qe.slice_id is None
    # Unknown keys must not leak through from_dict filtering either.
    assert set(entry.keys()) <= set(QueueEntry.__dataclass_fields__)


def test_authorization_ref_is_none_invariant(capture_sink):
    for builder in (_deferred_resolution, _unanswered_resolution):
        entry = handoff_to_queue(builder())
        assert entry["authorization_ref"] is None


def test_mapping_fields(capture_sink):
    r = _unanswered_resolution()
    entry = handoff_to_queue(r)
    assert entry["slice_id"] is None
    assert entry["hold"] is None
    assert entry["priority"] == 0.0
    assert entry["claim"] is None
    assert entry["dependencies"] == []
    assert entry["verification_named"] == "clarification answered and resolution resolved"
    assert entry["scope_bounded"].startswith("Answer clarification ")
    assert r.request.request_id in entry["scope_bounded"]
    hist = entry["history"]
    assert isinstance(hist, list) and len(hist) == 1
    assert hist[0]["intake_source"] == "miniClarify"
    assert hist[0]["request_id"] == r.request.request_id
    assert hist[0]["stage"] == "intake"


def test_embedded_selector_matches_render_selector(capture_sink):
    r = _unanswered_resolution()
    entry = handoff_to_queue(r)
    assert entry["history"][0]["selector"] == render_selector(r.request)


def test_output_json_serializable(capture_sink):
    for builder in (_deferred_resolution, _unanswered_resolution):
        json.dumps(handoff_to_queue(builder()))


def test_title_truncation_bound(capture_sink):
    long_field = "Q" * 500
    r = _KERNEL.inspect(ClarificationContext(
        mission_id="m-b3", stage="intake", required_fields=(long_field,),
    ))
    entry = handoff_to_queue(r)
    title = entry["title"]
    assert title.startswith("Clarification needed: ")
    assert len(title) == len("Clarification needed: ") + 240
    assert title.endswith("...")


# --- telemetry ---------------------------------------------------------------

def test_handoff_enqueued_emitted_once(capture_sink):
    r = _deferred_resolution()
    handoff_to_queue(r)
    enqueued = [p for (et, p) in capture_sink if et == "miniclarify.handoff_enqueued"]
    assert len(enqueued) == 1
    payload = enqueued[0]
    assert payload["request_id"] == r.request.request_id
    assert set(payload.keys()) <= _ALLOWED_TELEMETRY_KEYS


def test_telemetry_leaks_no_values_or_labels(capture_sink):
    r = _unanswered_resolution()  # question embeds SUPERSECRET_MARKER_XYZ
    handoff_to_queue(r)
    blob = json.dumps(capture_sink)
    assert "SUPERSECRET_MARKER_XYZ" not in blob


def test_emitter_never_raises_with_exploding_sink():
    def boom(event_type, payload):
        raise RuntimeError("sink is down")
    _telemetry.set_sink(boom)
    try:
        entry = handoff_to_queue(_deferred_resolution())
    finally:
        _telemetry.set_sink(None)
    assert isinstance(entry, dict) and entry["state"] == "DISCOVERED"


# --- structural guards ---------------------------------------------------------

def test_no_miniqueue_import_or_io_in_adapter():
    import pathlib
    import re
    src = pathlib.Path(__file__).parent.parent / "src" / "mini_muse" / "queue_handoff.py"
    text = src.read_text(encoding="utf-8")
    # No import of miniQueue code (prose mentions in the docstring are fine).
    assert not re.search(r"(?m)^\s*(import|from)\s+[\w.]*mini_?queue", text, re.IGNORECASE)
    assert "miniqueue." not in text.lower()
    # No I/O calls in the adapter body.
    assert "open(" not in text
    assert ".write(" not in text
