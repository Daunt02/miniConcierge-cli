# Forge — Artifact Builder + Deliverable Compiler

**Canonical invariant:** `Artifact -> Adapter -> Materialization -> Verification -> Receipt -> Deliverable -> .tubz`

Every external deliverable obeys the same contract regardless of substrate: CSV, PDF, PNG, MP4, GLB, STEP, Unreal, Unity, Blender, CAD.

## Architecture

```
IntakeV2 / Intent
       |
 DeliverableSpec (canonical schema)
       |
 Forge Planner (artifact DAG, topological ordering)
       |
 DataAdapter | MediaAdapter | SceneAdapter
       |            |            |
     CSV/JSON     SVG/PNG      GLTF/FBX
     XLSX/SQL     PDF/MP4      USD/UE/Unity
       |            |            |
      ArtifactVerifier
       |
     Receipt (hash+lineage+provenance)
       |
     .tubz / bundle
```

## Layers (must not conflate)

| Layer | Meaning |
|-------|---------|
| Artifact | Typed thing Forge creates (e.g., ProductCatalog, 3DScene, ManufacturingPackage) |
| Format | Concrete serialization (csv, pdf, glb, step) |
| Adapter | Translator/compiler into target substrate (canonical lifecycle) |
| Deliverable | User-facing package: 1+ artifacts + manifests + receipts + verification |

## Module Map

```
src/mini_concierge/forge/
  types.py            # canonical ArtifactSpec, DeliverableSpec, Manifest, Receipt, AdapterCapability
  hash_utils.py       # stable_stringify + canonical_hash (sorted keys, sha256)
  registry.py         # ArtifactRegistry + FormatRegistry + matrix()
  adapter_contract.py # ForgeAdapter lifecycle: discover→validate→plan→prepare→execute→verify→receipt
  planner.py          # ForgePlanner.plan() + topological ordering
  materializers.py    # 29 adapters: Csv, Tsv, Json, Yaml, Xml, Sql, Md, Html, Xlsx, Pdf, Docx, Pptx, Svg, Png, Jpeg, Webp, Wav, Mp4, Webm, Gltf, Glb, Obj, Stl, Step, Dxf, Unreal, Unity, Blender
  deliverable.py      # DeliverableCompiler.compile() + replay()
  __init__.py         # create_default_forge() + singletons
  schemas/forge.schema.json
src/mini_concierge/cli/commands/forge.py  # CLI: forge inspect|formats|adapters|matrix|hash|plan|build|verify|package
```

## Adapter Contract (v2)

Every adapter exposes:

```
adapter_id, version, schema_hash,
input_artifacts, output_artifacts, supported_formats,
dependencies, runtimeDependencies, platformConstraints,
determinism, permissions, costClass, executionModes
```

Lifecycle: `discover → validate → plan → prepare → execute → materialize → verify → receipt → rollback`

Requirements: capability negotiation, version+schema pinning, input/output manifests, structured failure codes, idempotency, dry-run, verification, receipt generation.

## Verification & Receipt

Each materialization:

- Writes deterministic bytes (sorted keys, stable serialization)
- Calculates `content_hash` (sha256)
- Runs format-specific checks (csv-header, json-valid, svg-structure, png-signature, pdf-header, mp4-ftyp, glb-magic, step-header, dxf-header, etc.)
- Produces `ArtifactManifest` + `ArtifactReceipt` with lineage, provenance, signature
- Deliverable bundles all artifacts into `DeliverableManifest` + `.tubz` bundle

## Usage

```bash
# Inspect
miniConcierge forge inspect
miniConcierge forge inspect Dataset
miniConcierge forge formats list
miniConcierge forge formats matrix
miniConcierge forge adapters list
miniConcierge forge hash

# Build (prime artifact)
# P3: --mission/--node are required (artifact envelope linkage, fail-closed).
# SIMULATION_TOKEN adapters (pdf/png/mp4/glb/step) need --allow-simulation.
miniConcierge forge build product_catalog --format csv --type Dataset --mission demo --node build
miniConcierge forge build report --format pdf --type Report --mission demo --node build --allow-simulation
miniConcierge forge build logo --format svg --type VectorScene --mission demo --node build
miniConcierge forge build image --format png --type RasterImage --mission demo --node build --allow-simulation
miniConcierge forge build movie --format mp4 --type Video --mission demo --node build --allow-simulation
miniConcierge forge build scene --format glb --type Scene --mission demo --node build --allow-simulation
miniConcierge forge build scene --target blender --format glb --type Scene --mission demo --node build --allow-simulation
miniConcierge forge build assembly --format step --type Assembly --mission demo --node build --allow-simulation

# Package deliverable
miniConcierge forge package demo-deliv --out demo.tubz --mission demo --node package --allow-simulation
```

## Determinism Guarantees

- `stable_stringify` sorts object keys recursively before hashing
- `canonical_hash` uses `sha256(stable_stringify(value))`
- All adapters are deterministic or `deterministic_with_pinning` (Unreal/Unity/Blender require engine version pin)
- Manifests serialize deterministically; re-running `forge build` with same spec produces identical `outputHash` or explicitly reports non-determinism via `DeliverableCompiler.replay()`

## Tests

See `tests/test_forge.py` — 10 scenarios covering:

1. canonical identity deterministic
2. stable hashes
3. manifest deterministic serialization
4. unsupported combinations fail explicitly
5. every build produces receipt
6. lifecycle, dry-run, idempotency, pinning
7. capability negotiation
8. format registry + matrix
9. deliverable compiler end-to-end (including replay)
10. graphics / media / 3D / CAD / game adapters (including Unreal/Unity portable vs native modes)
