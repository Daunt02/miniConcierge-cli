# miniConcierge CLI — Hardening & Production Release Plan

**Status:** In Progress  
**Target release:** Production Candidate  
**Last updated:** 2026-06-23  

---

## P0 — Secure the Boundary

### 1. Remove HMAC fallback in production signing
- Goal: Disable `default_worm_secret` HMAC path in `cli/core/crypto.py` for production.
- Owner: core
- Status: completed
- Completed in: `cli/core/crypto.py` + `tests/unit/test_crypto.py`
- Verification:
  - `python -m pytest tests/unit/test_crypto.py -v`
  - missing registered key now raises `FileNotFoundError`

### 2. Block unsafe actions in C0 intake
- Goal: Do not rely only on `DROP` / `remove` substring checks.
- Owner: cli/core
- Status: completed
- Completed in: `cli/core/fractal_manager.py` + `tests/unit/test_fractal_manager.py`
- Verification:
  - `python -m pytest tests/unit/test_fractal_manager.py -v`
  - Capsule tampering now reliably raises `IntegrityError`

### 3. Seal all new ledger records
- Goal: Every write path should call `seal_ledger_record` before persist.
- Owner: cli/core
- Status: completed
- Completed in: `cli/core/ledger_integrity.py`
- Verification:
  - Create a new run.
  - Open `.system_generated/ledgers/run-*.json`.
  - Confirm `trace_hash`, `trace_signature`, `integrity_algorithm` exist.

### 4. Expand secret/PII masking in sanitizer
- Goal: Redact emails, phones, AWS/Azure/GCP keys, PEM blocks outside vault paths.
- Owner: cli/core
- Status: pending (blocked by broken file state)
- Verification:
  - Run ledger/matrix commands with sensitive text injected.
  - Confirm `[REDACTED_*]` placeholders in output.

---

## P1 — Make It Debuggable

### 6. Complete DEPLOYMENT.md
- Goal: Provide one canonical production install + key rotation + runbook path.
- Owner: docs
- Status: completed
- Completed in: `DEPLOYMENT.md`
- Verification:
  - Reviewer can follow the doc to deploy from a clean clone.

### 7. Canonicalize docs and remove duplicates
- Goal: One source of truth under `docs/`.
- Owner: docs
- Status: completed
- Completed in: moved duplicate root-level miniConcierge docs into `docs/archive/`
- Verification:
  - `find . -maxdepth 1 -name '*miniConcierge*CLI*.md'` no longer lists duplicate docs.

### 8. Add security.md
- Goal: Supported versions, secret handling policy, vulnerability contact.
- Owner: docs
- Status: completed
- Completed in: `SECURITY.md`

### 9. CI hardening
- Goal: Add secrets scanning, type checking, pinned dependencies, reproducible test run.
- Owner: ci
- Status: completed
- Completed in: `.github/workflows/ci.yml`, `.github/workflows/docs-lint.yml`
- Verification:
  - `.github/workflows/ci.yml` exists and runs on PR.

---

## P2 — Enforce Correctness

### 10. Formalize DagValidator compliance
- Goal: Encode `MaxDepth=3`, `MaxNodes=25`, `MaxFanout=3`, cycle check, whitelist enforcement.
- Owner: cli/core
- Status: pending
- Verification:
  - `python -m pytest tests/unit/test_dag.py -v`

### 11. Add execution timeouts and caps
- Goal: HVM execution cannot exceed time/call/budget ceilings.
- Owner: cli/core
- Status: pending
- Verification:
  - End-to-end test triggers timeout and reports clean failure.

### 12. Worker pool config validation
- Goal: Do not silently edit `miniconcierge.toml`; validate reads and writes.
- Owner: cli/core
- Status: pending
- Verification:
  - Provide malformed TOML; expect clear error.
  - Scale pool and re-read config; expect same value.

---

## P3 — Harden Production Posture

### 13. Key management redesign
- Goal: Move toward env-based or OS-backed key references instead of repo-bound keystore.
- Owner: infra
- Status: pending
- Verification:
  - Repo-located private keys are no longer required for normal operation.

### 14. Realm hardening profiles
- Goal: Add auth, sandbox, logging, fusion stanzas to `config/realms/*.json`.
- Owner: cli/core
- Status: pending
- Verification:
  - Matrix report reads valid profiles without fallback to default.

### 15. Incident runbooks
- Goal: Key rotation, ledger verification failure, worker degradation, tamper response.
- Owner: docs
- Status: pending
- Verification:
  - Each runbook is a task-completable playbook, not a concept doc.

### 16. Signed release artifacts
- Goal: GitHub releases carry Ed25519-signed `.tubz` metadata.
- Owner: ci
- Status: pending
- Verification:
  - `python -m cli.main pack verify <release.tubz>` succeeds.

---

## P4 — Continuous Hardening

### 17. Dependency audits and periodic drills
- Goal: Monthly dependency review + tabletop incident drill.
- Owner: team
- Status: pending

### 18. Acceptance test gate
- Goal: Automated gate sends `matrix diagnostics` result to release decision.
- Owner: ci
- Status: pending

---

## Non-goals for this hardening cycle
- Adding new product features or adapters
- UI redesign
- Marketing output updates
