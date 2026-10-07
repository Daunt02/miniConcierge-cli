"""Forge — Artifact Builder + Deliverable Compiler."""
from .hash_utils import stable_stringify, canonical_hash, content_hash
from .types import *
from .registry import artifact_registry, format_registry, ArtifactRegistry, FormatRegistry
from .adapter_contract import ForgeAdapter, AdapterCapabilityRegistry, validate_adapter_capability
from .adapter_contract import (  # P3 — artifact contract surface
    build_execution_context, validate_envelope, validate_envelope_linkage,
    envelope_identity_hash, describe_adapter, check_contract_conformance)
from .capability import CapabilityRegistry, CapabilityResolver, apply_capability_freeze
from .planner import ForgePlanner
from .deliverable import DeliverableCompiler
from .materializers import (
    CsvAdapter, TsvAdapter, JsonAdapter, JsonlAdapter, YamlAdapter, XmlAdapter, SqlAdapterForge,
    MarkdownAdapter, HtmlAdapter, XlsxAdapter, PdfAdapter, DocxAdapter, PptxAdapter,
    SvgAdapter, PngAdapter, JpegAdapter, WebpAdapter,
    WavAdapter, Mp4Adapter, WebmAdapter,
    GltfAdapter, GlbAdapter, ObjAdapter, StlAdapter,
    StepAdapter, DxfAdapter, UnrealAdapter, UnityAdapter, BlenderAdapter,
)
from .codegen import (  # P4 — code forge
    GameDomainAdapter, CSharpAdapter, TestsAdapter, ProjectAdapter,
)
from .hash_utils import canonical_hash as _ch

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
           "build_execution_context","validate_envelope","validate_envelope_linkage","envelope_identity_hash","describe_adapter","check_contract_conformance",
           "ArtifactEnvelope","ARTIFACT_ENVELOPE_CONTRACT_VERSION","ENVELOPE_REQUIRED_FIELDS"]
