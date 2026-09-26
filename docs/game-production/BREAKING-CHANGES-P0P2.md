# Breaking-Change Analysis — P0P2 Capability Freeze

Mission: MC-GAME-PRODUCTION-001-P0P2-CAPABILITY-REGISTRY-001
Principle (§10): do not silently repair downstream consumers — record them.

## Callers that assumed demoted capabilities were production-ready

### 1. `forge build` CLI — `src/mini_concierge/cli/commands/forge.py::build`

- **Old assumption:** any adapter resolved by type/format could be built and its
  `verification: passed` reported as success — including SIMULATION_TOKEN
  adapters emitting fake PNG/JPEG/MP4/etc.
- **New state:** SIMULATION_TOKEN adapters fail closed (exit 2) with the
  demotion reason surfaced. `--allow-simulation` is the explicitly named
  simulation pathway; output panels now show `capabilityState` and a
  `simulationWarning` when applicable.
- **Impact:** scripts invoking `forge build -t RasterImage -f png` (or any
  demoted type/format) without the flag now fail instead of emitting fake
  artifacts. This is the intended break.
- **Migration:** pass `--allow-simulation` for explicitly non-production use;
  for production use, wait for a real adapter (P4–P8) — do not work around
  the gate.

### 2. `resolve_adapter` — `src/mini_concierge/forge/__init__.py`

- **Old assumption:** resolves purely on type/format/mode; used by
  `DeliverableCompiler.compile` / `replay` with no capability-state check.
- **New state:** unchanged in this mission (documented, not silently repaired).
- **Impact:** `forge package` (demo) and any compiler user can still
  materialize via SIMULATION_TOKEN adapters without a state check.
- **Required migration (P3+):** `resolve_adapter` / `DeliverableCompiler`
  must accept a `CapabilityRequirement` and consult `CapabilityResolver`
  before materializing for production deliverables.

### 3. `AdapterCapabilityRegistry.resolve` — `src/mini_concierge/forge/adapter_contract.py`

- **Old assumption:** type/format/mode matching implies usability.
- **New state:** unchanged by design — it is the low-level mechanism; policy
  lives in `CapabilityResolver`. Extended with `adapter_ids()` for the
  resolver's deterministic candidate enumeration.
- **Required migration:** none for the method itself; all production-path
  callers must route through `CapabilityResolver`.

### 4. `tests/test_forge.py` (existing suite)

- **Old assumption:** several tests directly execute stub adapters
  (png, pdf, mp4, glb, prefab/uasset) and assert
  `verification.status == "passed"`.
- **New state:** unchanged and still passing — direct adapter invocation is
  not a production-requirement path, and the assertions cover adapter-level
  behavior, not production eligibility. No silent repair was performed; the
  tests now document pre-freeze adapter behavior under the new regime.
- **Required migration (P3+):** production-path tests must resolve through
  `CapabilityResolver` and assert BLOCKED for non-PRODUCTION states.

### 5. `forge formats` / `forge matrix` CLI

- **Old assumption:** the format `status` column (`implemented`, `verified`,
  `adapter-ready`, …) could be read as production readiness.
- **New state:** format status is a separate axis from capability state; the
  two must not be conflated.
- **Mitigation applied:** `forge adapters list` and `forge adapters inspect`
  now display the machine-enforced `CapabilityState`. Renaming the legacy
  format-status vocabulary is deferred to P3.

### 6. `create_default_forge()["hash"]()` consumers

- **Old assumption:** forge hash covered artifact + format + adapter registries.
- **New state:** the hash now includes `capability_states`. Value changed.
- **Impact:** any pinned hash comparison against the pre-freeze value will
  mismatch. Intended — the freeze is a breaking change to registry identity.

## What was NOT changed (deliberately)

- Adapter implementations (`materializers.py`): demotion is classification,
  not deletion. SIMULATION_TOKEN adapters remain invocable through explicit
  pathways.
- `ArtifactRegistry` / `FormatRegistry` schemas: untouched; capability state
  is a new orthogonal axis, not a rewrite of the type/format registries.
- IntakeV2, artifact contract, code/art/engine/Android work: out of scope
  (hard boundary §14).
