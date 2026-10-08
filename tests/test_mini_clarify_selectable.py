"""MC-B2 conformance: selector seam + SENTINEL telemetry at every miniClarify seam.

The sealed Slice 1 kernel is not modified here; telemetry is observe-only and
never raises. A capture sink is injected for every test that asserts on
emitted events, so no test touches the real telemetry log.
"""
import json

import pytest

from mini_muse import (
    ClarificationAnswer, ClarificationContext, ClarificationReason,
    MiniClarify, MuseMode, Resolution,
    render_selector, answer_from_tap, resolve_tap,
)
from mini_muse import telemetry
from mini_muse.boundaries import clarify_intake, clarify_pre_execution
from mini_muse.speedmode import escalate_clarification

K = MiniClarify()


@pytest.fixture
def captured():
    events = []
    telemetry.set_sink(lambda event_type, payload: events.append((event_type, payload)))
    try:
        yield events
    finally:
        telemetry.set_sink(None)


def _unknown_selector_ctx():
    return ClarificationContext(
        mission_id="m1", stage="sel",
        selected_values={"domain": "invalid"},
        known_selector_values={"domain": ("ECONOMIC", "BUILD")},
    )


def _by_type(events, event_type):
    return [p for et, p in events if et == event_type]


# ---------------------------------------------------------------------------
# Renderer
# ---------------------------------------------------------------------------

def test_render_selector_payload_shape():
    r = K.inspect(_unknown_selector_ctx())
    payload = render_selector(r.request)
    assert set(payload.keys()) == {"request_id", "question", "options", "explanation", "reason"}
    assert payload["request_id"] == r.request.request_id
    assert payload["question"] == r.request.question
    assert payload["reason"] == "UNKNOWN_SELECTOR"
    assert payload["options"] == [
        {"option_id": "domain:ECONOMIC", "label": "ECONOMIC"},
        {"option_id": "domain:BUILD", "label": "BUILD"},
    ]
    json.dumps(payload)  # JSON-serializable


def test_render_selector_rejects_none():
    with pytest.raises(ValueError, match="no clarification request"):
        render_selector(None)


def test_render_selector_never_invents_options():
    r = K.inspect(_unknown_selector_ctx())
    payload = render_selector(r.request)
    declared = {"domain:ECONOMIC", "domain:BUILD"}
    assert {o["option_id"] for o in payload["options"]} == declared
    assert all(set(o.keys()) == {"option_id", "label"} for o in payload["options"])


# ---------------------------------------------------------------------------
# Tap mapping
# ---------------------------------------------------------------------------

def test_answer_from_tap_binds_canonically():
    r = K.inspect(_unknown_selector_ctx())
    ans = answer_from_tap(r.request, "domain:BUILD")
    assert isinstance(ans, ClarificationAnswer)
    assert ans.request_id == r.request.request_id
    assert ans.option_id == "domain:BUILD"


def test_answer_from_tap_rejects_non_canonical():
    r = K.inspect(_unknown_selector_ctx())
    with pytest.raises(ValueError, match="unknown clarification option"):
        answer_from_tap(r.request, "domain:EVIL")
    with pytest.raises(ValueError, match="no clarification request"):
        answer_from_tap(None, "domain:BUILD")


def test_resolve_tap_full_loop_no_auth(captured):
    r = K.inspect(_unknown_selector_ctx())
    a = resolve_tap(r, "domain:BUILD")
    assert a.resolved is True
    assert a.context.selected_values["domain"] == "BUILD"
    assert a.context.authorization_present is False
    recorded = _by_type(captured, telemetry.ANSWER_RECORDED)
    assert len(recorded) == 1
    assert recorded[0]["resolved"] is True
    assert recorded[0]["deferred"] is False
    assert recorded[0]["request_id"] == r.request.request_id


def test_resolve_tap_rejects_and_emits(captured):
    r = K.inspect(_unknown_selector_ctx())
    with pytest.raises(ValueError, match="unknown clarification option"):
        resolve_tap(r, "domain:EVIL")
    rejected = _by_type(captured, telemetry.ANSWER_REJECTED)
    assert len(rejected) == 1
    assert rejected[0]["request_id"] == r.request.request_id
    assert rejected[0]["reason"] == "UNKNOWN_SELECTOR"


def test_resolve_tap_without_request_rejected(captured):
    bare = Resolution(K.inspect(_unknown_selector_ctx()).context, resolved=True)
    with pytest.raises(ValueError, match="no clarification request"):
        resolve_tap(bare, "domain:BUILD")


def test_deferred_tap_emits_deferred_unresolved(captured):
    r = clarify_pre_execution(mission_id="m1", operation="exec.op",
                              is_exec_class=True, governance_present=False)
    assert r.request is not None
    assert r.request.reason is ClarificationReason.AUTHORITY_BOUNDARY
    a = resolve_tap(r, "defer")
    assert a.resolved is False
    assert a.context.authorization_present is False
    recorded = _by_type(captured, telemetry.ANSWER_RECORDED)
    assert len(recorded) == 1
    assert recorded[0]["deferred"] is True
    assert recorded[0]["resolved"] is False
    deferred = _by_type(captured, telemetry.DEFERRED)
    assert len(deferred) == 1
    assert deferred[0]["resolved"] is False
    assert deferred[0]["deferred"] is True


# ---------------------------------------------------------------------------
# Seam telemetry
# ---------------------------------------------------------------------------

def test_seam_request_issued_payload(captured):
    r = clarify_pre_execution(mission_id="m9", operation="exec.op",
                              is_exec_class=True, governance_present=False,
                              stage="pre-execution")
    assert r.request is not None
    issued = _by_type(captured, telemetry.REQUEST_ISSUED)
    assert len(issued) == 1
    p = issued[0]
    assert p["mission_id"] == "m9"
    assert p["stage"] == "pre-execution"
    assert p["request_id"] == r.request.request_id
    assert p["reason"] == "AUTHORITY_BOUNDARY"
    assert p["option_count"] == len(r.request.options)
    assert p["mode"] == "NORMAL"


def test_seam_fail_closed_emitted(captured):
    r = clarify_intake({"authorization_state": "EXECUTING", "submitter": "miniMuse"},
                       mission_id="m1")
    assert r.request is None and r.resolved is False
    failed = _by_type(captured, telemetry.FAIL_CLOSED)
    assert len(failed) == 1
    assert failed[0]["mission_id"] == "m1"
    assert failed[0]["resolved"] is False
    assert _by_type(captured, telemetry.REQUEST_ISSUED) == []


def test_speedmode_seam_records_mode(captured):
    decision = {
        "decision_id": "target-device", "prompt": "Pick one",
        "options": [{"option_id": "A", "label": "iPhone"},
                    {"option_id": "B", "label": "Android"}],
        "default_option": "A", "depends_on": [],
        "clarification_required": True, "authorization_action": False,
    }
    r = escalate_clarification(decision, mission_id="m1",
                               session_mode=MuseMode.SPEED,
                               current_selection="Z")
    assert r.request is not None
    issued = _by_type(captured, telemetry.REQUEST_ISSUED)
    assert len(issued) == 1
    assert issued[0]["mode"] == "SPEED"
    assert issued[0]["stage"] == "speedmode"


def test_telemetry_never_leaks_option_values_or_labels(captured):
    secret_value = "SECRET_VALUE_XYZ"
    ctx = ClarificationContext(
        mission_id="m1", stage="sel",
        selected_values={"k": "nope"},
        known_selector_values={"k": (secret_value,)},
    )
    # kernel option ids/labels embed the value for UNKNOWN_SELECTOR options
    r = K.inspect(ctx)
    assert r.request is not None
    payload = render_selector(r.request)
    assert secret_value in json.dumps(payload)  # UI payload may carry labels
    a = resolve_tap(r, "k:" + secret_value)
    assert a.resolved is True
    for event_type, p in captured:
        blob = json.dumps(p)
        assert secret_value not in blob, f"value leak in {event_type}: {blob}"


def test_emitter_never_raises_with_exploding_sink():
    def boom(event_type, payload):
        raise RuntimeError("sink exploded")
    telemetry.set_sink(boom)
    try:
        telemetry.emit(telemetry.REQUEST_ISSUED, {"mission_id": "m1"})
        r = clarify_intake({"submitter": "miniMuse"}, mission_id="m1")
        assert r.request is not None  # seam unaffected
        r2 = K.inspect(_unknown_selector_ctx())
        a = resolve_tap(r2, "domain:BUILD")
        assert a.resolved is True  # tap path unaffected
    finally:
        telemetry.set_sink(None)


def test_emit_sanitizes_payload():
    events = []
    telemetry.set_sink(lambda et, p: events.append((et, p)))
    try:
        telemetry.emit("x", {
            "mission_id": "m" * 500,  # allowed key, over the limit -> truncated
            "reason": "UNKNOWN_SELECTOR",
            "option_count": 2,
            "resolved": True,
            "forbidden_key": "must not appear",
            "question": "must not appear",
            "nested": {"a": 1},
            "none_val": None,
        })
    finally:
        telemetry.set_sink(None)
    assert len(events) == 1
    _et, p = events[0]
    assert set(p.keys()) == {"mission_id", "reason", "option_count", "resolved"}
    assert len(p["mission_id"]) == 240
    json.dumps(p)


def test_payload_bounded_keys_only(captured):
    r = clarify_intake({"submitter": "miniMuse"}, mission_id="m1")
    assert r.request is not None
    allowed = {"mission_id", "stage", "request_id", "reason",
               "option_count", "mode", "resolved", "deferred"}
    for _et, p in captured:
        assert set(p.keys()) <= allowed, f"unexpected keys in {_et}: {set(p.keys())}"
