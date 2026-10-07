# P5 Real 2D Asset Pipeline — MC-GAME-PRODUCTION-001-P5-ART-001

Closes gap B4 (fake raster adapters). The pipeline:

```
Art Specification (scene dict)
  → forge.graphics.svg            (genuine SVG, ARTIFACT_PRODUCING since P0/P2)
  → RASTERIZATION                 (cairosvg 2.7.1, ~/.raster-p5)
  → forge.graphics.png|jpeg|webp  (genuine, v2.0.0, ARTIFACT_PRODUCING by evidence)
  → Verify: 8 validator classes   (every execution, P3 Describe/Execute/Verify)
  → Asset Manifest                (provenance + hashes, tamper-evident)
```

## Honest toolchain

- Rasterizer: **cairosvg 2.7.1** in `~/.raster-p5` (reversible: `rm -rf ~/.raster-p5`).
  Pinned: cairosvg==2.7.1, cairocffi==1.7.1, cssselect2==0.7.0,
  defusedxml==0.7.1, pillow==10.4.0, tinycss2==1.3.0.
- `find_rasterizer()` → descriptor or `None`. No rasterizer ⇒
  `ForgeError("RASTERIZER_MISSING")` — fail closed, never a placeholder.
  `FORGE_RASTERIZER_OFF=1` forces absence (fail-closed test hook).
- Encoders: PIL with fixed settings (PNG default, JPEG q90 subsampling=1,
  WebP q90 method=4). Same SVG + same rasterizer version ⇒ byte-identical
  output (proven by test).

## The eight validator classes (Verify stage, every execution)

1. **Structure** — real parsers, not magic bytes: PNG chunk walk with CRC32
   (IHDR-first, IDAT present, IEND-last, no trailing bytes); JPEG marker walk
   with SOS scan handling (SOI…SOF…EOI); WebP RIFF container walk.
2. **Dimensions** — decoded dims equal the requested raster size.
3. **Alpha** — PNG: color type 6 *and* at least one transparent pixel
   (fully-opaque RGBA counts as missing); JPEG: format has no alpha;
   WebP: container alpha flag.
4. **Color space** — PNG color type 2/6; JPEG 3 components; WebP VP8/VP8L/VP8X.
5. **File size** — non-empty, within `max_bytes` (default 2 MB).
6. **Sprite bounds** — decoded image within `bound_w`×`bound_h`.
7. **Naming** — `^[a-z0-9][a-z0-9-]{0,63}\.(png|jpg|jpeg|webp)$`.
8. **Content hash** — sha256 recorded; binding to expected happens at
   manifest verification (`verify_asset_manifest` detects tampering).

## Promotion (first real exercise of the P0/P2 promotion path)

`promote_raster_adapters(forge, evidence)` walks each adapter
SIMULATION_TOKEN → DECLARED → SCAFFOLDED → IMPLEMENTED → ARTIFACT_PRODUCING
via `CapabilityRegistry.transition()` — one rung at a time, reason + evidence
mandatory, machine-enforced. The P0/P2 demotion record stays in the
append-only `state_history`. The seed is never hand-edited: fresh forges still
seed at SIMULATION_TOKEN; the fake 1.0.0 implementations are fully replaced
(adapter version 2.0.0) and not reachable as production.

## Proving target

Four original-art tower-defense sprites (tower, enemy, projectile, ground
tile), each through Art Spec → SvgAdapter → raster → PNG/JPEG/WebP with all
eight checks passing. Visual-inspection gate: rendered sprites viewed and
confirmed genuine (not noise/placeholders) — recorded in the artifact receipt.

## Files

- `src/mini_concierge/forge/raster.py` — rasterizer, encoders, parsers,
  validators, manifest, promotion.
- `src/mini_concierge/forge/materializers.py` — PngAdapter/JpegAdapter/
  WebpAdapter v2.0.0 (genuine implementations).
- `tests/test_art_pipeline.py` — 48 tests.
