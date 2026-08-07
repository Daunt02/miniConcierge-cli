# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
