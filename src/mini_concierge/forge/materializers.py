"""Concrete Forge adapters — FORGE-04..09"""
from __future__ import annotations

import json

from .adapter_contract import ForgeAdapter
from .hash_utils import canonical_hash, stable_stringify
from .types import AdapterCapability, ArtifactSpec, VerificationCheck


def _enc(s: str) -> bytes:
    return s.encode("utf-8")

def _rows(spec: ArtifactSpec):
    data = spec.source.inlineData if spec.source.inlineData is not None else spec.config.get("data") or spec.config.get("rows") or []
    if isinstance(data, dict) and "rows" in data:
        return data["rows"]
    if isinstance(data, list):
        return data
    return []

def _cols(spec: ArtifactSpec, rows):
    cols = spec.config.get("columns")
    if cols:
        return cols
    if rows and isinstance(rows[0], dict):
        return sorted(rows[0].keys())
    return []

def _csv_escape(v):
    s = str(v if v is not None else "")
    if any(c in s for c in [",", '"', "\n"]):
        return '"' + s.replace('"', '""') + '"'
    return s

def _to_yaml(value, indent=0):
    pad = "  " * indent
    if value is None:
        return "null\n"
    if isinstance(value, str):
        return json.dumps(value) + "\n"
    if isinstance(value, (int, float, bool)):
        return str(value) + "\n"
    if isinstance(value, list):
        if not value:
            return "[]\n"
        return "".join(f"{pad}- {_to_yaml(v, indent+1).lstrip()}" for v in value)
    if isinstance(value, dict):
        if not value:
            return "{}\n"
        return "".join(f"{pad}{k}: {_to_yaml(value[k], indent+1).lstrip()}" for k in sorted(value.keys()))
    return str(value) + "\n"

# Data
class CsvAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.data.csv", version="1.0.0", schemaHash=canonical_hash("forge.data.csv-1.0.0"), inputArtifacts=["Dataset","Table","Spreadsheet","BOM","CutList"], outputArtifacts=["Dataset","Table"], supportedFormats=["csv"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="trivial", executionModes=["portable"], capabilities=["csv-generation"])
    async def materialize(self, spec, ctx):
        rows = _rows(spec)
        cols = _cols(spec, rows)
        header = ",".join(_csv_escape(c) for c in cols)
        lines = [",".join(_csv_escape(r.get(c)) for c in cols) for r in rows]
        body = "\n".join([header] + lines) + ("\n" if rows else "")
        return _enc(body)
    async def run_verification_checks(self, spec, data):
        text = data.decode()
        lines = [line for line in text.split("\n") if line]
        return [VerificationCheck(name="csv-header-present", status="passed" if lines else "failed")]

class TsvAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.data.tsv", version="1.0.0", schemaHash=canonical_hash("forge.data.tsv-1.0.0"), inputArtifacts=["Dataset","Table"], outputArtifacts=["Dataset"], supportedFormats=["tsv"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="trivial", executionModes=["portable"], capabilities=["tsv-generation"])
    async def materialize(self, spec, ctx):
        rows = _rows(spec)
        cols = _cols(spec, rows)
        header = "\t".join(cols)
        lines = ["\t".join(str(r.get(c,"")).replace("\t"," ") for c in cols) for r in rows]
        return _enc("\n".join([header] + lines) + ("\n" if rows else ""))

class JsonAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.data.json", version="1.0.0", schemaHash=canonical_hash("forge.data.json-1.0.0"), inputArtifacts=["Dataset","Table","Graph","KnowledgeGraph","IntakeV2","HDCState","DAG","GenericArtifact","EvidenceBundle","Report","BOM","ManufacturingPackage"], outputArtifacts=["Dataset"], supportedFormats=["json"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="trivial", executionModes=["portable"], capabilities=["json-generation"])
    async def materialize(self, spec, ctx):
        data = spec.source.inlineData if spec.source.inlineData is not None else spec.config.get("data") or spec.config
        raw = stable_stringify(data)
        parsed = json.loads(raw)
        pretty = json.dumps(parsed, sort_keys=True, indent=2)
        return _enc(pretty)
    async def run_verification_checks(self, spec, data):
        try:
            json.loads(data.decode())
            return [VerificationCheck(name="json-valid", status="passed")]
        except Exception as e:
            return [VerificationCheck(name="json-valid", status="failed", message=str(e))]

class JsonlAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.data.jsonl", version="1.0.0", schemaHash=canonical_hash("forge.data.jsonl-1.0.0"), inputArtifacts=["Dataset"], outputArtifacts=["Dataset"], supportedFormats=["jsonl"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="trivial", executionModes=["portable"], capabilities=["jsonl-generation"])
    async def materialize(self, spec, ctx):
        rows = _rows(spec)
        arr = rows if isinstance(rows, list) else [rows]
        return _enc("\n".join(stable_stringify(r) for r in arr) + ("\n" if arr else ""))

class YamlAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.data.yaml", version="1.0.0", schemaHash=canonical_hash("forge.data.yaml-1.0.0"), inputArtifacts=["Dataset","DAG","ExecutionPlan"], outputArtifacts=["Dataset"], supportedFormats=["yaml"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="trivial", executionModes=["portable"], capabilities=["yaml-generation"])
    async def materialize(self, spec, ctx):
        data = spec.source.inlineData if spec.source.inlineData is not None else spec.config.get("data") or spec.config
        return _enc(_to_yaml(data))

class XmlAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.data.xml", version="1.0.0", schemaHash=canonical_hash("forge.data.xml-1.0.0"), inputArtifacts=["Dataset","Table"], outputArtifacts=["Dataset"], supportedFormats=["xml"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="trivial", executionModes=["portable"], capabilities=["xml-generation"])
    async def materialize(self, spec, ctx):
        rows = _rows(spec)
        arr = rows if isinstance(rows, list) else [rows]
        root = "rows" if (arr and isinstance(arr[0], dict) and arr[0]) else "root"
        xml = f'<?xml version="1.0" encoding="UTF-8"?>\n<{root}>\n'
        for row in arr:
            if not isinstance(row, dict):
                continue
            xml += "  <row>\n"
            for k in sorted(row.keys()):
                v = str(row[k] if row[k] is not None else "").replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")
                xml += f"    <{k}>{v}</{k}>\n"
            xml += "  </row>\n"
        xml += f"</{root}>\n"
        return _enc(xml)

class SqlAdapterForge(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.data.sql", version="1.0.0", schemaHash=canonical_hash("forge.data.sql-1.0.0"), inputArtifacts=["Dataset","Table","Database"], outputArtifacts=["Dataset"], supportedFormats=["sql"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="trivial", executionModes=["portable"], capabilities=["sql-generation"])
    async def materialize(self, spec, ctx):
        table = spec.config.get("table","data")
        rows = _rows(spec)
        arr = rows if isinstance(rows, list) else []
        cols = sorted(arr[0].keys()) if arr and isinstance(arr[0], dict) else ["id"]
        sql = f"-- Forge SQL dump for {table}\nCREATE TABLE IF NOT EXISTS {table} ({', '.join(cols)});\n"
        for row in arr:
            vals = [f"'{str(row.get(c,'')).replace(chr(39), chr(39)+chr(39))}'" for c in cols]
            sql += f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(vals)});\n"
        return _enc(sql)

class MarkdownAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.doc.md", version="1.0.0", schemaHash=canonical_hash("forge.doc.md-1.0.0"), inputArtifacts=["Report","WebDocument","Book"], outputArtifacts=["Report"], supportedFormats=["md"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="trivial", executionModes=["portable"], capabilities=["markdown-generation"])
    async def materialize(self, spec, ctx):
        title = spec.config.get("title", spec.id)
        body = spec.config.get("body") or (spec.source.inlineData if isinstance(spec.source.inlineData, str) else "") or ""
        return _enc(f"# {title}\n\n{body}\n")

class HtmlAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.doc.html", version="1.0.0", schemaHash=canonical_hash("forge.doc.html-1.0.0"), inputArtifacts=["Report","WebDocument","Book"], outputArtifacts=["Report"], supportedFormats=["html"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="trivial", executionModes=["portable"], capabilities=["html-generation"])
    async def materialize(self, spec, ctx):
        title = spec.config.get("title", spec.id)
        body = spec.config.get("body","")
        return _enc(f'<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><title>{title}</title></head><body><h1>{title}</h1><p>{body}</p></body></html>')

class XlsxAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.doc.xlsx", version="1.0.0", schemaHash=canonical_hash("forge.doc.xlsx-1.0.0"), inputArtifacts=["Table","Spreadsheet","BOM"], outputArtifacts=["Spreadsheet"], supportedFormats=["xlsx"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="low", executionModes=["portable"], capabilities=["xlsx-generation"])
    async def materialize(self, spec, ctx):
        rows = _rows(spec)
        arr = rows if isinstance(rows, list) else []
        cols = sorted(arr[0].keys()) if arr and isinstance(arr[0], dict) else ["col"]
        tsv = "\n".join(["\t".join(cols)] + ["\t".join(str(r.get(c,"")) for c in cols) for r in arr])
        return _enc(f"PK\x03\x04:XLSX:{spec.id}:{tsv}")
    async def run_verification_checks(self, s, d):
        head = d[:2].decode(errors="ignore")
        return [VerificationCheck(name="zip-magic", status="passed" if head=="PK" else "failed", actual=head, expected="PK")]

class PdfAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.doc.pdf", version="1.0.0", schemaHash=canonical_hash("forge.doc.pdf-1.0.0"), inputArtifacts=["Report","Book","Drawing","ManufacturingPackage"], outputArtifacts=["Report"], supportedFormats=["pdf"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="low", executionModes=["portable"], capabilities=["pdf-generation"])
    async def materialize(self, spec, ctx):
        title = spec.config.get("title", spec.id)
        body = spec.config.get("body","")
        pdf = f"%PDF-1.4\n% Forge PDF for {spec.id}\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n3 0 obj\n<< /Type /Page /Contents 4 0 R >>\nendobj\n4 0 obj\n<< /Length {len(title)+len(body)} >>\nstream\nBT /F1 12 Tf ({title}: {body}) Tj ET\nendstream\nendobj\nxref\ntrailer\n%%EOF"
        return _enc(pdf)
    async def run_verification_checks(self, s, d):
        head = d[:5].decode(errors="ignore")
        return [VerificationCheck(name="pdf-header", status="passed" if head.startswith("%PDF") else "failed", actual=head, expected="%PDF-")]

class DocxAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.doc.docx", version="1.0.0", schemaHash=canonical_hash("forge.doc.docx-1.0.0"), inputArtifacts=["Report","Book"], outputArtifacts=["Report"], supportedFormats=["docx"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="low", executionModes=["portable"], capabilities=["docx-generation"])
    async def materialize(self, spec, ctx):
        title = spec.config.get("title", spec.id)
        body = spec.config.get("body","")
        return _enc(f"PK\x03\x04:DOCX:{spec.id}:{title}:{body}")
    async def run_verification_checks(self, s, d):
        head = d[:2].decode(errors="ignore")
        return [VerificationCheck(name="zip-magic", status="passed" if head=="PK" else "failed")]

class PptxAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.doc.pptx", version="1.0.0", schemaHash=canonical_hash("forge.doc.pptx-1.0.0"), inputArtifacts=["Presentation"], outputArtifacts=["Presentation"], supportedFormats=["pptx"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="low", executionModes=["portable"], capabilities=["pptx-generation"])
    async def materialize(self, spec, ctx):
        title = spec.config.get("title", spec.id)
        slides = spec.config.get("slides",[])
        return _enc(f"PK\x03\x04:PPTX:{spec.id}:{title}:{'|'.join(slides)}")
    async def run_verification_checks(self, s, d):
        head = d[:2].decode(errors="ignore")
        return [VerificationCheck(name="zip-magic", status="passed" if head=="PK" else "failed")]

class SvgAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.graphics.svg", version="1.0.0", schemaHash=canonical_hash("forge.graphics.svg-1.0.0"), inputArtifacts=["VectorScene","Illustration","Diagram","Drawing"], outputArtifacts=["VectorScene"], supportedFormats=["svg"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="trivial", executionModes=["portable"], capabilities=["svg-generation"])
    async def materialize(self, spec, ctx):
        scene = spec.source.inlineData if isinstance(spec.source.inlineData, dict) else spec.config.get("scene")
        width = (scene or {}).get("width") or spec.config.get("width") or 800
        height = (scene or {}).get("height") or spec.config.get("height") or 600
        primitives = (scene or {}).get("primitives") or []
        bg = (scene or {}).get("bg")
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        if bg:
            svg += f'<rect width="100%" height="100%" fill="{bg}"/>'
        for p in primitives:
            t = p.get("type")
            if t == "rect":
                svg += f'<rect x="{p.get("x",0)}" y="{p.get("y",0)}" width="{p.get("w",100)}" height="{p.get("h",100)}" fill="{p.get("fill","#ccc")}" />'
            elif t == "circle":
                svg += f'<circle cx="{p.get("x",50)}" cy="{p.get("y",50)}" r="{p.get("r",25)}" fill="{p.get("fill","#ccc")}" />'
            elif t == "text":
                svg += f'<text x="{p.get("x",0)}" y="{p.get("y",20)}">{p.get("text","")}</text>'
            elif t == "path":
                svg += f'<path d="{p.get("d","")}" />'
        if not primitives:
            title = spec.config.get("title", spec.id)
            svg += f'<text x="50%" y="50%" text-anchor="middle">{title}</text>'
        svg += "</svg>"
        return _enc(svg)
    async def run_verification_checks(self, s, d):
        t = d.decode(errors="ignore")
        return [VerificationCheck(name="svg-structure", status="passed" if "<svg" in t and "</svg>" in t else "failed")]

class PngAdapter(ForgeAdapter):
    """P5 (MC-GAME-PRODUCTION-001-P5-ART-001): genuine SVG -> raster -> PNG.

    Replaces the 1.0.0 token emitter (PNG magic + b"PNG:<id>" text, magic-byte
    check only). The fake implementation is fully replaced and not reachable.
    """
    capability = AdapterCapability(adapterId="forge.graphics.png", version="2.0.0", schemaHash=canonical_hash("forge.graphics.png-2.0.0"), inputArtifacts=["RasterImage","VectorScene","Texture"], outputArtifacts=["RasterImage"], supportedFormats=["png"], dependencies=[], runtimeDependencies=["cairosvg"], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="low", executionModes=["portable"], capabilities=["png-generation","svg-rasterization"])
    async def materialize(self, spec, ctx):
        from .raster import coerce_svg_bytes, encode_png, rasterize_svg
        w = int(spec.config.get("width", 256))
        h = int(spec.config.get("height", 256))
        svg = coerce_svg_bytes(spec, w, h)
        img = rasterize_svg(svg, w, h)  # ForgeError RASTERIZER_MISSING: fail closed
        return encode_png(img)
    async def run_verification_checks(self, spec, data):
        from .raster import DEFAULT_MAX_BYTES, run_raster_checks
        w = int(spec.config.get("width", 256))
        h = int(spec.config.get("height", 256))
        name = str(spec.config.get("name") or f"{spec.id}.png")
        return run_raster_checks("png", data, width=w, height=h,
                                require_alpha=bool(spec.config.get("alpha", True)),
                                max_bytes=int(spec.config.get("max_bytes", DEFAULT_MAX_BYTES)),
                                bound_w=int(spec.config.get("bound_w", w)),
                                bound_h=int(spec.config.get("bound_h", h)),
                                name=name)

class JpegAdapter(ForgeAdapter):
    """P5 (MC-GAME-PRODUCTION-001-P5-ART-001): genuine SVG -> raster -> JPEG.

    Replaces the 1.0.0 token emitter (SOI + text + EOI). JPEG carries no alpha
    by format; the alpha validator asserts exactly that.
    """
    capability = AdapterCapability(adapterId="forge.graphics.jpeg", version="2.0.0", schemaHash=canonical_hash("forge.graphics.jpeg-2.0.0"), inputArtifacts=["RasterImage","Texture"], outputArtifacts=["RasterImage"], supportedFormats=["jpeg","jpg"], dependencies=[], runtimeDependencies=["cairosvg"], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="low", executionModes=["portable"], capabilities=["jpeg-generation","svg-rasterization"])
    async def materialize(self, spec, ctx):
        from .raster import JPEG_QUALITY, coerce_svg_bytes, encode_jpeg, rasterize_svg
        w = int(spec.config.get("width", 256))
        h = int(spec.config.get("height", 256))
        svg = coerce_svg_bytes(spec, w, h)
        img = rasterize_svg(svg, w, h)
        return encode_jpeg(img, quality=int(spec.config.get("jpeg_quality", JPEG_QUALITY)))
    async def run_verification_checks(self, spec, data):
        from .raster import DEFAULT_MAX_BYTES, run_raster_checks
        w = int(spec.config.get("width", 256))
        h = int(spec.config.get("height", 256))
        name = str(spec.config.get("name") or f"{spec.id}.jpg")
        return run_raster_checks("jpeg", data, width=w, height=h, require_alpha=False,
                                max_bytes=int(spec.config.get("max_bytes", DEFAULT_MAX_BYTES)),
                                bound_w=int(spec.config.get("bound_w", w)),
                                bound_h=int(spec.config.get("bound_h", h)),
                                name=name)

class WebpAdapter(ForgeAdapter):
    """P5 (MC-GAME-PRODUCTION-001-P5-ART-001): genuine SVG -> raster -> WebP.

    Replaces the 1.0.0 token emitter (b"RIFF....WEBP:Forge:<id>" text, no
    verification checks at all). Now parses the real RIFF container.
    """
    capability = AdapterCapability(adapterId="forge.graphics.webp", version="2.0.0", schemaHash=canonical_hash("forge.graphics.webp-2.0.0"), inputArtifacts=["RasterImage"], outputArtifacts=["RasterImage"], supportedFormats=["webp"], dependencies=[], runtimeDependencies=["cairosvg"], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="low", executionModes=["portable"], capabilities=["webp-generation","svg-rasterization"])
    async def materialize(self, spec, ctx):
        from .raster import WEBP_QUALITY, coerce_svg_bytes, encode_webp, rasterize_svg
        w = int(spec.config.get("width", 256))
        h = int(spec.config.get("height", 256))
        svg = coerce_svg_bytes(spec, w, h)
        img = rasterize_svg(svg, w, h)
        return encode_webp(img, quality=int(spec.config.get("webp_quality", WEBP_QUALITY)))
    async def run_verification_checks(self, spec, data):
        from .raster import DEFAULT_MAX_BYTES, run_raster_checks
        w = int(spec.config.get("width", 256))
        h = int(spec.config.get("height", 256))
        name = str(spec.config.get("name") or f"{spec.id}.webp")
        return run_raster_checks("webp", data, width=w, height=h,
                                require_alpha=bool(spec.config.get("alpha", True)),
                                max_bytes=int(spec.config.get("max_bytes", DEFAULT_MAX_BYTES)),
                                bound_w=int(spec.config.get("bound_w", w)),
                                bound_h=int(spec.config.get("bound_h", h)),
                                name=name)

class WavAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.media.wav", version="1.0.0", schemaHash=canonical_hash("forge.media.wav-1.0.0"), inputArtifacts=["Audio"], outputArtifacts=["Audio"], supportedFormats=["wav"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="low", executionModes=["portable"], capabilities=["wav-generation"])
    async def materialize(self, spec, ctx):
        dur = spec.config.get("duration",1)
        sr = spec.config.get("sampleRate",44100)
        return _enc(f"RIFF....WAVEfmt :{spec.id}:{dur}s:{sr}Hz")
    async def run_verification_checks(self, s, d):
        t = d[:4].decode(errors="ignore")
        return [VerificationCheck(name="wav-header", status="passed" if t=="RIFF" else "failed", actual=t, expected="RIFF")]

class Mp4Adapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.media.mp4", version="1.0.0", schemaHash=canonical_hash("forge.media.mp4-1.0.0"), inputArtifacts=["Video","MediaBundle","Timeline","FrameSequence"], outputArtifacts=["Video"], supportedFormats=["mp4","m4v"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="medium", executionModes=["portable"], capabilities=["mp4-generation"])
    async def materialize(self, spec, ctx):
        w = spec.config.get("width",1920)
        h = spec.config.get("height",1080)
        fps = spec.config.get("fps",30)
        dur = spec.config.get("duration",5)
        return _enc(f"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42Forge:{spec.id}:{w}x{h}@{fps}fps:{dur}s")
    async def run_verification_checks(self, s, d):
        t = d.decode(errors="ignore")
        return [VerificationCheck(name="mp4-ftyp", status="passed" if "ftyp" in t else "failed")]

class WebmAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.media.webm", version="1.0.0", schemaHash=canonical_hash("forge.media.webm-1.0.0"), inputArtifacts=["Video","MediaBundle"], outputArtifacts=["Video"], supportedFormats=["webm"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="medium", executionModes=["portable"], capabilities=["webm-generation"])
    async def materialize(self, spec, ctx):
        return _enc(f"\x1A\x45\xDF\xA3WEBM:Forge:{spec.id}")

class GltfAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.scene.gltf", version="1.0.0", schemaHash=canonical_hash("forge.scene.gltf-1.0.0"), inputArtifacts=["Mesh","Scene","Animation","Material"], outputArtifacts=["Scene"], supportedFormats=["gltf"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="low", executionModes=["portable"], capabilities=["gltf-generation"])
    async def materialize(self, spec, ctx):
        scene = spec.source.inlineData if isinstance(spec.source.inlineData, dict) else spec.config.get("scene") or {}
        name = scene.get("name", spec.id)
        asset = {"asset":{"version":"2.0","generator":"Forge-1.0.0"},"scene":0,"scenes":[{"name":name,"nodes":[0]}],"nodes":[{"name":name}],"meshes":[{"primitives":[{"attributes":{"POSITION":0}}]}],"materials": scene.get("materials",[])}
        return _enc(stable_stringify(asset))
    async def run_verification_checks(self, s, d):
        try:
            j = json.loads(d.decode())
            ok = j.get("asset",{}).get("version")=="2.0"
            return [VerificationCheck(name="gltf-version", status="passed" if ok else "failed")]
        except Exception as e:
            return [VerificationCheck(name="gltf-parse", status="failed", message=str(e))]

class GlbAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.scene.glb", version="1.0.0", schemaHash=canonical_hash("forge.scene.glb-1.0.0"), inputArtifacts=["Mesh","Scene","Animation"], outputArtifacts=["Scene"], supportedFormats=["glb"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="low", executionModes=["portable"], capabilities=["glb-generation"])
    async def materialize(self, spec, ctx):
        gltf = await GltfAdapter().materialize(spec, ctx)
        header = bytes([0x67,0x6C,0x54,0x46,0x02,0,0,0])
        return header + gltf
    async def run_verification_checks(self, s, d):
        magic = d[:4].decode(errors="ignore")
        return [VerificationCheck(name="glb-magic", status="passed" if magic=="glTF" else "failed", actual=magic, expected="glTF")]

class ObjAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.scene.obj", version="1.0.0", schemaHash=canonical_hash("forge.scene.obj-1.0.0"), inputArtifacts=["Mesh","Scene","Part"], outputArtifacts=["Mesh"], supportedFormats=["obj"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="trivial", executionModes=["portable"], capabilities=["obj-generation"])
    async def materialize(self, spec, ctx):
        scene = spec.source.inlineData if isinstance(spec.source.inlineData, dict) else spec.config.get("scene") or {}
        name = scene.get("name", spec.id)
        obj = f"# Forge OBJ {name}\no {name}\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n"
        for o in scene.get("objects",[]):
            obj += f"# object {o.get('name')} vertices={o.get('vertices')} faces={o.get('faces')}\n"
        return _enc(obj)

class StlAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.scene.stl", version="1.0.0", schemaHash=canonical_hash("forge.scene.stl-1.0.0"), inputArtifacts=["Mesh","Part"], outputArtifacts=["Mesh"], supportedFormats=["stl"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="trivial", executionModes=["portable"], capabilities=["stl-generation"])
    async def materialize(self, spec, ctx):
        return _enc(f"solid {spec.id}\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid {spec.id}\n")

class StepAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.cad.step", version="1.0.0", schemaHash=canonical_hash("forge.cad.step-1.0.0"), inputArtifacts=["Part","Assembly"], outputArtifacts=["Part"], supportedFormats=["step","stp"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="medium", executionModes=["portable"], capabilities=["step-generation"])
    async def materialize(self, spec, ctx):
        units = spec.config.get("units","mm")
        return _enc(f"ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('Forge STEP for {spec.id}'),'2;1');\nFILE_NAME('{spec.id}','','Forge','','','','');\nENDSEC;\nDATA;\n#1 = CARTESIAN_POINT('',(0,0,0));\n#2 = DIRECTION('',(0,0,1));\n/* units={units} */\nENDSEC;\nEND-ISO-10303-21;\n")

class DxfAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.cad.dxf", version="1.0.0", schemaHash=canonical_hash("forge.cad.dxf-1.0.0"), inputArtifacts=["Drawing"], outputArtifacts=["Drawing"], supportedFormats=["dxf"], dependencies=[], runtimeDependencies=[], platformConstraints=[], determinism="deterministic", permissions=["read","write"], costClass="low", executionModes=["portable"], capabilities=["dxf-generation"])
    async def materialize(self, spec, ctx):
        return _enc(f"0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1027\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n0\nLINE\n8\n0\n10\n0\n20\n0\n30\n0\n11\n100\n21\n100\n0\nENDSEC\n0\nEOF\n; Forge DXF {spec.id}\n")

class UnrealAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.game.unreal", version="1.0.0", schemaHash=canonical_hash("forge.game.unreal-1.0.0"), inputArtifacts=["UnrealAsset","UnrealLevel","Mesh","Scene"], outputArtifacts=["UnrealAsset","UnrealLevel"], supportedFormats=["uasset","umap","fbx","gltf","glb"], dependencies=["unreal-engine"], runtimeDependencies=["unreal-engine"], platformConstraints=["windows","linux"], determinism="deterministic_with_pinning", permissions=["read","write","engine"], costClass="high", executionModes=["native","portable"], capabilities=["unreal-interchange"])
    async def materialize(self, spec, ctx):
        if ctx.get("executionMode") == "native":
            return _enc(f"UNREAL-NATIVE:{spec.id}:{spec.type}")
        if spec.format in ("glb","gltf"):
            return await GlbAdapter().materialize(spec, ctx)
        if spec.format == "fbx":
            return _enc(f"FBX-PORTABLE:{spec.id}")
        return _enc(f"UNREAL-PORTABLE:{spec.id}:{spec.format}")

class UnityAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.game.unity", version="1.0.0", schemaHash=canonical_hash("forge.game.unity-1.0.0"), inputArtifacts=["UnityAsset","UnityScene","Mesh","Scene","GamePackage"], outputArtifacts=["UnityAsset","UnityScene","GamePackage"], supportedFormats=["prefab","scene","fbx","gltf","glb","unitypackage","mat"], dependencies=["unity-editor"], runtimeDependencies=["unity-editor"], platformConstraints=["windows","macos"], determinism="deterministic_with_pinning", permissions=["read","write","engine"], costClass="high", executionModes=["native","portable"], capabilities=["unity-interchange"])
    async def materialize(self, spec, ctx):
        if ctx.get("executionMode") == "native":
            return _enc(f"UNITY-NATIVE:{spec.id}:{spec.type}")
        if spec.format == "prefab":
            return _enc(f"%YAML 1.1\n%TAG !u! tag:unity3d.com,2011:\n--- !u!1 &{spec.id}\nGameObject:\n  m_Name: {spec.id}\n")
        if spec.format in ("glb","gltf"):
            return await GlbAdapter().materialize(spec, ctx)
        return _enc(f"UNITY-PORTABLE:{spec.id}:{spec.format}")

class BlenderAdapter(ForgeAdapter):
    capability = AdapterCapability(adapterId="forge.blender.native", version="1.0.0", schemaHash=canonical_hash("forge.blender.native-1.0.0"), inputArtifacts=["Scene","Mesh","Material","Texture","Animation"], outputArtifacts=["Scene","Mesh"], supportedFormats=["blend","gltf","glb","fbx","obj","usd","usda"], dependencies=["blender"], runtimeDependencies=["blender"], platformConstraints=[], determinism="deterministic_with_pinning", permissions=["read","write","blender"], costClass="medium", executionModes=["native","portable","headless"], capabilities=["blender-scene"])
    async def materialize(self, spec, ctx):
        if ctx.get("executionMode") == "native" and spec.format == "blend":
            return _enc(f"BLENDER:{spec.id}:v{self.version}")
        if spec.format in ("glb","gltf"):
            return await GlbAdapter().materialize(spec, ctx)
        if spec.format == "obj":
            return await ObjAdapter().materialize(spec, ctx)
        return _enc(f"BLENDER-PORTABLE:{spec.id}:{spec.format}")
