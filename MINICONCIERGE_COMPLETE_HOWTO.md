# miniConcierge-cli — Complete How-To (Every Aspect)

This document is a practical runbook for **miniConcierge-cli**: what it does, how to operate every CLI surface, what inputs/outputs/artifacts exist, and how the cryptography + integrity + execution lifecycle works in this repository.

> Scope note: The code in this repo is a “verified scaffold” style implementation: several engines enforce constraints and produce tamper-evident traces, while some subsystems (docs/system/worker scaling/minibuild/matrix) are “thin” orchestration around the core primitives.

---

## 1) What this application is

miniConcierge-cli is a **Python Typer** command-line suite that orchestrates an execution pipeline centered around:

- **WORM capsules**: sealed `.tubz` archives with manifest + signature + geometry hash.
- **HVM sandbox**: executes payload code extracted from a capsule, while intercepting file writes/reads and recording “state drift”.
- **miniHDC ledger**: append-only blockchain-like JSON chain of ledger events for execution traces.
- **ΩΣ-CIV** (C0–C4): policy gates + deterministic DAG plan construction + sealed “DIGESTCAPSULE” structure.
- **Temporal rewind**: writes cryptographic tombstones (`*_REVERT.json`) to mark runs as reverted.
- **Spectral introspection**: scans ledgers for “spectral gaps” (runs with invalid terminal states / integrity failures).
- **Matrix diagnostics + TUI dashboard**: reports global health in one-shot and in a live terminal UI.

---

## 2) Repository structure (relevant runtime code)

- `cli/main.py` — Typer router and global flags.
- `cli/commands/*` — CLI command namespaces.
- `cli/core/*` — actual engines/primitives.
- `miniconcierge.toml` — local configuration file (worker pool, etc.).
- `.system_generated/ledgers/` — ledger trace events (created at runtime).
- `.miniconcierge/hdc_ledger.json` — miniHDC chain ledger file created by `ChronologicalLedger`.
- `prompt_vault/` — “vault” directory created by `vault` commands.

---

## 3) Install / run

### 3.1 Create environment

Typical (adjust as needed):

```bash
python -m venv .venv
.venv\Scripts\activate  # Windows
pip install -r requirements.txt  # if repo provides it
pip install -e .
```

### 3.2 Run CLI

From repo root:

```bash
python -m cli.main --help
```

You’ll see namespaces:

- `pack` (WORM capsules)
- `run` (HVM runtime)
- `ledger` (forensic ledger)
- `civ` (intent→DAG→gates→digest capsule)
- `keygen` (Ed25519 keys)
- `dag` (DAG compile/seal/replay; mostly stub-orchestrated)
- `vault` (vault storage + introspection)
- `audit` (matrix/audit checks; currently mostly stubs)
- `docs` (doc processing; currently mostly mocks)
- `system` (CI pipeline; mock)
- `worker` (scale pool + spectral introspection)
- `minibuild` (compile sealed TUBz artifacts)
- `matrix` (diagnostics + dashboard)
- `execution` (sandbox execution + forensic trace)

---

## 4) Global CLI flags and state

`cli/main.py` defines global options:

- `--verbose/-v`
- `--config/-c` (path to `miniconcierge.toml` overrides; note: in current repo code, this option is stored in state but the config file loader is not wired everywhere)
- `--log-level` (default `INFO`)
- `--no-color`
- `--format` (default `rich`, choices include `rich|json|yaml|plain`; stored in state)

At startup:

- `logging_cfg.configure(level=log_level)` configures structured logging.

---

## 5) Configuration: `miniconcierge.toml`

Current file in repo:

```toml
[worker_pool]
max_workers = 15
```

### 5.1 Worker pool scaling

`worker pool-scale` updates `miniconcierge.toml` by regex substitution.

- `worker pool-scale up <count>` increases `max_workers`.
- `worker pool-scale down <count>` decreases `max_workers` but not below `1`.

### 5.2 Environment variable overlays (available in code)

`cli/core/config_loader.py` supports env-var overlay mapping:

- `MINICONCIERE_MAX_WORKERS` → `worker_pool.max_workers`
- `MINICONCIERE_LOG_LEVEL` → `logging.log_level`
- `MINICONCIERE_SANDBOX_TIMEOUT` → `sandbox.timeout`
- `MINICONCIERE_TELEMETRY` → `telemetry.enabled`

However, the current CLI commands in this repo mostly read `miniconcierge.toml` directly or use hardcoded defaults.

---

## 6) Artifacts and on-disk conventions

### 6.1 WORM capsule: `.tubz`

Produced by:

- `pack publish`
- `minibuild run`

Layout inside the zip:

- `TUB_MANIFEST.json`
- `payload/**` (all files from source dir)

Manifest contains:

- `version`
- `geometry_hash`
- `timestamp`
- `seal_algorithm`
- `status`
- `signature`

### 6.2 Extracted payload directory

Produced by:

- `pack extract`
- `vault export`
- `run execute` (extracts into a temp dir)

Extraction verifies WORM seal signature and geometry hash before writing extracted files.

### 6.3 Forensic trace ledger for sandbox runs

Produced by `execution sandbox`.

- Directory: `.system_generated/ledgers`
- File: `.system_generated/ledgers/run-<id>.json`

Contents include:

- `run_id`
- `timestamp`
- `target`
- `status` (`COMPLETED|FAILED|TIMEOUT|ERROR`)
- `exit_code`
- `duration_sec`
- `sandbox_env`
- `stdout`
- `stderr`

Each trace event is tamper-evident:

- sealed via `cli/core/ledger_integrity.py` (`sha256+hmac-v1` approach)
- verified by `get_forensic_trace()`.

### 6.4 Temporal rewind tombstones

Produced by `ledger rewind` (via `rewind_engine.execute_temporal_rewind`).

- Tombstone file: `.system_generated/ledgers/<run_id>_REVERT.json`
- It contains:
  - `event_type = TEMPORAL_REVERSION`
  - `target_run_id`
  - `original_hash`
  - `status = REVERTED`

### 6.5 miniHDC chain ledger file (HVM drift ledger)

Produced by `run execute` when state drift is detected.

- Path: `.miniconcierge/hdc_ledger.json`
- First block is a `GENESIS` block.
- Each drift recording appends a block with `prev_hash` linking.

---

## 7) Security model (what is “protected”)

### 7.1 WORM integrity (capsule sealing)

`cli/core/fractal_manager.py`:

- Sealing computes a **geometry hash** of the source directory:
  - includes file paths + file contents
  - deterministic ordering by sorted file paths
- Generates a manifest:
  - adds signature using `cli/core/crypto.sign_payload()`
  - **if no key_path is passed**, signature falls back to **HMAC-SHA256** with default secret `default_worm_secret`.
- Writes `TUB_MANIFEST.json` into the capsule.

Extraction verifies:

1. `signature` matches recomputed signature
2. extracted directory re-hashes and matches manifest `geometry_hash`

If either fails: `IntegrityError` is raised (reported by CLI as integrity drift).

### 7.2 HVM “isolation” behavior

There are two different runtime paths in this repo:

1. **`execution sandbox`** (`cli/core/hvm_engine.py`)
   - runs the target script in a temporary directory with a “safe” environment.
   - captures stdout/stderr
   - seals forensic trace into `.system_generated/ledgers`.

2. **`run execute`** (`cli/commands/run.py` + `cli/core/hvm.py`)
   - extracts `.tubz` into a temp directory
   - reads an entrypoint file from extracted payload
   - runs it via `exec()` inside `HolographicVirtualMachine`
   - intercepts `builtins.open`:
     - write/append redirects to a **virtual in-memory filesystem** (`virtual_fs`)
     - read checks `virtual_fs` first then falls back to original open
   - if `state_drifts > 0`, it records drift sizes/hashes to `ChronologicalLedger`.

> Important: This repo’s “HVM” is not a full OS-level sandbox. It’s an application-level sandbox for Python `exec()` and `open()` interception.

### 7.3 Ledger integrity

`cli/core/ledger_integrity.py`:

- Computes canonical deterministic JSON bytes for the record (excluding integrity fields)
- Computes `trace_hash = sha256(canonical_bytes)`
- Signs `trace_hash` via `crypto.sign_payload()`
- Verifies by recomputing canonical hash and verifying signature.

`execution audit-trail` verifies the trace record before displaying.

### 7.4 ΩΣ-CIV policy gates (C0–C4)

`cli/core/gate_engine.py` implements:

- **C0_intake**: blocks actions that contain forbidden substrings:
  - `DROP` or `remove` (case-sensitive substring check in code)
- **C1_integrity**: validates DAG constraints with `DagValidator.validate_dag`
- **C2_budget**: rejects plans with > 10 nodes
- **C3_execute**: currently always approves
- **C4_finalize**: rejects if capsule missing `manifestHash`

`cli/commands/civ.py` uses:

- `IntentParser.parse_intent(intent)` → heuristic DAG nodes/actions
- `CheckpointGate.run_gates(dag_nodes)` → C0–C4 approval report
- If not approved: command fails

---

## 8) Complete CLI How-To (every namespace/command)

### 8.1 pack — WORM capsules

#### `pack hash <target_dir>`

Computes geometry hash of a directory.

Run:

```bash
python -m cli.main pack hash ./my_pack
```

Output:

- prints computed hash.

#### `pack publish <source_dir> <output_tubz> --version <v>`

Seals a directory into a `.tubz` capsule.

Run:

```bash
python -m cli.main pack publish ./my_pack ./my_pack_v1.0.0.tubz --version 1.0.0
```

Outputs:

- writes capsule file
- prints manifest key/value table.

#### `pack extract <tubz_path> <dest_dir>`

Verifies WORM integrity and extracts payload.

Run:

```bash
python -m cli.main pack extract ./my_pack_v1.0.0.tubz ./extracted
```

Failure modes:

- missing `TUB_MANIFEST.json`
- signature mismatch
- post-extraction geometry hash mismatch

#### `pack verify <version> [--manifest-hash <hash>]`

Currently prints a canned “OK” message (mock).

#### `pack run <version>`

Currently prints a canned “Execution completed successfully” message (mock).

#### `pack publish-all`

Currently prints canned pipeline completion messages (mock).

#### `pack template-create <name>`

Currently prints scaffolding success (mock) and does not actually create a directory in the current file.

#### `pack ci-pipeline-init`

Currently prints CI/CD scaffolding completion (mock).

---

### 8.2 execution — script sandbox + forensic traces

This namespace uses `cli/core/hvm_engine.py`.

#### `execution sandbox <target> --timeout <seconds>`

Runs a Python script as a subprocess in a temp directory.

Run:

```bash
python -m cli.main execution sandbox ./dummy_pack/alpomega_intent.py --timeout 10
```

Outputs:

- run id: `run-xxxxxxxx`
- sealed trace record at `.system_generated/ledgers/<run_id>.json`

#### `execution audit-trail <run_id>`

Verifies and displays the forensic trace.

Run:

```bash
python -m cli.main execution audit-trail run-abc12345
```

Shows:

- timestamp, target, status, exit code, duration
- panels for stdout/stderr if present

---

### 8.3 run — execute a sealed TUBz via HVM exec + drift capture

This namespace uses:

- `cli/core/fractal_manager.extract_tubz`
- `cli/core/hvm.HolographicVirtualMachine`
- `cli/core/hdc.ChronologicalLedger`

#### `run execute <tubz_path> --entrypoint <plugin.py>`

Run:

```bash
python -m cli.main run execute ./my_pack_v1.0.0.tubz --entrypoint plugin.py
```

What it does:

1. Extracts capsule into a temp directory (verifies WORM seal + geometry hash)
2. Reads `entrypoint` file text from extracted payload
3. `exec()` executes code inside `HolographicVirtualMachine`
4. The HVM intercepts `open()`:
   - any write/append calls increment `state_drifts`
   - intercepted writes are stored in `hvm.virtual_fs`
5. If drifts were intercepted:
   - records drift metadata (size + hash) to `.miniconcierge/hdc_ledger.json`

Expected payload format:

- your capsule must contain an internal file matching the chosen `--entrypoint` path

---

### 8.4 ledger — ledger log + verification + rewind

#### `ledger log`

Prints execution ledger blocks.

```bash
python -m cli.main ledger log
```

Notes:

- The command prints via `ChronologicalLedger()._read_ledger()`.
- This is **miniHDC chain**, not `.system_generated/ledgers`.

#### `ledger verify`

Verifies miniHDC chain cryptographic links.

```bash
python -m cli.main ledger verify
```

If integrity fails: raises `PermissionError`.

#### `ledger rewind <run_id>`

Important: `ledger.py` CLI file in this repo currently only defines `log` and `verify`.

The **temporal rewind** engine exists in `cli/core/rewind_engine.py`, but the top-level `ledger rewind` Typer command is not visible in the code we read (may be stub or missing).

If you need temporal rewind:

- check `cli/commands/ledger.py` in your repo state

---

### 8.5 civ — ALPOmega intent → DAG → gates → DIGESTCAPSULE

This is the “chat-only” router in CLI form.

#### `civ chat <intent>`

Run:

```bash
python -m cli.main civ chat "Seal and run a capsule for my task"
```

What happens:

1. `IntentParser.parse_intent(intent)` uses regex rules to create heuristic “dag nodes” actions.
2. `CheckpointGate.run_gates(dag_nodes)` runs C0–C4 approval.
3. If `overall_status != APPROVED`, command fails.
4. If approved, it creates a sealed `capsule` structure:
   - capsule_id
   - timestamp
   - provenance: E/I/H values
   - `dag_plan`
   - `governance` report
   - `capsule_hash = sha256(capsule_json)`
5. Prints the capsule JSON.

Governance block constraints (practical):

- The gate logic as written will reject actions containing substrings:
  - `DROP` or `remove`
- It also rejects plans with too many nodes (C2 budget) — but note: `CheckpointGate` currently uses heuristic nodes; the stubbed pipeline always returns APPROVED unless it finds a `NO_OP` node.

---

### 8.6 keygen — Ed25519 key management

#### `keygen generate --out-dir <dir> --force`

```bash
python -m cli.main keygen generate --out-dir ./keys --force
```

Creates:

- `private.pem`
- `public.pem`

#### `keygen show <key_path>`

Displays key file text.

---

### 8.7 dag — DAG lint/compile/seal/replay (hybrid + mock)

This command namespace uses `cli/core/dag_compiler.py`, `cli/core/dag_ir.py`, and `cli/core/dag_sealer.py`.

#### `dag lint <portal>`

Currently prints “OK” and does minimal checks.

#### `dag compile <intent> [--portal <portal>] [--provider node|... ] [--out plan.json]`

Two modes:

- `--provider node`:
  - calls an external Node CLI at `node_implementation/dist/cli.js`
  - writes the output to `plan.json`
- otherwise:
  - calls local `compile_intent(intent, portal, provider)`
  - validates with `DagValidator.validate_dag`
  - writes JSON model dump

Run (local stub compile):

```bash
python -m cli.main dag compile "remember/save/store something" --provider stub --out plan.json
```

#### `dag seal <plan_file> [--key <private_key.pem>] [--signer <id>] [--out SealedCapsule.json]`

The current `cli/commands/dag.py` implementation shells out to the Node CLI for sealing:

- it does not call the local `seal_dag_to_capsule()` directly.

If Node CLI is not present, this may fail.

#### `dag replay <capsule_file> [--key <public_key.pem>]`

Also calls Node CLI and verifies signature.

---

### 8.8 vault — vault storage and capsule introspection

Vault directory used in this repo:

- `prompt_vault/`

#### `vault list`

Lists `.tubz` files in `prompt_vault/`.

```bash
python -m cli.main vault list
```

#### `vault export <version> <destination_dir>`

Exports a capsule from vault by version matching:

- it attempts `pack_v{version}.tubz`
- if missing: falls back to `*{version}*.tubz`

Then calls `extract_tubz`.

Run:

```bash
python -m cli.main vault export 1.0.0 ./exported
```

#### `vault build`

Currently prints “vector index built successfully” (mock).

#### `vault view`

Lists vault capsules and inspects geometry without extracting by calling:

- `cli/core/build_engine.inspect_tubz_geometry`

Shows filename, version, geometry hash.

#### `vault validate`

For each vault capsule:

- inspects geometry
- checks if manifest includes `signature` and prints VALID/UNSIGNED/FAILED

#### `vault sync <src> <dst>`

Prints a mocked offline vector sync.

#### `vault query <vault_name> <query_str> --k <K>`

Prints a mocked keyword/distance scoring result.

#### `vault sign-capsule <capsule_id> [--key <private.pem>]`

Prints a success message (does not actually rotate signatures in the current file).

#### `vault diff <id1> <id2>`

Prints mocked diff analysis.

---

### 8.9 worker — pool scaling and spectral introspection

#### `worker pool-scale <up|down> <count>`

Updates `miniconcierge.toml` and returns new limit.

Example:

```bash
python -m cli.main worker pool-scale up 5
```

#### `worker introspect`

Runs `execute_spectral_introspection()`:

- scans `.system_generated/ledgers/run-*.json`
- verifies each record integrity via `verify_ledger_record`
- detects:
  - ledger integrity failures
  - runs with invalid status
  - “reverted” runs if tombstone exists

If gaps found: prints a table and exits with code 1 (because CLI raises `typer.Exit(1)`).

---

### 8.10 minibuild — compile directories into sealed `.tubz`

Uses `cli/core/build_engine.compile_tubz_artifact()`.

#### `minibuild run <source_dir> <version>`

Produces:

- output path: `{source_dir.name}_v{version}.tubz`

Run:

```bash
python -m cli.main minibuild run ./my_pack 1.0.0
```

#### `minibuild view-tubz <tubz_path>`

Introspects capsule by reading `TUB_MANIFEST.json` and listing zip members.

Run:

```bash
python -m cli.main minibuild view-tubz ./my_pack_v1.0.0.tubz
```

---

### 8.11 matrix — global diagnostics + live dashboard

#### `matrix diagnostics`

Runs `cli/core/matrix_engine.run_global_diagnostics()` which performs checks:

1. Ledger directory exists?
2. Reads worker pool config from `miniconcierge.toml`
3. Spectral gap detection (status validity)
4. Runs a runtime probe: `python --version`
5. Checks CIV engine import availability

Prints a table and a banner panel.

If matrix_state != `FULLY OPERATIONAL`: exits with code 1.

Run:

```bash
python -m cli.main matrix diagnostics
```

#### `matrix dashboard --refresh <seconds>`

Runs `cli/core/dashboard_engine.start_dashboard_loop(refresh_interval=refresh)`.

This uses Rich `Live` TUI with:

- matrix status + checks
- recent executions (from miniHDC chain, not from `.system_generated/ledgers`)
- worker pool and spectral gap count

Run:

```bash
python -m cli.main matrix dashboard --refresh 2.0
```

---

### 8.12 audit, docs, system

These namespaces currently behave like mocked schedulers/validators:

- `audit ephemeral` prints no paradox locks detected (mock)
- `audit matrix` prints ledger signatures verified (mock)
- `audit zero-drift` prints zero drift conforms (mock)

- `docs schedule` prints scheduled doc processing (mock)
- `docs process <src> <dst>` copies `.md` files into destination (non-mock: it actually writes files)
- `docs convert` prints “0 files converted” (mock)

- `system build-pipeline` prints mocked success statuses

---

## 9) End-to-end walkthrough (typical real run)

### Step A: Create a prompt pack directory

Create a directory `./my_pack/` containing at least:

- a payload entrypoint file you can exec (for `run execute`), for example `plugin.py`

Example `plugin.py`:

```python
# inside capsule payload
print('Hello from capsule')

# Demonstrate state drift: writing via open(...,'w')
with open('virtual_out.txt','w',encoding='utf-8') as f:
    f.write('state drift content')
```

### Step B: Seal it into a `.tubz`

```bash
python -m cli.main pack publish ./my_pack ./my_pack_v1.0.0.tubz --version 1.0.0
```

### Step C: Verify and extract

```bash
python -m cli.main pack extract ./my_pack_v1.0.0.tubz ./extracted
```

### Step D: Execute capsule via HVM

```bash
python -m cli.main run execute ./my_pack_v1.0.0.tubz --entrypoint plugin.py
```

If `plugin.py` writes with `open(...,'w')`, you will see:

- a drift warning with drift metadata
- ledger recorded to `.miniconcierge/hdc_ledger.json`

### Step E: Check matrix diagnostics

```bash
python -m cli.main matrix diagnostics
```

### Step F: If you also want forensic traces (subprocess-based)

```bash
python -m cli.main execution sandbox ./extracted/plugin.py --timeout 10
python -m cli.main execution audit-trail run-<id>
```

---

## 10) Debugging and failure modes

### 10.1 Capsule integrity drift

Symptoms:

- `pack extract` fails with `INTEGRITY_DRIFT` or signature mismatch
- `run execute` fails during `extract_tubz`

Causes:

- modified capsule payload
- tampered manifest
- geometry hash mismatch

Fix:

- re-seal with `pack publish` / `minibuild run`

### 10.2 HVM drift ledger verification fails

Symptoms:

- `ledger verify` fails with `prev_hash mismatch` or invalid hash

Cause:

- ledger file tampered manually

Fix:

- delete the ledger file and re-run drift recording (or restore from backups)

### 10.3 Spectral gaps found

Symptoms:

- `worker introspect` prints gaps table and exits with code 1

Causes:

- missing/invalid `status` fields
- ledger record integrity verification failed
- corrupted JSON

Fix:

- re-run `execution sandbox` to generate correct traces

---

## 11) How to extend the application (practical developer notes)

If you add new commands:

1. Create `cli/commands/<name>.py` with a `typer.Typer()` app.
2. Register it in `cli/main.py` with `app.add_typer()`.

If you add new core engines:

1. Implement functions under `cli/core/`.
2. Ensure you use:
   - consistent artifact paths
   - integrity sealing utilities when producing trace records

Key patterns to reuse:

- WORM sealing/extraction:
  - `cli/core/fractal_manager.py`
- Forensic trace signing/verification:
  - `cli/core/ledger_integrity.py`
- HVM drift interception:
  - `cli/core/hvm.py` + ledger `cli/core/hdc.py`

---

## 12) Quick command reference

```bash
# Help
python -m cli.main --help

# Pack
python -m cli.main pack hash ./my_pack
python -m cli.main pack publish ./my_pack ./my_pack_v1.0.0.tubz --version 1.0.0
python -m cli.main pack extract ./my_pack_v1.0.0.tubz ./extracted

# Capsule execution
python -m cli.main run execute ./my_pack_v1.0.0.tubz --entrypoint plugin.py

# Forensic sandbox traces
python -m cli.main execution sandbox ./extracted/plugin.py --timeout 10
python -m cli.main execution audit-trail run-xxxxxxxx

# Ledger drift chain
python -m cli.main ledger log
python -m cli.main ledger verify

# Intent → capsule
python -m cli.main civ chat "Seal and run a capsule for task"

# Worker scaling + introspection
python -m cli.main worker pool-scale up 5
python -m cli.main worker introspect

# Build sealed capsules
python -m cli.main minibuild run ./my_pack 1.0.0
python -m cli.main minibuild view-tubz ./my_pack_v1.0.0.tubz

# Global diagnostics
python -m cli.main matrix diagnostics
python -m cli.main matrix dashboard --refresh 2.0

# Vault
python -m cli.main vault list
python -m cli.main vault view
python -m cli.main vault validate
python -m cli.main vault export 1.0.0 ./exported
```

---

## 13) What is currently stubbed/mocked in this repo

Based on code we read:

- `pack verify`, `pack run`, `pack publish-all`, `pack template-create`, `pack ci-pipeline-init` → mostly print canned outputs.
- `dag lint` minimal mock.
- `dag seal/replay` mostly delegated to Node CLI at `node_implementation/dist/cli.js`.
- `vault build/sync/query/sign-capsule/diff` mostly mocked.
- `audit` namespace is mostly mocked.
- `docs convert`, `system build-pipeline` are mocked.

Everything involving:

- `.tubz` manifest sealing/extraction
- `execution sandbox` forensic traces
- drift capture in HVM + miniHDC ledger chain
- spectral introspection
- matrix diagnostics + dashboard
  …is implemented with real code in this repo.
