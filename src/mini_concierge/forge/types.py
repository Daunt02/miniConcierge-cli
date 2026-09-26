"""Forge Canonical Artifact Model — FORGE-01"""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

class ArtifactCategory(str, Enum):
    data = "data"; document = "document"; raster = "raster"; vector = "vector"
    audio = "audio"; video = "video"; three_d = "three_d"; texture = "texture"
    cad = "cad"; game_unreal = "game_unreal"; game_unity = "game_unity"
    blender = "blender"; web = "web"; software = "software"; knowledge = "knowledge"; miniconcierge = "miniconcierge"

class ArtifactType(str, Enum):
    Dataset="Dataset"; Table="Table"; Database="Database"; Graph="Graph"; VectorDataset="VectorDataset"
    Report="Report"; Book="Book"; Presentation="Presentation"; Spreadsheet="Spreadsheet"; WebDocument="WebDocument"
    VectorScene="VectorScene"; RasterImage="RasterImage"; Illustration="Illustration"; Diagram="Diagram"
    Audio="Audio"; Video="Video"; Timeline="Timeline"; FrameSequence="FrameSequence"; Subtitle="Subtitle"; MediaBundle="MediaBundle"
    Mesh="Mesh"; Material="Material"; Texture="Texture"; Scene="Scene"; Animation="Animation"; Camera="Camera"; Light="Light"
    Part="Part"; Assembly="Assembly"; Drawing="Drawing"; BOM="BOM"; ManufacturingPackage="ManufacturingPackage"; CutList="CutList"
    UnrealAsset="UnrealAsset"; UnrealLevel="UnrealLevel"; UnityAsset="UnityAsset"; UnityScene="UnityScene"; GamePackage="GamePackage"
    SourceTree="SourceTree"; Package="Package"; Container="Container"; SDK="SDK"; Plugin="Plugin"; DeploymentBundle="DeploymentBundle"
    KnowledgeGraph="KnowledgeGraph"; Ontology="Ontology"; HDCState="HDCState"; ALPIR="ALPIR"; DAG="DAG"; ExecutionPlan="ExecutionPlan"
    IntakeV2="IntakeV2"; DIGESTCAPSULE="DIGESTCAPSULE"; TUBz="TUBz"; EvidenceBundle="EvidenceBundle"; Receipt="Receipt"; ReplayPackage="ReplayPackage"; VerificationPackage="VerificationPackage"
    GenericArtifact="GenericArtifact"

class ArtifactFormat(str, Enum):
    txt="txt"; md="md"; rst="rst"; html="html"; xml="xml"; yaml="yaml"; json="json"; jsonl="jsonl"; toml="toml"; ini="ini"; env="env"; csv="csv"; tsv="tsv"; ndjson="ndjson"; sql="sql"; sqlite="sqlite"; parquet="parquet"; arrow="arrow"; avro="avro"; orc="orc"
    pdf="pdf"; docx="docx"; odt="odt"; rtf="rtf"; epub="epub"; mobi="mobi"; pptx="pptx"; odp="odp"; xlsx="xlsx"; ods="ods"
    png="png"; jpeg="jpeg"; jpg="jpg"; webp="webp"; tiff="tiff"; bmp="bmp"; gif="gif"; avif="avif"; heic="heic"
    svg="svg"; eps="eps"; ai="ai"; dxf="dxf"; dwg="dwg"
    wav="wav"; aiff="aiff"; flac="flac"; mp3="mp3"; aac="aac"; m4a="m4a"; ogg="ogg"; opus="opus"; midi="midi"
    mp4="mp4"; m4v="m4v"; mov="mov"; mkv="mkv"; webm="webm"; avi="avi"; mpeg="mpeg"; mpg="mpg"; ts="ts"; mxf="mxf"
    obj="obj"; fbx="fbx"; gltf="gltf"; glb="glb"; stl="stl"; ply="ply"; off="off"; dae="dae"; abc="abc"; usd="usd"; usda="usda"; usdc="usdc"; usdz="usdz"; c3mf="3mf"; step="step"; stp="stp"; iges="iges"; igs="igs"; brep="brep"
    exr="exr"; hdr="hdr"; tga="tga"; dds="dds"; ktx2="ktx2"
    uasset="uasset"; umap="umap"; prefab="prefab"; unitypackage="unitypackage"; blend="blend"; mat="mat"; asset="asset"; scene="scene"
    css="css"; js="js"; typescript="ts"
    docker="docker"; oci="oci"; helm="helm"; terraform="terraform"; openapi="openapi"
    jsonld="jsonld"; ttl="ttl"; nt="nt"
    tubz="tubz"; receipt="receipt"; manifest="manifest"

class VerificationStatus(str, Enum):
    passed="passed"; failed="failed"; skipped="skipped"; pending="pending"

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
    artifact_types: List[str] = field(default_factory=list)
    state: str = CapabilityState.DECLARED.value
    state_history: List[StateTransition] = field(default_factory=list)
    implementation_hash: Optional[str] = None   # hash of adapter source
    source_file: Optional[str] = None
    verification_required: List[str] = field(default_factory=list)
    verification_completed: List[str] = field(default_factory=list)
    reproducibility_policy: Optional[str] = None
    reproducibility_status: Optional[str] = None
    promotion_evidence: Optional[str] = None
    promotion_receipt: Optional[str] = None
    demotion_reason: Optional[str] = None
    demotion_receipt: Optional[str] = None

    def is_production_eligible(self) -> bool:
        return self.state == CapabilityState.PRODUCTION.value

@dataclass(frozen=True)
class CapabilityRequirement:
    """What a caller needs. production=True is fail-closed: only a
    PRODUCTION-state capability returns ADMISSIBLE."""
    adapter_id: Optional[str] = None
    artifact_type: Optional[str] = None
    format: Optional[str] = None
    production: bool = True
    allow_simulation: bool = False   # explicit opt-in to SIMULATION_TOKEN

@dataclass(frozen=True)
class ResolutionResult:
    status: str                   # ADMISSIBLE | BLOCKED
    adapter_id: Optional[str]
    state: Optional[str]
    reason: str
    evidence: Optional[str] = None

class BuildStage(str, Enum):
    intake="intake"; spec="spec"; plan="plan"; govern="govern"; prepare="prepare"; build="build"; materialize="materialize"; verify="verify"; package="package"; receipt="receipt"; seal="seal"

class ExecutionMode(str, Enum):
    native="native"; portable="portable"; headless="headless"; sandboxed="sandboxed"

class DeterminismLevel(str, Enum):
    deterministic="deterministic"; deterministic_with_pinning="deterministic_with_pinning"; nondeterministic="nondeterministic"

class CostClass(str, Enum):
    trivial="trivial"; low="low"; medium="medium"; high="high"; enterprise="enterprise"

@dataclass(frozen=True)
class ArtifactSource:
    kind: str
    uri: Optional[str] = None
    artifactId: Optional[str] = None
    inlineData: Any = None
    hash: Optional[str] = None

@dataclass(frozen=True)
class ArtifactTarget:
    format: str
    path: Optional[str] = None
    adapterId: Optional[str] = None
    runtime: Optional[str] = None

@dataclass(frozen=True)
class ArtifactDependency:
    artifactId: str
    type: str
    format: Optional[str] = None
    optional: bool = False
    hash: Optional[str] = None

@dataclass(frozen=True)
class ArtifactSpec:
    id: str
    type: str
    category: str
    format: str
    version: str
    source: ArtifactSource
    target: ArtifactTarget
    dependencies: List[ArtifactDependency] = field(default_factory=list)
    config: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    createdAt: int = 0

@dataclass
class ArtifactBuildPlan:
    planId: str; artifactSpec: ArtifactSpec; adapterId: str; adapterVersion: str; schemaHash: str
    stages: List[str]; dependencies: List[str]; deterministic: bool; estimatedCost: str; createdAt: int

@dataclass
class ArtifactManifest:
    manifestId: str; artifactId: str; type: str; format: str; version: str
    inputHash: str; outputHash: str; configHash: str; adapterId: str; adapterVersion: str; schemaHash: str
    dependencies: List[ArtifactDependency]; provenance: Dict[str, Any]; createdAt: int

@dataclass
class DeliverableSpec:
    deliverableId: str; name: str; artifacts: List[ArtifactSpec]; permissions: List[str] = field(default_factory=list)
    description: Optional[str] = None; createdAt: int = 0

@dataclass
class DeliverableManifest:
    deliverableId: str; artifactIds: List[str]; adapterIds: List[str]
    adapterVersions: Dict[str, str]; schemaHashes: Dict[str, str]
    inputHashes: Dict[str, str]; outputHashes: Dict[str, str]
    dependencies: Dict[str, List[str]]; permissions: List[str]
    buildGraph: Dict[str, List[str]]; verificationResults: Dict[str, Any]; receiptIds: List[str]
    createdAt: int; sealed: bool; tubzPath: Optional[str] = None
    sentinelDecision: Optional[str] = "approved"

@dataclass
class VerificationCheck:
    name: str; status: str; message: Optional[str] = None; expected: Optional[str] = None; actual: Optional[str] = None

@dataclass
class ArtifactVerification:
    artifactId: str; status: str; checks: List[VerificationCheck]; outputHash: str; verifiedAt: int; verifierVersion: str

@dataclass
class ArtifactProvenance:
    sourceHash: str; buildPlanId: str; parentArtifacts: List[str]; toolVersions: Dict[str, str]; permissions: List[str]; sentinelDecision: Optional[str] = "approved"

@dataclass
class ArtifactReceipt:
    receiptId: str; artifactId: str; adapterId: str; adapterVersion: str; schemaHash: str
    inputHash: str; outputHash: str; configHash: str; verificationStatus: str
    provenance: Dict[str, Any]; lineage: List[str]; timestamp: int; signature: str
    deliverableId: Optional[str] = None

@dataclass
class AdapterCapability:
    adapterId: str; version: str; schemaHash: str
    inputArtifacts: List[str]; outputArtifacts: List[str]; supportedFormats: List[str]
    dependencies: List[str]; runtimeDependencies: List[str]; platformConstraints: List[str]
    determinism: str; permissions: List[str]; costClass: str; executionModes: List[str]
    capabilities: List[str] = field(default_factory=list)
    sandboxRequirements: Optional[str] = None

@dataclass
class ArtifactTypeRegistration:
    type: str; category: str; supportedFormats: List[str]; defaultFormat: str
    verificationStrategy: str; receiptStrategy: str; description: str
    requiredAdapter: Optional[str] = None

class ForgeError(Exception):
    def __init__(self, message: str, code: str, artifact_id: Optional[str] = None):
        super().__init__(message); self.code = code; self.artifact_id = artifact_id

class UnsupportedCombinationError(ForgeError):
    def __init__(self, t: str, fmt: str):
        super().__init__(f"Unsupported artifact/format combination: {t} -> {fmt}", "UNSUPPORTED_COMBINATION")
