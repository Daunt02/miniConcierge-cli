# miniConcierge CLI Reference

The **miniConcierge** suite provides two powerful command-line interfaces for managing prompt vaults, orchestrating deterministic executions, auditing system states, and formally verifying tasks. This document covers the full CLI set, making it easy to inject miniConcierge features deeply into any project.

> [!NOTE]
> Ensure you have the `miniConcierge` binaries in your path (`miniConcierge.cmd` for Python Orchestration and `miniConcierge.bat` for JS Deterministic Execution) before using these commands.

---

## 1. Deterministic Execution CLI (Node.js)

The Node.js CLI focuses on planning, sealing, and replaying task dependency DAGs with strict cryptographic guarantees.

### `lint`
Validates structural ceilings and portal configurations.
```bash
miniConcierge lint <portal-name>
```

### `compile`
Plans task dependency paths and builds plan DAG graphs from objectives.
```bash
miniConcierge compile <objective> [constraints] [--portal <portal-name>]
```

### `seal`
Seals intent, plan, and trace logs into a cryptographically signed capsule.
```bash
miniConcierge seal <plan-file> [options]

# Options:
#   --key <key-path>           Path to Ed25519 private key file
#   --receipts <receipts-path> Path to receipt ledger file
#   --evidence <evidence-path> Path to evidence ledger file
#   --signer <signer-id>       Signer identifier
```

### `replay`
Re-executes plan parameters to verify drift limits via Forensic Replay Engine. Checks original hashes and signature validity.
```bash
miniConcierge replay <capsule-file> [--key <public-key-path>]
```

---

## 2. Orchestration & Subsystem CLI (Python / Typer)

The Python-based Typer CLI orchestrates background workers, vault management, deterministic build pipelines, formal verification (CIV), and ALPOmega orchestration.

### Global System Commands
- `miniConcierge init` - Initializes the local prompt vault, miniHDC vault, and script environments.
- `miniConcierge status` - Shows the current system commit and the latest operational logs.
- `miniConcierge health` - Runs system health diagnostics and generates reports.
- `miniConcierge intake-v2 <src> <pack>` - Runs the full end-to-end Intake V2 pipeline with ΩΣ-CIV Formal Verification.
- `miniConcierge tag [version]` - Creates a semantic tag and SHA manifest.
- `miniConcierge list-tags` - Lists system Git tags.

---

### Namespace: `vault`
Manage the prompt vault, ChromaDB vectors, and compliance capsules.

| Command | Arguments | Description |
|---|---|---|
| `list` | | List prompt packs in the vault. |
| `export` | `<version> <destination>` | Export a specific pack to a target folder. |
| `build` | | Trigger the miniHDC vault build pipeline. |
| `view` | | Open the secure vault visualizer in the default browser. |
| `validate` | | Validate vault capsules against manifests. |
| `sync` | `<src> <dst>` | Build the ChromaDB vector vault from ingestion matrices. |
| `query` | `<vault> <query> [--k K]` | Query the vector vault for top K results. |
| `sign-capsule` | `<capsule_id>` | Re-sign a C4 capsule (supports key-rotation). |
| `diff` | `<id1> <id2>` | Compute semantic & hash diff between two capsules. |

---

### Namespace: `pack`
Manage prompt packs (hashing, running, and publishing).

| Command | Arguments | Description |
|---|---|---|
| `hash` | `[version]` | Compute directory hash and update version manifest. |
| `verify` | `[version]` | Verify computed hash against the stored manifest hash. |
| `run` | `[version]` | Process the given prompt pack. |
| `publish` | `[version]` | Full pipeline: Hash, commit, tag, run, and archive pack to vault. |
| `publish-all` | | Run the publish pipeline for all prompt packs in `prompt_packs/`. |
| `template-create` | `<name>` | Scaffold a prompt-pack template repository. |
| `template-publish` | `<name>` | Publish a user-created template to the Marketplace. |
| `ci-pipeline-init` | | Scaffold GitHub/GitLab CI pipelines for automatic pack verification. |

---

### Namespace: `execution`
ALPOmega Execution Node management.

| Command | Arguments | Description |
|---|---|---|
| `oracle-start` | `[--interval] [--single-pass]` | Start Pipeline 010: Temporal Execution Oracle daemon. |
| `crawl` | `--url <url>` | Run Predictive Extraction Engine and vector ingestion. |
| `run` | `[intent] [--use-cache] ...` | Route an execution intent through Omni-Dimensional Matrix or ALPOmega. |
| `store-cache` | `[intent] [--vault-dir]` | Store a semantic intent cache in the matrix. |
| `sandbox` | `<intent>` | Run an ALPOmega DAG inside an isolated, network-blocked sandbox. |
| `audit-trail` | `<run_id>` | Export a sealed forensic trace of sandbox memory and state. |
| `rewind` | `<target_run_id>` | Phase 9: Synthesize an AST to deterministically rebuild/rewind system state. |
| `pipeline-run` | `<ast_file>` | Trans-compile and dispatch an ALPOmega AST to the Replication Grid. |

---

### Namespace: `civ`
ΩΣ-CIV Formal Verifier Layer commands.

| Command | Arguments | Description |
|---|---|---|
| `verify` | `<target_run_id>` | Run Phase 4 mathematical and deontic validation on an execution trace. |
| `audit-export` | `<target_run_id>` | Export a cryptographically signed compliance JSON receipt. |

---

### Namespace: `minibuild`
Manage the deterministic miniBuild pipeline compilation and TUBz execution.

| Command | Arguments | Description |
|---|---|---|
| `run` | `[version]` | Compile a miniBuild pipeline and produce a sealed capsule. |
| `status` | `[version]` | Check sealed miniBuild capsule signatures and steps. |
| `compile-docs` | | Compile repository documentation into capsules. |
| `view-tubz` | `<version>` | Output a detailed terminal JSON dump of a TUBz capsule. |
| `engine-start` | `[--daemon] [--single-pass]` | Start the Continuous Build Engine. |

---

### Namespace: `audit`
Manage system audits, paradox locks, and ledgers.

| Command | Arguments | Description |
|---|---|---|
| `ephemeral` | | Pipeline 011: Validate Ephemeral Validation Ledger (Paradox Locks). |
| `matrix` | | Pipeline 012: Validate Immutable Execution Matrix. |
| `zero-drift` | | Check all new capsules for zero-drift compliance (vector distance/hash chain). |

---

### Namespace: `worker`
Background worker and distributed pooling commands.

| Command | Arguments | Description |
|---|---|---|
| `introspect` | | Run the Distributed Introspection Cycle across the grid. |
| `run` | `[version]` | Process a worker payload by version. |
| `spectral` | | Run the Spectral Gap analysis daemon. |
| `pool-scale` | `<direction> <target>` | Dynamically scale backend worker pool (up/down). |
| `audit-log` | `[--tail]` | Introspect worker daemons and retrieve live operational logs. |
| `sync-start` | `[--interval] [--single-pass]` | Start the Omni-Dimensional Synchronization Swarm to unify metrics. |

---

### Namespace: `system`
Global system orchestrators.

| Command | Arguments | Description |
|---|---|---|
| `build-pipeline` | `[options]` | Run repository-wide build pipeline (backend, frontend, AIStudio, minibuild). Options: `--no-backend`, `--no-frontend`, `--no-minibuild`, `--minibuild-all`. |

---

### Namespace: `docs`
Documentation automation operations.

| Command | Arguments | Description |
|---|---|---|
| `schedule` | | Schedule Docs processing every 30 minutes in System Agent Scheduler. |
| `process` | `<src> <dst>` | Process documentation folder. |
| `convert` | | Convert DOCX to TXT formats. |

---

> [!TIP]
> Use `<command> --help` for any of the Typer-based Python commands to explore specific flag arguments and extended descriptions.
