# cabdriver Changelog

All notable changes to the `cabdriver` Rust binary are recorded here.
Every policy threshold change and key rotation appears in this file.

Format: [Version] — [Date] — [Type: POLICY | KEY_ROTATION | FEATURE | FIX | SECURITY]

---

## [Unreleased]

## [0.1.0-beta] — 2026-08-08 — FEATURE
### Added
- Initial `cabdriver` binary with five subcommands: `lint`, `run`, `seal`, `replay`, `diff`
- `policy show` helper that prints all C0-C4 thresholds with descriptions
- `keygen` command to generate ECDSA-P256 keypairs
- AlpOmega manifest schema: `prompt`, `dig`, and `emit` node types
- DAG validation: acyclicity, max depth 3, max nodes 25, max fan-out 3
- SHA-256 trace hashing for deterministic receipt production
- ECDSA-P256 signing of execution receipts
- Sealed capsule format: tamper-evident JSON archive
- Deterministic replay: re-executes manifest and compares receipt hashes
- Typed capsule diff: field-by-field structural comparison
- `policy.toml` configuration file for all C0-C4 thresholds
- GitHub Actions CI: `cargo fmt --check`, `cargo clippy -D warnings`, `cargo test`, golden-run verification
- GitHub Actions security audit: `cargo audit` on push and nightly cron
- Staged release workflow: beta (pre-release) and GA (signed binary) tags
- GitHub Pages documentation landing page with quick-start guide
- Pack registry JSON (`docs/registry.json`)
- Golden-run baseline scripts (`scripts/golden_run_generate.py`, `scripts/golden_run_verify.py`)

### Policy Baseline (v0.1.0-beta)
All C0-C4 thresholds initialized to 0.85.
Key rotation interval: 180 days.

---

<!-- KEY ROTATION TEMPLATE — copy and fill when rotating keys:

## [KEY_ROTATION] — YYYY-MM-DD
### Signing Key Rotated
- Previous fingerprint: <old_fingerprint>
- New fingerprint: <new_fingerprint>
- Rotation reason: Scheduled 180-day rotation
- Announced in Discussions: <link>
- policy.toml updated: Yes

-->
