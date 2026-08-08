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

## [Unreleased]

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
