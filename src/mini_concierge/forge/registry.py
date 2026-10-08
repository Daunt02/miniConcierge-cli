"""Artifact & Format registries."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .hash_utils import canonical_hash
from .types import ArtifactTypeRegistration, UnsupportedCombinationError

ARTIFACT_REGISTRATIONS: list[ArtifactTypeRegistration] = [
    ArtifactTypeRegistration(type="Dataset", category="data", supportedFormats=["csv","tsv","json","jsonl","yaml","xml","parquet","sqlite","sql"], defaultFormat="json", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="Dataset"),
    ArtifactTypeRegistration(type="Table", category="data", supportedFormats=["csv","tsv","json","xlsx","parquet","sqlite"], defaultFormat="csv", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="Table"),
    ArtifactTypeRegistration(type="Database", category="data", supportedFormats=["sqlite","sql","parquet"], defaultFormat="sqlite", verificationStrategy="integrity-check", receiptStrategy="hash-lineage", description="Database"),
    ArtifactTypeRegistration(type="Graph", category="knowledge", supportedFormats=["json","jsonld","ttl","nt","xml"], defaultFormat="jsonld", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="Graph"),
    ArtifactTypeRegistration(type="VectorDataset", category="data", supportedFormats=["json","parquet","arrow"], defaultFormat="parquet", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="Vector dataset"),
    ArtifactTypeRegistration(type="Report", category="document", supportedFormats=["pdf","docx","html","md"], defaultFormat="pdf", verificationStrategy="structure+hash", receiptStrategy="hash-lineage", description="Report"),
    ArtifactTypeRegistration(type="Book", category="document", supportedFormats=["pdf","epub","docx","html"], defaultFormat="pdf", verificationStrategy="structure+hash", receiptStrategy="hash-lineage", description="Book"),
    ArtifactTypeRegistration(type="Presentation", category="document", supportedFormats=["pptx","pdf","html"], defaultFormat="pptx", verificationStrategy="structure+hash", receiptStrategy="hash-lineage", description="Presentation"),
    ArtifactTypeRegistration(type="Spreadsheet", category="document", supportedFormats=["xlsx","csv","ods","tsv"], defaultFormat="xlsx", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="Spreadsheet"),
    ArtifactTypeRegistration(type="WebDocument", category="web", supportedFormats=["html","md","json"], defaultFormat="html", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="WebDocument"),
    ArtifactTypeRegistration(type="VectorScene", category="vector", supportedFormats=["svg","pdf","eps","dxf"], defaultFormat="svg", verificationStrategy="svg-validator", receiptStrategy="hash-lineage", description="Vector scene"),
    ArtifactTypeRegistration(type="RasterImage", category="raster", supportedFormats=["png","jpeg","jpg","webp","tiff","bmp","gif","avif"], defaultFormat="png", verificationStrategy="raster-validator", receiptStrategy="hash-lineage", description="Raster"),
    ArtifactTypeRegistration(type="Illustration", category="vector", supportedFormats=["svg","png","pdf"], defaultFormat="svg", verificationStrategy="svg-validator", receiptStrategy="hash-lineage", description="Illustration"),
    ArtifactTypeRegistration(type="Diagram", category="vector", supportedFormats=["svg","png","pdf"], defaultFormat="svg", verificationStrategy="svg-validator", receiptStrategy="hash-lineage", description="Diagram"),
    ArtifactTypeRegistration(type="Audio", category="audio", supportedFormats=["wav","flac","mp3","aac","m4a","ogg","opus"], defaultFormat="wav", verificationStrategy="media-metadata", receiptStrategy="hash-lineage", description="Audio"),
    ArtifactTypeRegistration(type="Video", category="video", supportedFormats=["mp4","mpeg","mpg","mov","mkv","webm","m4v"], defaultFormat="mp4", verificationStrategy="media-metadata", receiptStrategy="hash-lineage", description="Video"),
    ArtifactTypeRegistration(type="Timeline", category="video", supportedFormats=["json","mp4","webm"], defaultFormat="json", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="Timeline"),
    ArtifactTypeRegistration(type="FrameSequence", category="video", supportedFormats=["png","jpeg","mp4","webm"], defaultFormat="png", verificationStrategy="frame-count", receiptStrategy="hash-lineage", description="FrameSeq"),
    ArtifactTypeRegistration(type="Subtitle", category="video", supportedFormats=["txt","json","xml"], defaultFormat="txt", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="Subtitle"),
    ArtifactTypeRegistration(type="MediaBundle", category="video", supportedFormats=["mp4","mkv","webm"], defaultFormat="mp4", verificationStrategy="media-metadata", receiptStrategy="hash-lineage", description="MediaBundle"),
    ArtifactTypeRegistration(type="Mesh", category="three_d", supportedFormats=["obj","fbx","gltf","glb","stl","ply","usd","usda","usdc","usdz"], defaultFormat="glb", verificationStrategy="mesh-structure", receiptStrategy="hash-lineage", description="Mesh"),
    ArtifactTypeRegistration(type="Material", category="texture", supportedFormats=["json","png","exr","hdr"], defaultFormat="json", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="Material"),
    ArtifactTypeRegistration(type="Texture", category="texture", supportedFormats=["png","jpg","jpeg","exr","hdr","tga","dds","ktx2","webp"], defaultFormat="png", verificationStrategy="raster-validator", receiptStrategy="hash-lineage", description="Texture"),
    ArtifactTypeRegistration(type="Scene", category="three_d", supportedFormats=["gltf","glb","usd","usda","usdc","usdz","fbx","obj","blend"], defaultFormat="glb", verificationStrategy="scene-structure", receiptStrategy="hash-lineage", description="Scene"),
    ArtifactTypeRegistration(type="Animation", category="three_d", supportedFormats=["fbx","gltf","glb","usd","abc"], defaultFormat="glb", verificationStrategy="scene-structure", receiptStrategy="hash-lineage", description="Animation"),
    ArtifactTypeRegistration(type="Camera", category="three_d", supportedFormats=["json","gltf","glb"], defaultFormat="json", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="Camera"),
    ArtifactTypeRegistration(type="Light", category="three_d", supportedFormats=["json","gltf","glb"], defaultFormat="json", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="Light"),
    ArtifactTypeRegistration(type="Part", category="cad", supportedFormats=["step","stp","iges","igs","stl","3mf","obj","brep"], defaultFormat="step", verificationStrategy="cad-structure", receiptStrategy="hash-lineage", description="Part"),
    ArtifactTypeRegistration(type="Assembly", category="cad", supportedFormats=["step","stp","iges","stl","3mf"], defaultFormat="step", verificationStrategy="cad-structure", receiptStrategy="hash-lineage", description="Assembly"),
    ArtifactTypeRegistration(type="Drawing", category="cad", supportedFormats=["dxf","dwg","svg","pdf"], defaultFormat="dxf", verificationStrategy="structure+hash", receiptStrategy="hash-lineage", description="Drawing"),
    ArtifactTypeRegistration(type="BOM", category="cad", supportedFormats=["json","csv","xlsx","pdf"], defaultFormat="json", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="BOM"),
    ArtifactTypeRegistration(type="ManufacturingPackage", category="cad", supportedFormats=["pdf","json","tubz"], defaultFormat="tubz", verificationStrategy="package-verify", receiptStrategy="hash-lineage", description="ManufacturingPackage"),
    ArtifactTypeRegistration(type="CutList", category="cad", supportedFormats=["json","csv","xlsx"], defaultFormat="json", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="CutList"),
    ArtifactTypeRegistration(type="UnrealAsset", category="game_unreal", supportedFormats=["uasset","fbx","gltf","glb","png","exr"], defaultFormat="uasset", verificationStrategy="engine-manifest", receiptStrategy="hash-lineage", description="UnrealAsset"),
    ArtifactTypeRegistration(type="UnrealLevel", category="game_unreal", supportedFormats=["umap","fbx","gltf","glb"], defaultFormat="umap", verificationStrategy="engine-manifest", receiptStrategy="hash-lineage", description="UnrealLevel"),
    ArtifactTypeRegistration(type="UnityAsset", category="game_unity", supportedFormats=["prefab","fbx","gltf","glb","png","mat"], defaultFormat="prefab", verificationStrategy="engine-manifest", receiptStrategy="hash-lineage", description="UnityAsset"),
    ArtifactTypeRegistration(type="UnityScene", category="game_unity", supportedFormats=["scene","fbx","gltf","glb"], defaultFormat="scene", verificationStrategy="engine-manifest", receiptStrategy="hash-lineage", description="UnityScene"),
    ArtifactTypeRegistration(type="GamePackage", category="software", supportedFormats=["unitypackage","tubz","json"], defaultFormat="unitypackage", verificationStrategy="package-verify", receiptStrategy="hash-lineage", description="GamePackage"),
    ArtifactTypeRegistration(type="SourceTree", category="software", supportedFormats=["json","tubz"], defaultFormat="tubz", verificationStrategy="hash", receiptStrategy="hash-lineage", description="SourceTree"),
    ArtifactTypeRegistration(type="Package", category="software", supportedFormats=["json","tubz"], defaultFormat="tubz", verificationStrategy="hash", receiptStrategy="hash-lineage", description="Package"),
    ArtifactTypeRegistration(type="GameSpec", category="software", supportedFormats=["json"], defaultFormat="json", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="Engine-neutral game specification (P4)"),
    ArtifactTypeRegistration(type="DomainModel", category="software", supportedFormats=["json"], defaultFormat="json", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="Normalized game domain model (P4)"),
    ArtifactTypeRegistration(type="CSharpSource", category="software", supportedFormats=["cs"], defaultFormat="cs", verificationStrategy="dotnet-build", receiptStrategy="hash-lineage", description="C# source file (P4)"),
    ArtifactTypeRegistration(type="TestSuite", category="software", supportedFormats=["cs"], defaultFormat="cs", verificationStrategy="dotnet-test", receiptStrategy="hash-lineage", description="Generated unit test source (P4)"),
    ArtifactTypeRegistration(type="CodeProject", category="software", supportedFormats=["json"], defaultFormat="json", verificationStrategy="dotnet-build", receiptStrategy="hash-lineage", description="Code project manifest (P4)"),
    ArtifactTypeRegistration(type="Container", category="software", supportedFormats=["docker","oci","json"], defaultFormat="oci", verificationStrategy="hash", receiptStrategy="hash-lineage", description="Container"),
    ArtifactTypeRegistration(type="SDK", category="software", supportedFormats=["json","tubz"], defaultFormat="tubz", verificationStrategy="hash", receiptStrategy="hash-lineage", description="SDK"),
    ArtifactTypeRegistration(type="Plugin", category="software", supportedFormats=["json","tubz"], defaultFormat="tubz", verificationStrategy="hash", receiptStrategy="hash-lineage", description="Plugin"),
    ArtifactTypeRegistration(type="DeploymentBundle", category="software", supportedFormats=["helm","terraform","json","yaml"], defaultFormat="helm", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="DeploymentBundle"),
    ArtifactTypeRegistration(type="KnowledgeGraph", category="knowledge", supportedFormats=["json","jsonld","ttl","nt"], defaultFormat="jsonld", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="KnowledgeGraph"),
    ArtifactTypeRegistration(type="Ontology", category="knowledge", supportedFormats=["ttl","jsonld","xml"], defaultFormat="ttl", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="Ontology"),
    ArtifactTypeRegistration(type="HDCState", category="knowledge", supportedFormats=["json","tubz"], defaultFormat="json", verificationStrategy="hash", receiptStrategy="hash-lineage", description="HDCState"),
    ArtifactTypeRegistration(type="ALPIR", category="knowledge", supportedFormats=["json","tubz"], defaultFormat="json", verificationStrategy="hash", receiptStrategy="hash-lineage", description="ALPIR"),
    ArtifactTypeRegistration(type="DAG", category="knowledge", supportedFormats=["json","yaml"], defaultFormat="json", verificationStrategy="dag-verify", receiptStrategy="hash-lineage", description="DAG"),
    ArtifactTypeRegistration(type="ExecutionPlan", category="knowledge", supportedFormats=["json","yaml"], defaultFormat="json", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="ExecutionPlan"),
    ArtifactTypeRegistration(type="IntakeV2", category="miniconcierge", supportedFormats=["json","yaml"], defaultFormat="json", verificationStrategy="schema+hash", receiptStrategy="hash-lineage", description="IntakeV2"),
    ArtifactTypeRegistration(type="DIGESTCAPSULE", category="miniconcierge", supportedFormats=["json","tubz"], defaultFormat="tubz", verificationStrategy="capsule-verify", receiptStrategy="hash-lineage", description="DIGESTCAPSULE"),
    ArtifactTypeRegistration(type="TUBz", category="miniconcierge", supportedFormats=["tubz","json"], defaultFormat="tubz", verificationStrategy="tubz-verify", receiptStrategy="hash-lineage", description="TUBz"),
    ArtifactTypeRegistration(type="EvidenceBundle", category="miniconcierge", supportedFormats=["json","tubz"], defaultFormat="json", verificationStrategy="hash", receiptStrategy="hash-lineage", description="EvidenceBundle"),
    ArtifactTypeRegistration(type="Receipt", category="miniconcierge", supportedFormats=["receipt","json"], defaultFormat="json", verificationStrategy="receipt-verify", receiptStrategy="hash-lineage", description="Receipt"),
    ArtifactTypeRegistration(type="ReplayPackage", category="miniconcierge", supportedFormats=["json","tubz"], defaultFormat="tubz", verificationStrategy="hash", receiptStrategy="hash-lineage", description="ReplayPackage"),
    ArtifactTypeRegistration(type="VerificationPackage", category="miniconcierge", supportedFormats=["json","tubz"], defaultFormat="json", verificationStrategy="hash", receiptStrategy="hash-lineage", description="VerificationPackage"),
    ArtifactTypeRegistration(type="GenericArtifact", category="data", supportedFormats=["json","txt","md"], defaultFormat="json", verificationStrategy="hash", receiptStrategy="hash-lineage", description="Generic"),
]

class ArtifactRegistry:
    def __init__(self) -> None:
        self._map: dict[str, ArtifactTypeRegistration] = {r.type: r for r in ARTIFACT_REGISTRATIONS}
    def list(self) -> Sequence[ArtifactTypeRegistration]:
        return list(self._map.values())
    def get(self, t: str) -> ArtifactTypeRegistration | None:
        return self._map.get(t)
    def get_or_throw(self, t: str) -> ArtifactTypeRegistration:
        r = self._map.get(t)
        if not r:
            raise KeyError(f"Unknown artifact type: {t}")
        return r
    def is_supported(self, t: str, fmt: str) -> bool:
        r = self._map.get(t)
        return bool(r and fmt in r.supportedFormats)
    def assert_supported(self, t: str, fmt: str) -> None:
        if not self.is_supported(t, fmt):
            raise UnsupportedCombinationError(t, fmt)
    def supported_formats_for(self, t: str) -> Sequence[str]:
        reg = self._map.get(t)
        return list(reg.supportedFormats) if reg else []
    def hash(self) -> str:
        return canonical_hash([{"t": r.type, "f": sorted(r.supportedFormats)} for r in ARTIFACT_REGISTRATIONS])

def _mime(fmt: str) -> str:
    m={"csv":"text/csv","tsv":"text/tab-separated-values","json":"application/json","yaml":"application/yaml","xml":"application/xml","pdf":"application/pdf","png":"image/png","jpeg":"image/jpeg","jpg":"image/jpeg","webp":"image/webp","svg":"image/svg+xml","mp4":"video/mp4","webm":"video/webm","wav":"audio/wav","mp3":"audio/mpeg","glb":"model/gltf-binary","gltf":"model/gltf+json","fbx":"application/octet-stream","usd":"model/vnd.usd","obj":"model/obj","stl":"model/stl","step":"application/step","dxf":"application/dxf","xlsx":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document","pptx":"application/vnd.openxmlformats-officedocument.presentationml.presentation","sqlite":"application/vnd.sqlite3","sql":"application/sql","html":"text/html","md":"text/markdown","txt":"text/plain","cs":"text/x-csharp"}
    return m.get(fmt,"application/octet-stream")

# Format registry entries


@dataclass
class FormatRegistryEntry:
    format: str
    category: str
    mimeType: str
    extension: str
    status: str
    adapterId: str | None
    version: str | None
    inputTypes: list[str]
    outputFormats: list[str]
    runtimeDependencies: list[str]
    platformConstraints: list[str]
    verificationMethod: str

FORMAT_ENTRIES: list[FormatRegistryEntry] = [
    FormatRegistryEntry(format="csv", category="data", mimeType=_mime("csv"), extension=".csv", status="implemented", adapterId="forge.data.csv", version="1.0.0", inputTypes=["Dataset","Table","BOM","CutList"], outputFormats=["csv"], runtimeDependencies=[], platformConstraints=[], verificationMethod="hash+row-count"),
    FormatRegistryEntry(format="tsv", category="data", mimeType=_mime("tsv"), extension=".tsv", status="implemented", adapterId="forge.data.tsv", version="1.0.0", inputTypes=["Dataset","Table"], outputFormats=["tsv"], runtimeDependencies=[], platformConstraints=[], verificationMethod="hash+row-count"),
    FormatRegistryEntry(format="json", category="data", mimeType=_mime("json"), extension=".json", status="verified", adapterId="forge.data.json", version="1.0.0", inputTypes=["Dataset","Table","Graph","KnowledgeGraph","IntakeV2","HDCState","DAG"], outputFormats=["json"], runtimeDependencies=[], platformConstraints=[], verificationMethod="json-schema+hash"),
    FormatRegistryEntry(format="jsonl", category="data", mimeType="application/jsonl", extension=".jsonl", status="implemented", adapterId="forge.data.jsonl", version="1.0.0", inputTypes=["Dataset"], outputFormats=["jsonl"], runtimeDependencies=[], platformConstraints=[], verificationMethod="line-json+hash"),
    FormatRegistryEntry(format="yaml", category="data", mimeType=_mime("yaml"), extension=".yaml", status="implemented", adapterId="forge.data.yaml", version="1.0.0", inputTypes=["Dataset","DAG","ExecutionPlan"], outputFormats=["yaml"], runtimeDependencies=[], platformConstraints=[], verificationMethod="yaml-parse+hash"),
    FormatRegistryEntry(format="xml", category="data", mimeType=_mime("xml"), extension=".xml", status="implemented", adapterId="forge.data.xml", version="1.0.0", inputTypes=["Dataset","Table"], outputFormats=["xml"], runtimeDependencies=[], platformConstraints=[], verificationMethod="xml-parse+hash"),
    FormatRegistryEntry(format="sql", category="data", mimeType=_mime("sql"), extension=".sql", status="implemented", adapterId="forge.data.sql", version="1.0.0", inputTypes=["Dataset","Table","Database"], outputFormats=["sql"], runtimeDependencies=[], platformConstraints=[], verificationMethod="sql-parse+hash"),
    FormatRegistryEntry(format="sqlite", category="data", mimeType=_mime("sqlite"), extension=".sqlite", status="adapter-ready", adapterId="forge.data.sqlite", version="1.0.0", inputTypes=["Dataset","Database"], outputFormats=["sqlite"], runtimeDependencies=["sqlite3"], platformConstraints=[], verificationMethod="integrity-check"),
    FormatRegistryEntry(format="parquet", category="data", mimeType="application/parquet", extension=".parquet", status="planned", adapterId=None, version=None, inputTypes=["Dataset","Table"], outputFormats=["parquet"], runtimeDependencies=["parquet-tools"], platformConstraints=[], verificationMethod="parquet-verify"),
    FormatRegistryEntry(format="xlsx", category="document", mimeType=_mime("xlsx"), extension=".xlsx", status="implemented", adapterId="forge.doc.xlsx", version="1.0.0", inputTypes=["Table","Spreadsheet","BOM"], outputFormats=["xlsx"], runtimeDependencies=[], platformConstraints=[], verificationMethod="zip-structure+hash"),
    FormatRegistryEntry(format="pdf", category="document", mimeType=_mime("pdf"), extension=".pdf", status="implemented", adapterId="forge.doc.pdf", version="1.0.0", inputTypes=["Report","Book","Drawing","ManufacturingPackage"], outputFormats=["pdf"], runtimeDependencies=[], platformConstraints=[], verificationMethod="pdf-header+hash"),
    FormatRegistryEntry(format="docx", category="document", mimeType=_mime("docx"), extension=".docx", status="implemented", adapterId="forge.doc.docx", version="1.0.0", inputTypes=["Report","Book"], outputFormats=["docx"], runtimeDependencies=[], platformConstraints=[], verificationMethod="zip-structure+hash"),
    FormatRegistryEntry(format="pptx", category="document", mimeType=_mime("pptx"), extension=".pptx", status="implemented", adapterId="forge.doc.pptx", version="1.0.0", inputTypes=["Presentation"], outputFormats=["pptx"], runtimeDependencies=[], platformConstraints=[], verificationMethod="zip-structure+hash"),
    FormatRegistryEntry(format="html", category="web", mimeType=_mime("html"), extension=".html", status="implemented", adapterId="forge.doc.html", version="1.0.0", inputTypes=["Report","WebDocument","Book"], outputFormats=["html"], runtimeDependencies=[], platformConstraints=[], verificationMethod="html-parse+hash"),
    FormatRegistryEntry(format="md", category="document", mimeType=_mime("md"), extension=".md", status="implemented", adapterId="forge.doc.md", version="1.0.0", inputTypes=["Report","WebDocument","Book"], outputFormats=["md"], runtimeDependencies=[], platformConstraints=[], verificationMethod="hash"),
    FormatRegistryEntry(format="svg", category="vector", mimeType=_mime("svg"), extension=".svg", status="implemented", adapterId="forge.graphics.svg", version="1.0.0", inputTypes=["VectorScene","Illustration","Diagram","Drawing"], outputFormats=["svg"], runtimeDependencies=[], platformConstraints=[], verificationMethod="svg-validator"),
    FormatRegistryEntry(format="png", category="raster", mimeType=_mime("png"), extension=".png", status="implemented", adapterId="forge.graphics.png", version="1.0.0", inputTypes=["RasterImage","VectorScene","Texture"], outputFormats=["png"], runtimeDependencies=[], platformConstraints=[], verificationMethod="png-signature+hash"),
    FormatRegistryEntry(format="jpeg", category="raster", mimeType=_mime("jpeg"), extension=".jpeg", status="implemented", adapterId="forge.graphics.jpeg", version="1.0.0", inputTypes=["RasterImage","Texture"], outputFormats=["jpeg"], runtimeDependencies=[], platformConstraints=[], verificationMethod="jpeg-soi+hash"),
    FormatRegistryEntry(format="webp", category="raster", mimeType=_mime("webp"), extension=".webp", status="implemented", adapterId="forge.graphics.webp", version="1.0.0", inputTypes=["RasterImage"], outputFormats=["webp"], runtimeDependencies=[], platformConstraints=[], verificationMethod="hash"),
    FormatRegistryEntry(format="tiff", category="raster", mimeType="image/tiff", extension=".tiff", status="adapter-ready", adapterId="forge.graphics.tiff", version="1.0.0", inputTypes=["RasterImage"], outputFormats=["tiff"], runtimeDependencies=[], platformConstraints=[], verificationMethod="hash"),
    FormatRegistryEntry(format="wav", category="audio", mimeType=_mime("wav"), extension=".wav", status="implemented", adapterId="forge.media.wav", version="1.0.0", inputTypes=["Audio"], outputFormats=["wav"], runtimeDependencies=[], platformConstraints=[], verificationMethod="wav-header+hash"),
    FormatRegistryEntry(format="mp3", category="audio", mimeType=_mime("mp3"), extension=".mp3", status="adapter-ready", adapterId="forge.media.mp3", version="1.0.0", inputTypes=["Audio"], outputFormats=["mp3"], runtimeDependencies=["ffmpeg"], platformConstraints=[], verificationMethod="media-metadata"),
    FormatRegistryEntry(format="mp4", category="video", mimeType=_mime("mp4"), extension=".mp4", status="implemented", adapterId="forge.media.mp4", version="1.0.0", inputTypes=["Video","MediaBundle","Timeline","FrameSequence"], outputFormats=["mp4"], runtimeDependencies=[], platformConstraints=[], verificationMethod="mp4-ftyp+hash"),
    FormatRegistryEntry(format="webm", category="video", mimeType=_mime("webm"), extension=".webm", status="implemented", adapterId="forge.media.webm", version="1.0.0", inputTypes=["Video","MediaBundle"], outputFormats=["webm"], runtimeDependencies=[], platformConstraints=[], verificationMethod="hash"),
    FormatRegistryEntry(format="obj", category="three_d", mimeType=_mime("obj"), extension=".obj", status="implemented", adapterId="forge.scene.obj", version="1.0.0", inputTypes=["Mesh","Scene","Part"], outputFormats=["obj"], runtimeDependencies=[], platformConstraints=[], verificationMethod="obj-parse+hash"),
    FormatRegistryEntry(format="fbx", category="three_d", mimeType=_mime("fbx"), extension=".fbx", status="adapter-ready", adapterId="forge.scene.fbx", version="1.0.0", inputTypes=["Mesh","Scene","Animation"], outputFormats=["fbx"], runtimeDependencies=["fbx-sdk"], platformConstraints=[], verificationMethod="hash"),
    FormatRegistryEntry(format="gltf", category="three_d", mimeType=_mime("gltf"), extension=".gltf", status="implemented", adapterId="forge.scene.gltf", version="1.0.0", inputTypes=["Mesh","Scene","Animation","Material"], outputFormats=["gltf"], runtimeDependencies=[], platformConstraints=[], verificationMethod="gltf-schema+hash"),
    FormatRegistryEntry(format="glb", category="three_d", mimeType=_mime("glb"), extension=".glb", status="implemented", adapterId="forge.scene.glb", version="1.0.0", inputTypes=["Mesh","Scene","Animation"], outputFormats=["glb"], runtimeDependencies=[], platformConstraints=[], verificationMethod="glb-magic+hash"),
    FormatRegistryEntry(format="usd", category="three_d", mimeType=_mime("usd"), extension=".usd", status="specified", adapterId="forge.scene.usd", version="1.0.0", inputTypes=["Scene","Mesh"], outputFormats=["usd"], runtimeDependencies=["usd-core"], platformConstraints=[], verificationMethod="usd-header+hash"),
    FormatRegistryEntry(format="usda", category="three_d", mimeType="model/vnd.usd+ascii", extension=".usda", status="specified", adapterId="forge.scene.usda", version="1.0.0", inputTypes=["Scene","Mesh"], outputFormats=["usda"], runtimeDependencies=["usd-core"], platformConstraints=[], verificationMethod="hash"),
    FormatRegistryEntry(format="stl", category="three_d", mimeType=_mime("stl"), extension=".stl", status="implemented", adapterId="forge.scene.stl", version="1.0.0", inputTypes=["Mesh","Part"], outputFormats=["stl"], runtimeDependencies=[], platformConstraints=[], verificationMethod="stl-header+hash"),
    FormatRegistryEntry(format="step", category="cad", mimeType=_mime("step"), extension=".step", status="implemented", adapterId="forge.cad.step", version="1.0.0", inputTypes=["Part","Assembly"], outputFormats=["step"], runtimeDependencies=[], platformConstraints=[], verificationMethod="step-header+hash"),
    FormatRegistryEntry(format="dxf", category="cad", mimeType=_mime("dxf"), extension=".dxf", status="implemented", adapterId="forge.cad.dxf", version="1.0.0", inputTypes=["Drawing"], outputFormats=["dxf"], runtimeDependencies=[], platformConstraints=[], verificationMethod="dxf-header+hash"),
    FormatRegistryEntry(format="uasset", category="game_unreal", mimeType="application/octet-stream", extension=".uasset", status="adapter-ready", adapterId="forge.game.unreal", version="1.0.0", inputTypes=["UnrealAsset"], outputFormats=["uasset"], runtimeDependencies=["unreal-engine"], platformConstraints=["windows","linux"], verificationMethod="engine-manifest"),
    FormatRegistryEntry(format="umap", category="game_unreal", mimeType="application/octet-stream", extension=".umap", status="adapter-ready", adapterId="forge.game.unreal", version="1.0.0", inputTypes=["UnrealLevel"], outputFormats=["umap"], runtimeDependencies=["unreal-engine"], platformConstraints=["windows","linux"], verificationMethod="engine-manifest"),
    FormatRegistryEntry(format="prefab", category="game_unity", mimeType="application/octet-stream", extension=".prefab", status="adapter-ready", adapterId="forge.game.unity", version="1.0.0", inputTypes=["UnityAsset","UnityScene"], outputFormats=["prefab"], runtimeDependencies=["unity-editor"], platformConstraints=["windows","macos"], verificationMethod="engine-manifest"),
    FormatRegistryEntry(format="unitypackage", category="game_unity", mimeType="application/octet-stream", extension=".unitypackage", status="specified", adapterId="forge.game.unity", version="1.0.0", inputTypes=["GamePackage"], outputFormats=["unitypackage"], runtimeDependencies=["unity-editor"], platformConstraints=[], verificationMethod="tar-header+hash"),
    FormatRegistryEntry(format="blend", category="blender", mimeType="application/x-blender", extension=".blend", status="adapter-ready", adapterId="forge.blender.native", version="1.0.0", inputTypes=["Scene","Mesh"], outputFormats=["blend"], runtimeDependencies=["blender"], platformConstraints=[], verificationMethod="blend-header+hash"),
    FormatRegistryEntry(format="cs", category="software", mimeType=_mime("cs"), extension=".cs", status="implemented", adapterId="forge.code.csharp", version="1.0.0", inputTypes=["CSharpSource","TestSuite"], outputFormats=["cs"], runtimeDependencies=[], platformConstraints=[], verificationMethod="dotnet-build"),
]

class FormatRegistry:
    def __init__(self) -> None:
        self._map: dict[str, FormatRegistryEntry] = {e.format:e for e in FORMAT_ENTRIES}
    def list(self) -> Sequence[FormatRegistryEntry]:
        return list(self._map.values())
    def get(self, fmt: str) -> FormatRegistryEntry | None:
        return self._map.get(fmt)
    def get_or_throw(self, fmt: str) -> FormatRegistryEntry:
        e=self._map.get(fmt)
        if not e:
            raise KeyError(f"Unknown format: {fmt}")
        return e
    def matrix(self) -> Sequence[dict[str, Any]]:
        out=[]
        for e in FORMAT_ENTRIES:
            for t in e.inputTypes:
                out.append({"artifactType": t, "format": e.format, "adapterId": e.adapterId, "status": e.status})
        return sorted(out, key=lambda x: (x["artifactType"], x["format"]))
    def hash(self) -> str:
        return canonical_hash(sorted([{"f": e.format, "s": e.status, "a": e.adapterId} for e in self._map.values()], key=lambda x: x["f"]))

artifact_registry = ArtifactRegistry()
format_registry = FormatRegistry()
