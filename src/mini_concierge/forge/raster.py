"""P5 Real 2D Asset Pipeline — MC-GAME-PRODUCTION-001-P5-ART-001.

Shared SVG rasterization, genuine PNG/JPEG/WebP encoding, and the eight
validator classes run by the raster adapters' Verify stage.

Chunk-level honesty: validators parse real file structures (PNG chunks with
CRC32 verification, JPEG marker walk, WebP RIFF container). Magic-byte
checks alone are the known-fake pattern (that is what the demoted
SIMULATION_TOKEN adapters did) and are never sufficient here.

Rasterizer: cairosvg 2.7.1 provisioned in ~/.raster-p5
  reversible : rm -rf ~/.raster-p5
  pinned     : cairosvg==2.7.1 cairocffi==1.7.1 cssselect2==0.7.0
               defusedxml==0.7.1 pillow==10.4.0 tinycss2==1.3.0
find_rasterizer() returns None when no rasterizer is available;
rasterize_svg() then raises ForgeError("RASTERIZER_MISSING") — fail closed,
never a placeholder. FORGE_RASTERIZER_OFF=1 forces absence (fail-closed test
hook, mirrors P4's FORGE_DOTNET_PATH).
"""
from __future__ import annotations

import binascii
import hashlib
import io
import json
import os
import re
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .types import ForgeError, VerificationCheck
from .hash_utils import stable_stringify

MISSION_ID = "MC-GAME-PRODUCTION-001-P5-ART-001"
RASTERIZER_NAME = "cairosvg"
RASTERIZER_VERSION = "2.7.1"
RASTERIZER_VENV = Path.home() / ".raster-p5"
RASTERIZER_PINS = {
    "cairosvg": "2.7.1", "cairocffi": "1.7.1", "cssselect2": "0.7.0",
    "defusedxml": "0.7.1", "pillow": "10.4.0", "tinycss2": "1.3.0",
}
RASTER_ADAPTER_IDS = (
    "forge.graphics.png",
    "forge.graphics.jpeg",
    "forge.graphics.webp",
)
# Machine-enforced ladder walk for promotion (P0/P2 CapabilityRegistry
# enforces one rung at a time; SIMULATION_TOKEN is off-ladder, so the walk
# starts at DECLARED).
_PROMOTION_RUNGS = ("DECLARED", "SCAFFOLDED", "IMPLEMENTED", "ARTIFACT_PRODUCING")

JPEG_QUALITY = 90
WEBP_QUALITY = 90
DEFAULT_MAX_BYTES = 2_000_000
_NAMING_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{0,63}\.(png|jpg|jpeg|webp)$")


# ---------------------------------------------------------------------------
# Rasterizer provisioning (honest toolchain)
# ---------------------------------------------------------------------------

def find_rasterizer() -> Optional[Dict[str, str]]:
    """Locate a real SVG rasterizer. Returns a descriptor or None.

    Resolution order: FORGE_RASTERIZER_OFF=1 (test hook, forces absence) ->
    in-process cairosvg import -> ~/.raster-p5 venv python subprocess probe.
    None means the pipeline fails closed; callers must not fake output.
    """
    if os.environ.get("FORGE_RASTERIZER_OFF") == "1":
        return None
    try:
        import cairosvg  # noqa: F401
        import importlib.metadata as md
        ver = md.version("cairosvg")
        return {"name": RASTERIZER_NAME, "version": ver, "mode": "in-process"}
    except Exception:
        pass
    venv_python = RASTERIZER_VENV / "bin" / "python"
    if venv_python.is_file():
        try:
            out = subprocess.run(
                [str(venv_python), "-c",
                 "import importlib.metadata as md; print(md.version('cairosvg'))"],
                capture_output=True, text=True, timeout=30)
            ver = (out.stdout or "").strip()
            if out.returncode == 0 and ver:
                return {"name": RASTERIZER_NAME, "version": ver,
                        "mode": "subprocess", "python": str(venv_python)}
        except Exception:
            pass
    return None


def rasterize_svg(svg_bytes: bytes, width: int, height: int):
    """Real SVG parse -> RGBA pixel buffer. Raises ForgeError(RASTERIZER_MISSING)
    when no rasterizer is available. Deterministic for identical inputs."""
    from PIL import Image
    r = find_rasterizer()
    if r is None:
        raise ForgeError(
            "SVG rasterizer not found (cairosvg missing, ~/.raster-p5 absent, "
            "FORGE_RASTERIZER_OFF=1): raster pipeline cannot execute — fail closed",
            "RASTERIZER_MISSING", "raster-pipeline")
    if r["mode"] == "in-process":
        import cairosvg
        png = cairosvg.svg2png(bytestring=svg_bytes,
                               output_width=width, output_height=height)
    else:
        prog = ("import sys, cairosvg; sys.stdout.buffer.write("
                "cairosvg.svg2png(bytestring=sys.stdin.buffer.read(), "
                f"output_width={int(width)}, output_height={int(height)}))")
        proc = subprocess.run([r["python"], "-c", prog], input=svg_bytes,
                              capture_output=True, timeout=120)
        if proc.returncode != 0:
            raise ForgeError(f"rasterizer subprocess failed: "
                             f"{proc.stderr.decode(errors='replace')[:300]}",
                             "RASTERIZER_FAILED", "raster-pipeline")
        png = proc.stdout
    img = Image.open(io.BytesIO(png)).convert("RGBA")
    if img.size != (width, height):
        # Defensive: rasterizer must honor requested dimensions.
        img = img.resize((width, height))
    return img


# ---------------------------------------------------------------------------
# Deterministic encoders (fixed settings; no timestamps)
# ---------------------------------------------------------------------------

def encode_png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")  # PIL writes no tIME/iTXt by default: deterministic
    return buf.getvalue()


def encode_jpeg(img, quality: int = JPEG_QUALITY) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=quality,
                            subsampling=1, optimize=False, progressive=False)
    return buf.getvalue()


def encode_webp(img, quality: int = WEBP_QUALITY) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=quality, method=4)
    return buf.getvalue()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Structural parsers (independent of PIL; the validators' ground truth)
# ---------------------------------------------------------------------------

_PNG_SIG = bytes([137, 80, 78, 71, 13, 10, 26, 10])


def parse_png_chunks(data: bytes) -> List[Tuple[str, bytes]]:
    """Walk PNG chunks, verifying CRC32 of each. Raises ValueError on any
    structural defect. Returns [(type, payload), ...]."""
    if data[:8] != _PNG_SIG:
        raise ValueError("bad PNG signature")
    chunks = []
    off = 8
    while True:
        if off + 8 > len(data):
            raise ValueError("truncated chunk header")
        (length,) = struct.unpack(">I", data[off:off + 4])
        ctype = data[off + 4:off + 8].decode("ascii", errors="replace")
        if off + 12 + length > len(data):
            raise ValueError(f"truncated chunk {ctype}")
        payload = data[off + 8:off + 8 + length]
        (crc,) = struct.unpack(">I", data[off + 8 + length:off + 12 + length])
        if binascii.crc32(data[off + 4:off + 8 + length]) & 0xFFFFFFFF != crc:
            raise ValueError(f"CRC mismatch in chunk {ctype}")
        chunks.append((ctype, payload))
        off += 12 + length
        if ctype == "IEND":
            break
    if off != len(data):
        raise ValueError("trailing bytes after IEND")
    return chunks


def png_info(data: bytes) -> Dict[str, Any]:
    chunks = parse_png_chunks(data)
    types = [t for t, _ in chunks]
    if types[0] != "IHDR":
        raise ValueError("IHDR is not the first chunk")
    if "IDAT" not in types:
        raise ValueError("no IDAT chunk")
    if types[-1] != "IEND":
        raise ValueError("IEND is not the last chunk")
    ihdr = chunks[0][1]
    w, h, bitdepth, colortype, comp, filt, interlace = struct.unpack(
        ">IIBBBBB", ihdr)
    return {"width": w, "height": h, "bit_depth": bitdepth,
            "color_type": colortype, "chunks": types}


def parse_jpeg(data: bytes) -> Dict[str, Any]:
    """Walk JPEG markers. Raises ValueError on structural defects. Returns
    SOF-derived width/height/components."""
    if len(data) < 4 or data[0] != 0xFF or data[1] != 0xD8:
        raise ValueError("missing SOI marker")
    off = 2
    sof = None
    # Markers without a length field (standalone).
    standalone = {0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7,
                  0xD8, 0xD9, 0x01}
    found_eoi = False
    while off + 2 <= len(data):
        if data[off] != 0xFF:
            raise ValueError(f"expected marker at offset {off}")
        marker = data[off + 1]
        while marker == 0xFF:  # fill bytes
            off += 1
            marker = data[off + 1]
        if marker == 0xD9:
            found_eoi = True
            off += 2
            break
        if marker in standalone:
            off += 2
            continue
        if off + 4 > len(data):
            raise ValueError("truncated segment header")
        (seglen,) = struct.unpack(">H", data[off + 2:off + 4])
        if seglen < 2 or off + 2 + seglen > len(data):
            raise ValueError(f"bad segment length for marker FF{marker:02X}")
        if marker in (0xC0, 0xC2):  # SOF0 / SOF2
            seg = data[off + 4:off + 2 + seglen]
            h, w = struct.unpack(">HH", seg[1:5])
            sof = {"width": w, "height": h, "components": seg[5],
                   "sof": f"SOF{marker - 0xC0}"}
        if marker == 0xDA:  # SOS: entropy-coded scan follows; not markers.
            # Skip the SOS header, then scan for EOI honoring byte stuffing
            # (0xFF00) and restart markers (0xFFD0-0xFFD7).
            scan = off + 2 + seglen
            while scan + 1 < len(data):
                if data[scan] != 0xFF:
                    scan += 1
                    continue
                nxt = data[scan + 1]
                if nxt == 0x00 or 0xD0 <= nxt <= 0xD7:
                    scan += 2
                    continue
                if nxt == 0xD9:
                    found_eoi = True
                    off = scan + 2
                    break
                raise ValueError(f"unexpected marker FF{nxt:02X} in scan data")
            break
        off += 2 + seglen
    if not found_eoi:
        raise ValueError("missing EOI marker")
    if off != len(data):
        raise ValueError("trailing bytes after EOI")
    if sof is None:
        raise ValueError("no SOF marker found")
    return sof


def parse_webp(data: bytes) -> Dict[str, Any]:
    """Parse the WebP RIFF container. Raises ValueError on defects. Returns
    width/height/alpha for VP8/VP8L/VP8X payloads."""
    if len(data) < 12 or data[0:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ValueError("not a RIFF/WEBP container")
    (riff_size,) = struct.unpack("<I", data[4:8])
    if 8 + riff_size > len(data):
        raise ValueError("RIFF size exceeds file length")
    off = 12
    first = None
    info: Dict[str, Any] = {"container": "RIFF/WEBP"}
    while off + 8 <= len(data):
        tag = data[off:off + 4]
        (csize,) = struct.unpack("<I", data[off + 4:off + 8])
        cdata = data[off + 8:off + 8 + csize]
        if len(cdata) < csize:
            raise ValueError(f"truncated chunk {tag!r}")
        if first is None:
            first = tag
            if tag == b"VP8 ":
                if len(cdata) < 10 or cdata[3:6] != b"\x9d\x01\x2a":
                    raise ValueError("bad VP8 frame start code")
                w = struct.unpack("<H", cdata[6:8])[0] & 0x3FFF
                h = struct.unpack("<H", cdata[8:10])[0] & 0x3FFF
                info.update({"codec": "VP8", "width": w, "height": h,
                             "alpha": False})
            elif tag == b"VP8L":
                if not cdata or cdata[0] != 0x2F:
                    raise ValueError("bad VP8L signature")
                v = struct.unpack("<I", cdata[1:5])[0]
                info.update({"codec": "VP8L",
                             "width": (v & 0x3FFF) + 1,
                             "height": ((v >> 14) & 0x3FFF) + 1,
                             "alpha": bool((v >> 28) & 1)})
            elif tag == b"VP8X":
                if len(cdata) < 10:
                    raise ValueError("truncated VP8X header")
                flags = cdata[0]
                w = int.from_bytes(cdata[4:7], "little") + 1
                h = int.from_bytes(cdata[7:10], "little") + 1
                info.update({"codec": "VP8X", "width": w, "height": h,
                             "alpha": bool(flags & 0x10)})
            else:
                raise ValueError(f"unexpected first chunk {tag!r}")
        off += 8 + csize + (csize % 2)  # pad byte on odd sizes
    if first is None:
        raise ValueError("no chunks in WebP container")
    return info


# ---------------------------------------------------------------------------
# The eight validator classes
# ---------------------------------------------------------------------------

def _check(name: str, passed: bool, actual: str = "",
           expected: str = "") -> VerificationCheck:
    return VerificationCheck(name=name,
                             status="passed" if passed else "failed",
                             actual=actual, expected=expected)


def check_structure(fmt: str, data: bytes) -> VerificationCheck:
    """Class 1: format structural validity (chunk parse, not magic bytes)."""
    try:
        if fmt == "png":
            info = png_info(data)
            return _check("png-structure-valid", True,
                          actual=f"chunks={','.join(info['chunks'])}",
                          expected="IHDR-first, IDAT present, IEND-last, CRCs ok")
        if fmt in ("jpeg", "jpg"):
            info = parse_jpeg(data)
            return _check("jpeg-structure-valid", True,
                          actual=f"{info['sof']} {info['width']}x{info['height']}",
                          expected="SOI..SOF..EOI, segment walk clean")
        if fmt == "webp":
            info = parse_webp(data)
            return _check("webp-structure-valid", True,
                          actual=f"{info['codec']} {info['width']}x{info['height']}",
                          expected="RIFF/WEBP container, VP8/VP8L/VP8X")
    except ValueError as e:
        return _check(f"{fmt}-structure-valid", False,
                      actual=f"structural defect: {e}", expected="clean parse")
    return _check(f"{fmt}-structure-valid", False,
                  actual=f"unknown format {fmt}", expected="png|jpeg|webp")


def _parsed_dims(fmt: str, data: bytes) -> Tuple[int, int]:
    if fmt == "png":
        i = png_info(data)
        return i["width"], i["height"]
    if fmt in ("jpeg", "jpg"):
        i = parse_jpeg(data)
        return i["width"], i["height"]
    i = parse_webp(data)
    return i["width"], i["height"]


def check_dimensions(fmt: str, data: bytes, exp_w: int,
                     exp_h: int) -> VerificationCheck:
    """Class 2: decoded dimensions match the requested raster size."""
    try:
        w, h = _parsed_dims(fmt, data)
    except ValueError as e:
        return _check("dimensions-match", False, actual=f"unparseable: {e}",
                      expected=f"{exp_w}x{exp_h}")
    return _check("dimensions-match", (w, h) == (exp_w, exp_h),
                  actual=f"{w}x{h}", expected=f"{exp_w}x{exp_h}")


def _png_alpha_used(data: bytes) -> bool:
    """True when at least one pixel is actually transparent. A fully-opaque
    RGBA image carries an alpha channel structurally but does not use it —
    for sprite work that counts as missing alpha."""
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    if img.mode not in ("RGBA", "LA"):
        return False
    alpha = img.getchannel("A")
    return alpha.getextrema()[0] < 255


def check_alpha(fmt: str, data: bytes, required: bool) -> VerificationCheck:
    """Class 3: alpha channel presence matches the format contract.

    PNG sprites carry real, used alpha (color type 6 with at least one
    transparent pixel); JPEG never has alpha; WebP reports its container
    alpha flag.
    """
    try:
        if fmt == "png":
            ct = png_info(data)["color_type"]
            has = ct in (4, 6) and _png_alpha_used(data)
            detail = f"color_type={ct} alpha_used={has}"
        elif fmt in ("jpeg", "jpg"):
            has = False
            detail = "JPEG has no alpha channel by format"
        else:
            has = bool(parse_webp(data).get("alpha"))
            detail = f"container alpha={has}"
    except ValueError as e:
        return _check("alpha-channel", False, actual=f"unparseable: {e}",
                      expected=f"alpha_required={required}")
    ok = (has == required) if fmt != "jpeg" else (not required and not has)
    # JPEG: required must be False (format cannot carry alpha); has is False.
    return _check("alpha-channel", ok, actual=detail,
                  expected=f"alpha_required={required}")


def check_color_space(fmt: str, data: bytes) -> VerificationCheck:
    """Class 4: sane color encoding for the format."""
    try:
        if fmt == "png":
            ct = png_info(data)["color_type"]
            ok = ct in (2, 6)
            return _check("color-space", ok, actual=f"color_type={ct}",
                          expected="2 (RGB) or 6 (RGBA)")
        if fmt in ("jpeg", "jpg"):
            comps = parse_jpeg(data)["components"]
            return _check("color-space", comps == 3,
                          actual=f"components={comps}", expected="3 (YCbCr/RGB)")
        codec = parse_webp(data)["codec"]
        return _check("color-space", codec in ("VP8", "VP8L", "VP8X"),
                      actual=f"codec={codec}", expected="VP8/VP8L/VP8X")
    except ValueError as e:
        return _check("color-space", False, actual=f"unparseable: {e}",
                      expected="parseable color encoding")


def check_file_size(data: bytes, max_bytes: int) -> VerificationCheck:
    """Class 5: non-empty and within the configured cap."""
    n = len(data)
    return _check("file-size", 0 < n <= max_bytes, actual=f"{n} bytes",
                  expected=f"0 < size <= {max_bytes}")


def check_sprite_bounds(fmt: str, data: bytes, bound_w: int,
                        bound_h: int) -> VerificationCheck:
    """Class 6: decoded image fits inside the declared sprite bounds."""
    try:
        w, h = _parsed_dims(fmt, data)
    except ValueError as e:
        return _check("sprite-bounds", False, actual=f"unparseable: {e}",
                      expected=f"within {bound_w}x{bound_h}")
    return _check("sprite-bounds", w <= bound_w and h <= bound_h,
                  actual=f"{w}x{h}", expected=f"within {bound_w}x{bound_h}")


def check_naming(name: str) -> VerificationCheck:
    """Class 7: asset filename follows the convention."""
    return _check("naming-convention", bool(_NAMING_RE.match(name or "")),
                  actual=name or "", expected="[a-z0-9-].(png|jpg|jpeg|webp)")


def check_hash(data: bytes) -> VerificationCheck:
    """Class 8: content hash computable and recorded (binding to the expected
    hash happens at manifest assembly; see verify_asset_manifest)."""
    return _check("content-hash", True, actual=f"sha256:{sha256_hex(data)}",
                  expected="sha256 recorded")


def run_raster_checks(fmt: str, data: bytes, *, width: int, height: int,
                      require_alpha: bool, max_bytes: int,
                      bound_w: int, bound_h: int,
                      name: str) -> List[VerificationCheck]:
    """Run all eight validator classes for one raster artifact."""
    return [
        check_structure(fmt, data),
        check_dimensions(fmt, data, width, height),
        check_alpha(fmt, data, require_alpha),
        check_color_space(fmt, data),
        check_file_size(data, max_bytes),
        check_sprite_bounds(fmt, data, bound_w, bound_h),
        check_naming(name),
        check_hash(data),
    ]


# ---------------------------------------------------------------------------
# SVG input coercion (scene dict -> SVG, mirroring SvgAdapter's primitive set)
# ---------------------------------------------------------------------------

def scene_to_svg(scene: Dict[str, Any], width: int, height: int) -> str:
    """Build SVG from a scene dict (rect/circle/text/path primitives + bg),
    the same primitive contract the genuine SvgAdapter implements."""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
           f'height="{height}" viewBox="0 0 {width} {height}">')
    bg = scene.get("bg")
    if bg:
        svg += f'<rect width="{width}" height="{height}" fill="{bg}"/>'
    for p in scene.get("primitives") or []:
        t = p.get("type")
        if t == "rect":
            svg += (f'<rect x="{p.get("x", 0)}" y="{p.get("y", 0)}" '
                    f'width="{p.get("w", 100)}" height="{p.get("h", 100)}" '
                    f'fill="{p.get("fill", "#ccc")}" />')
        elif t == "circle":
            svg += (f'<circle cx="{p.get("x", 50)}" cy="{p.get("y", 50)}" '
                    f'r="{p.get("r", 25)}" fill="{p.get("fill", "#ccc")}" />')
        elif t == "text":
            svg += f'<text x="{p.get("x", 0)}" y="{p.get("y", 20)}">{p.get("text", "")}</text>'
        elif t == "path":
            fill = p.get("fill")
            fill_attr = f' fill="{fill}"' if fill else ' fill="none"'
            stroke = p.get("stroke")
            stroke_attr = (f' stroke="{stroke}" stroke-width="{p.get("stroke_width", 2)}"'
                           if stroke else "")
            svg += f'<path d="{p.get("d", "")}"{fill_attr}{stroke_attr} />'
    svg += "</svg>"
    return svg


def coerce_svg_bytes(spec, width: int, height: int) -> bytes:
    """Extract SVG bytes from a spec: inline SVG text/bytes, scene dict, or
    config svg. Fail-closed on anything that is not SVG."""
    inline = spec.source.inlineData if spec.source is not None else None
    raw: bytes
    if isinstance(inline, bytes):
        raw = inline
    elif isinstance(inline, str):
        raw = inline.encode("utf-8")
    elif isinstance(inline, dict):
        raw = scene_to_svg(inline, width, height).encode("utf-8")
    else:
        raw = (spec.config.get("svg") or "").encode("utf-8")
    if b"<svg" not in raw or b"</svg>" not in raw:
        raise ForgeError("raster input is not SVG (no <svg> root): fail closed",
                         "SVG_INPUT_INVALID", spec.id)
    return raw


# ---------------------------------------------------------------------------
# Asset manifest (deterministic; timestamps excluded from identity, P3 S5.6)
# ---------------------------------------------------------------------------

def assemble_asset_manifest(mission_id: str, node_id: str,
                            entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Assemble the canonical Asset Manifest. entries carry name/format/width/
    height/sha256/size_bytes/has_alpha/color_space/source. The manifest hash
    covers the canonical manifest minus itself (no self-reference)."""
    assets = []
    for e in entries:
        assets.append({
            "name": e["name"],
            "format": e["format"],
            "width": int(e["width"]),
            "height": int(e["height"]),
            "sha256": e["sha256"],
            "size_bytes": int(e["size_bytes"]),
            "has_alpha": bool(e["has_alpha"]),
            "color_space": e["color_space"],
            "source": e.get("source", f"{RASTERIZER_NAME} {RASTERIZER_VERSION} svg-raster"),
        })
    assets.sort(key=lambda a: a["name"])
    manifest = {
        "manifest_version": "1.0.0",
        "mission_id": mission_id,
        "node_id": node_id,
        "rasterizer": {"name": RASTERIZER_NAME, "version": RASTERIZER_VERSION,
                       "pins": RASTERIZER_PINS},
        "assets": assets,
    }
    canonical = stable_stringify(manifest)
    manifest["manifest_sha256"] = hashlib.sha256(
        canonical.encode("utf-8")).hexdigest()
    return manifest


def verify_asset_manifest(manifest: Dict[str, Any],
                          name_to_bytes: Dict[str, bytes]) -> Tuple[bool, List[str]]:
    """Recompute every recorded hash from the actual bytes. Returns
    (ok, issues). Any tampering or missing asset fails."""
    issues: List[str] = []
    seen = set()
    for a in manifest.get("assets", []):
        name = a["name"]
        seen.add(name)
        data = name_to_bytes.get(name)
        if data is None:
            issues.append(f"{name}: bytes missing")
            continue
        if sha256_hex(data) != a["sha256"]:
            issues.append(f"{name}: hash mismatch (tampered or regenerated)")
        if len(data) != a["size_bytes"]:
            issues.append(f"{name}: size mismatch")
    for name in name_to_bytes:
        if name not in seen:
            issues.append(f"{name}: bytes present but not in manifest")
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    if hashlib.sha256(stable_stringify(body).encode()).hexdigest() != manifest.get("manifest_sha256"):
        issues.append("manifest_sha256 mismatch")
    return (not issues, issues)


# ---------------------------------------------------------------------------
# Promotion via the machine-enforced lifecycle (P0/P2 transition API)
# ---------------------------------------------------------------------------

def promote_raster_adapters(forge, evidence: Dict[str, str]):
    """Promote forge.graphics.png/jpeg/webp SIMULATION_TOKEN -> ARTIFACT_PRODUCING
    through CapabilityRegistry.transition() — one rung at a time, reason and
    evidence mandatory at every step. The demotion record stays in
    state_history (append-only). Fail-closed: refuses unless the adapter is
    currently SIMULATION_TOKEN (no silent re-promotion, no skips)."""
    from .capability import CapabilityStateError
    reg = forge["capability_states"]
    rung_evidence = {
        "DECLARED": ("P5 declares genuine raster implementation; fake token "
                     "implementation removed", evidence["declared"]),
        "SCAFFOLDED": ("shared rasterization component + adapter wiring "
                       "scaffolded", evidence["scaffolded"]),
        "IMPLEMENTED": ("real SVG parse -> pixel buffer -> format encode; "
                       "eight validator classes in Verify", evidence["implemented"]),
        "ARTIFACT_PRODUCING": ("validator matrix + independent-parser evidence; "
                              "determinism proven; fail-closed paths tested",
                              evidence["producing"]),
    }
    for aid in RASTER_ADAPTER_IDS:
        rec = reg.get_or_throw(aid)
        if rec.state != "SIMULATION_TOKEN":
            raise CapabilityStateError(
                f"{aid} is {rec.state}, not SIMULATION_TOKEN: refusing "
                f"promotion (no silent re-promotion)")
        for rung in _PROMOTION_RUNGS:
            reason, ev = rung_evidence[rung]
            reg.transition(aid, rung,
                           reason=f"[P5 {MISSION_ID}] {reason}", evidence=ev)
    return {aid: reg.get(aid) for aid in RASTER_ADAPTER_IDS}
