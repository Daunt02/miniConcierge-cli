# Capability Matrix — MC-GAME-PRODUCTION-001 P0/P2

Mission: MC-GAME-PRODUCTION-001-P0P2-CAPABILITY-REGISTRY-001
Freeze commit: d55bf42 (base) — states recorded as data in
`src/mini_concierge/forge/capability.py` (`CAPABILITY_SEED`), enforced by
`CapabilityRegistry` / `CapabilityResolver`.

Doctrine: **no capability is promoted because its interface exists. It is
promoted only when the system can produce the claimed artifact and
independently verify the claim.**

Consequence of the freeze: **nothing is PRODUCTION.** Promotion gates do not
exist yet (they are defined in P11 certification). Every adapter sits at or
below ARTIFACT_PRODUCING, and 16 adapters are explicitly demoted to
SIMULATION_TOKEN.

## Legend

| State | Meaning |
|---|---|
| ARTIFACT_PRODUCING | Emits genuine bytes for the claimed artifact type (parser-verified). No independent verification or promotion gates yet — NOT production-eligible. |
| SIMULATION_TOKEN | Emits placeholders, tokens, skeletons, or magic-bytes fakes. MUST NOT satisfy any production requirement. Only admissible via an explicitly named simulation pathway. |

## Matrix

| Capability | Previous claim | New state | Evidence | Production eligible |
|---|---|---|---|---|
| forge.data.csv | registered | ARTIFACT_PRODUCING | materializers.py:54-58; audit: genuine CSV w/ escaping | no |
| forge.data.tsv | registered | ARTIFACT_PRODUCING | materializers.py:66-70; audit: genuine TSV | no |
| forge.data.json | registered | ARTIFACT_PRODUCING | materializers.py:74-78; audit: genuine JSON, json-valid check | no |
| forge.data.jsonl | registered | ARTIFACT_PRODUCING | materializers.py:87-89; audit: genuine JSONL | no |
| forge.data.yaml | registered | ARTIFACT_PRODUCING | materializers.py:93-95; audit: genuine YAML | no |
| forge.data.xml | registered | ARTIFACT_PRODUCING | materializers.py:99-112; audit: genuine XML | no |
| forge.data.sql | registered | ARTIFACT_PRODUCING | materializers.py:116-123; audit: genuine SQL text | no |
| forge.doc.md | registered | ARTIFACT_PRODUCING | materializers.py:128-130; audit: genuine Markdown | no |
| forge.doc.html | registered | ARTIFACT_PRODUCING | materializers.py:134-136; audit: genuine HTML | no |
| forge.doc.xlsx | registered | SIMULATION_TOKEN | materializers.py:140-144; audit: `PK\x03\x04:XLSX:`+text, no ZIP central directory | no |
| forge.doc.pdf | registered | SIMULATION_TOKEN | materializers.py:150-154; audit: %PDF header, EMPTY xref table | no |
| forge.doc.docx | registered | SIMULATION_TOKEN | materializers.py:159-162; audit: `PK\x03\x04:DOCX:`+text, no ZIP central directory | no |
| forge.doc.pptx | registered | SIMULATION_TOKEN | materializers.py:165-170; audit: `PK\x03\x04:PPTX:`+text, no ZIP central directory | no |
| forge.graphics.svg | registered | ARTIFACT_PRODUCING | materializers.py:175-198; audit: XML parser accepts `<svg>` root | no |
| forge.graphics.png | registered | SIMULATION_TOKEN | materializers.py:202-204; audit: PNG signature+text, NO IHDR | no |
| forge.graphics.jpeg | registered | SIMULATION_TOKEN | materializers.py:213-216; audit: SOI/text/EOI, no SOF marker | no |
| forge.graphics.webp | registered | SIMULATION_TOKEN | materializers.py:221-222; audit: RIFF/WEBP wrapper, no VP8 chunk | no |
| forge.media.wav | registered | SIMULATION_TOKEN | materializers.py:226-230; audit: RIFF/WAVE text, no fmt/data chunks | no |
| forge.media.mp4 | registered | SIMULATION_TOKEN | materializers.py:234-238; audit: ftyp only, no moov box | no |
| forge.media.webm | registered | SIMULATION_TOKEN | materializers.py:240-243; audit: EBML header bytes + text only | no |
| forge.scene.gltf | registered | SIMULATION_TOKEN | materializers.py:247-257; audit: dangling accessor ref (POSITION->0, no accessors) | no |
| forge.scene.glb | registered | SIMULATION_TOKEN | materializers.py:261-265; audit: glTF magic + same invalid JSON payload | no |
| forge.scene.obj | registered | ARTIFACT_PRODUCING | materializers.py:269-274; audit: valid v/f Wavefront lines | no |
| forge.scene.stl | registered | ARTIFACT_PRODUCING | materializers.py:279-280; audit: valid ASCII STL | no |
| forge.cad.step | registered | SIMULATION_TOKEN | materializers.py:284-286; audit: ISO-10303-21 wrapper, 2 placeholder entities | no |
| forge.cad.dxf | registered | ARTIFACT_PRODUCING | materializers.py:290-291; audit: valid SECTION/ENTITIES through EOF | no |
| forge.game.unreal | registered | SIMULATION_TOKEN | materializers.py:295-302; audit: `UNREAL-PORTABLE:` token; unreal-engine not present | no |
| forge.game.unity | registered | SIMULATION_TOKEN | materializers.py:306-313; audit: minimal YAML prefab skeleton / `UNITY-PORTABLE:` tokens; unity-editor not present | no |
| forge.blender.native | registered | SIMULATION_TOKEN | materializers.py:317-324; audit: `BLENDER-PORTABLE:` token; blender not present | no |

## SVG note (per mission §6)

`forge.graphics.svg` was inspected carefully, not auto-demoted. It produces
XML-valid SVG (verified with a real parser). Classification: ARTIFACT_PRODUCING
for **SVG generation only**. SVG→raster is NOT claimed and remains a future P5
capability. Do not conflate the two.

## Resolution rule (P2)

`CapabilityResolver.resolve(CapabilityRequirement(...))` → ADMISSIBLE | BLOCKED.

- production=True → ADMISSIBLE **iff** state == PRODUCTION. All 8 other
  outcomes (7 ladder states + SIMULATION_TOKEN + unknown/malformed) → BLOCKED.
- Unknown capability, unhandled type/format, missing state record, ambiguous
  multi-adapter match → BLOCKED. No silent fallback, no stub substitution.
- SIMULATION_TOKEN is admissible only for production=False **with**
  `allow_simulation=True` — the explicitly named simulation pathway.
