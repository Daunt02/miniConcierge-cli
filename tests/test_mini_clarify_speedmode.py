"""MC-B1 conformance: S1 §4 miniClarify escalation path.

Covers the entry guard, the R1/R2/R3 bounds, and the kernel invariants the
escalation path relies on (binding, no-authorization).
"""
import pytest

from mini_muse import (
    ClarificationAnswer, ClarificationReason, MiniClarify, MuseMode,
)
from mini_muse.speedmode import escalate_clarification

K = MiniClarify()


def _decision(**over):
    d = {
        "decision_id": "target-device",
        "prompt": "Which device?",
        "options": [
            {"option_id": "A", "label": "iPhone 14"},
            {"option_id": "B", "label": "Moto G"},
            {"option_id": "C", "label": "Defer"},
        ],
        "default_option": None,
        "depends_on": [],
        "clarification_required": True,
        "authorization_action": False,
    }
    d.update(over)
    return d


def _fail_closed(r):
    assert r.resolved is False and r.request is None


# ---------------------------------------------------------------------------
# Entry guard: malformed declarations fail closed
# ---------------------------------------------------------------------------

def test_one_option_fails_closed():
    d = _decision(options=[{"option_id": "A", "label": "only"}])
    _fail_closed(escalate_clarification(d, mission_id="m1"))


def test_six_options_fails_closed():
    d = _decision(options=[{"option_id": str(i), "label": str(i)} for i in range(6)])
    _fail_closed(escalate_clarification(d, mission_id="m1"))


def test_duplicate_option_ids_fails_closed():
    d = _decision(options=[
        {"option_id": "A", "label": "one"},
        {"option_id": "A", "label": "two"},
    ])
    _fail_closed(escalate_clarification(d, mission_id="m1"))


def test_undeclared_default_option_fails_closed():
    d = _decision(default_option="ZZZ")
    _fail_closed(escalate_clarification(d, mission_id="m1"))


def test_non_boolean_clarification_required_fails_closed():
    d = _decision(clarification_required="yes")
    _fail_closed(escalate_clarification(d, mission_id="m1"))


def test_non_boolean_authorization_action_fails_closed():
    d = _decision(authorization_action=1)
    _fail_closed(escalate_clarification(d, mission_id="m1"))


def test_missing_decision_id_fails_closed():
    d = _decision()
    del d["decision_id"]
    _fail_closed(escalate_clarification(d, mission_id="m1"))


def test_non_mapping_decision_fails_closed():
    _fail_closed(escalate_clarification(["not", "a", "mapping"], mission_id="m1"))
    _fail_closed(escalate_clarification(None, mission_id="m1"))


# ---------------------------------------------------------------------------
# R3: authorization_action decisions are never routed as selectors
# ---------------------------------------------------------------------------

def test_authorization_action_fails_closed_no_request():
    d = _decision(authorization_action=True)
    r = escalate_clarification(d, mission_id="m1", current_selection="A")
    _fail_closed(r)
    assert r.context.authorization_present is False


# ---------------------------------------------------------------------------
# Escalation through the kernel
# ---------------------------------------------------------------------------

def test_clarification_required_valid_selection_resolves():
    r = escalate_clarification(_decision(), mission_id="m1", current_selection="B")
    assert r.resolved is True and r.request is None


def test_no_selection_yet_resolves_routing_is_the_escalation():
    # Nothing ambiguous for the kernel to clarify; the caller proceeds to
    # present the §4.2 selector.
    r = escalate_clarification(_decision(), mission_id="m1")
    assert r.resolved is True and r.request is None


def test_invalid_selection_unknown_selector_declared_options_only():
    r = escalate_clarification(_decision(), mission_id="m1", current_selection="EVIL")
    assert r.request is not None
    assert r.request.reason is ClarificationReason.UNKNOWN_SELECTOR
    assert r.resolved is False
    # R1: only the decision's declared admissible set — nothing invented.
    assert [o.option_id for o in r.request.options] == [
        "target-device:A", "target-device:B", "target-device:C",
    ]


def test_speed_mode_gate_fires_explanation_suppressed():
    r = escalate_clarification(
        _decision(), mission_id="m1", current_selection="EVIL",
        session_mode=MuseMode.SPEED)
    assert r.request is not None
    assert r.request.reason is ClarificationReason.UNKNOWN_SELECTOR
    assert r.request.explanation is None


def test_default_normal_mode():
    r = escalate_clarification(_decision(), mission_id="m1", current_selection="EVIL")
    assert r.request is not None and r.request.explanation is not None


# ---------------------------------------------------------------------------
# Kernel invariants through the escalation path
# ---------------------------------------------------------------------------

def test_kernel_binding_enforced_on_answers():
    r = escalate_clarification(_decision(), mission_id="m1", current_selection="EVIL")
    with pytest.raises(ValueError, match="unknown clarification option"):
        K.answer(r, ClarificationAnswer(r.request.request_id, "target-device:EVIL"))


def test_answer_never_sets_authorization():
    r = escalate_clarification(_decision(), mission_id="m1", current_selection="EVIL")
    a = K.answer(r, ClarificationAnswer(r.request.request_id, "target-device:B"))
    assert a.resolved is True
    assert a.context.selected_values["target-device"] == "B"
    assert a.context.authorization_present is False


def test_deterministic_request_id():
    r1 = escalate_clarification(_decision(), mission_id="m1", current_selection="EVIL")
    r2 = escalate_clarification(_decision(), mission_id="m1", current_selection="EVIL")
    assert r1.request.request_id == r2.request.request_id == \
        "m1:speedmode:UNKNOWN_SELECTOR"
