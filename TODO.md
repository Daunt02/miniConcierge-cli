# TODO — UM-2.36-ΔDeterminism Implementation (Phase 1)

> **Scope:** Phase 1 = Epic 1 (Gemma3 local-SLM hardening) + Epic 4 (Deterministic L1 cache / ΔDeterminism).
> This is the foundational deterministic core of miniSLM v2.36.2.

## Foundational (v2.36.1 baseline)

- [x] 1. Create `schemas/` JSON + base pydantic models (`event_log`, `adapter_manifest`, `environment_fingerprint`, `model_config`, `drift_point`, `effective_policy`, `message`)

## EventLog

- [x] 2. Create `event_log.py` (EventType, Event, EventLog)
- [ ] 3. Wire EventLog into `ledger_integrity`/`hdc`/`hvm_engine`/`dag_replay`

## Adapter Pinning (MC-040/041/042)

- [x] 4. Create `adapter_manifest.py`, `environment_fingerprint.py`, `model_config.py`
- [ ] 5. Wire into `dag_sealer`, `web_adapter`, LLM path

## DriftPoint (MC-050)

- [x] 6. Create `drift_point.py` (DriftCategory, DriftPoint, ReplayReport, classify_drift)
- [ ] 7. Rework `hvm.py`/`hdc.py` drift handling

## PolicyCompiler (MC-070)

- [x] 8. Create `policy_compiler.py` (EffectivePolicy, compile_policy)
- [ ] 9. Rewire `gate_engine.py` C0–C4 to consult EffectivePolicy

## Behavior Changes

- [x] 11. Create `message.py` (ActorMessage + GovernanceEnforcer) + `message.schema.json`
- [x] 13. Create `acceptance_dsl.py` (AcceptanceCheck DSL)
- [x] 14. Create `retry_policy.py` (deterministic retry strategy)
- [ ] 10. ScrapeAllowed snapshots (`web_adapter.py` snapshot modes)
- [ ] 12. miniSLM boundaries (`slm_adapter.py`, TUB writes → EventLog)

## CLI Commands

- [ ] 15. Create `eventlog.py`, `policy.py`, `replay.py`, `snapshot.py` commands
- [ ] 16. Register commands + update `CHANGELOG.md`

## Tests

- [ ] 17. Add tests covering all new modules + backward compat

---

## PHASE 1 — Epic 4: Deterministic L1 Cache & ΔDeterminism

- [x] 18. `TUB_WRITE` EventType already present in `event_log.py`
- [x] 19. `ModelConfig` already enforces temp=0 / top_p=1 (D6)
- [ ] 20. Create `tub_config.py` — canonical config-hash module (Gemma version, prompt-template version, vocabulary hash, temperature flag, overflow-decay constants) (D2)
- [ ] 21. Create `evidence_index.py` — EvidenceIndex B-tree keyed on `(tenant_id, tub_id)` (D3)
- [ ] 22. Wire `TUB_WRITE` event emission into `slm_adapter.insert` (D1)
- [ ] 23. Add L1-cache read path — `rebuild_from_eventlog()` deterministic rebuild (D4/D5)
- [ ] 24. Add `ModelConfigValidator` helper (rejects temp≠0 / top_p≠1 at runtime) (D6)

## EPIC 1: Gemma3 Local-SLM Hardening

- [ ] 25. Create `gemma3_profile.py` — Gemma3 backend detection + context-window config (A1)
- [ ] 26. Create `prompt_template_registry.py` — static prompt-template registry (A2)
- [ ] 27. Create `overflow_decay.py` — deterministic exponential decay `v_new = v_old·e^(−γ·Δt)` (A3)
- [ ] 28. Create `vocabulary_freeze.py` — vocab-freeze file + validation tooling (A4)
- [ ] 29. Zero-temperature + schema-mask enforcement (A5) via `ModelConfig`
- [ ] 30. Create `citation.py` — citation-embedding + confidence-prefix tags (A6)
- [ ] 31. Redaction guard (A7) — already present in `mini_slm_translator.py` (verify + extend)

## Integration & CLI

- [ ] 32. Update `mini_slm_translator.py` — add citation/confidence tag rendering (A6)
- [ ] 33. Update `commands/slm.py` — `slm health` reports `runtime=gemma3` + `context_window=N`; `slm calibrate` emits deterministic calibration hash (A1/A4)
- [ ] 34. Wire `slm_adapter.py` — Gemma3 profile + L1-cache read path + TUB_WRITE event emission
- [ ] 35. Update `event_log.schema.json` to document `TUB_WRITE` payload fields
- [ ] 36. Add `templates/` directory with frozen prompt templates

## Tests

- [ ] 37. Add tests: config-hash stability, evidence-index replay, gemma3 profile, overflow decay, zero-temp enforcement, TUB_WRITE emission
- [ ] 38. Update `CHANGELOG.md`
