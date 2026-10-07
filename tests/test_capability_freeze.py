"""P0/P2 capability freeze tests — MUSE-MC-GAME-PRODUCTION-P0P2-001 §11.

Deterministic: no time, no randomness, no network. Every assertion is a
pure function of registry state + requirement.
"""
from __future__ import annotations
import pytest
from mini_concierge.forge import create_default_forge
from mini_concierge.forge.types import (
    CapabilityState, CapabilityRecord, CapabilityRequirement,
    ResolutionStatus, StateTransition,
)
from mini_concierge.forge.adapter_contract import ForgeAdapter, AdapterCapabilityRegistry
from mini_concierge.forge.capability import (
    CapabilityRegistry, CapabilityResolver, CapabilityStateError,
    apply_capability_freeze, CAPABILITY_SEED,
)
from mini_concierge.forge.types import AdapterCapability
from mini_concierge.forge.hash_utils import canonical_hash


def _forge():
    return create_default_forge()


class _StubAdapter(ForgeAdapter):
    def __init__(self, aid, types, fmts):
        self.capability = AdapterCapability(
            adapterId=aid, version="9.9.9", schemaHash=canonical_hash(aid),
            inputArtifacts=types, outputArtifacts=types, supportedFormats=fmts,
            dependencies=[], runtimeDependencies=[], platformConstraints=[],
            determinism="deterministic", permissions=[], costClass="trivial",
            executionModes=["portable"])

    async def materialize(self, spec, ctx):
        return b"stub"


def _stub_world(state_map):
    """Fresh adapter registry + capability registry with stub adapters seeded
    to the given {adapter_id: state} mapping."""
    areg = AdapterCapabilityRegistry()
    creg = CapabilityRegistry()
    for aid, state in state_map.items():
        areg.register(_StubAdapter(aid, ["FakeType"], ["fakefmt"]))
        rec_kwargs = dict(capability_id=aid, adapter_id=aid, version="9.9.9",
                          domain="test", artifact_types=["FakeType"], state=state,
                          reason="test seed", evidence="test")
        if state == CapabilityState.PRODUCTION.value:
            r = creg.seed(**rec_kwargs)
            r.promotion_receipt = "rcpt-test-promotion"
        else:
            creg.seed(**rec_kwargs)
    return CapabilityResolver(areg, creg)


# ---------------------------------------------------------------- §11a state validation
def test_only_production_satisfies_production_requirement():
    states = [s.value for s in CapabilityState]
    assert len(states) == 8, "lifecycle must have exactly 8 states"
    world = _stub_world({f"cap.{s}": s for s in states})
    for s in states:
        req = CapabilityRequirement(adapter_id=f"cap.{s}", production=True)
        res = world.resolve(req)
        if s == CapabilityState.PRODUCTION.value:
            assert res.status == ResolutionStatus.ADMISSIBLE.value, s
        else:
            assert res.status == ResolutionStatus.BLOCKED.value, s
            assert s in res.reason, f"blocked reason must name the actual state: {res.reason}"


# ---------------------------------------------------------------- §11b resolver matrix
def test_production_plus_production_is_admissible():
    world = _stub_world({"cap.prod": CapabilityState.PRODUCTION.value})
    res = world.resolve(CapabilityRequirement(adapter_id="cap.prod", production=True))
    assert res.status == ResolutionStatus.ADMISSIBLE.value
    assert res.adapter_id == "cap.prod" and res.state == "PRODUCTION"


def test_production_plus_simulation_token_is_blocked():
    world = _stub_world({"cap.sim": CapabilityState.SIMULATION_TOKEN.value})
    res = world.resolve(CapabilityRequirement(adapter_id="cap.sim", production=True))
    assert res.status == ResolutionStatus.BLOCKED.value
    assert "SIMULATION_TOKEN" in res.reason


def test_simulation_token_needs_explicit_opt_in():
    f = _forge()
    res = f["capability_resolver"]
    blocked = res.resolve(CapabilityRequirement(adapter_id="forge.graphics.png",
                                                production=False, allow_simulation=False))
    assert blocked.status == ResolutionStatus.BLOCKED.value
    ok = res.resolve(CapabilityRequirement(adapter_id="forge.graphics.png",
                                           production=False, allow_simulation=True))
    assert ok.status == ResolutionStatus.ADMISSIBLE.value
    assert "allow_simulation" in ok.reason


# ---------------------------------------------------------------- §11c no silent fallback
def test_unknown_capability_fails_closed():
    f = _forge()
    res = f["capability_resolver"].resolve(
        CapabilityRequirement(adapter_id="forge.does.not.exist", production=True))
    assert res.status == ResolutionStatus.BLOCKED.value
    assert "unknown capability" in res.reason


def test_unhandled_type_format_fails_closed():
    f = _forge()
    res = f["capability_resolver"].resolve(
        CapabilityRequirement(artifact_type="Dataset", format="mp4", production=True))
    assert res.status == ResolutionStatus.BLOCKED.value
    assert "no adapter" in res.reason


def test_no_stub_substitution_on_ambiguity():
    areg = AdapterCapabilityRegistry()
    creg = CapabilityRegistry()
    for aid in ("cap.a", "cap.b"):
        areg.register(_StubAdapter(aid, ["DupType"], ["dupfmt"]))
        r = creg.seed(capability_id=aid, adapter_id=aid, version="1", domain="t",
                      artifact_types=["DupType"], state="PRODUCTION",
                      reason="t", evidence="t")
        r.promotion_receipt = "rcpt-x"
    world = CapabilityResolver(areg, creg)
    res = world.resolve(CapabilityRequirement(artifact_type="DupType", format="dupfmt",
                                              production=True))
    assert res.status == ResolutionStatus.BLOCKED.value
    assert "ambiguous" in res.reason and "explicitly" in res.reason


def test_missing_state_record_fails_closed():
    areg = AdapterCapabilityRegistry()
    areg.register(_StubAdapter("cap.nostate", ["T"], ["f"]))
    world = CapabilityResolver(areg, CapabilityRegistry())
    res = world.resolve(CapabilityRequirement(adapter_id="cap.nostate", production=True))
    assert res.status == ResolutionStatus.BLOCKED.value
    assert "no capability state record" in res.reason


# ---------------------------------------------------------------- §11d registry integrity
def test_malformed_seed_state_rejected():
    creg = CapabilityRegistry()
    with pytest.raises(CapabilityStateError):
        creg.seed(capability_id="x", adapter_id="x", version="1", domain="t",
                  artifact_types=[], state="BOGUS", reason="r", evidence="e")


def test_seed_requires_reason_and_evidence():
    creg = CapabilityRegistry()
    with pytest.raises(CapabilityStateError):
        creg.seed(capability_id="x", adapter_id="x", version="1", domain="t",
                  artifact_types=[], state="DECLARED", reason="", evidence="e")


def test_transition_rejects_unknown_state():
    creg = CapabilityRegistry()
    creg.seed(capability_id="x", adapter_id="x", version="1", domain="t",
              artifact_types=[], state="DECLARED", reason="r", evidence="e")
    with pytest.raises(CapabilityStateError):
        creg.transition("x", "BOGUS", reason="r", evidence="e")


def test_transition_rejects_missing_evidence():
    creg = CapabilityRegistry()
    creg.seed(capability_id="x", adapter_id="x", version="1", domain="t",
              artifact_types=[], state="DECLARED", reason="r", evidence="e")
    with pytest.raises(CapabilityStateError):
        creg.transition("x", "SCAFFOLDED", reason="", evidence="")


def test_transition_cannot_skip_rungs():
    creg = CapabilityRegistry()
    creg.seed(capability_id="x", adapter_id="x", version="1", domain="t",
              artifact_types=[], state="DECLARED", reason="r", evidence="e")
    with pytest.raises(CapabilityStateError):
        creg.transition("x", "VERIFIED", reason="r", evidence="e")
    # one rung is fine
    rec = creg.transition("x", "SCAFFOLDED", reason="r", evidence="e")
    assert rec.state == "SCAFFOLDED"
    assert len(rec.state_history) == 2


def test_production_requires_promotion_receipt():
    creg = CapabilityRegistry()
    creg.seed(capability_id="x", adapter_id="x", version="1", domain="t",
              artifact_types=[], state="REPRODUCIBLE", reason="r", evidence="e")
    with pytest.raises(CapabilityStateError):
        creg.transition("x", "PRODUCTION", reason="r", evidence="e")


def test_freeze_rejects_unclassified_adapter():
    areg = AdapterCapabilityRegistry()
    areg.register(_StubAdapter("cap.mystery", ["T"], ["f"]))
    with pytest.raises(CapabilityStateError):
        apply_capability_freeze(areg)


def test_malformed_record_state_fails_closed_at_resolve():
    f = _forge()
    rec = f["capability_states"].get("forge.data.csv")
    rec.state = "BOGUS"  # simulate corruption
    res = f["capability_resolver"].resolve(
        CapabilityRequirement(adapter_id="forge.data.csv", production=True))
    assert res.status == ResolutionStatus.BLOCKED.value
    assert "malformed" in res.reason


# ---------------------------------------------------------------- §11e demotion integrity
EXPECTED_DEMOTED = {
    "forge.doc.xlsx", "forge.doc.pdf", "forge.doc.docx", "forge.doc.pptx",
    "forge.graphics.png", "forge.graphics.jpeg", "forge.graphics.webp",
    "forge.media.wav", "forge.media.mp4", "forge.media.webm",
    "forge.scene.gltf", "forge.scene.glb",
    "forge.cad.step",
    "forge.game.unreal", "forge.game.unity", "forge.blender.native",
}
EXPECTED_PRODUCING = {
    "forge.data.csv", "forge.data.tsv", "forge.data.json", "forge.data.jsonl",
    "forge.data.yaml", "forge.data.xml", "forge.data.sql",
    "forge.doc.md", "forge.doc.html",
    "forge.graphics.svg",
    "forge.scene.obj", "forge.scene.stl",
    "forge.cad.dxf",
    # P4 code forge (MC-GAME-PRODUCTION-001-P4-CODE-FORGE-001)
    "forge.code.gamedomain", "forge.code.csharp", "forge.code.tests", "forge.code.project",
}


def test_audit_classification_pins_all_33_adapters():
    f = _forge()
    states = f["capability_states"]
    assert len(states.list()) == 33  # 29 (P3) + 4 (P4 code forge)
    demoted = {r.capability_id for r in states.list() if r.state == "SIMULATION_TOKEN"}
    producing = {r.capability_id for r in states.list() if r.state == "ARTIFACT_PRODUCING"}
    assert demoted == EXPECTED_DEMOTED
    assert producing == EXPECTED_PRODUCING
    assert not any(r.state == "PRODUCTION" for r in states.list()), \
        "nothing may be PRODUCTION before P11 certification gates exist"


def test_every_demoted_adapter_blocked_for_production():
    f = _forge()
    res = f["capability_resolver"]
    for aid in sorted(EXPECTED_DEMOTED):
        r = res.resolve(CapabilityRequirement(adapter_id=aid, production=True))
        assert r.status == ResolutionStatus.BLOCKED.value, aid
        assert r.state == "SIMULATION_TOKEN", aid
        rec = f["capability_states"].get(aid)
        assert rec.demotion_reason, f"{aid} demotion must record a reason"


def test_type_format_resolution_also_fails_closed_for_demoted():
    f = _forge()
    res = f["capability_resolver"]
    for typ, fmt in [("RasterImage", "png"), ("UnityAsset", "prefab"),
                     ("Audio", "wav"), ("Report", "pdf")]:
        r = res.resolve(CapabilityRequirement(artifact_type=typ, format=fmt, production=True))
        assert r.status == ResolutionStatus.BLOCKED.value, f"{typ}->{fmt}"


# ---------------------------------------------------------------- determinism
def test_resolution_is_deterministic():
    f = _forge()
    req = CapabilityRequirement(adapter_id="forge.graphics.png", production=True)
    r1 = f["capability_resolver"].resolve(req)
    r2 = f["capability_resolver"].resolve(req)
    assert (r1.status, r1.reason) == (r2.status, r2.reason)
    assert f["capability_states"].hash() == create_default_forge()["capability_states"].hash()
