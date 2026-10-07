# Breaking Changes — P3 Artifact Contract

Mission: MC-GAME-PRODUCTION-001-P3-ARTIFACT-CONTRACT-001
Branch: `mission/MC-GAME-PRODUCTION-001-P3-ARTIFACT-CONTRACT-001`
Date: 2026-10-07

P3 makes the artifact envelope mandatory and moves SIMULATION_TOKEN
exclusion into the contract execution path. Every caller below was migrated
explicitly — nothing was silently repaired. "Old assumption" is what the
caller relied on; "new behavior" is what the contract now enforces.

## 1. `ForgeAdapter.execute(spec, ctx)` — contract admission (no bypass)

- **Caller:** any direct `adapter.execute()` invocation (all adapters).
- **Old assumption:** any context dict works; SIMULATION_TOKEN adapters
  execute freely unless the caller goes through the `forge build` CLI.
- **New behavior:** `_contract_admission` runs first and raises `ForgeError`
  unless: spec carries `mission_id`/`node_id` (`ENVELOPE_INCOMPLETE`);
  `ctx["capabilityRegistry"]` is present (`NO_CAPABILITY_REGISTRY`);
  the adapter has a state record (`NO_CAPABILITY_RECORD`); and the adapter
  is not SIMULATION_TOKEN in production mode (`SIMULATION_TOKEN_BLOCKED`).
- **Migration:** callers must build contexts with `build_execution_context()`.
  The `DeliverableCompiler` path was the only in-repo production-pathway
  bypass (it called `execute()` with no gate); it now threads the registry
  through `compile()`.

## 2. `forge build` CLI — gate relocated, mission linkage required

- **Caller:** `miniConcierge forge build ...`
- **Old assumption:** `--mission`/`--node` do not exist; the CLI itself
  enforces the SIMULATION_TOKEN gate before calling `execute()`.
- **New behavior:** `--mission` and `--node` are required (fail-closed,
  exit 2 with an actionable message when missing). The CLI-level gate is
  removed; enforcement lives in `ForgeAdapter.execute()`. The CLI maps
  `--allow-simulation` to the explicit simulation context and translates
  `SIMULATION_TOKEN_BLOCKED` into the previous user-facing message (exit 2).
  Build output now reports `capabilityState`, `productionPathway`, and the
  `envelopeHash`.
- **Migration:** explicit — new flags added, gate code deleted, error
  translation added. `docs/FORGE.md` examples updated.

## 3. `forge package` CLI — registry threading

- **Caller:** `miniConcierge forge package ...`
- **Old assumption:** `DeliverableCompiler.compile(deliverable, resolve_adapter)`
  with no registry; sample specs without mission linkage.
- **New behavior:** `--mission`/`--node` required; `--allow-simulation`
  added (the demo includes a `glb` artifact whose adapter is
  SIMULATION_TOKEN); `compile()` receives `capability_registry` explicitly.
- **Migration:** explicit — flags added, `compile()` call updated.

## 4. `DeliverableCompiler.compile()` / `.replay()` — signature extension

- **Caller:** `forge package` CLI, `tests/test_forge.py`.
- **Old assumption:** `compile(deliverable, resolve_adapter, options=None)`
  builds a hand-rolled context; no admission check.
- **New behavior:** keyword-only `capability_registry=None`,
  `simulation=False` (also readable from `options["simulation"]` /
  `options["capabilityRegistry"]`). Contexts are built with
  `build_execution_context()`; without a registry, `execute()` raises
  `NO_CAPABILITY_REGISTRY` (fail closed). `replay()` threads both through.
- **Migration:** explicit — signature extended, test call sites updated.

## 5. `ArtifactSpec` — `mission_id` / `node_id`

- **Caller:** `forge build`, `forge package`, `tests/test_forge.py`
  (all construction sites).
- **Old assumption:** specs carry no mission linkage; `execute()` seals anyway.
- **New behavior:** fields default to `None`; `execute()` raises
  `ENVELOPE_INCOMPLETE` when either is missing (fail-closed defaults).
- **Migration:** explicit — CLI synthesizes from `--mission`/`--node`;
  tests use a `_spec()` helper defaulting to `test-mission`/`test-node`.

## 6. `ArtifactManifest` / `ArtifactReceipt` — new required fields

- **Caller:** `ForgeAdapter._build_manifest()`, `ForgeAdapter.receipt()`
  (only in-repo constructors).
- **Old assumption:** manifests/receipts have no mission linkage and no
  verification-receipt reference.
- **New behavior:** `ArtifactManifest` requires `mission_id`, `node_id`,
  `verification_receipt_id`, `verification_receipt_hash`, `capability_state`,
  `production_pathway` (no defaults — construction without them fails).
  `ArtifactReceipt` requires `mission_id`, `node_id`.
- **Migration:** explicit — both constructors updated in `adapter_contract.py`.
  No other in-repo constructors exist at this base.

## 7. `tests/test_forge.py` — SIMULATION_TOKEN executions

- **Caller:** `test_every_build_produces_receipt` (png, mp4),
  `test_graphics_media_3d_cad_game` (png, wav, mp4, glb, step, prefab,
  uasset, blend), `test_deliverable_compiler_end_to_end` (pdf via compiler).
- **Old assumption:** direct `execute()` on SIMULATION_TOKEN adapters
  succeeds in production mode.
- **New behavior:** raises `SIMULATION_TOKEN_BLOCKED`.
- **Migration:** explicit — each site now passes `simulation=True` with a
  comment citing the adapter's P0/P2 state (non-production, honestly marked).

## 8. `test_manifests_deterministic` — wall-clock exclusion (test bug fix)

- **Caller:** the test itself.
- **Old assumption:** two consecutive manifests are byte-identical, including
  `createdAt` (wall-clock ms). Pre-existing flake (~20% on this machine).
- **New behavior:** the test compares manifests excluding `createdAt` and
  additionally asserts `envelope_identity_hash` equality across executions.
- **Migration:** explicit — the comparison was always wrong per P3 §5.6
  (timestamps recorded, never hashed into identity); the added envelope work
  only made the pre-existing flake more visible. Production code untouched.

## Non-changes (explicitly out of scope)

- P0/P2 `CapabilityRegistry` / `CapabilityResolver` semantics: untouched
  (read-only consultation only).
- P1 `intakev2`: untouched.
- Adapter `materialize()` implementations: untouched (demotion remains
  classification-only).
- `ArtifactReceipt.signature` semantics: untouched (hash-based, pre-existing).
