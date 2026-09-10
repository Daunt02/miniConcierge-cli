# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.36.0] - 2026 - ΔDeterminism (Deterministic Hardening & Drift Finalization)

> Full official release list: [`RELEASE_NOTES_v2.36.md`](./RELEASE_NOTES_v2.36.md).
> Authoritative product-spec source: `miniConcierge v2.35 Upgrade Manifest UM-2.36-ΔDeterminism.docx`.

### Added

- **MC-090 EventLog**: append-only, canonicalized, typed execution stream (`PLAN_PROPOSAL`, `TOOL_CALL`, `TOOL_RESULT`, `LLM_OUTPUT`, `CHECKPOINT_DECISION`, `BUDGET_TICK`, `EVIDENCE_ADD`, `POLICY_COMPILE`, `QUORUM_DECISION`, `TUB_WRITE`). EventLog hash is the authoritative run hash; RunReceipt references `event_log_hash`.
- **MC-040 AdapterManifest**: adapter version + schema-hash pinning with declared `effect_class`, `idempotent`, and `retry_policy_hash`.
- **MC-041 EnvironmentFingerprint**: runtime / OS / lib-hash / timezone pinning (required for ScrapeAllowed).
- **MC-042 ModelConfig**: deterministic model settings (`temperature: 0`, `top_p: 1`, structured mode, provider snapshot hash) required for all LLM nodes.
- **MC-050 DriftPoint**: typed drift taxonomy (`SCHEMA`, `CONTENT`, `ORDER`, `DOM`, `TOOL`, `BUDGET`, `POLICY`, `MEMORY`) mapped to EventLog `seq`; ReplayReport must include `DriftPoint[]`.
- **MC-070 PolicyCompiler**: compiles raw policy into `EffectivePolicy` (adapter allow list, effect ceilings, retry bounds, drift tolerance thresholds) with Effect Algebra.
- **Actor Message Protocol Finalization**: `message.schema.json` with typed message stream and governance invariants (only Mnemos commits to ledger; only Quorum escalates effect ceilings; Null may challenge but not mutate).
- **Acceptance Check DSL**: structured acceptance checks (e.g. regex targets) evaluated by Checkpoint before PASS.
- **ScrapeAllowed snapshot modes**: `MINIMAL` / `AUDIT` / `FORENSIC`; replay operates over snapshot artifacts only; snapshot hash appears in RunReceipt.

### Changed

- **Drift classification**: replay/verification now emits typed `DriftPoint[]` for forensic classification instead of opaque drift signals.
- **Run hashing**: run hash is now derived from canonical EventLog ordering (`event_log_hash`) rather than an ambiguous transcript hash.
- **Policy enforcement (ΩΣ-CIV gates C0–C4)**: aligned to compiled `EffectivePolicy` with deny-by-default and no escalation without quorum.
- **miniSLM boundary**: TUB writes must surface as EventLog events and in EvidenceIndex with a TUB config hash; TUB state is rebuilt deterministically from EventLog (L1 cache, not side-channel mutation).
- **Retry strategy**: retries restricted to idempotent adapters, non-POLICY nondeterminism source, within `EffectivePolicy.max_retries`, on a seed-deterministic schedule.
- **HVM drift interception** (`cli/core/hvm.py`, `cli/core/hvm_engine.py`) aligned to typed DriftPoint categories.

### Compatibility

- Backward compatible with v2.35 capsules.
- EventLog required for new capsules.
- AdapterManifest required for ScrapeAllowed and ToolsAllowed.
- DriftPoint classification mandatory for ReplayReport.
- Legacy runs marked `"determinism_level": "legacy-v2.35"`.

### Notes

- TRANSACT effects remain disabled (deferred to future UM, e.g. Economic-Sealing).
- Formal (TLA+) verification deferred (candidate UM-2.36-Formal).

## [Unreleased] — v2.36.2 Phase 1 (miniSLM L1-cache / ΔDeterminism + Gemma3 hardening)

### Added

- **MC-D2 TUB config-hash** (`src/mini_concierge/cli/core/tub_config.py`): canonical deterministic configuration digest — any hardening-field change changes the config hash and resulting vector.
- **MC-D3 EvidenceIndex** (`evidence_index.py`): B-tree index over `TUB_WRITE` events keyed by `(tenant_id, tub_id)`; derived from EventLog so rebuild reproduces it exactly.
- **MC-D4/D5 miniSLM L1 cache** (`l1_cache.py`): pure replay-able cache with `rebuild_from_eventlog()` deterministic bootstrap and `compare_states()` typed MEMORY `DriftPoint` emission.
- **MC-D6 ModelConfigValidator** (`model_config_validator.py`): runtime guard rejecting `temperature != 0` / `top_p != 1` and non-SHA-256 vocabulary hashes.
- **MC-A1 Gemma3 profile** (`gemma3_profile.py`): backend detection + native context-window profile; `slm health` reports `runtime=gemma3` + exact `context_window`.
- **MC-A2 Prompt-template registry** (`prompt_template_registry.py`): frozen, versioned templates with byte-deterministic rendering.
- **MC-A3 Overflow decay** (`overflow_decay.py`): deterministic `v_new = v_old·e^(−γ·Δt)` with fixed-precision rounding to mask arch jitter.
- **MC-A4 Vocabulary freeze** (`vocabulary_freeze.py`): frozen vocab manifest; changes without a version bump fail validation; wired into `slm calibrate`.
- **MC-A6 Citations** (`citation.py` + `mini_slm_translator.py`): `<fact source=… confidence=…/>` tags + `【c=0.84】` confidence prefix (verified within ±0.02).
- **P0-6 EventLog v2 semantics** (`event_log_v2.py` + migration): canonical payload hashing, forensic-metadata exclusion from replay, cross-process serialization stability.
- **Sealing/pinning surface**: `dag_sealer` accepts `adapter_manifest` / `environment_fingerprint` / `event_log_hash` and reports `determinism_level`; `ledger_integrity.seal_ledger_record` carries `event_log_hash`; `gate_engine.run_gate_sequence` accepts a compiled `EffectivePolicy`.

### Tests

- `tests/test_phase1_slm_hardening.py` — config-hash stability, EvidenceIndex replay, Gemma3 profile, overflow decay, zero-temp enforcement, citation tags, L1-cache rebuild.
- `tests/test_p06_eventlog_semantics.py` — canonical EventLog semantics (A–L).

## [Unreleased] — docs backlog (pre-existing)

### Added

- Documentation mitigation plan at `docs/DOCUMENTATION_MITIGATION_PLAN.md`.
- Full CLI reference in `docs/cli/reference.md`.
- CLI usage and setup docs in `docs/cli/README.md` and `docs/cli/getting-started.md`.
- Config reference in `docs/cli/config.md`.
- Data-format references for TUBz, capsules, the Chronological Ledger, and on-disk storage.
- End-to-end workflow docs under `docs/workflows/`.
- Namespace-level CLI usage docs under `docs/cli/namespaces/`.
- Security docs: key lifecycle, hardening checklist, and STRIDE threat model.
- Deployment, testing docs, and a populated `CODE_MAP.md`.
- Populated `STRIDE.md` with concrete STRIDE analysis.

### Changed

- Expanded `README.md` command-reference narrative coverage.

## [0.1.0] - 2026-06-23

### Added

- Functional CLI namespaces: `pack`, `execution`, `ledger`, `civ`, `worker`, `minibuild`, and `matrix`.
- Sealed WORM TUBz capsules compilation and secure extraction mechanisms.
- Cryptographic verification via HMAC signatures.
- Local sandbox HVM execution simulation.
- Compliance receipt verification engine (OmegaSigma-CIV).
- Spectral Introspection gaps detector.
- Domain exception taxonomy (`ConfigError`, `LedgerError`, `SandboxError`, `VerificationError`, `DiagnosticError`, `IntegrityError`).
- Configurable JSON-structured structured logging infrastructure.
