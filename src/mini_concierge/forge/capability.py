"""Capability Freeze + Fail-Closed Resolution — MC-GAME-PRODUCTION-001 P0/P2.

Doctrine: «No capability is promoted because its interface exists. It is
promoted only when the system can produce the claimed artifact and
independently verify the claim.»

A registry entry is not evidence of capability. Only PRODUCTION satisfies a
production requirement. Everything else fails closed.

Seed classifications below are EVIDENCE from the P0P2 demotion audit
(mission/MUSE-MC-GAME-PRODUCTION-P0P2-001): every adapter was executed and
its emitted bytes validated with format-appropriate parsers. Citations are
file:line into src/mini_concierge/forge/materializers.py at commit d55bf42.
"""
from __future__ import annotations

import time
from typing import Dict, List, Optional, Tuple

from .hash_utils import canonical_hash
from .types import (
    _CAPABILITY_STATE_ORDER,
    CapabilityRecord,
    CapabilityRequirement,
    CapabilityState,
    ResolutionResult,
    ResolutionStatus,
    StateTransition,
)

_M = "src/mini_concierge/forge/materializers.py"

# adapter_id -> seed classification. "genuine" = a real parser accepts the
# emitted bytes as the claimed format (audit evidence, not a claim).
CAPABILITY_SEED: Dict[str, dict] = {
    # --- data: genuine structural generation -> ARTIFACT_PRODUCING ---
    "forge.data.csv":  dict(state="ARTIFACT_PRODUCING", domain="data",
        artifact_types=["Dataset", "Table", "Spreadsheet", "BOM", "CutList"],
        evidence=f"{_M}:54-58 audit=genuine csv w/ escaping; header check passes",
        reason="Produces genuine parseable CSV. No independent verification or promotion gates yet."),
    "forge.data.tsv":  dict(state="ARTIFACT_PRODUCING", domain="data",
        artifact_types=["Dataset", "Table"],
        evidence=f"{_M}:66-70 audit=genuine tsv",
        reason="Produces genuine TSV. No independent verification or promotion gates yet."),
    "forge.data.json": dict(state="ARTIFACT_PRODUCING", domain="data",
        artifact_types=["Dataset", "Table", "Graph", "KnowledgeGraph", "IntakeV2", "HDCState", "DAG"],
        evidence=f"{_M}:74-78 audit=genuine json; json-valid check at :81-84",
        reason="Produces genuine JSON. No independent verification or promotion gates yet."),
    "forge.data.jsonl": dict(state="ARTIFACT_PRODUCING", domain="data",
        artifact_types=["Dataset"],
        evidence=f"{_M}:87-89 audit=genuine jsonl",
        reason="Produces genuine JSONL. No independent verification or promotion gates yet."),
    "forge.data.yaml": dict(state="ARTIFACT_PRODUCING", domain="data",
        artifact_types=["Dataset", "DAG", "ExecutionPlan"],
        evidence=f"{_M}:93-95 audit=genuine yaml",
        reason="Produces genuine YAML. No independent verification or promotion gates yet."),
    "forge.data.xml":  dict(state="ARTIFACT_PRODUCING", domain="data",
        artifact_types=["Dataset", "Table"],
        evidence=f"{_M}:99-112 audit=genuine xml",
        reason="Produces genuine XML. No independent verification or promotion gates yet."),
    "forge.data.sql":  dict(state="ARTIFACT_PRODUCING", domain="data",
        artifact_types=["Dataset", "Table", "Database"],
        evidence=f"{_M}:116-123 audit=genuine sql dump text",
        reason="Produces genuine SQL text. No independent verification or promotion gates yet."),
    # --- document: genuine md/html; office formats are magic-bytes tokens ---
    "forge.doc.md":   dict(state="ARTIFACT_PRODUCING", domain="document",
        artifact_types=["Report", "WebDocument", "Book"],
        evidence=f"{_M}:128-130 audit=genuine markdown",
        reason="Produces genuine Markdown. No independent verification or promotion gates yet."),
    "forge.doc.html": dict(state="ARTIFACT_PRODUCING", domain="document",
        artifact_types=["Report", "WebDocument", "Book"],
        evidence=f"{_M}:134-136 audit=genuine html",
        reason="Produces genuine HTML. No independent verification or promotion gates yet."),
    "forge.doc.xlsx": dict(state="SIMULATION_TOKEN", domain="document",
        artifact_types=["Table", "Spreadsheet", "BOM"],
        evidence=f"{_M}:140-144 audit=NOT genuine: emits b'PK\\x03\\x04:XLSX:'+tsv text, no ZIP central directory (len=34)",
        reason="DEMOTED: emits magic-bytes + text, not a valid OOXML/ZIP package. Must never satisfy an xlsx production requirement."),
    "forge.doc.pdf":  dict(state="SIMULATION_TOKEN", domain="document",
        artifact_types=["Report", "Book", "Drawing", "ManufacturingPackage"],
        evidence=f"{_M}:150-154 audit=NOT genuine: %PDF-1.4 header with EMPTY xref table (no byte offsets); not parseable as PDF",
        reason="DEMOTED: skeleton PDF with empty xref. Must never satisfy a pdf production requirement."),
    "forge.doc.docx": dict(state="SIMULATION_TOKEN", domain="document",
        artifact_types=["Report", "Book"],
        evidence=f"{_M}:159-162 audit=NOT genuine: emits b'PK\\x03\\x04:DOCX:'+text, no ZIP central directory (len=34)",
        reason="DEMOTED: emits magic-bytes + text, not a valid OOXML/ZIP package. Must never satisfy a docx production requirement."),
    "forge.doc.pptx": dict(state="SIMULATION_TOKEN", domain="document",
        artifact_types=["Presentation"],
        evidence=f"{_M}:165-170 audit=NOT genuine: emits b'PK\\x03\\x04:PPTX:'+text, no ZIP central directory (len=33)",
        reason="DEMOTED: emits magic-bytes + text, not a valid OOXML/ZIP package. Must never satisfy a pptx production requirement."),
    # --- graphics: svg is genuine; raster adapters are signature-only fakes ---
    "forge.graphics.svg": dict(state="ARTIFACT_PRODUCING", domain="vector",
        artifact_types=["VectorScene", "Illustration", "Diagram", "Drawing"],
        evidence=f"{_M}:175-198 audit=genuine: xml parser accepts root {{http://www.w3.org/2000/svg}}svg",
        reason="Produces valid SVG per an actual XML parser. NOTE: valid SVG generation only — SVG->raster remains a future P5 capability, not claimed here."),
    "forge.graphics.png": dict(state="SIMULATION_TOKEN", domain="raster",
        artifact_types=["RasterImage", "VectorScene", "Texture"],
        evidence=f"{_M}:202-204 audit=NOT genuine: PNG signature + text, NO IHDR chunk -> not decodable as PNG",
        reason="DEMOTED: signature-only fake PNG. Must never satisfy a png production requirement."),
    "forge.graphics.jpeg": dict(state="SIMULATION_TOKEN", domain="raster",
        artifact_types=["RasterImage", "Texture"],
        evidence=f"{_M}:213-216 audit=NOT genuine: SOI/text/EOI, no SOF marker, 35 bytes -> not a JPEG image",
        reason="DEMOTED: SOI/text/EOI fake. Must never satisfy a jpeg production requirement."),
    "forge.graphics.webp": dict(state="SIMULATION_TOKEN", domain="raster",
        artifact_types=["RasterImage"],
        evidence=f"{_M}:221-222 audit=NOT genuine: RIFF/WEBP wrapper + text, no VP8/VP8L/VP8X chunk (len=44)",
        reason="DEMOTED: container wrapper with no image data. Must never satisfy a webp production requirement."),
    # --- media: header-only fakes ---
    "forge.media.wav": dict(state="SIMULATION_TOKEN", domain="audio",
        artifact_types=["Audio"],
        evidence=f"{_M}:226-230 audit=NOT genuine: b'RIFF....WAVEfmt :'+text, no fmt/data chunks (len=49)",
        reason="DEMOTED: header text, not a WAV. Must never satisfy a wav production requirement."),
    "forge.media.mp4": dict(state="SIMULATION_TOKEN", domain="video",
        artifact_types=["Video", "MediaBundle", "Timeline", "FrameSequence"],
        evidence=f"{_M}:234-238 audit=NOT genuine: ftyp box + text, no moov box (len=66)",
        reason="DEMOTED: ftyp header only, not a playable MP4. Must never satisfy an mp4 production requirement."),
    "forge.media.webm": dict(state="SIMULATION_TOKEN", domain="video",
        artifact_types=["Video", "MediaBundle"],
        evidence=f"{_M}:240-243 audit=NOT genuine: EBML header bytes + text only (len=39)",
        reason="DEMOTED: EBML magic + text, not a WebM. Must never satisfy a webm production requirement."),
    # --- 3d: obj/stl genuine minimal; gltf/glb skeletons ---
    "forge.scene.gltf": dict(state="SIMULATION_TOKEN", domain="three_d",
        artifact_types=["Mesh", "Scene", "Animation", "Material"],
        evidence=f"{_M}:247-257 audit=NOT genuine: asset.version 2.0 but attributes.POSITION references accessor 0 with NO accessors array -> schema-invalid glTF",
        reason="DEMOTED: schema-invalid glTF skeleton (dangling accessor refs). Must never satisfy a gltf production requirement."),
    "forge.scene.glb": dict(state="SIMULATION_TOKEN", domain="three_d",
        artifact_types=["Mesh", "Scene", "Animation"],
        evidence=f"{_M}:261-265 audit=NOT genuine: glTF magic + the same schema-invalid JSON payload as gltf",
        reason="DEMOTED: magic bytes wrapping an invalid glTF skeleton. Must never satisfy a glb production requirement."),
    "forge.scene.obj": dict(state="ARTIFACT_PRODUCING", domain="three_d",
        artifact_types=["Mesh", "Scene", "Part"],
        evidence=f"{_M}:269-274 audit=genuine: valid v/f Wavefront lines (minimal single-triangle mesh)",
        reason="Produces genuine (minimal) OBJ. No independent verification or promotion gates yet."),
    "forge.scene.stl": dict(state="ARTIFACT_PRODUCING", domain="three_d",
        artifact_types=["Mesh", "Part"],
        evidence=f"{_M}:279-280 audit=genuine: valid ASCII STL solid/facet/endsolid",
        reason="Produces genuine ASCII STL. No independent verification or promotion gates yet."),
    # --- cad: step skeleton; dxf genuine minimal ---
    "forge.cad.step": dict(state="SIMULATION_TOKEN", domain="cad",
        artifact_types=["Part", "Assembly"],
        evidence=f"{_M}:284-286 audit=NOT genuine: ISO-10303-21 wrapper with 2 placeholder entities (CARTESIAN_POINT/DIRECTION) -> skeleton, not a STEP model",
        reason="DEMOTED: STEP skeleton with placeholder entities. Must never satisfy a step production requirement."),
    "forge.cad.dxf": dict(state="ARTIFACT_PRODUCING", domain="cad",
        artifact_types=["Drawing"],
        evidence=f"{_M}:290-291 audit=genuine: valid SECTION/HEADER/ENTITIES(LINE)/ENDSEC through EOF (watermark comment after EOF)",
        reason="Produces genuine minimal DXF. No independent verification or promotion gates yet."),
    # --- game engines: tokens/skeletons, no toolchains ---
    "forge.game.unreal": dict(state="SIMULATION_TOKEN", domain="game_unreal",
        artifact_types=["UnrealAsset", "UnrealLevel", "Mesh", "Scene"],
        evidence=f"{_M}:295-302 audit=NOT genuine: portable mode emits b'UNREAL-PORTABLE:<id>:<fmt>' token; declares runtimeDependencies=['unreal-engine'] which is not present",
        reason="DEMOTED: token output, no Unreal production toolchain. Must never satisfy a uasset/umap production requirement."),
    "forge.game.unity": dict(state="SIMULATION_TOKEN", domain="game_unity",
        artifact_types=["UnityAsset", "UnityScene", "Mesh", "Scene", "GamePackage"],
        evidence=f"{_M}:306-313 audit=NOT genuine: portable prefab is a minimal YAML skeleton (GameObject name only); other formats emit b'UNITY-PORTABLE:<id>:<fmt>' tokens; declares runtimeDependencies=['unity-editor'] which is not present",
        reason="DEMOTED: minimal prefab skeleton / portable tokens, no Unity production toolchain. Must never satisfy a prefab/scene production requirement."),
    "forge.blender.native": dict(state="SIMULATION_TOKEN", domain="blender",
        artifact_types=["Scene", "Mesh", "Material", "Texture", "Animation"],
        evidence=f"{_M}:317-324 audit=NOT genuine: portable blend emits b'BLENDER-PORTABLE:<id>:blend' token; declares runtimeDependencies=['blender'] which is not present",
        reason="DEMOTED: token output, no Blender production toolchain. Must never satisfy a blend production requirement."),
    # --- P4 code forge: genuine generation -> ARTIFACT_PRODUCING (mission
    # MC-GAME-PRODUCTION-001-P4-CODE-FORGE-001). Seeded at ARTIFACT_PRODUCING
    # on genuine-production evidence. P4 completion is not acceptance:
    # advancement awaits the independent verification after handoff.
    "forge.code.gamedomain": dict(state="ARTIFACT_PRODUCING", domain="code",
        artifact_types=["GameSpec"],
        evidence="src/mini_concierge/forge/codegen.py:200 (normalize_game_spec, pure/deterministic), :1447 (GameDomainAdapter) P4 audit=genuine: validates GameSpec JSON and emits canonical DomainModel JSON (sorted keys); mission tests execute the adapter and validate output structure",
        reason="Produces genuine normalized DomainModel artifacts. Seeded at ARTIFACT_PRODUCING; advancement awaits independent verification."),
    "forge.code.csharp": dict(state="ARTIFACT_PRODUCING", domain="code",
        artifact_types=["DomainModel"],
        evidence="src/mini_concierge/forge/codegen.py:751 (generate_component_source, pure/deterministic), :1490 (CSharpAdapter) P4 audit=genuine: generates complete C# source per component from the DomainModel (namespace, class/struct decl, balanced braces, no stub markers); 13/13 components generate",
        reason="Produces genuine C# source artifacts. Seeded at ARTIFACT_PRODUCING; advancement awaits independent verification."),
    "forge.code.tests": dict(state="ARTIFACT_PRODUCING", domain="code",
        artifact_types=["DomainModel"],
        evidence="src/mini_concierge/forge/codegen.py:1220 (generate_test_source, pure/deterministic), :1537 (TestsAdapter) P4 audit=genuine: generates xUnit test sources with [Fact] methods per component from the DomainModel; 13/13 components generate",
        reason="Produces genuine xUnit test artifacts. Seeded at ARTIFACT_PRODUCING; advancement awaits independent verification."),
    "forge.code.project": dict(state="ARTIFACT_PRODUCING", domain="code",
        artifact_types=["DomainModel"],
        evidence="src/mini_concierge/forge/codegen.py:1282 (assemble_project_files), :1334 (verify_dotnet_build), :1365 (verify_dotnet_test), :1571 (ProjectAdapter) P4 audit=genuine: assembles full project manifest (28 files); Verify runs a REAL dotnet build + dotnet test via subprocess and fails closed when the SDK is missing — no simulated compiles",
        reason="Produces genuine project manifests; compile/test gates are real toolchain invocations. Seeded at ARTIFACT_PRODUCING; advancement awaits independent verification."),
}

_KNOWN_STATES = {s.value for s in CapabilityState}
_LADDER = list(_CAPABILITY_STATE_ORDER)  # DECLARED..PRODUCTION, no skips upward


class CapabilityStateError(ValueError):
    """Raised when a state operation would violate the machine-enforced lifecycle."""


class CapabilityRegistry:
    """Machine-readable capability state store. State is DATA, not docs."""

    def __init__(self):
        self._records: Dict[str, CapabilityRecord] = {}

    # -- reads --
    def get(self, capability_id: str) -> Optional[CapabilityRecord]:
        return self._records.get(capability_id)

    def get_or_throw(self, capability_id: str) -> CapabilityRecord:
        rec = self._records.get(capability_id)
        if rec is None:
            raise KeyError(f"Unknown capability (fail closed): {capability_id}")
        return rec

    def list(self) -> List[CapabilityRecord]:
        return [self._records[k] for k in sorted(self._records)]

    def ids(self) -> List[str]:
        return sorted(self._records)

    def hash(self) -> str:
        return canonical_hash([{"id": r.capability_id, "state": r.state,
                               "v": r.version} for r in self.list()])

    # -- writes: every transition needs evidence; no implicit transitions --
    def seed(self, capability_id: str, adapter_id: str, version: str, domain: str,
             artifact_types: List[str], state: str, reason: str, evidence: str,
             source_file: Optional[str] = None,
             implementation_hash: Optional[str] = None) -> CapabilityRecord:
        if state not in _KNOWN_STATES:
            raise CapabilityStateError(f"refusing to seed unknown state: {state!r} (fail closed)")
        if not reason or not evidence:
            raise CapabilityStateError("seeding requires reason and evidence (no implicit classification)")
        now = int(time.time() * 1000)
        rec = CapabilityRecord(
            capability_id=capability_id, adapter_id=adapter_id, version=version,
            domain=domain, artifact_types=list(artifact_types), state=state,
            state_history=[StateTransition(previous=CapabilityState.DECLARED.value,
                                           current=state, reason=reason,
                                           evidence=evidence, timestamp=now)],
            source_file=source_file, implementation_hash=implementation_hash,
            demotion_reason=reason if state == CapabilityState.SIMULATION_TOKEN.value else None,
        )
        self._records[capability_id] = rec
        return rec

    def transition(self, capability_id: str, new_state: str, reason: str,
                   evidence: str) -> CapabilityRecord:
        """Machine-enforced promotion/demotion. Rules:
        - new_state must be a known CapabilityState (unknown -> fail closed)
        - reason and evidence are mandatory (no implicit transitions)
        - upward moves must walk the ladder one rung at a time (no skips)
        - demotion to SIMULATION_TOKEN is always allowed with reason
        - promotion to PRODUCTION additionally requires a promotion receipt
        """
        rec = self.get_or_throw(capability_id)
        if new_state not in _KNOWN_STATES:
            raise CapabilityStateError(f"unknown state {new_state!r}: fail closed")
        if not reason or not evidence:
            raise CapabilityStateError("transition requires reason and evidence")
        if new_state == rec.state:
            raise CapabilityStateError(f"{capability_id} already {new_state}: no-op transitions are not recorded")
        now = int(time.time() * 1000)
        if new_state == CapabilityState.SIMULATION_TOKEN.value:
            rec.state = new_state
            rec.demotion_reason = reason
        elif new_state == CapabilityState.PRODUCTION.value:
            if not rec.promotion_receipt:
                raise CapabilityStateError(
                    f"{capability_id}: PRODUCTION requires a promotion receipt (P11 certification)")
            rec.state = new_state
            rec.promotion_evidence = evidence
        else:
            cur_idx = _LADDER.index(rec.state) if rec.state in _LADDER else -1
            new_idx = _LADDER.index(new_state)
            if new_idx != cur_idx + 1:
                raise CapabilityStateError(
                    f"{capability_id}: {rec.state} -> {new_state} skips rungs; walk the ladder one step at a time")
            rec.state = new_state
        rec.state_history.append(StateTransition(previous=rec.state_history[-1].current,
                                                 current=new_state, reason=reason,
                                                 evidence=evidence, timestamp=now))
        return rec

    def demote(self, capability_id: str, reason: str, evidence: str) -> CapabilityRecord:
        return self.transition(capability_id, CapabilityState.SIMULATION_TOKEN.value,
                               reason=reason, evidence=evidence)


class CapabilityResolver:
    """Fail-closed capability resolution (P2). Given a requirement, returns
    ADMISSIBLE or BLOCKED. Only PRODUCTION satisfies a production requirement.
    Deterministic: pure function of registry state + requirement."""

    def __init__(self, adapter_registry, capability_registry: CapabilityRegistry):
        self._adapters = adapter_registry
        self._states = capability_registry

    def _candidates(self, req: CapabilityRequirement) -> List[Tuple[str, Optional[CapabilityRecord]]]:
        if req.adapter_id:
            adapter = self._adapters.get(req.adapter_id)
            if adapter is None:
                return []
            return [(req.adapter_id, self._states.get(req.adapter_id))]
        if not req.artifact_type or not req.format:
            return []
        out = []
        for aid in sorted(self._adapters.adapter_ids()):
            adapter = self._adapters.get(aid)
            if adapter is not None and adapter.can_handle(req.artifact_type, req.format):
                out.append((aid, self._states.get(aid)))
        return out

    def _evaluate(self, adapter_id: str, rec: Optional[CapabilityRecord],
                  req: CapabilityRequirement) -> ResolutionResult:
        if rec is None:
            return ResolutionResult(status=ResolutionStatus.BLOCKED.value,
                                    adapter_id=adapter_id, state=None,
                                    reason=f"{adapter_id} has no capability state record: fail closed",
                                    evidence="missing state record")
        if rec.state not in _KNOWN_STATES:
            return ResolutionResult(status=ResolutionStatus.BLOCKED.value,
                                    adapter_id=adapter_id, state=rec.state,
                                    reason=f"{adapter_id} has malformed state {rec.state!r}: fail closed",
                                    evidence="unknown state")
        if req.production:
            if rec.state == CapabilityState.PRODUCTION.value:
                return ResolutionResult(status=ResolutionStatus.ADMISSIBLE.value,
                                        adapter_id=adapter_id, state=rec.state,
                                        reason=f"{adapter_id} is PRODUCTION: satisfies production requirement",
                                        evidence=rec.promotion_receipt)
            detail = rec.demotion_reason or rec.state_history[-1].reason if rec.state_history else rec.state
            return ResolutionResult(status=ResolutionStatus.BLOCKED.value,
                                    adapter_id=adapter_id, state=rec.state,
                                    reason=(f"{adapter_id} is {rec.state}, not PRODUCTION: "
                                            f"blocked for production requirement ({detail})"),
                                    evidence=rec.demotion_reason)
        # non-production requirement
        if rec.state == CapabilityState.PRODUCTION.value:
            return ResolutionResult(status=ResolutionStatus.ADMISSIBLE.value,
                                    adapter_id=adapter_id, state=rec.state,
                                    reason=f"{adapter_id} is PRODUCTION",
                                    evidence=rec.promotion_receipt)
        if req.allow_simulation and rec.state == CapabilityState.SIMULATION_TOKEN.value:
            return ResolutionResult(status=ResolutionStatus.ADMISSIBLE.value,
                                    adapter_id=adapter_id, state=rec.state,
                                    reason=(f"{adapter_id} is SIMULATION_TOKEN: admissible only via "
                                            f"explicit allow_simulation (non-production use)"),
                                    evidence=rec.demotion_reason)
        return ResolutionResult(status=ResolutionStatus.BLOCKED.value,
                                adapter_id=adapter_id, state=rec.state,
                                reason=(f"{adapter_id} is {rec.state}: non-production requirement needs "
                                        f"explicit allow_simulation for SIMULATION_TOKEN, or a PRODUCTION capability"),
                                evidence=None)

    def resolve(self, req: CapabilityRequirement) -> ResolutionResult:
        if req.adapter_id and self._adapters.get(req.adapter_id) is None:
            return ResolutionResult(status=ResolutionStatus.BLOCKED.value,
                                    adapter_id=req.adapter_id, state=None,
                                    reason=f"unknown capability {req.adapter_id!r}: fail closed (no silent fallback)",
                                    evidence="unknown capability id")
        cands = self._candidates(req)
        if not cands:
            what = req.adapter_id or f"{req.artifact_type}->{req.format}"
            return ResolutionResult(status=ResolutionStatus.BLOCKED.value,
                                    adapter_id=req.adapter_id, state=None,
                                    reason=f"no adapter for {what}: fail closed (no stub substitution)",
                                    evidence="no candidate")
        results = [self._evaluate(aid, rec, req) for aid, rec in cands]
        admissible = [r for r in results if r.status == ResolutionStatus.ADMISSIBLE.value]
        if len(admissible) == 1:
            return admissible[0]
        if len(admissible) > 1:
            ids = sorted(r.adapter_id for r in admissible)
            return ResolutionResult(status=ResolutionStatus.BLOCKED.value,
                                    adapter_id=None, state=None,
                                    reason=(f"ambiguous: {len(admissible)} admissible adapters {ids} for "
                                            f"{req.artifact_type}->{req.format}: name adapter_id explicitly (no substitution)"),
                                    evidence="ambiguous resolution")
        # none admissible: report the first (deterministic order) blocked reason
        return results[0]


def apply_capability_freeze(adapter_registry) -> CapabilityRegistry:
    """Classify every registered adapter per the P0P2 audit seed. Raises if a
    registered adapter has no audit classification (fail closed: unclassified
    capabilities must not silently enter the registry)."""
    states = CapabilityRegistry()
    for aid in sorted(adapter_registry.adapter_ids()):
        adapter = adapter_registry.get(aid)
        seed = CAPABILITY_SEED.get(aid)
        if seed is None:
            raise CapabilityStateError(
                f"{aid} is registered but has no P0P2 audit classification: fail closed")
        cap = adapter.capability
        states.seed(capability_id=aid, adapter_id=aid, version=cap.version,
                    domain=seed["domain"], artifact_types=list(seed["artifact_types"]),
                    state=seed["state"], reason=seed["reason"], evidence=seed["evidence"],
                    source_file=_M,
                    implementation_hash=canonical_hash(f"{aid}-{cap.version}-{cap.schemaHash}"))
    return states
