# TODO — UM-2.36-ΔDeterminism Implementation (Phase 1)

> **Scope:** Phase 1 = Epic 1 (Gemma3 local-SLM hardening) + Epic 4 (Deterministic L1 cache / ΔDeterminism).
> This is the foundational deterministic core of miniSLM v2.36.2.

## Foundational (v2.36.1 baseline)

- [x] 1. Create `schemas/` JSON + base pydantic models (`event_log`, `adapter_manifest`, `environment_fingerprint`, `model_config`, `drift_point`, `effective_policy`, `message`)

## EventLog

- [x] 2. Create `event_log.py` (EventType, Event, EventLog)
- [x] 3. Wire EventLog into `ledger_integrity`/`hvm_engine`/`dag_replay` — PARTIAL-DONE (`hvm_engine.execute_sandboxed` emits TOOL_CALL/TOOL_RESULT + seals `event_log_hash` into ledger trace; `ledger_integrity.seal_ledger_record` carries `event_log_hash`; `dag_replay.execute_dag_replay` creates + taps a session EventLog; remaining: Item 2 MC-090 — close every write path + replay hash equality test)

## Adapter Pinning (MC-040/041/042)

- [x] 4. Create `adapter_manifest.py`, `environment_fingerprint.py`, `model_config.py` — DONE (`src/mini_concierge/cli/core/{adapter_manifest,environment_fingerprint,model_config}.py`)
- [ ] 5. Wire into `dag_sealer`, `web_adapter`, LLM path — PARTIAL-DONE (`dag_sealer.seal_dag_to_capsule` accepts `adapter_manifest`/`environment_fingerprint`/`event_log_hash` + reports `determinism_level`; remaining: `web_adapter` snapshot modes + LLM-path pinning → Next-10 Items 3/6)

## DriftPoint (MC-050)

- [x] 6. Create `drift_point.py` (DriftCategory, DriftPoint, ReplayReport, classify_drift) — DONE (`src/mini_concierge/cli/core/drift_point.py`)
- [ ] 7. Rework `hvm.py`/`hdc.py` drift handling → Next-10 Item 2 (MC-090 closeout)

## PolicyCompiler (MC-070)

- [x] 8. Create `policy_compiler.py` (EffectivePolicy, compile_policy) — DONE (`src/mini_concierge/cli/core/policy_compiler.py`; `gate_engine.run_gate_sequence(..., effective_policy=...)` already accepts it at C2 — remaining enforcement on every gate is Item 4 MC-070)
- [ ] 9. Rewire `gate_engine.py` C0–C4 to consult EffectivePolicy (`run_gate_sequence(..., effective_policy=...)` already threads it into C2 → Next-10 Item 4 MC-070)

## Behavior Changes

- [x] 11. Create `message.py` (ActorMessage + GovernanceEnforcer) + `message.schema.json` — DONE (`src/mini_concierge/cli/core/message.py`)
- [x] 13. Create `acceptance_dsl.py` (AcceptanceCheck DSL) — DONE (`src/mini_concierge/cli/core/acceptance_dsl.py`)
- [x] 14. Create `retry_policy.py` (deterministic retry strategy) — DONE (`src/mini_concierge/cli/core/retry_policy.py`)
- [ ] 10. ScrapeAllowed snapshots (`web_adapter.py` snapshot modes) — `WebSnapshotManager` save/get present; MINIMAL/AUDIT/FORENSIC modes + snapshot-only replay still open → Next-10 Item 6
- [ ] 12. miniSLM boundaries (`slm_adapter.py`, TUB writes → EventLog) — `L1Cache.rebuild_from_eventlog` + TUB_WRITE EventType present; `slm_adapter.insert` emission still open → Next-10 Item 5

## CLI Commands

- [ ] 15. Create `eventlog.py`, `policy.py`, `replay.py`, `snapshot.py` commands → Next-10 Item 7
- [ ] 16. Register commands + update `CHANGELOG.md` (CHANGELOG portion DONE for Phase 1 — `## [Unreleased] — v2.36.2 Phase 1`; command registration still open → Next-10 Item 7)

## Tests

- [ ] 17. Add tests covering all new modules + backward compat (Phase-1 surface covered by `test_phase1_slm_hardening.py` + `test_p06_eventlog_semantics.py`; 82 passed / 10.31 s; remaining new-surface coverage → Next-10 Item 8)

---

## PHASE 1 — Epic 4: Deterministic L1 Cache & ΔDeterminism

- [x] 18. `TUB_WRITE` EventType already present in `event_log.py`
- [x] 19. `ModelConfig` already enforces temp=0 / top_p=1 (D6)
- [x] 20. Create `tub_config.py` — canonical config-hash module (Gemma version, prompt-template version, vocabulary hash, temperature flag, overflow-decay constants) (D2) — DONE (`src/mini_concierge/cli/core/tub_config.py`, covered by `tests/test_phase1_slm_hardening.py`)
- [x] 21. Create `evidence_index.py` — EvidenceIndex B-tree keyed on `(tenant_id, tub_id)` (D3) — DONE (`src/mini_concierge/cli/core/evidence_index.py`)
- [ ] 22. Wire `TUB_WRITE` event emission into `slm_adapter.insert` (D1) → Next-10 Item 5
- [x] 23. Add L1-cache read path — `rebuild_from_eventlog()` deterministic rebuild (D4/D5) — DONE (`src/mini_concierge/cli/core/l1_cache.py::L1Cache.rebuild_from_eventlog`)
- [x] 24. Add `ModelConfigValidator` helper (rejects temp≠0 / top_p≠1 at runtime) (D6) — DONE (`src/mini_concierge/cli/core/model_config_validator.py`)

## EPIC 1: Gemma3 Local-SLM Hardening

- [x] 25. Create `gemma3_profile.py` — Gemma3 backend detection + context-window config (A1) — DONE (`src/mini_concierge/cli/core/gemma3_profile.py`)
- [x] 26. Create `prompt_template_registry.py` — static prompt-template registry (A2) — DONE (`src/mini_concierge/cli/core/prompt_template_registry.py`)
- [x] 27. Create `overflow_decay.py` — deterministic exponential decay `v_new = v_old·e^(−γ·Δt)` (A3) — DONE (`src/mini_concierge/cli/core/overflow_decay.py`)
- [x] 28. Create `vocabulary_freeze.py` — vocab-freeze file + validation tooling (A4) — DONE (`src/mini_concierge/cli/core/vocabulary_freeze.py`)
- [x] 29. Zero-temperature + schema-mask enforcement (A5) via `ModelConfig` — DONE (`model_config.py` + `model_config_validator.py`)
- [x] 30. Create `citation.py` — citation-embedding + confidence-prefix tags (A6) — DONE (`src/mini_concierge/cli/core/citation.py`)
- [x] 31. Redaction guard (A7) — already present in `mini_slm_translator.py` (verify + extend) — DONE (`_redact_enabled()` + `MINICONCIERGE_REDACT_DEBUG` switch verified in code)

## Integration & CLI

- [x] 32. Update `mini_slm_translator.py` — add citation/confidence tag rendering (A6) — DONE (`embed_fact` wiring, A7 redaction guard verified)
- [x] 33. Update `commands/slm.py` — `slm health` reports `runtime=gemma3` + `context_window=N`; `slm calibrate` emits deterministic calibration hash (A1/A4) — DONE
- [ ] 34. Wire `slm_adapter.py` — Gemma3 profile + L1-cache read path + TUB_WRITE event emission → Next-10 Item 5
- [ ] 35. Update `event_log.schema.json` to document `TUB_WRITE` payload fields → Next-10 Item 5
- [ ] 36. Add `templates/` directory with frozen prompt templates → Next-10 Item 5 (registry present in `prompt_template_registry.py`; on-disk templates still open)

## Tests

- [x] 37. Add tests: config-hash stability, evidence-index replay, gemma3 profile, overflow decay, zero-temp enforcement, TUB_WRITE emission — DONE (`tests/test_phase1_slm_hardening.py` + `tests/test_p06_eventlog_semantics.py`)
- [x] 38. Update `CHANGELOG.md` — DONE (`## [Unreleased] — v2.36.2 Phase 1` section added)
