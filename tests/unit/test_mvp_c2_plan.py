"""Mission 02 / C2 tests: plan artifact with explicit non-authorized status."""

from mini_concierge.mvp.plan import emit_plan, plan_from_intent


def _slices():
    return [
        {
            "slice_id": "s1",
            "title": "first slice",
            "scope": "bounded s1",
            "verification_named": "check-one",
        }
    ]


def test_emit_plan_status_is_proposed_not_authorized():
    plan = emit_plan("M-1", "spec text", _slices())
    assert plan.status == "PROPOSED"
    assert plan.mission_id == "M-1"
    assert len(plan.proposed_slices) == 1


def test_plan_hash_deterministic():
    a = emit_plan("M-1", "spec", _slices())
    b = emit_plan("M-1", "spec", _slices())
    assert a.plan_hash == b.plan_hash
    c = emit_plan("M-1", "different spec", _slices())
    assert c.plan_hash != a.plan_hash


def test_plan_bound_to_mission():
    a = emit_plan("M-1", "spec", _slices())
    b = emit_plan("M-2", "spec", _slices())
    assert a.plan_hash != b.plan_hash


def test_plan_from_intent_offline():
    plan = plan_from_intent("M-9", "spec", "run the reference mission")
    assert plan.status == "PROPOSED"
    assert plan.mission_id == "M-9"
    assert len(plan.proposed_slices) >= 1
