"""Forge Canonical Artifact Model — FORGE-01"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ArtifactCategory(str, Enum):
    data = "data"
    document = "document"
    raster = "raster"
    vector = "vector"
    audio = "audio"
    video = "video"
    three_d = "three_d"
    texture = "texture"
    cad = "cad"
    game_unreal = "game_unreal"
    game_unity = "game_unity"
    blender = "blender"
    web = "web"
    software = "software"
    knowledge = "knowledge"
    miniconcierge = "miniconcierge"

class ArtifactType(str, Enum):
    Dataset="Dataset"
    Table="Table"
    Database="Database"
    Graph="Graph"
    VectorDataset="VectorDataset"
    Report="Report"
    Book="Book"
    Presentation="Presentation"
    Spreadsheet="Spreadsheet"
    WebDocument="WebDocument"
    VectorScene="VectorScene"
    RasterImage="RasterImage"
    Illustration="Illustration"
    Diagram="Diagram"
    Audio="Audio"
    Video="Video"
    Timeline="Timeline"
    FrameSequence="FrameSequence"
    Subtitle="Subtitle"
    MediaBundle="MediaBundle"
    Mesh="Mesh"
    Material="Material"
    Texture="Texture"
    Scene="Scene"
    Animation="Animation"
    Camera="Camera"
    Light="Light"
    Part="Part"
    Assembly="Assembly"
    Drawing="Drawing"
    BOM="BOM"
    ManufacturingPackage="ManufacturingPackage"
    CutList="CutList"
    UnrealAsset="UnrealAsset"
    UnrealLevel="UnrealLevel"
    UnityAsset="UnityAsset"
    UnityScene="UnityScene"
    GamePackage="GamePackage"
    SourceTree="SourceTree"
    Package="Package"
    Container="Container"
    SDK="SDK"
    Plugin="Plugin"
    DeploymentBundle="DeploymentBundle"
    KnowledgeGraph="KnowledgeGraph"
    Ontology="Ontology"
    HDCState="HDCState"
    ALPIR="ALPIR"
    DAG="DAG"
    ExecutionPlan="ExecutionPlan"
    IntakeV2="IntakeV2"
    DIGESTCAPSULE="DIGESTCAPSULE"
    TUBz="TUBz"
    EvidenceBundle="EvidenceBundle"
    Receipt="Receipt"
    ReplayPackage="ReplayPackage"
    VerificationPackage="VerificationPackage"
    GenericArtifact="GenericArtifact"

class ArtifactFormat(str, Enum):
    txt="txt"
    md="md"
    rst="rst"
    html="html"
    xml="xml"
    yaml="yaml"
    json="json"
    jsonl="jsonl"
    toml="toml"
    ini="ini"
    env="env"
    csv="csv"
    tsv="tsv"
    ndjson="ndjson"
    sql="sql"
    sqlite="sqlite"
    parquet="parquet"
    arrow="arrow"
    avro="avro"
    orc="orc"
    pdf="pdf"
    docx="docx"
    odt="odt"
    rtf="rtf"
    epub="epub"
    mobi="mobi"
    pptx="pptx"
    odp="odp"
    xlsx="xlsx"
    ods="ods"
    png="png"
    jpeg="jpeg"
    jpg="jpg"
    webp="webp"
    tiff="tiff"
    bmp="bmp"
    gif="gif"
    avif="avif"
    heic="heic"
    svg="svg"
    eps="eps"
    ai="ai"
    dxf="dxf"
    dwg="dwg"
    wav="wav"
    aiff="aiff"
    flac="flac"
    mp3="mp3"
    aac="aac"
    m4a="m4a"
    ogg="ogg"
    opus="opus"
    midi="midi"
    mp4="mp4"
    m4v="m4v"
    mov="mov"
    mkv="mkv"
    webm="webm"
    avi="avi"
    mpeg="mpeg"
    mpg="mpg"
    ts="ts"
    mxf="mxf"
    obj="obj"
    fbx="fbx"
    gltf="gltf"
    glb="glb"
    stl="stl"
    ply="ply"
    off="off"
    dae="dae"
    abc="abc"
    usd="usd"
    usda="usda"
    usdc="usdc"
    usdz="usdz"
    c3mf="3mf"
    step="step"
    stp="stp"
    iges="iges"
    igs="igs"
    brep="brep"
    exr="exr"
    hdr="hdr"
    tga="tga"
    dds="dds"
    ktx2="ktx2"
    uasset="uasset"
    umap="umap"
    prefab="prefab"
    unitypackage="unitypackage"
    blend="blend"
    mat="mat"
    asset="asset"
    scene="scene"
    css="css"
    js="js"
    typescript="ts"
    docker="docker"
    oci="oci"
    helm="helm"
    terraform="terraform"
    openapi="openapi"
    jsonld="jsonld"
    ttl="ttl"
    nt="nt"
    tubz="tubz"
    receipt="receipt"
    manifest="manifest"

class VerificationStatus(str, Enum):
    passed="passed"
    failed="failed"
    skipped="skipped"
    pending="pending"

class CapabilityState(str, Enum):
    """Canonical capability lifecycle — MC-GAME-PRODUCTION-001 P0/P2.

    A registry entry's state is DATA, not documentation. Only PRODUCTION
    satisfies a production requirement. SIMULATION_TOKEN is an explicit
    demotion: the adapter emits placeholders/tokens/skeletons, never
    production artifacts.
    """
    DECLARED = "DECLARED"
    SCAFFOLDED = "SCAFFOLDED"
    IMPLEMENTED = "IMPLEMENTED"
    ARTIFACT_PRODUCING = "ARTIFACT_PRODUCING"
    VERIFIED = "VERIFIED"
    REPRODUCIBLE = "REPRODUCIBLE"
    PRODUCTION = "PRODUCTION"
    SIMULATION_TOKEN = "SIMULATION_TOKEN"

# States that are terminal-without-evidence: a transition INTO any of these
# from SIMULATION_TOKEN, or INTO PRODUCTION from anything, requires evidence.
_CAPABILITY_STATE_ORDER = (
    "DECLARED", "SCAFFOLDED", "IMPLEMENTED", "ARTIFACT_PRODUCING",
    "VERIFIED", "REPRODUCIBLE", "PRODUCTION",
)

class ResolutionStatus(str, Enum):
    ADMISSIBLE = "ADMISSIBLE"
    BLOCKED = "BLOCKED"

@dataclass(frozen=True)
class StateTransition:
    """One machine-recorded capability state change. Evidence is mandatory:
    no implicit transitions are allowed."""
    previous: str
    current: str
    reason: str
    evidence: str
    timestamp: int = 0

@dataclass
class CapabilityRecord:
    """Machine-readable capability state for one adapter capability."""
    capability_id: str            # adapterId, e.g. forge.graphics.png
    adapter_id: str
    version: str
    domain: str                   # e.g. raster, game_unity
    artifact_types: list[str] = field(default_factory=list)
    state: str = CapabilityState.DECLARED.value
    state_history: list[StateTransition] = field(default_factory=list)
    implementation_hash: str | None = None   # hash of adapter source
    source_file: str | None = None
    verification_required: list[str] = field(default_factory=list)
    verification_completed: list[str] = field(default_factory=list)
    reproducibility_policy: str | None = None
    reproducibility_status: str | None = None
    promotion_evidence: str | None = None
    promotion_receipt: str | None = None
    demotion_reason: str | None = None
    demotion_receipt: str | None = None

    def is_production_eligible(self) -> bool:
        return self.state == CapabilityState.PRODUCTION.value

@dataclass(frozen=True)
class CapabilityRequirement:
    """What a caller needs. production=True is fail-closed: only a
    PRODUCTION-state capability returns ADMISSIBLE."""
    adapter_id: str | None = None
    artifact_type: str | None = None
    format: str | None = None
    production: bool = True
    allow_simulation: bool = False   # explicit opt-in to SIMULATION_TOKEN

@dataclass(frozen=True)
class ResolutionResult:
    status: str                   # ADMISSIBLE | BLOCKED
    adapter_id: str | None
    state: str | None
    reason: str
    evidence: str | None = None

class BuildStage(str, Enum):
    intake="intake"
    spec="spec"
    plan="plan"
    govern="govern"
    prepare="prepare"
    build="build"
    materialize="materialize"
    verify="verify"
    package="package"
    receipt="receipt"
    seal="seal"

class ExecutionMode(str, Enum):
    native="native"
    portable="portable"
    headless="headless"
    sandboxed="sandboxed"

class DeterminismLevel(str, Enum):
    deterministic="deterministic"
    deterministic_with_pinning="deterministic_with_pinning"
    nondeterministic="nondeterministic"

class CostClass(str, Enum):
    trivial="trivial"
    low="low"
    medium="medium"
    high="high"
    enterprise="enterprise"

@dataclass(frozen=True)
class ArtifactSource:
    kind: str
    uri: str | None = None
    artifactId: str | None = None
    inlineData: Any = None
    hash: str | None = None

@dataclass(frozen=True)
class ArtifactTarget:
    format: str
    path: str | None = None
    adapterId: str | None = None
    runtime: str | None = None

@dataclass(frozen=True)
class ArtifactDependency:
    artifactId: str
    type: str
    format: str | None = None
    optional: bool = False
    hash: str | None = None

@dataclass(frozen=True)
class ArtifactSpec:
    id: str
    type: str
    category: str
    format: str
    version: str
    source: ArtifactSource
    target: ArtifactTarget
    dependencies: list[ArtifactDependency] = field(default_factory=list)
    config: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    createdAt: int = 0
    # P3 — mission linkage. Fail-closed defaults: None is never a valid
    # mission/node; ForgeAdapter.execute() raises ENVELOPE_INCOMPLETE when
    # either is missing rather than sealing an unlinked artifact.
    mission_id: str | None = None
    node_id: str | None = None

@dataclass
class ArtifactBuildPlan:
    planId: str
    artifactSpec: ArtifactSpec
    adapterId: str
    adapterVersion: str
    schemaHash: str
    stages: list[str]
    dependencies: list[str]
    deterministic: bool
    estimatedCost: str
    createdAt: int

@dataclass
class ArtifactManifest:
    manifestId: str
    artifactId: str
    type: str
    format: str
    version: str
    inputHash: str
    outputHash: str
    configHash: str
    adapterId: str
    adapterVersion: str
    schemaHash: str
    dependencies: list[ArtifactDependency]
    provenance: dict[str, Any]
    createdAt: int
    # P3 — envelope linkage. Required (no defaults): a manifest without
    # mission/node linkage or without a verification-receipt reference
    # cannot be constructed, let alone sealed.
    mission_id: str
    node_id: str
    verification_receipt_id: str
    verification_receipt_hash: str
    capability_state: str
    production_pathway: bool

@dataclass
class DeliverableSpec:
    deliverableId: str
    name: str
    artifacts: list[ArtifactSpec]
    permissions: list[str] = field(default_factory=list)
    description: str | None = None
    createdAt: int = 0

@dataclass
class DeliverableManifest:
    deliverableId: str
    artifactIds: list[str]
    adapterIds: list[str]
    adapterVersions: dict[str, str]
    schemaHashes: dict[str, str]
    inputHashes: dict[str, str]
    outputHashes: dict[str, str]
    dependencies: dict[str, list[str]]
    permissions: list[str]
    buildGraph: dict[str, list[str]]
    verificationResults: dict[str, Any]
    receiptIds: list[str]
    createdAt: int
    sealed: bool
    tubzPath: str | None = None
    sentinelDecision: str | None = "approved"

@dataclass
class VerificationCheck:
    name: str
    status: str
    message: str | None = None
    expected: str | None = None
    actual: str | None = None

@dataclass
class ArtifactVerification:
    artifactId: str
    status: str
    checks: list[VerificationCheck]
    outputHash: str
    verifiedAt: int
    verifierVersion: str

@dataclass
class ArtifactProvenance:
    sourceHash: str
    buildPlanId: str
    parentArtifacts: list[str]
    toolVersions: dict[str, str]
    permissions: list[str]
    sentinelDecision: str | None = "approved"

@dataclass
class ArtifactReceipt:
    receiptId: str
    artifactId: str
    adapterId: str
    adapterVersion: str
    schemaHash: str
    inputHash: str
    outputHash: str
    configHash: str
    verificationStatus: str
    provenance: dict[str, Any]
    lineage: list[str]
    timestamp: int
    signature: str
    # P3 — mission linkage + artifact back-link. Required (no defaults):
    # a receipt that cannot say which mission/node it belongs to cannot
    # participate in envelope linkage validation.
    mission_id: str
    node_id: str
    deliverableId: str | None = None

@dataclass
class AdapterCapability:
    adapterId: str
    version: str
    schemaHash: str
    inputArtifacts: list[str]
    outputArtifacts: list[str]
    supportedFormats: list[str]
    dependencies: list[str]
    runtimeDependencies: list[str]
    platformConstraints: list[str]
    determinism: str
    permissions: list[str]
    costClass: str
    executionModes: list[str]
    capabilities: list[str] = field(default_factory=list)
    sandboxRequirements: str | None = None

# P3 — canonical artifact envelope contract version. The envelope schema is
# versioned so future phases can evolve it without silent incompatibility.
ARTIFACT_ENVELOPE_CONTRACT_VERSION = "3.0.0"

# The 11 blueprint-required envelope fields, in canonical order.
ENVELOPE_REQUIRED_FIELDS = (
    "artifact_id", "mission_id", "node_id",
    "adapter_id", "adapter_version",
    "input_hashes", "output_hash",
    "schema", "provenance", "timestamp",
    "verification_receipt",
)

# P3 extensions required by the fail-closed production boundary. These are
# part of the machine-validated envelope alongside the 11 canonical fields.
ENVELOPE_EXTENSION_FIELDS = (
    "capability_state",     # the adapter's P0/P2 CapabilityState at execution time
    "production_pathway",   # True only when executed outside an explicit simulation context
                            # AND verification passed. This is NOT P11 certification:
                            # certification is read from capability_state == "PRODUCTION".
)

@dataclass(frozen=True)
class ArtifactEnvelope:
    """Canonical production artifact envelope (P3 — MC-GAME-PRODUCTION-001).

    The single sealed unit every ForgeAdapter.execute() must produce. The
    envelope validator (validate_envelope, in adapter_contract.py) is the
    choke point: any execute() that cannot produce a complete envelope
    raises instead of returning a partial artifact.

    Field semantics:
    - input_hashes: complete named set {"source", "config", "dependencies"}.
    - schema: {"contract", "contract_version", "adapter_schema_hash"}.
    - provenance: mandatory, complete (includes mission_id, node_id,
      capability_state, build plan, parent artifacts, tool versions).
    - timestamp: recorded wall-clock ms. Recorded but NEVER hashed into
      artifact identity (see envelope_identity_hash).
    - verification_receipt: {"receipt_id", "receipt_hash", "verification_status"}.
    - capability_state: P0/P2 state string (e.g. "ARTIFACT_PRODUCING",
      "SIMULATION_TOKEN"). Honest marking — never inferred.
    - production_pathway: True only for non-simulation execution with
      verification passed. Does NOT imply PRODUCTION certification.
    """
    artifact_id: str
    mission_id: str
    node_id: str
    adapter_id: str
    adapter_version: str
    input_hashes: dict[str, str]
    output_hash: str
    schema: dict[str, str]
    provenance: dict[str, Any]
    timestamp: int
    verification_receipt: dict[str, str]
    capability_state: str
    production_pathway: bool

@dataclass
class ArtifactTypeRegistration:
    type: str
    category: str
    supportedFormats: list[str]
    defaultFormat: str
    verificationStrategy: str
    receiptStrategy: str
    description: str
    requiredAdapter: str | None = None

class ForgeError(Exception):
    def __init__(self, message: str, code: str, artifact_id: str | None = None):
        super().__init__(message)
        self.code = code
        self.artifact_id = artifact_id

class UnsupportedCombinationError(ForgeError):
    def __init__(self, t: str, fmt: str):
        super().__init__(f"Unsupported artifact/format combination: {t} -> {fmt}", "UNSUPPORTED_COMBINATION")
