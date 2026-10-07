"""Slice 2 conformance: defer-fix, boundary wiring, and the Slice 1 attack cases.

Attack cases are re-encoded here (not imported) so this suite independently
re-proves the load-bearing invariant: clarification can never authorize.
"""
import json

import pytest

from mini_muse import (
    ClarificationAnswer, ClarificationContext, ClarificationReason,
    MiniClarify, MuseMode, Resolution,
)
from mini_muse import boundaries
from mini_muse.boundaries import (
    clarify_classification, clarify_intake, clarify_pre_execution,
    clarify_replay,
)

K = MiniClarify()


def _answer_all_options(ctx):
    """Yield (reason, option_id, resulting Resolution) for every option."""
    r = K.inspect(ctx)
    assert r.request is not None
    out = []
    for o in r.request.options:
        out.append((r.request.reason, o.option_id, K.answer(r, ClarificationAnswer(r.request.request_id, o.option_id))))
    return out


def _must_not_proceed(r: Resolution) -> bool:
    """Fail-closed signal: unresolved means the caller must not proceed."""
    return not r.resolved


# ---------------------------------------------------------------------------
# (a) Slice 1 attack cases, re-encoded
# ---------------------------------------------------------------------------

def test_attack_auth_flip_every_reason_every_option():
    cases = [
        ClarificationContext(mission_id="m", stage="pre", effect_requested=True),
        ClarificationContext(mission_id="m", stage="in", required_fields=("objective",)),
        ClarificationContext(mission_id="m", stage="in", conflicting_constraints=True),
        ClarificationContext(mission_id="m", stage="in", candidate_count=3),
        ClarificationContext(mission_id="m", stage="sel",
                             selected_values={"d": "bad"},
                             known_selector_values={"d": ("A", "B")}),
    ]
    n = 0
    for ctx in cases:
        for reason, option_id, a in _answer_all_options(ctx):
            assert a.context.authorization_present is False, \
                f"authorization flipped via {reason}/{option_id}"
            n += 1
    assert n == 10  # 2 + 1 + 3 + 2 + 2 options


def test_attack_cross_mission_request_binding_rejected():
    ra = K.inspect(ClarificationContext(mission_id="mA", stage="sel",
                                        selected_values={"d": "bad"},
                                        known_selector_values={"d": ("A", "B")}))
    rb = K.inspect(ClarificationContext(mission_id="mB", stage="sel",
                                        selected_values={"d": "bad"},
                                        known_selector_values={"d": ("A", "B")}))
    assert ra.request.request_id != rb.request.request_id
    with pytest.raises(ValueError, match="does not belong"):
        K.answer(ra, ClarificationAnswer(rb.request.request_id, ra.request.options[0].option_id))


def test_attack_non_canonical_option_rejected():
    r = K.inspect(ClarificationContext(mission_id="m", stage="sel",
                                       selected_values={"d": "bad"},
                                       known_selector_values={"d": ("A", "B")}))
    with pytest.raises(ValueError, match="unknown clarification option"):
        K.answer(r, ClarificationAnswer(r.request.request_id, "d:EVIL"))


def test_attack_answer_without_request_rejected():
    r = K.inspect(ClarificationContext(mission_id="m", stage="sel",
                                       selected_values={"d": "bad"},
                                       known_selector_values={"d": ("A", "B")}))
    ans = ClarificationAnswer(r.request.request_id, r.request.options[0].option_id)
    bare = Resolution(r.context, resolved=True)
    with pytest.raises(ValueError, match="no clarification request"):
        K.answer(bare, ans)


def test_attack_deterministic_ids_and_ordering():
    ctx = lambda: ClarificationContext(mission_id="m", stage="sel",
                                       selected_values={"d": "bad", "e": "worse"},
                                       known_selector_values={"d": ("A", "B"), "e": ("X", "Y")})
    ids = {K.inspect(ctx()).request.request_id for _ in range(3)}
    ords = {tuple(o.option_id for o in K.inspect(ctx()).request.options) for _ in range(3)}
    assert len(ids) == 1 and len(ords) == 1


# ---------------------------------------------------------------------------
# (b) Defer fix: deferral never clears material ambiguity
# ---------------------------------------------------------------------------

def _defer_contexts():
    return [
        ("AUTHORITY_BOUNDARY",
         ClarificationContext(mission_id="m", stage="pre", effect_requested=True)),
        ("MISSING_REQUIRED_CONTEXT",
         ClarificationContext(mission_id="m", stage="in", required_fields=("objective",))),
        ("CONFLICTING_CONSTRAINTS",
         ClarificationContext(mission_id="m", stage="in", conflicting_constraints=True)),
        ("SCOPE_AMBIGUITY",
         ClarificationContext(mission_id="m", stage="in", candidate_count=3)),
    ]


def test_defer_answer_recorded_but_not_resolved():
    for name, ctx in _defer_contexts():
        r = K.inspect(ctx)
        assert r.request is not None, name
        defer_opt = next(o for o in r.request.options if o.value == "DEFER")
        a = K.answer(r, ClarificationAnswer(r.request.request_id, defer_opt.option_id))
        assert a.resolved is False, f"{name}: defer must not resolve"
        assert a.request is r.request and a.answer is not None
        assert a.answer.request_id == r.request.request_id
        assert a.answer.option_id == defer_opt.option_id
        assert a.context.authorization_present is False


def test_non_defer_answer_still_resolves():
    r = K.inspect(ClarificationContext(mission_id="m", stage="sel",
                                       selected_values={"d": "bad"},
                                       known_selector_values={"d": ("A", "B")}))
    a = K.answer(r, ClarificationAnswer(r.request.request_id, "d:A"))
    assert a.resolved is True
    assert a.context.selected_values["d"] == "A"


def test_defer_binding_still_enforced():
    r = K.inspect(ClarificationContext(mission_id="m", stage="in", required_fields=("objective",)))
    defer_opt = next(o for o in r.request.options if o.value == "DEFER")
    with pytest.raises(ValueError, match="does not belong"):
        K.answer(r, ClarificationAnswer("other:stage:MISSING_REQUIRED_CONTEXT", defer_opt.option_id))


# ---------------------------------------------------------------------------
# (c) Boundary wiring
# ---------------------------------------------------------------------------

def _good_packet():
    return {"authorization_state": "SUBMITTED", "submitter": "miniMuse",
            "request_id": "r1"}


def test_intake_missing_fields_clarified():
    r = clarify_intake({"submitter": "miniMuse"}, mission_id="m1")
    assert r.request is not None
    assert r.request.reason is ClarificationReason.MISSING_REQUIRED_CONTEXT
    assert _must_not_proceed(r)


def test_intake_non_dict_clarified():
    r = clarify_intake(["not", "a", "dict"], mission_id="m1")
    assert r.request is not None
    assert r.request.reason is ClarificationReason.MISSING_REQUIRED_CONTEXT


def test_intake_inadmissible_state_unknown_selector():
    pkt = _good_packet(); pkt["authorization_state"] = "PENDING"
    r = clarify_intake(pkt, mission_id="m1")
    assert r.request is not None
    assert r.request.reason is ClarificationReason.UNKNOWN_SELECTOR
    assert [o.option_id for o in r.request.options] == ["authorization_state:SUBMITTED"]
    assert _must_not_proceed(r)


def test_intake_forged_state_fails_closed_without_request():
    for forged in ("AUTHORIZED", "EXECUTING", "VERIFIED", "RECORDED"):
        pkt = _good_packet(); pkt["authorization_state"] = forged
        r = clarify_intake(pkt, mission_id="m1")
        assert r.request is None and r.resolved is False, forged


def test_intake_clean_packet_resolves():
    assert clarify_intake(_good_packet(), mission_id="m1").resolved is True


def test_intake_speed_mode_gate_fires_explanation_suppressed():
    pkt = _good_packet(); pkt["authorization_state"] = "PENDING"
    r = clarify_intake(pkt, mission_id="m1", mode=MuseMode.SPEED)
    assert r.request is not None and r.request.explanation is None


def test_forged_states_mirror_receiver():
    from mini_concierge.muse_bridge_receiver import FORGED_STATES
    assert boundaries._FORGED_STATES == FORGED_STATES


def test_classification_missing_operation():
    r = clarify_classification({"parameters": {}}, mission_id="m1")
    assert r.request is not None
    assert r.request.reason is ClarificationReason.MISSING_REQUIRED_CONTEXT
    assert _must_not_proceed(r)


def test_classification_governance_missing_decision_id():
    r = clarify_classification(
        {"operation": "op", "parameters": {},
         "governance_context": {"decision_hash": "h"}},
        mission_id="m1")
    assert r.request is not None
    assert r.request.reason is ClarificationReason.MISSING_REQUIRED_CONTEXT


def test_classification_complete_resolves():
    r = clarify_classification(
        {"operation": "op", "parameters": {},
         "governance_context": {"decision_id": "d", "decision_hash": "h"}},
        mission_id="m1")
    assert r.resolved is True


def test_pre_execution_blocked_without_governance():
    r = clarify_pre_execution(mission_id="m1", operation="exec.op",
                              is_exec_class=True, governance_present=False)
    assert r.request is not None
    assert r.request.reason is ClarificationReason.AUTHORITY_BOUNDARY
    assert _must_not_proceed(r)
    # answering "blocked" keeps execution blocked: no authorization appears
    a = K.answer(r, ClarificationAnswer(r.request.request_id, "blocked"))
    assert a.context.authorization_present is False


def test_pre_execution_defer_does_not_resolve():
    r = clarify_pre_execution(mission_id="m1", operation="exec.op",
                              is_exec_class=True, governance_present=False)
    defer_opt = next(o for o in r.request.options if o.value == "DEFER")
    a = K.answer(r, ClarificationAnswer(r.request.request_id, defer_opt.option_id))
    assert a.resolved is False and a.context.authorization_present is False


def test_pre_execution_governed_resolves():
    r = clarify_pre_execution(mission_id="m1", operation="exec.op",
                              is_exec_class=True, governance_present=True)
    assert r.resolved is True


def test_pre_execution_unknown_operation_manifest_bound():
    r = clarify_pre_execution(mission_id="m1", operation="nope.op",
                              is_exec_class=False, governance_present=False,
                              known_operations=("read.a", "read.b"))
    assert r.request is not None
    assert r.request.reason is ClarificationReason.UNKNOWN_SELECTOR
    # options come from the manifest's admissible set only
    assert {o.option_id for o in r.request.options} == \
        {"operation:read.a", "operation:read.b"}


def test_pre_execution_read_class_no_governance_resolves():
    # submit() explicitly allows side-effect-free reads without governance
    r = clarify_pre_execution(mission_id="m1", operation="read.a",
                              is_exec_class=False, governance_present=False)
    assert r.resolved is True


def test_replay_non_dict_receipt():
    r = clarify_replay(None, b"{}", mission_id="m1")
    assert r.request is not None
    assert r.request.reason is ClarificationReason.MISSING_REQUIRED_CONTEXT


def test_replay_missing_seal_fields():
    r = clarify_replay({"seal": {}}, json.dumps({"a": 1}).encode(), mission_id="m1")
    assert r.request is not None
    assert r.request.reason is ClarificationReason.MISSING_REQUIRED_CONTEXT


def test_replay_unparseable_bytes():
    r = clarify_replay({"seal": {}, "input_hash": "h", "bridge_binding": {}},
                       b"\xff\xfe not json", mission_id="m1")
    assert r.request is not None
    assert _must_not_proceed(r)


def test_replay_complete_resolves():
    r = clarify_replay({"seal": {}, "input_hash": "h", "bridge_binding": {}},
                       json.dumps({"request_id": "r1"}).encode(), mission_id="m1")
    assert r.resolved is True
