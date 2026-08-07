# The miniConcierge System Bible
*A Complete Reference & Architecture Specifications Manual for miniConcierge*

---

## 1. Executive Summary & Design Philosophy

`miniConcierge` is a next-generation autonomous agent orchestration platform designed for high-assurance, tamper-evident execution of agentic behaviors. Its primary mission is to solve the reliability, security, and traceability challenges inherent in non-deterministic large language model (LLM) execution environments.

### Core Philosophy
1. **Zero-Drift Compliance**: Every modification to the file system or state vector must be explicitly audited, checked against deontic security policies, and logged. Any unauthorized drift triggers a sandbox-level override or system halt.
2. **Temporal Reversibility**: If an agent executes an erroneous or chaotic sequence of actions, the system can write a cryptographic tombstone to revert the state back to a previous verified checkpoint in the transaction history, without losing the forensic audit trail.
3. **Cryptographic Immutability (WORM)**: Agent packages, prompts, and execution instructions are stored as sealed **Write Once, Read Many (WORM)** capsules (`.tubz` files). Once sealed, they cannot be modified without breaking the cryptographic signature chain.
4. **Deontic Verification**: Before any agent pipeline is scheduled or run, its intent AST (Abstract Syntax Tree) is statically analyzed through compliance gates (C0 to C4) to detect dangerous commands, resource exhaustions, or protocol violations.

---

## 2. Comprehensive System Architecture

The following diagram illustrates the lifecycle of agent instructions and execution states through `miniConcierge`:

```mermaid
graph TD
    A[Natural Language Intent] -->|civ compile/chat| B[Plan DAG / AST]
    B -->|civ verify / C0-C4 Gates| C{Compliance Check}
    C -->|Fail| D[Halt Execution]
    C -->|Pass| E[Sealed DIGESTCAPSULE]
    E -->|pack publish / minibuild| F[WORM Capsule .tubz]
    F -->|run execute / HVM Sandbox| G[Holographic Virtual Machine]
    G -->|Virtual File System open Intercept| H[State Drift Tracker]
    H -->|Append Event| I[miniHDC Chain Ledger]
    G -->|Write Forensic Log| J[Audit Ledger Trace]
    J -->|Tamper Verification| K[Security Auditor]
    J -->|ledger rewind| L[Cryptographic Tombstone _REVERT]
```

### Module Breakdown
- **[`cli/main.py`](file:///c:/Users/yumja/miniConcierge-cli/cli/main.py)**: The global command router built on Typer, mounting 14 namespaces with consistent argument parsing and output formatting.
- **[`cli/core/fractal_manager.py`](file:///c:/Users/yumja/miniConcierge-cli/cli/core/fractal_manager.py)**: Manages WORM capsule compilation, geometry hashing (verifying exact directory hierarchies), and signature generation.
- **[`cli/core/hvm_engine.py`](file:///c:/Users/yumja/miniConcierge-cli/cli/core/hvm_engine.py) / [`hvm.py`](file:///c:/Users/yumja/miniConcierge-cli/cli/core/hvm.py)**: Integrates subprocess isolation and application-level `exec()` virtualization. Overrides Python's built-in `open()` function to redirect unauthorized writes to an in-memory virtual filesystem.
- **[`cli/core/civ_engine.py`](file:///c:/Users/yumja/miniConcierge-cli/cli/core/civ_engine.py)**: The ΩΣ-CIV engine. Parses unstructured texts into plan DAGs, evaluates security gates, and exports signed verification receipts.
- **[`cli/core/rewind_engine.py`](file:///c:/Users/yumja/miniConcierge-cli/cli/core/rewind_engine.py)**: Implements state-reversion policies by executing forensic rollbacks and appending tombstone events.
- **[`cli/core/worker_engine.py`](file:///c:/Users/yumja/miniConcierge-cli/cli/core/worker_engine.py)**: Manages concurrent worker nodes, scales pool counts, and runs "Spectral Introspection" to detect desynchronized system states.
- **[`cli/core/build_engine.py`](file:///c:/Users/yumja/miniConcierge-cli/cli/core/build_engine.py)**: The continuous build engine compiling environments into sealed TUBz artifacts.

---

## 3. CLI Command Taxonomy

All commands support the following global options (must be specified **before** the namespace):
- `--verbose / -v`: Enable verbose logging context.
- `--config / -c <path>`: Path to custom `miniconcierge.toml` configuration.
- `--log-level <DEBUG|INFO|WARN|ERROR>`: Set structured logger thresholds.
- `--no-color`: Disable colored terminal formatting.
- `--format <rich|json|yaml|plain>`: Format output payload styles.

### Namespace Summary
| Namespace | Command | Arguments | Options | Functional Description |
|---|---|---|---|---|
| **`pack`** | `hash` | `<target_dir>` | None | Compute directory geometric manifest hash. |
| | `publish` | `<source_dir> <output_tubz>` | `--version / -v` | Seal a directory payload into a `.tubz` capsule. |
| | `extract` | `<tubz_path> <dest_dir>` | None | Cryptographically verify seal and unpack files. |
| | `verify` | `<version>` | `--manifest-hash` | Compare workspace hashes against catalog targets. |
| | `run` | `[version]` | None | Trigger a run loop for the designated version. |
| | `publish-all` | None | None | Process bulk pack sealing. |
| | `template-create`| `<name>` | None | Initialize scaffold template directories. |
| | `ci-pipeline-init`| None | None | Generate automated verification configs. |
| **`run`** | `execute` | `<tubz_path>` | `--entrypoint / -e` | Run entrypoint script inside HVM open-interception sandbox. |
| **`execution`**| `sandbox` | `<script>` | `--timeout / -t` | Execute payload under isolated HVM subprocess tracker. |
| | `audit-trail`| `<run_id>` | None | Fetch the forensic run execution log block. |
| **`ledger`** | `log` | None | None | Read history of HVM execution events. |
| | `verify` | None | None | Walk ledger block hash references. |
| | `rewind` | `<run_id>` | None | Revoke run via temporal revert tombstones. |
| | `status` | None | None | Fetch complete run summaries and state changes. |
| **`civ`** | `chat` | `<intent>` | None | Compile natural intent text to approved DIGESTCAPSULE. |
| | `verify` | `<target_run_id>` | None | Validate the deontic safety of a previous execution trace. |
| | `audit-export`| `<target_run_id>` | None | Produce a signed verification receipt for audit export. |
| **`dag`** | `lint` | `<portal>` | None | Ensure structural ceilings conform to portal rules. |
| | `compile` | `<intent>` | `--portal`, `--provider`, `--out` | Build structured DAG JSON from text commands. |
| | `seal` | `<plan_file>` | `--key`, `--signer`, `--out` | Certify the DAG with Ed25519 signatures. |
| | `replay` | `<capsule_file>` | `--key` | Re-run a capsule, inspecting drift variables. |
| **`vault`** | `list` | None | None | List available prompt packs in store. |
| | `export` | `<version> <destination>` | None | Export package to target folder. |
| | `build` | None | None | Index all stored capsules. |
| | `view` | None | None | Introspect vault payloads. |
| | `validate` | None | None | Verify signatures across all stored vault packages. |
| | `sync` | `<src> <dst>` | None | Map raw ingestion layers to vector DBs. |
| | `query` | `<vault> <query>` | `--k` | Retrieve context blocks using semantic search. |
| | `sign-capsule`| `<capsule_id>` | `--key` | Generate signature overrides for rotated keys. |
| | `diff` | `<id1> <id2>` | None | Compute difference between two vaults. |
| | `verify-history`| `<capsule_id>` | None | Trace and verify history of signatures. |
| **`keygen`** | `generate` | None | `--out-dir`, `--force` | Generate new cryptographic key pairs. |
| | `show` | `[key_path]` | None | View details of Ed25519 keys. |
| | `rotate` | None | `--key-id`, `--out-dir`, `--set-current` | Cycle active signing credentials. |
| | `current` | None | None | Report active operational key metadata. |
| **`audit`** | `ephemeral` | None | None | Audit the Paradox Lock registry database. |
| | `matrix` | None | None | Validate the blockchain structure of the execution matrix. |
| | `zero-drift` | None | None | Audit overall zero-drift conformance. |
| **`minibuild`**| `run` | `<source_dir> <version>` | None | Compile versioned WORM containers. |
| | `view-tubz` | `<tubz_path>` | None | Show internal configuration layout of `.tubz` target. |
| | `status` | `[version]` | None | Fetch current build pipeline conditions. |
| | `compile-docs`| None | None | Consolidate documentation into sealed capsules. |
| | `engine-start`| None | `--daemon`, `--single-pass` | Spawn the continuous build monitoring loop. |
| **`matrix`** | `diagnostics`| None | None | Run global checks across all local modules. |
| | `dashboard` | None | `--refresh` | Display live interactive Rich dashboard of health metrics. |
| **`worker`** | `pool-scale` | `<direction> <target>` | None | Adjust worker pool targets in local configs. |
| | `introspect` | None | None | Sweep worker clusters for desync errors. |
| | `run` | `[version]` | None | Direct worker target executions. |
| | `spectral` | None | None | Spin up daemon verifying spectral synchronization gaps. |
| | `audit-log` | None | `--tail` | Intercept live logs of worker threads. |
| | `sync-start` | None | `--interval`, `--single-pass` | Run the synchronization engines. |
| **`system`** | `build-pipeline`| None | Options below | Trigger consolidated repository-wide CI execution. |
| **`docs`** | `schedule` | None | None | Setup automated doc indexing pipelines. |
| | `process` | `<src> <dst>` | None | Transform source directories into output builds. |
| | `convert` | None | None | Run bulk DOCX-to-text translators. |

---

## 4. Configuration and Environment Layout

### Local Configuration: `miniconcierge.toml`
Located at the project root or in `./config/miniconcierge.toml`. 

```toml
[worker_pool]
max_workers = 15

[sandbox]
timeout_seconds = 30
allowed_temp_dirs = ["/tmp", "C:/Users/yumja/AppData/Local/Temp"]

[security]
enforce_signatures = true
trusted_public_keys = [".miniconcierge/public.pem"]
```

### Environment Variables
- `MINICONCIERGE_WORKER_KEY`: Overrides signature credentials for worker validation.
- `MINICONCIERGE_API_TOKEN`: Access token for integration gateways.
- `MINICONCIERE_MAX_WORKERS`: Environmental scale-override for worker pools.
- `MINICONCIERE_LOG_LEVEL`: Override for console logging outputs (`DEBUG`, `INFO`, etc.).
- `MINICONCIERE_SANDBOX_TIMEOUT`: Sets execution duration limits.

---

## 5. On-Disk Data Formats and Schemas

### A. WORM Capsule Manifest (`TUB_MANIFEST.json`)
Contained inside every sealed `.tubz` (ZIP format) package.
```json
{
  "version": "1.0.0",
  "geometry_hash": "23a49fbf8d132c324e930129a0bce81deabf2103f1a2380d9c490ff456a23b9d",
  "timestamp": "2026-08-06T12:00:00Z",
  "seal_algorithm": "ed25519-sha256",
  "status": "sealed",
  "signature": "8a32d18fe9bc81e3ad..."
}
```

### B. Forensic Trace Log (`.system_generated/ledgers/run-<id>.json`)
```json
{
  "run_id": "run-30fd5c29",
  "timestamp": "2026-08-06T12:55:01Z",
  "target": "dummy_pack/alpomega_intent.py",
  "status": "COMPLETED",
  "exit_code": 0,
  "duration_sec": 0.45,
  "sandbox_env": {},
  "stdout": "Pipeline trace initialized...\n",
  "stderr": "",
  "integrity_hash": "a490cfd218...",
  "signature": "321bf4e8..."
}
```

### C. Revert Tombstone (`.system_generated/ledgers/<run_id>_REVERT.json`)
```json
{
  "event_type": "TEMPORAL_REVERSION",
  "target_run_id": "run-30fd5c29",
  "original_hash": "a490cfd218...",
  "status": "REVERTED",
  "timestamp": "2026-08-06T12:56:00Z",
  "authorized_by": "rot1"
}
```

### D. Drift Block (`.miniconcierge/hdc_ledger.json`)
Uses a cryptographic block-chain configuration:
```json
[
  {
    "block_index": 0,
    "event_type": "GENESIS",
    "timestamp": "2026-08-06T00:00:00Z",
    "block_hash": "0000000000000000000000000000000000000000000000000000000000000000",
    "metadata": {}
  },
  {
    "block_index": 1,
    "event_type": "STATE_DRIFT",
    "timestamp": "2026-08-06T12:57:32Z",
    "prev_hash": "0000000000000000000000000000000000000000000000000000000000000000",
    "metadata": {
      "path": "temp_file.txt",
      "drift_type": "write",
      "bytes_written": 1024,
      "drift_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    },
    "block_hash": "4392a8fc17bc..."
  }
]
```

---

## 6. Execution & Verification Lifecycle

The platform executes payload actions via two modes:

### 1. Subprocess Sandbox (`execution sandbox`)
- Isolates system calls, redirects stdout and stderr output targets.
- Seals transaction telemetry within the `.system_generated/ledgers/` location.

### 2. Holographic Virtual Machine (HVM Exec Interception)
- Employs runtime interception by hooking into builtins:
```python
# Conceptual redirection logic
def virtual_open(file, mode='r', *args, **kwargs):
    if 'w' in mode or 'a' in mode:
        # Redirect writes to the in-memory Virtual FS
        virtual_fs[file] = VirtualFileStream()
        return virtual_fs[file]
    else:
        if file in virtual_fs:
            return virtual_fs[file]
        return original_open(file, mode, *args, **kwargs)
```
- Logs all redirected inputs and outputs to compile system-drift offsets.

---

## 7. Security Architecture & Threat Model

### Key Rotation & Management
- Ed25519 asymmetric cryptography is utilized to generate signatures.
- Active keys are managed within `.miniconcierge/keys.json`.
- Rotate credentials with: `keygen rotate --key-id <id>`. Previous keys are transferred to the validation list inside `trusted_public_keys` to ensure historic payloads remain valid.

### Compliance Validation Gates
- **C0 (Intake)**: Evaluates raw script contents to flag forbidden keywords (`os.system`, `subprocess`, `DROP TABLE`).
- **C1 (Integrity)**: Inspects structural nodes to guarantee Directed Acyclic Graph (DAG) structures.
- **C2 (Budget)**: Limits the complexity footprint (maximum of 10 nodes).
- **C3 (Execution)**: Evaluates environment parameters before sandbox deployment.
- **C4 (Finalize)**: Ensures WORM sealing matches geometry hashes.

### Threat Categories & Enforcements
- **Spoofing (S)**: Enforced via mandatory Ed25519 signature checks.
- **Tampering (T)**: Manifest geometries protect directories against payload alteration.
- **Elevation of Privilege (E)**: HVM virtual open layers isolate Python commands.

---

## 8. Verification and Test Framework

### Tests Location & Organization
All tests reside in [`tests/`](file:///c:/Users/yumja/miniConcierge-cli/tests) and use **pytest**.
- **[`conftest.py`](file:///c:/Users/yumja/miniConcierge-cli/tests/conftest.py)**: Configures isolated temporary directories to prevent local developer setups from impacting execution variables.
- **[`test_civ_engine.py`](file:///c:/Users/yumja/miniConcierge-cli/tests/test_civ_engine.py)**: Assesses gate validations (C0-C4) and intent parse flows.
- **[`test_matrix_engine.py`](file:///c:/Users/yumja/miniConcierge-cli/tests/test_matrix_engine.py)**: Assesses system diagnostic checks and desynchronization sweep components.
- **[`test_worker_engine.py`](file:///c:/Users/yumja/miniConcierge-cli/tests/test_worker_engine.py)**: Tests scaling limits and reports desync conditions.

Run checks via:
```bash
python -m pytest tests/ -v
```

---

## 9. Diagnostics and Maintenance

### Diagnostic Indicators (`matrix diagnostics`)
Scans modules to check:
1. **Ledger Integrity**: Recomputes block hashes from block zero to tip.
2. **Spectral Desynchronization**: Ensures that all records in the ledger have matching `REVERT` histories, matching active pools.
3. **Sandbox Probes**: Deploys a mock payload to ensure filesystem overrides execute within expected execution times.

### Resolving Spectral Gaps
A **Spectral Gap** is flagged if:
- A run exists in the transaction record but is missing validation tags.
- An HVM execution event is missing.
- Revert files mismatch existing hashes.

Resolve anomalies with:
```bash
python -m cli.main worker introspect
python -m cli.main ledger verify
```
This forces synchronization and verifies block references across the grid.
