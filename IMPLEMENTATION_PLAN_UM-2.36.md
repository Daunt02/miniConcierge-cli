# Implementation Plan — UM-2.36-ΔDeterminism

> **Scope:** Core Kernel + ScrapeAllowed + LIVE + miniHack + miniSLM Integration
> **Effect Class:** STRUCTURAL
> **Upgrade Type:** MITIGATION + SPEC COMPLETION
> **Baseline spec:** `RELEASE_NOTES_v2.36.md` (authoritative) + `miniConcierge v2.35 Upgrade Manifest UM-2.36-ΔDeterminism.docx`
> **Compatibility:** Backward compatible with v2.35 (legacy runs → `determinism_level: legacy-v2.35`)

---

## 0. Information Gathered (Codebase Map)

The implementation targets the Python source under **`src/mini_concierge/cli/core`** and **`src/mini_concierge/cli/commands`**. Key existing primitives that v2.36 extends or replaces:

| Concern         | Existing file                                                          | Current behavior                                                            | v2.36 delta                                                                                             |
| --------------- | ---------------------------------------------------------------------- | --------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| Execution trace | `hvm_engine.execute_sandboxed` + `ledger_integrity.seal_ledger_record` | Single opaque `trace_event` sealed per run                                  | Promote to typed **MC-090 EventLog**; EventLog hash becomes authoritative run hash                      |
| Forensic ledger | `hdc.py` (`ChronologicalLedger`)                                       | Append-only blocks + Merkle root; `record_execution` stores opaque `drifts` | RunReceipt references `event_log_hash`; drift becomes typed **MC-050 DriftPoint**                       |
| Capsule sealing | `dag_sealer.py` + `crypto.py` (`generate_geometry_hash`)               | Manifest hash + Ed25519 signature                                           | Capsule sealing requires **MC-040 AdapterManifest**                                                     |
| Replay          | `dag_replay.execute_dag_replay`                                        | Re-executes nodes topologically; returns `{nodeId, action, run_id}`         | Replay over EventLog; produce ReplayReport with `DriftPoint[]`; enforce snapshot-only for ScrapeAllowed |
| Policy gates    | `gate_engine.py` (C0–C4) + `error.py`                                  | Hard-coded structural/budget checks                                         | Enforce compiled **MC-070 EffectivePolicy** (effect algebra, retry bounds, drift tolerance)             |
| HVM drift       | `hvm.py` (`state_drifts` counter) + `hvm_engine.AEM`                   | Opaque `state_drifts` integer                                               | Classify drift into typed DriftPoint categories (DOM/CONTENT/ORDER/TOOL/MEMORY)                         |
| Web adapters    | `web_adapter.py` (Search/Fetch/Extract)                                | Live calls only, no snapshot mode                                           | Add **snapshot mode** (MINIMAL/AUDIT/FORENSIC); replay operates on snapshots only                       |
| miniSLM         | `slm_adapter.py` + `mini_slm_translator.py`                            | Global singleton; TUB writes side-channel                                   | TUB writes become EventLog events + EvidenceIndex entries; SLM = L1 cache                               |
| Memory          | `memory_guard.py` (I4 write barrier)                                   | Write barrier + PII scan                                                    | TUB writes carry TUB config hash; state rebuilt deterministically from EventLog                         |
| Orchestrator    | `orchestrator.py` (3-agent)                                            | Planner→Executor→Verifier                                                   | Emit typed events; model config required for LLM nodes                                                  |
| CLI             | `cli/commands/*`                                                       | dag/run/ledger/hvm/etc.                                                     | New commands: `eventlog`, `policy`, `replay`                                                            |

**Key architectural decision:** Keep the existing `seal_ledger_record`/`verify_ledger_record` tamper-evidence layer intact, and _layer_ the EventLog on top. The EventLog hash becomes the authoritative run hash; the HDC ledger/RunReceipt reference it.

---

## 1. New Entities (MC-090, MC-040/041/042, MC-050, MC-070)

### 1.1 MC-090 EventLog — Canonical Execution Trace

**New file:** `src/mini_concierge/cli/core/event_log.py`

- `EventType` enum: `PLAN_PROPOSAL, TOOL_CALL, TOOL_RESULT, LLM_OUTPUT, CHECKPOINT_DECISION, BUDGET_TICK, EVIDENCE_ADD, POLICY_COMPILE, QUORUM_DECISION, TUB_WRITE`
- `Event` dataclass/pydantic model mirroring the spec JSON:
  - `event_id` (uuid), `seq` (int), `event_type`, `actor`, `timestamp` (logical_clock), `payload_hash` (sha256), `deterministic` (bool), `nondeterministic_reason` (str | None)
- `EventLog` class:
  - Append-only; enforces topological ordering via `seq`; `seq` strictly monotonically increasing
  - `append(event)` → re-checks ordering, computes `payload_hash`, seals via `ledger_integrity.seal_ledger_record`
  - `compute_run_hash()` → canonical chained hash of all events (or Merkle root reusing `hdc.build_merkle_tree`); this is the **authoritative run hash**
  - `to_receipt()` → produces `event_log_hash` field for RunReceipt
  - `replay()` → yields events in order for deterministic rebuild
- **Invariants enforced:** topological order; EventLog hash authoritative; RunReceipt references `event_log_hash`; replay reads EventLog as source of truth.

**Integration points:**

- `hvm_engine.execute_sandboxed` → append `TOOL_CALL` + `TOOL_RESULT` events; return `event_log_hash` alongside `run_id`.
- `dag_replay.execute_dag_replay` → create an `EventLog`, append per-node `TOOL_CALL`/`TOOL_RESULT`, seal, and return the run hash.
- `hdc.py` → add `event_log_hash` to block metadata and RunReceipt; `record_execution` accepts drift as typed DriftPoints.
- `orchestrator.BoundedAgentOrchestrator.run_workflow` → emit `PLAN_PROPOSAL`, `CHECKPOINT_DECISION`, `BUDGET_TICK`.

### 1.2 MC-040/041/042 — Deterministic Adapter Pinning

**New files:**

- `src/mini_concierge/cli/core/adapter_manifest.py` — **MC-040 AdapterManifest**
  - Pydantic model: `adapter_id`, `adapter_version`, `schema_hash`, `effect_class` (`READ|WRITE|TRANSACT`), `idempotent` (bool), `retry_policy_hash`
  - `seal_manifest()` computes `schema_hash`
- `src/mini_concierge/cli/core/environment_fingerprint.py` — **MC-041 EnvironmentFingerprint**
  - Pydantic model: `runtime`, `os`, `lib_hashes` (list), `timezone`
  - `capture_fingerprint()` → deterministic snapshot of `sys.version`, platform, key lib versions, `TZ`
- `src/mini_concierge/cli/core/model_config.py` — **MC-042 ModelConfig**
  - Pydantic model: `model`, `temperature` (must be 0), `top_p` (must be 1), `structured_mode` (bool), `provider_snapshot_hash`
  - `validate_determinism()` → rejects nonzero temperature / non-1 top_p

**Invariants wired:**

- `dag_sealer.seal_dag_to_capsule` → require (or default with explicit flag) an `AdapterManifest` in the capsule envelope.
- ScrapeAllowed snapshots require `EnvironmentFingerprint.capture_fingerprint()`.
- All LLM nodes (orchestrator LLM handler) require `ModelConfig`.

### 1.3 MC-050 DriftPoint — Drift Taxonomy Completion

**New file:** `src/mini_concierge/cli/core/drift_point.py`

- `DriftCategory` enum: `SCHEMA, CONTENT, ORDER, DOM, TOOL, BUDGET, POLICY, MEMORY`
- `DriftPoint` pydantic model mirroring spec JSON: `category`, `artifact_path`, `expected_hash`, `actual_hash`, `nondeterminism_source`, plus `event_seq` (maps to EventLog `seq`)
- Helpers: `classify_drift(prev, curr, artifact_path) -> DriftPoint` with deterministic heuristics per category
- `ReplayReport` model: `event_log_hash`, `status` (`PASS|DRIFT`), `drift_points: list[DriftPoint]`, `determinism_level`

**Integration:**

- `hvm.py` — replace opaque `state_drifts` counter with typed `DriftPoint` classification (DOM for HTML writes, TOOL for sandbox tool drift, MEMORY for virtual_fs writes, ORDER for ordering changes, CONTENT/SCHEMA for content diffs).
- `hdc.py` — `record_execution(drifts: list[DriftPoint])` stores typed drift list.
- `dag_replay.py` — ReplayReport must include `DriftPoint[]`; drift maps to `event_seq`.

### 1.4 MC-070 PolicyCompiler — Policy Compilation & Effect Algebra

**New file:** `src/mini_concierge/cli/core/policy_compiler.py`

- `EffectivePolicy` pydantic model: `adapter_allow_list`, `effect_ceilings` (`READ|WRITE|TRANSACT`), `max_retries`, `drift_tolerance_thresholds`
- `compile_policy(raw_policy: dict) -> EffectivePolicy`
- Effect algebra rules:
  - Adapters declare `effect_class`, `data_sensitivity_class`, `side_effect_potential`
  - Deny-by-default: any adapter not in allow list → denied
  - No escalation without quorum: TRANSACT disabled unless quorum grants it
- `PolicyCompiler` emits a `POLICY_COMPILE` EventLog event.

**Integration:** `gate_engine.py` — C0–C4 checks consult `EffectivePolicy` (adapter allow list, effect ceilings, retry bounds, drift tolerance) instead of hard-coded constants.

---

## 2. Behavior Changes & Protocol Completion

### 2.1 ScrapeAllowed Replay Semantics

**Modify:** `web_adapter.py`

- Add `SnapshotMode` enum: `MINIMAL, AUDIT, FORENSIC`
- Add `capture_snapshot(url, mode) -> SnapshotArtifact`:
  - `MINIMAL`: extracted fields only
  - `AUDIT`: raw HTML + extracted fields
  - `FORENSIC`: HTML + DOM tree + headers + timing
- Add `replay_snapshot(snapshot) -> extracted` (no live network)
- Capture `EnvironmentFingerprint` before live fetch; store snapshot hash in EvidenceIndex and RunReceipt.
- **New rules:** live calls prohibited during replay (raise if `replay_mode` and live fetch attempted); snapshot artifacts included in EvidenceIndex; snapshot hash in RunReceipt.

### 2.2 Actor Message Protocol Finalization

**New file:** `src/mini_concierge/cli/core/message.py` + **schema:** `src/mini_concierge/cli/core/schemas/message.schema.json`

- `ActorMessage` pydantic model: `message_id`, `from_actor`, `to_actor`, `type`, `payload_hash`, `event_ref`, `signature`
- `MessageType` enum: `PLAN_PROPOSAL, BUDGET_DECISION, POLICY_OVERRIDE, QUORUM_DECISION, NULL_CHALLENGE, MEMORY_COMMIT`
- Governance invariants:
  - Only Mnemos commits to ledger (guard in `hdc.py` message path)
  - Only Quorum escalates effect ceilings (guard in policy path)
  - Null may challenge but not mutate (read-only wrapper)
- `sign_message()`/`verify_message()` using `crypto.sign_payload`/`verify_payload`.

### 2.3 miniSLM Integration Boundaries

**Modify:** `slm_adapter.py`, `mini_slm_translator.py`, `orchestrator.py`

- TUB writes emitted as `TUB_WRITE` EventLog events with TUB config hash.
- TUB writes appear in EvidenceIndex.
- TUB state rebuilt deterministically from EventLog (replay path).
- `slm_adapter` becomes an L1 cache: reads consult EventLog for authoritative state; no side-channel mutation.

### 2.4 Acceptance Check DSL

**New file:** `src/mini_concierge/cli/core/acceptance_dsl.py`

- `AcceptanceCheck` (type `regex|contains|exists|numeric`), `target`, `pattern`
- `evaluate_check(check, report_content) -> bool`
- Checkpoint must evaluate the acceptance DSL before PASS (wire into `dag_replay`/orchestrator finalization).

### 2.5 Deterministic Retry Strategy Hardening

**New file:** `src/mini_concierge/cli/core/retry_policy.py`

- `can_retry(adapter, drift_point, effective_policy, attempt) -> bool`:
  - `adapter.idempotent == True`
  - `drift_point.nondeterminism_source != POLICY`
  - `attempt <= effective_policy.max_retries`
  - retry delay is a deterministic function of `(seed, attempt)` (reuse `hvm_engine.blake3_hash`)

---

## 3. New JSON Schemas

Create `src/mini_concierge/cli/core/schemas/`:

- `event_log.schema.json`
- `adapter_manifest.schema.json`
- `environment_fingerprint.schema.json`
- `model_config.schema.json`
- `drift_point.schema.json`
- `effective_policy.schema.json`
- `message.schema.json`

Each validated by its pydantic model; pydantic models are the source of truth, schemas are exported for documentation/foreign consumers.

---

## 4. CLI Commands

**New files in `src/mini_concierge/cli/commands/`:**

- `eventlog.py` → `miniconcierge eventlog inspect <run_hash>`: render EventLog, verify ordering + run hash.
- `policy.py` → `miniconcierge policy compile <policy.json>`: output `EffectivePolicy` + `POLICY_COMPILE` event.
- `replay.py` → `miniconcierge replay <capsule|run_hash>`: deterministic replay over EventLog/snapshots; emit `ReplayReport` with `DriftPoint[]`.
- `snapshot.py` (ScrapeAllowed) → `miniconcierge snapshot capture <url> --mode AUDIT`: capture artifact; `miniconcierge snapshot replay <snapshot>`.

---

## 5. Registering Commands

- Update the command dispatcher/registry (the place where `dag.py`, `run.py`, `ledger.py` etc. are wired) to register the new subcommands.
- Add `[2.36.0]` entry to `CHANGELOG.md` summarizing the structural changes.

---

## 6. Tests

Add `tests/` (or extend existing test suite) covering:

- EventLog ordering + run-hash chaining + replay determinism
- AdapterManifest/EnvironmentFingerprint/ModelConfig determinism validation
- DriftPoint classification heuristics (DOM/CONTENT/ORDER/TOOL/MEMORY)
- EffectivePolicy effect algebra (deny-by-default, no escalation without quorum)
- ScrapeAllowed snapshot capture/replay (no live calls in replay)
- Actor message signing + governance invariants (Mnemos/Quorum/Null)
- miniSLM TUB-write → EventLog visibility + deterministic rebuild
- Acceptance DSL evaluation before PASS
- Retry policy gating (idempotent, non-POLICY, bound, deterministic schedule)
- Backward compatibility: legacy v2.35 capsule replay flagged `determinism_level: legacy-v2.35`

---

## 7. Implementation Order (Dependency-First)

1. **Foundations:** `schemas/` JSON + base pydantic models (`event_log`, `adapter_manifest`, `environment_fingerprint`, `model_config`, `drift_point`, `effective_policy`, `message`).
2. **EventLog** (`event_log.py`) + wire into `ledger_integrity`/`hdc`/`hvm_engine`/`dag_replay`.
3. **Adapter pinning** (MC-040/041/042) + wire into `dag_sealer`, `web_adapter`, LLM path.
4. **DriftPoint** (MC-050) + rework `hvm.py`/`hdc.py` drift handling.
5. **PolicyCompiler** (MC-070) + rewire `gate_engine.py` C0–C4.
6. **Behavior changes:** ScrapeAllowed snapshots, actor messages, miniSLM boundaries, acceptance DSL, retry policy.
7. **CLI commands** + registration + `CHANGELOG.md`.
8. **Tests** + backward-compat verification.

---

## 8. Non-Goals (per spec §6)

- TRANSACT effects remain disabled.
- No TLA+ formal verification.
- Live web not replayable (only snapshot artifacts).
- No new governance actors.

---

_Version 2.36 Implementation Plan — Deterministic Hardening & Drift Finalization (UM-2.36-ΔDeterminism)._
