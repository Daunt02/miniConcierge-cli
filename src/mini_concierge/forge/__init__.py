"""Forge — Artifact Builder + Deliverable Compiler."""
from .adapter_contract import (  # P3 — artifact contract surface
    AdapterCapabilityRegistry,
    ForgeAdapter,
    build_execution_context,
    check_contract_conformance,
    describe_adapter,
    envelope_identity_hash,
    validate_adapter_capability,
    validate_envelope,
    validate_envelope_linkage,
)
from .capability import CapabilityRegistry, CapabilityResolver, apply_capability_freeze
from .codegen import (  # P4 — code forge
    CSharpAdapter,
    GameDomainAdapter,
    ProjectAdapter,
    TestsAdapter,
)
from .deliverable import DeliverableCompiler
from .hash_utils import canonical_hash, content_hash, stable_stringify
from .hash_utils import canonical_hash as _ch
from .materializers import (
    BlenderAdapter,
    CsvAdapter,
    DocxAdapter,
    DxfAdapter,
    GlbAdapter,
    GltfAdapter,
    HtmlAdapter,
    JpegAdapter,
    JsonAdapter,
    JsonlAdapter,
    MarkdownAdapter,
    Mp4Adapter,
    ObjAdapter,
    PdfAdapter,
    PngAdapter,
    PptxAdapter,
    SqlAdapterForge,
    StepAdapter,
    StlAdapter,
    SvgAdapter,
    TsvAdapter,
    UnityAdapter,
    UnrealAdapter,
    WavAdapter,
    WebmAdapter,
    WebpAdapter,
    XlsxAdapter,
    XmlAdapter,
    YamlAdapter,
)
from .planner import ForgePlanner
from .registry import ArtifactRegistry, FormatRegistry, artifact_registry, format_registry
from .types import *  # noqa: F403


def create_default_forge():
    reg = AdapterCapabilityRegistry()
    adapters = [
        CsvAdapter(), TsvAdapter(), JsonAdapter(), JsonlAdapter(), YamlAdapter(), XmlAdapter(), SqlAdapterForge(),
        MarkdownAdapter(), HtmlAdapter(), XlsxAdapter(), PdfAdapter(), DocxAdapter(), PptxAdapter(),
        SvgAdapter(), PngAdapter(), JpegAdapter(), WebpAdapter(),
        WavAdapter(), Mp4Adapter(), WebmAdapter(),
        GltfAdapter(), GlbAdapter(), ObjAdapter(), StlAdapter(),
        StepAdapter(), DxfAdapter(),
        UnrealAdapter(), UnityAdapter(), BlenderAdapter(),
        GameDomainAdapter(), CSharpAdapter(), TestsAdapter(), ProjectAdapter(),  # P4 — code forge
    ]
    for a in adapters:
        reg.register(a)
    # P0/P2 capability freeze: machine-enforced state for every adapter.
    # Fail-closed: an adapter with no audit classification raises here.
    capability_states = apply_capability_freeze(reg)
    capability_resolver = CapabilityResolver(reg, capability_states)
    planner = ForgePlanner()
    compiler = DeliverableCompiler()
    def resolve_adapter(spec):
        a = reg.resolve(spec.type, spec.format)
        if not a:
            raise KeyError(f"No adapter for {spec.type} -> {spec.format}")
        return a
    def hash_all():
        return _ch({"artifacts": artifact_registry.hash(), "formats": format_registry.hash(), "adapters": reg.hash(), "capability_states": capability_states.hash()})
    return {
        "artifact_registry": artifact_registry,
        "format_registry": format_registry,
        "adapters": reg,
        "capability_states": capability_states,
        "capability_resolver": capability_resolver,
        "planner": planner,
        "compiler": compiler,
        "resolve_adapter": resolve_adapter,
        "hash": hash_all,
    }

forge = create_default_forge()
__all__ = ["forge","create_default_forge","artifact_registry","format_registry","ForgeAdapter","AdapterCapabilityRegistry","ForgePlanner","DeliverableCompiler","CapabilityRegistry","CapabilityResolver","apply_capability_freeze",
           # P3 — artifact contract surface
           "build_execution_context","validate_envelope","validate_envelope_linkage","envelope_identity_hash","describe_adapter","check_contract_conformance","validate_adapter_capability",
           "ArtifactEnvelope","ARTIFACT_ENVELOPE_CONTRACT_VERSION","ENVELOPE_REQUIRED_FIELDS",  # noqa: F405
           # hash_utils re-exports
           "canonical_hash","content_hash","stable_stringify",
           # registry re-exports
           "ArtifactRegistry","FormatRegistry"]
