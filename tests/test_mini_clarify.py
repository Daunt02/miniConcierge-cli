from mini_muse.clarify import ClarificationAnswer, ClarificationContext, ClarificationReason, MiniClarify, MuseMode

def test_no_material_ambiguity_resolves_without_question() -> None:
    r = MiniClarify().inspect(ClarificationContext(mission_id="m1", stage="intake"))
    assert r.resolved and r.request is None

def test_missing_required_context_is_clarified() -> None:
    r = MiniClarify().inspect(ClarificationContext(mission_id="m1", stage="intake", required_fields=("objective",)))
    assert r.request is not None and r.request.reason is ClarificationReason.MISSING_REQUIRED_CONTEXT

def test_speed_mode_still_clarifies_unknown_selector() -> None:
    r = MiniClarify().inspect(ClarificationContext(mission_id="m1", stage="selector", mode=MuseMode.SPEED,
        selected_values={"domain": "invalid"}, known_selector_values={"domain": ("ECONOMIC", "BUILD")}))
    assert r.request is not None and r.request.reason is ClarificationReason.UNKNOWN_SELECTOR

def test_unknown_selector_answer_is_bounded() -> None:
    k = MiniClarify(); r = k.inspect(ClarificationContext(mission_id="m1", stage="selector",
        selected_values={"domain": "invalid"}, known_selector_values={"domain": ("ECONOMIC", "BUILD")}))
    a = k.answer(r, ClarificationAnswer(r.request.request_id, "domain:BUILD"))
    assert a.context.selected_values["domain"] == "BUILD"
    assert not a.context.authorization_present

def test_invalid_answer_is_rejected() -> None:
    k = MiniClarify(); r = k.inspect(ClarificationContext(mission_id="m1", stage="selector",
        selected_values={"domain": "invalid"}, known_selector_values={"domain": ("ECONOMIC", "BUILD")}))
    try: k.answer(r, ClarificationAnswer(r.request.request_id, "domain:UNKNOWN"))
    except ValueError as exc: assert "unknown clarification option" in str(exc)
    else: raise AssertionError("invalid clarification answer was accepted")

def test_authorization_boundary_never_becomes_authorization() -> None:
    k = MiniClarify(); r = k.inspect(ClarificationContext(mission_id="m1", stage="pre-execute", effect_requested=True))
    assert r.request is not None and r.request.reason is ClarificationReason.AUTHORITY_BOUNDARY
    a = k.answer(r, ClarificationAnswer(r.request.request_id, "blocked"))
    assert not a.context.authorization_present

def test_deterministic_priority() -> None:
    r = MiniClarify().inspect(ClarificationContext(mission_id="m1", stage="intake", required_fields=("objective",),
        conflicting_constraints=True, candidate_count=2))
    assert r.request.reason is ClarificationReason.MISSING_REQUIRED_CONTEXT