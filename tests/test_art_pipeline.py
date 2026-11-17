"""P5 Real 2D Asset Pipeline tests — MC-GAME-PRODUCTION-001-P5-ART-001.

Proves the brief S6 acceptance criteria:
- genuine SVG -> raster -> PNG/JPEG/WebP (no token output)
- eight validator classes, positive + negative (validators REJECT broken assets)
- independent-parser confirmation (parsers written in THIS file, not the
  adapters' own checks)
- determinism: byte-identical across runs
- promotion-transition integrity via the machine-enforced P0/P2 ladder
- fail-closed when the rasterizer is absent
- asset manifest assembly + tamper detection

Honest-toolchain rule (brief S5.4): rasterization runs through the real
cairosvg 2.7.1 provisioned in ~/.raster-p5. FORGE_RASTERIZER_OFF=1 simulates
absence for the fail-closed tests.
"""
from __future__ import annotations

import asyncio
import binascii
import hashlib
import io
import struct

import pytest

from mini_concierge.forge import create_default_forge
from mini_concierge.forge import raster as R
from mini_concierge.forge.adapter_contract import (
    build_execution_context,
    check_contract_conformance,
    validate_envelope,
)
from mini_concierge.forge.capability import CapabilityStateError
from mini_concierge.forge.types import (
    ArtifactSource,
    ArtifactSpec,
    ArtifactTarget,
    ForgeError,
)

MISSION = "MC-GAME-PRODUCTION-001-P5-ART-001"
NODE = "p5-test-node"
W = H = 256

# --- Original-art sprite scenes (rect/circle primitives; the SvgAdapter contract).
TOWER = {"primitives": [
    {"type": "rect", "x": 126, "y": 36, "w": 4, "h": 48, "fill": "#6b4f35"},
    {"type": "rect", "x": 130, "y": 40, "w": 40, "h": 22, "fill": "#c0392b"},
    {"type": "rect", "x": 88, "y": 80, "w": 16, "h": 20, "fill": "#8a8f98"},
    {"type": "rect", "x": 108, "y": 80, "w": 16, "h": 20, "fill": "#8a8f98"},
    {"type": "rect", "x": 128, "y": 80, "w": 16, "h": 20, "fill": "#8a8f98"},
    {"type": "rect", "x": 148, "y": 80, "w": 16, "h": 20, "fill": "#8a8f98"},
    {"type": "rect", "x": 88, "y": 96, "w": 80, "h": 120, "fill": "#8a8f98"},
    {"type": "rect", "x": 88, "y": 96, "w": 14, "h": 120, "fill": "#6e7480"},
    {"type": "rect", "x": 112, "y": 176, "w": 32, "h": 40, "fill": "#4a3226"},
    {"type": "circle", "x": 128, "y": 176, "r": 16, "fill": "#4a3226"},
    {"type": "circle", "x": 128, "y": 130, "r": 12, "fill": "#2c3e50"},
]}
ENEMY = {"primitives": [
    {"type": "rect", "x": 100, "y": 52, "w": 12, "h": 20, "fill": "#5b2c6f"},
    {"type": "rect", "x": 124, "y": 44, "w": 12, "h": 24, "fill": "#5b2c6f"},
    {"type": "rect", "x": 148, "y": 52, "w": 12, "h": 20, "fill": "#5b2c6f"},
    {"type": "circle", "x": 128, "y": 140, "r": 62, "fill": "#7d3c98"},
    {"type": "circle", "x": 128, "y": 160, "r": 36, "fill": "#9b59b6"},
    {"type": "circle", "x": 108, "y": 120, "r": 14, "fill": "#ffffff"},
    {"type": "circle", "x": 148, "y": 120, "r": 14, "fill": "#ffffff"},
    {"type": "circle", "x": 110, "y": 122, "r": 6, "fill": "#1a1a1a"},
    {"type": "circle", "x": 150, "y": 122, "r": 6, "fill": "#1a1a1a"},
    {"type": "rect", "x": 96, "y": 196, "w": 22, "h": 12, "fill": "#5b2c6f"},
    {"type": "rect", "x": 138, "y": 196, "w": 22, "h": 12, "fill": "#5b2c6f"},
]}
PROJECTILE = {"primitives": [
    {"type": "circle", "x": 128, "y": 128, "r": 54, "fill": "#f9e79f"},
    {"type": "circle", "x": 128, "y": 128, "r": 34, "fill": "#f5b041"},
    {"type": "rect", "x": 72, "y": 118, "w": 96, "h": 20, "fill": "#e67e22"},
    {"type": "circle", "x": 172, "y": 128, "r": 14, "fill": "#e67e22"},
    {"type": "rect", "x": 96, "y": 122, "w": 48, "h": 12, "fill": "#fdebd0"},
]}
TILE = {"primitives": [
    {"type": "rect", "x": 16, "y": 16, "w": 224, "h": 224, "fill": "#5da24a"},
    {"type": "rect", "x": 16, "y": 16, "w": 224, "h": 12, "fill": "#4a8a3d"},
    {"type": "rect", "x": 16, "y": 228, "w": 224, "h": 12, "fill": "#4a8a3d"},
    {"type": "rect", "x": 16, "y": 28, "w": 12, "h": 200, "fill": "#4a8a3d"},
    {"type": "rect", "x": 228, "y": 28, "w": 12, "h": 200, "fill": "#4a8a3d"},
    {"type": "rect", "x": 60, "y": 80, "w": 6, "h": 24, "fill": "#3f7a35"},
    {"type": "rect", "x": 72, "y": 84, "w": 6, "h": 20, "fill": "#3f7a35"},
    {"type": "rect", "x": 170, "y": 150, "w": 6, "h": 24, "fill": "#3f7a35"},
    {"type": "rect", "x": 182, "y": 154, "w": 6, "h": 20, "fill": "#3f7a35"},
    {"type": "circle", "x": 180, "y": 90, "r": 10, "fill": "#7fb069"},
    {"type": "circle", "x": 70, "y": 180, "r": 8, "fill": "#7fb069"},
]}
SPRITES = {"tower": TOWER, "enemy": ENEMY, "projectile": PROJECTILE, "tile": TILE}
FORMATS = (("forge.graphics.png", "png"), ("forge.graphics.jpeg", "jpeg"),
           ("forge.graphics.webp", "webp"))


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="module")
def forge():
    f = create_default_forge()
    ev = {k: f"p5-test-evidence {k} (MC-GAME-PRODUCTION-001-P5-ART-001)"
          for k in ("declared", "scaffolded", "implemented", "producing")}
    R.promote_raster_adapters(f, ev)
    return f


def _svg_bytes(forge, scene):
    adapter = forge["adapters"].get("forge.graphics.svg")
    ctx = build_execution_context(adapter, forge["capability_states"])
    spec = ArtifactSpec(id="p5-svg-src", type="VectorScene", category="graphics",
                        format="svg", version="1.0.0",
                        source=ArtifactSource(kind="inline", inlineData=scene),
                        target=ArtifactTarget(format="svg"),
                        config={"width": W, "height": H},
                        mission_id=MISSION, node_id=NODE)
    return _run(adapter.materialize(spec, ctx))


def _raster_spec(aid, fmt, svg_bytes, name, **cfg):
    config = {"width": W, "height": H, "name": name}
    config.update(cfg)
    return ArtifactSpec(id=f"p5-{name}-{fmt}", type="RasterImage",
                        category="graphics", format=fmt, version="1.0.0",
                        source=ArtifactSource(kind="inline", inlineData=svg_bytes),
                        target=ArtifactTarget(format=fmt), config=config,
                        mission_id=MISSION, node_id=NODE)


def _ctx(forge, aid):
    adapter = forge["adapters"].get(aid)
    return adapter, build_execution_context(adapter, forge["capability_states"])


def _execute(forge, aid, fmt, svg_bytes, name, **cfg):
    adapter, ctx = _ctx(forge, aid)
    return _run(adapter.execute(_raster_spec(aid, fmt, svg_bytes, name, **cfg), ctx))


# ---------------------------------------------------------------------------
# 1. Rasterizer provisioning (honest toolchain)
# ---------------------------------------------------------------------------

def test_rasterizer_provisioned_pinned():
    r = R.find_rasterizer()
    assert r is not None, "rasterizer missing: pipeline must fail closed, not fake"
    assert r["name"] == "cairosvg" and r["version"] == "2.7.1", r


def test_fail_closed_without_rasterizer(forge, monkeypatch):
    monkeypatch.setenv("FORGE_RASTERIZER_OFF", "1")
    assert R.find_rasterizer() is None
    adapter, ctx = _ctx(forge, "forge.graphics.png")
    spec = _raster_spec("forge.graphics.png", "png", b"<svg></svg>", "x.png")
    with pytest.raises(ForgeError) as e:
        _run(adapter.materialize(spec, ctx))
    assert e.value.code == "RASTERIZER_MISSING"


# ---------------------------------------------------------------------------
# 2. Promotion-transition integrity (machine-enforced P0/P2 ladder)
# ---------------------------------------------------------------------------

def test_seed_stays_simulation_token_with_demotion_record():
    f = create_default_forge()  # fresh: no promotion applied
    for aid in R.RASTER_ADAPTER_IDS:
        rec = f["capability_states"].get(aid)
        assert rec.state == "SIMULATION_TOKEN", aid
        assert rec.demotion_reason and "DEMOTED" in rec.demotion_reason, aid
        # Adapter implementation moved to 2.0.0; registry state untouched by hand.
        assert rec.version == "2.0.0", aid


def test_promotion_walks_ladder_with_history(forge):
    for aid in R.RASTER_ADAPTER_IDS:
        rec = forge["capability_states"].get(aid)
        assert rec.state == "ARTIFACT_PRODUCING", aid
        hist = [t.current for t in rec.state_history]
        assert hist == ["SIMULATION_TOKEN", "DECLARED", "SCAFFOLDED",
                        "IMPLEMENTED", "ARTIFACT_PRODUCING"], hist
        # Demotion record preserved (append-only history).
        assert "DEMOTED" in rec.state_history[0].reason, aid
        # Every rung carries reason + evidence (machine-enforced).
        for t in rec.state_history[1:]:
            assert t.reason and t.evidence, (aid, t.current)


def test_no_silent_repromotion(forge):
    ev = {k: "x" for k in ("declared", "scaffolded", "implemented", "producing")}
    with pytest.raises(CapabilityStateError):
        R.promote_raster_adapters(forge, ev)


def test_completion_is_not_acceptance(forge):
    # P5 completion must not self-promote: states stay exactly at the evidence.
    for aid in R.RASTER_ADAPTER_IDS:
        rec = forge["capability_states"].get(aid)
        assert rec.state == "ARTIFACT_PRODUCING", aid
        assert rec.state not in ("VERIFIED", "REPRODUCIBLE", "PRODUCTION"), aid


def test_fake_behavior_no_longer_reachable(forge):
    svg = _svg_bytes(forge, TOWER)
    png = _execute(forge, "forge.graphics.png", "png", svg, "tower-sprite.png")["bytes"]
    # Old 1.0.0 token pattern was PNG magic + b"PNG:<id>:<w>x<h>" text.
    assert b"PNG:p5-" not in png
    R.png_info(png)  # real chunk parse succeeds


def test_contract_conformance_three_adapters(forge):
    for aid in R.RASTER_ADAPTER_IDS:
        report = check_contract_conformance(forge["adapters"].get(aid))
        assert report["valid"], f"{aid}: {report['errors']}"


# ---------------------------------------------------------------------------
# 3. Independent parsers (written in THIS file; not the adapters' own checks)
# ---------------------------------------------------------------------------

def _indep_png_ok(data: bytes) -> bool:
    """Independent PNG validation: signature, chunk walk, CRC32, IHDR-first,
    IDAT present, IEND last, no trailing bytes."""
    try:
        if data[:8] != bytes([137, 80, 78, 71, 13, 10, 26, 10]):
            return False
        off, types = 8, []
        while True:
            (ln,) = struct.unpack(">I", data[off:off + 4])
            t = data[off + 4:off + 8]
            if binascii.crc32(data[off + 4:off + 8 + ln]) & 0xFFFFFFFF != \
               struct.unpack(">I", data[off + 8 + ln:off + 12 + ln])[0]:
                return False
            types.append(t)
            off += 12 + ln
            if t == b"IEND":
                break
        return types[0] == b"IHDR" and b"IDAT" in types and off == len(data)
    except Exception:
        return False


def _indep_jpeg_ok(data: bytes) -> bool:
    """Independent JPEG validation: SOI, segment walk with SOS scan handling,
    SOF present, EOI-terminated, no trailing bytes."""
    try:
        if data[:2] != b"\xff\xd8":
            return False
        off, sof, eoi = 2, False, False
        while off + 2 <= len(data):
            if data[off] != 0xFF:
                return False
            m = data[off + 1]
            if m == 0xD9:
                eoi, off = True, off + 2
                break
            if m in (0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0x01):
                off += 2
                continue
            (ln,) = struct.unpack(">H", data[off + 2:off + 4])
            if m in (0xC0, 0xC2):
                sof = True
            if m == 0xDA:
                s = off + 2 + ln
                while s + 1 < len(data):
                    if data[s] != 0xFF:
                        s += 1
                        continue
                    n = data[s + 1]
                    if n == 0x00 or 0xD0 <= n <= 0xD7:
                        s += 2
                        continue
                    if n == 0xD9:
                        eoi, off = True, s + 2
                        break
                    return False
                break
            off += 2 + ln
        return sof and eoi and off == len(data)
    except Exception:
        return False


def _indep_webp_ok(data: bytes) -> bool:
    """Independent WebP validation: RIFF/WEBP container, chunk walk, payload."""
    try:
        if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
            return False
        (rsz,) = struct.unpack("<I", data[4:8])
        if 8 + rsz > len(data):
            return False
        off, seen = 12, False
        while off + 8 <= len(data):
            tag, (csz,) = data[off:off + 4], struct.unpack("<I", data[off + 4:off + 8])
            if tag in (b"VP8 ", b"VP8L", b"VP8X"):
                seen = True
            off += 8 + csz + (csz % 2)
        return seen
    except Exception:
        return False


_INDEP = {"png": _indep_png_ok, "jpeg": _indep_jpeg_ok, "webp": _indep_webp_ok}


# ---------------------------------------------------------------------------
# 4. Raster correctness matrix: 4 sprites x 3 formats, all 8 checks pass
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("sprite", sorted(SPRITES))
@pytest.mark.parametrize("aid,fmt", FORMATS)
def test_raster_matrix_all_checks_pass(forge, sprite, aid, fmt):
    svg = _svg_bytes(forge, SPRITES[sprite])
    ext = "jpg" if fmt == "jpeg" else fmt
    result = _execute(forge, aid, fmt, svg, f"{sprite}-sprite.{ext}")
    assert result["verification"].status == "passed"
    checks = {c.name: c for c in result["verification"].checks}
    assert len(checks) == 8, [c.name for c in result["verification"].checks]
    failed = [n for n, c in checks.items() if c.status != "passed"]
    assert not failed, failed
    # P3 envelope on every output.
    assert validate_envelope(result["envelope"])["valid"]


@pytest.mark.parametrize("sprite", sorted(SPRITES))
@pytest.mark.parametrize("aid,fmt", FORMATS)
def test_independent_parser_confirms_output(forge, sprite, aid, fmt):
    svg = _svg_bytes(forge, SPRITES[sprite])
    ext = "jpg" if fmt == "jpeg" else fmt
    data = _execute(forge, aid, fmt, svg, f"{sprite}-sprite.{ext}")["bytes"]
    assert _INDEP[fmt](data), f"independent parser rejects {sprite}/{fmt}"


# ---------------------------------------------------------------------------
# 5. Validator matrix, negative: each class REJECTS broken assets
# ---------------------------------------------------------------------------

def _real_png(forge, w=W, h=H, opaque=False):
    scene = {"bg": "#112233" if opaque else None,
             "primitives": [{"type": "circle", "x": w // 2, "y": h // 2,
                             "r": min(w, h) // 3, "fill": "#ff8800"}]}
    if opaque:
        scene.pop("bg")
        scene["primitives"].insert(
            0, {"type": "rect", "x": 0, "y": 0, "w": w, "h": h, "fill": "#112233"})
    svg = R.scene_to_svg(scene, w, h).encode()
    return R.encode_png(R.rasterize_svg(svg, w, h))


def _failed(checks, name):
    return next(c for c in checks if c.name == name).status == "failed"


def test_negative_truncated_png_rejected(forge):
    data = _real_png(forge)[:100]
    assert _failed(R.run_raster_checks("png", data, width=W, height=H,
                                      require_alpha=True, max_bytes=2_000_000,
                                      bound_w=W, bound_h=H, name="t.png"),
                  "png-structure-valid")


def test_negative_bad_crc_rejected(forge):
    data = bytearray(_real_png(forge))
    data[60] ^= 0xFF  # corrupt a byte inside IDAT
    assert _failed(R.run_raster_checks("png", bytes(data), width=W, height=H,
                                      require_alpha=True, max_bytes=2_000_000,
                                      bound_w=W, bound_h=H, name="t.png"),
                  "png-structure-valid")


def test_negative_jpeg_missing_eoi_rejected(forge):
    svg = _svg_bytes(forge, TOWER)
    data = _execute(forge, "forge.graphics.jpeg", "jpeg", svg, "t.jpg")["bytes"]
    assert _failed(R.run_raster_checks("jpeg", data[:-2], width=W, height=H,
                                      require_alpha=False, max_bytes=2_000_000,
                                      bound_w=W, bound_h=H, name="t.jpg"),
                  "jpeg-structure-valid")


def test_negative_webp_bad_container_rejected():
    bad = b"RIFF\x00\x00\x00\x00NOTW" + b"\x00" * 16
    assert _failed(R.run_raster_checks("webp", bad, width=W, height=H,
                                      require_alpha=True, max_bytes=2_000_000,
                                      bound_w=W, bound_h=H, name="t.webp"),
                  "webp-structure-valid")


def test_negative_wrong_dimensions_rejected(forge):
    data = _real_png(forge, w=64, h=64)
    assert _failed(R.run_raster_checks("png", data, width=128, height=128,
                                      require_alpha=True, max_bytes=2_000_000,
                                      bound_w=256, bound_h=256, name="t.png"),
                  "dimensions-match")


def test_negative_missing_alpha_rejected(forge):
    data = _real_png(forge, opaque=True)  # RGB, color type 2
    assert _failed(R.run_raster_checks("png", data, width=W, height=H,
                                      require_alpha=True, max_bytes=2_000_000,
                                      bound_w=W, bound_h=H, name="t.png"),
                  "alpha-channel")


def test_negative_alpha_demanded_of_jpeg_rejected(forge):
    svg = _svg_bytes(forge, TOWER)
    data = _execute(forge, "forge.graphics.jpeg", "jpeg", svg, "t.jpg")["bytes"]
    assert _failed(R.run_raster_checks("jpeg", data, width=W, height=H,
                                      require_alpha=True, max_bytes=2_000_000,
                                      bound_w=W, bound_h=H, name="t.jpg"),
                  "alpha-channel")


def test_negative_grayscale_color_space_rejected():
    from PIL import Image
    img = Image.new("L", (32, 32), 128)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    assert _failed(R.run_raster_checks("png", buf.getvalue(), width=32, height=32,
                                      require_alpha=False, max_bytes=2_000_000,
                                      bound_w=32, bound_h=32, name="t.png"),
                  "color-space")


def test_negative_oversize_file_rejected(forge):
    data = _real_png(forge)
    assert _failed(R.run_raster_checks("png", data, width=W, height=H,
                                      require_alpha=True, max_bytes=10,
                                      bound_w=W, bound_h=H, name="t.png"),
                  "file-size")


def test_negative_out_of_bounds_rejected(forge):
    data = _real_png(forge)
    assert _failed(R.run_raster_checks("png", data, width=W, height=H,
                                      require_alpha=True, max_bytes=2_000_000,
                                      bound_w=32, bound_h=32, name="t.png"),
                  "sprite-bounds")


def test_negative_bad_naming_rejected(forge):
    data = _real_png(forge)
    for bad in ("Bad Name.PNG", "../evil.png", "x.bmp", ""):
        assert _failed(R.run_raster_checks("png", data, width=W, height=H,
                                          require_alpha=True, max_bytes=2_000_000,
                                          bound_w=W, bound_h=H, name=bad),
                      "naming-convention"), bad


def test_negative_hash_mismatch_detected_in_manifest(forge):
    svg = _svg_bytes(forge, TOWER)
    data = _execute(forge, "forge.graphics.png", "png", svg, "tower-sprite.png")["bytes"]
    entry = {"name": "tower-sprite.png", "format": "png", "width": W, "height": H,
             "sha256": R.sha256_hex(data), "size_bytes": len(data),
             "has_alpha": True, "color_space": "RGBA"}
    manifest = R.assemble_asset_manifest(MISSION, NODE, [entry])
    tampered = bytearray(data)
    tampered[100] ^= 0x01
    ok, issues = R.verify_asset_manifest(manifest, {"tower-sprite.png": bytes(tampered)})
    assert not ok and any("hash mismatch" in i for i in issues)


# ---------------------------------------------------------------------------
# 6. Determinism + manifest
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("aid,fmt", FORMATS)
def test_determinism_byte_identical(forge, aid, fmt):
    svg = _svg_bytes(forge, ENEMY)
    ext = "jpg" if fmt == "jpeg" else fmt
    a = _execute(forge, aid, fmt, svg, f"enemy-sprite.{ext}")["bytes"]
    b = _execute(forge, aid, fmt, svg, f"enemy-sprite.{ext}")["bytes"]
    assert a == b and len(a) > 0


def test_manifest_assembly_and_verification(forge):
    entries = []
    blobs = {}
    for sprite in sorted(SPRITES):
        svg = _svg_bytes(forge, SPRITES[sprite])
        data = _execute(forge, "forge.graphics.png", "png", svg,
                        f"{sprite}-sprite.png")["bytes"]
        blobs[f"{sprite}-sprite.png"] = data
        entries.append({"name": f"{sprite}-sprite.png", "format": "png",
                        "width": W, "height": H, "sha256": R.sha256_hex(data),
                        "size_bytes": len(data), "has_alpha": True,
                        "color_space": "RGBA"})
    m1 = R.assemble_asset_manifest(MISSION, NODE, entries)
    m2 = R.assemble_asset_manifest(MISSION, NODE, entries)
    assert m1 == m2  # deterministic; timestamps excluded from identity (P3 S5.6)
    assert "timestamp" not in m1 and "timestamp" not in str(m1["assets"])
    assert [a["name"] for a in m1["assets"]] == sorted(blobs)
    ok, issues = R.verify_asset_manifest(m1, blobs)
    assert ok, issues
    # Manifest hash binds the canonical manifest.
    from mini_concierge.forge.hash_utils import stable_stringify
    body = {k: v for k, v in m1.items() if k != "manifest_sha256"}
    assert hashlib.sha256(
        stable_stringify(body).encode()).hexdigest() == m1["manifest_sha256"]
