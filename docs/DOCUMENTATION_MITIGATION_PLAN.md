# Documentation Mitigation Plan

## Objective
Fill the identified documentation gaps with code-first, maintainable artifacts that keep docs aligned with the live CLI and on-disk data formats. Every proposal maps to repo reality, so it can be implemented incrementally and verified with existing pytest tests.

---

## 1. Canonical CLI Reference
**Gap:** `cli/main.py` mounts namespaces that aren’t reflected in the user-facing docs; `miniConcierge_CLI_Reference.md` contains stale or vaguely defined global commands.

**Proposed docs:**
- `docs/cli/README.md` — CLI overview and installation
- `docs/cli/reference.md` — full command taxonomy extracted from live source
- `docs/cli/getting-started.md` — step-by-step setup and first commands
- `docs/cli/troubleshooting.md` — common failure modes and exit codes

### A. Capture every exposed command from source
- Build a command inventory from:
  - `cli/commands/*.py`
  - `cli/main.py`
  - All command decorators (`@app.command`)
- Name each reference section after the exact `app.add_typer(... name="...")` namespace.
- Include:
  - command signature
  - argument and option types
  - default values
  - exit code behavior
  - at least one concrete example
  - cross-links to related commands (e.g., `pack publish` → `vault list`)

### B. Freeze namespaces and signatures in CI
- Add a **doc-test** CI job that runs a lightweight script to compare `docs/cli/reference.md` headers to the actual registered command names in `cli/main.py`.
- If drift is detected, the CI job should fail and print the mismatched commands. This ensures docs are updated before PRs merge.

---

## 2. Installation / Setup Docs
**Gap:** No Windows-specific guidance; conflicting entrypoints in different docs.

### A. Single source of truth entrypoint
- Standardize on `python -m cli.main` for Python namespace usage, and `miniConcierge.cmd` for Node.js deterministic execution where applicable.
- Use `python -m cli.main --help` output as the authoritative source.

### B. OS-specific setup steps
**Windows:**
- Recommend creating a dedicated venv (`python -m venv .venv`)
- Activation instructions for PowerShell and CMD
- Note that GLIBC-related Linux-only wheels will not run on Windows; flag packages that need prebuilt wheels
- Recommend using `uv` when wheel-heavy dependencies are needed

**Cross-platform:**
- State minimum Python version and Git dependency
- Include basic `python -m pytest tests/ -v` step for users verifying their install

---

## 3. Configuration Schema and Env Vars
**Gap:** `--config`, logging options, and env vars are mentioned but not documented as a schema.

### A. `miniconcierge.toml` reference
- Document default path resolution (`./miniconcierge.toml`, then `./config/miniconcierge.toml`)
- List each accepted key with:
  - type (string, int, list, table)
  - default value
  - whether it is required
  - example value

### B. CLI flag documentation
- Show the impact of each global flag in `cli/main.py`:
  - `--verbose / -v`
  - `--config / -c`
  - `--log-level`
  - `--no-color`
  - `--format`

### C. Env var list
- Document all vars mentioned in the codebase and domain docs:
  - `MINICONCIERGE_WORKER_KEY`
  - `MINICONCIERGE_API_TOKEN`
- Include notes on how each var is loaded, overridden precedence, and security implications.

---

## 4. Data Format and Storage Contracts
**Gap:** No docs for `.tubz`, capsules, ledgers, `.miniconcierge/`, or `.system_generated/ledgers/`.

### A. `docs/data-formats/tubz.md`
- Specify the binary container layout:
  - manifest location and naming
  - payload directory structure
  - signature field format and algorithm
  - hash and verification procedure
- Include instructions for using `python -m cli.main minibuild view-tubz ...` to inspect a capsule’s geometry and manifest.

### B. `docs/data-formats/capsule.md`
- JSON schema for sealed capsules
  - required top-level fields (`signature`, `ast_plan`, `receipts`, `evidence`, `signer`)
  - `signature_history` structure and semantics
- Document cap on resigs and how previous signatures move into history.

### C. `docs/data-formats/ledger.md`
- Chronological Ledger JSON schema:
  - block fields (`block_index`, `event_type`, `timestamp`, `block_hash`, `metadata`)
  - metadata keys for HVM runs and state drifts
- Document append-only invariant and HASH chain validation behavior.

### D. `docs/storage.md`
- Document `.system_generated/ledgers/run-*.json` naming and lifecycle
- Document `.miniconcierge/keys.json` and `rot<id>/` rotation layout
- Document `prompt_vault/` behavior and versioned `.tubz` naming rules.

---

## 5. Namespace-Level Usage Docs
**Gap:** Only snippets exist. Realistic examples, pitfalls, and verification steps are missing for most commands.

### A. Per-namespace pages in `docs/cli/namespaces/`
Create one page per mounted namespace:
- `pack.md`
- `run.md`
- `ledger.md`
- `civ.md`
- `keygen.md`
- `dag.md`
- `vault.md`
- `minibuild.md`
- `worker.md`
- `matrix.md`
- `audit.md`
- `docs.md`
- `system.md`

Each page must include:
- command sequence examples
- expected terminal output
- error scenarios and recovery tips
- references to related commands and data formats

### B. End-to-end walkthroughs in `docs/workflows/`
Translate `miniConcierge_CLI_HowTo.md` into the actual namespace names:
- `init-health.md`
- `pack-lifecycle.md`
- `deterministic-execution.md`
- `vault-vector-sync.md`

Include versioned commands, real code paths from `cli/commands/`, and notes about optional flags.

---

## 6. Security, Hardening, and Key Lifecycle
**Gap:** `Key_Lifecycle.md` is a brief guide only. No hardening or deployment security docs.

### A. `docs/security/key-lifecycle.md`
- Expand current content to cover:
  - secure key storage recommendations
  - environment variable handling and rotation policy
  - signing and verification procedures
  - how `vault sign-capsule`, `civ verify`, and `civ audit-export` validate keys

### B. `docs/security/hardening.md`
- Replace or supplement the incomplete `docs/HARDENING_PLAN.md`
- Cover:
  - OS-level secrets strategy
  - avoiding generated keys inside source trees
  - network isolation for sandboxed execution
  - auditing and logging best practices
  - recommended file permissions for Windows

### C. `docs/security/threat-model.md`
- Unify the empty `STRIDE.md` into a concrete threat categorization:
  - Spoofing
  - Tampering
  - Repudiation
  - Information disclosure
  - Denial of service
  - Elevation of privilege
- Map each threat to mitigation controls and CLI commands or configuration choices that enforce it.

---

## 7. Deployment, Architecture, and Testing
**Gap:** `DEPLOYMENT.md` is empty. No architecture docs. No integration deploy instructions.

### A. `docs/deployment.md`
- Replace the empty file with:
  - local development deployment steps
  - CI/CD pipeline entrypoints (`system build-pipeline`, `minibuild engine-start`)
  - recommended directory layout and symlinks
  - service startup checklist

### B. `docs/architecture.md`
- Expand the empty `CODE_MAP.md` into a real map:
  - module dependency graph
  - interaction of `cli/main.py` with `core/` modules
  - on-disk artifacts per command
  - tracing and error flow through `cli/core/`

### C. Test documentation
- Add `docs/testing.md`
- Describe how to run pytest, the purpose of each test class, and how to reproduce fixture state.
- Include instructions for adding new tests to correspond to new commands.

---

## 8. Changelog and Governance
**Gap:** `CHANGELOG.md` contains a stub and is not maintained. There is no governance or contributing doc section for docs.

### A. Changelog upkeep policy
- Require changelog updates in PR templates.
- Auto-generate the `[Unreleased]` section from conventional commit messages where possible.

### B. Docs contribution guide
- Add a `docs/CONTRIBUTING.md` section specifying:
  - doc-first review expectations
  - command doc durability rules (must match `cli/commands/*.py`)
  - data-format docs must include example JSON blocks
  - formatting and link conventions

---

## 9. Maintenance Process
**Gap:** No automated continuity between code and docs.

### A. Doc-lint scripts
- Add a `scripts/doc_lint.py`:
  - Parse `cli/main.py` Typer registrations
  - Verify `docs/cli/reference.md` contains entries for every command
  - Verify data-format JSON examples in docs parse successfully
- Gate the script in pre-commit and CI.

### B. Ownership policy
- Mark each `docs/` page with an `owner:` front-matter field.
- Require the most recent PR author to update affected docs of changed commands.

---

## Verification Checklist
After implementing the plan, validate by:
1. Re-running `python -m pytest tests/ -v` to confirm no behavior changed
2. Running `scripts/doc_lint.py` and having it pass
3. Reviewing each new doc page for at least one working example verified against the current Windows host and `python -m cli.main ...`

---

## Estimated Scope
- Small pages / updates: 8
- Medium pages: 6
- Large pages: 5
- New automation scripts: 2
- Recommended first pass priority:
  1. Canonical CLI reference
  2. Installation/setup + `--config` schema
  3. Data-format docs
  4. Namespace-level usage docs
  5. Security docs (`key-lifecycle`, `hardening`, `threat-model`)
