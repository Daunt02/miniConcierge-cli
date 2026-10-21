# miniConcierge CLI Reference

The `miniConcierge` command-line interface provides a structured set of command namespaces to execute sandboxed environments, perform cryptographic auditing, manage secure local vaults, build package matrices, and run diagnostics.

## Global Usage

```bash
python -m cli.main [OPTIONS] COMMAND [ARGS]...
```

### Global Options

These options must be specified before the subcommand namespace.

| Option | Type / Value | Description |
|---|---|---|
| `--verbose / -v` | FLAG | Enable verbose logging context. |
| `--config / -c <path>` | PATH | Path to `miniconcierge.toml` overrides. |
| `--log-level <level>` | DEBUG, INFO, WARNING, ERROR, CRITICAL | Set structured logging verbosity. (Default: INFO) |
| `--log-file <path>` | PATH | Write structured JSON logs to this file path. |
| `--no-color` | FLAG | Disable Rich color output formatting. |
| `--format <fmt>` | rich, json, yaml, plain | Output encoding format. (Default: rich) |

---

## 1. ⚡ Core Sandbox & Execution

Manage sandboxed script executions, VM states, and distributed concurrency pools.

### Namespace: `run`
* **`python -m cli.main run execute <tubz_path> [--entrypoint <file>]`**
  Executes a sealed `.tubz` package execution matrix inside the Holographic Virtual Machine (HVM) Sandbox.

### Namespace: `execution`
* **`python -m cli.main execution sandbox <script> [--timeout <seconds>]`**
  Runs a targeted script in a sandboxed process with constrained system capabilities.
* **`python -m cli.main execution audit-trail <run_id>`**
  Retrieves the recorded forensic audit trace of a given run execution.

### Namespace: `worker`
* **`python -m cli.main worker pool-scale <up|down> <target_size>`**
  Scales the concurrency worker pool up or down.
* **`python -m cli.main worker introspect`**
  Trigger grid-wide spectral introspection metrics across workers.
* **`python -m cli.main worker run [version]`**
  Executes the active payload for the given worker execution version.
* **`python -m cli.main worker spectral`**
  Launches the continuous spectral analysis daemon.
* **`python -m cli.main worker audit-log [--tail <lines>]`**
  Tails the internal daemon events and logs.

---

## 2. 🛡️ Audit & Verification

Ensure compliance mappings, zero-drift verification, and ledger validation.

### Namespace: `ledger`
* **`python -m cli.main ledger log`**
  Displays the chronological history of the HVM execution state ledger.
* **`python -m cli.main ledger verify`**
  Performs hash-chain signature verification on the active event ledger.
* **`python -m cli.main ledger rewind <run_id>`**
  Inserts a tombstone record to temporal rewind a run execution context.
* **`python -m cli.main ledger status`**
  Reports summary status of current ledgers and temporal states.

### Namespace: `audit`
* **`python -m cli.main audit zero-drift`**
  Guarantees zero modifications to vault/WORM capsules by comparing active execution matrices.
* **`python -m cli.main audit matrix`**
  Validates the integrity chain signatures of output matrices.
* **`python -m cli.main audit ephemeral`**
  Validates paradox locks on the ephemeral runtime state ledger.

### Namespace: `civ`
* **`python -m cli.main civ chat "<intent>"`**
  Processes input intent and converts it into a valid, signed DIGESTCAPSULE.
* **`python -m cli.main civ verify <run_id>`**
  Runs mathematical verifications to check deontic compliance.
* **`python -m cli.main civ audit-export <run_id>`**
  Exports signed verification logs to audit JSON formats.

---

## 3. 🔒 Configuration & Security

Establish cryptography configurations and manage vector databases.

### Namespace: `vault`
* **`python -m cli.main vault list`**
  Lists all stored capsules and package versions in the secure vault.
* **`python -m cli.main vault export <version> <dest_dir>`**
  Extracts an archived vault package into a local directory.
* **`python -m cli.main vault build`**
  Triggers the index sequence and updates vault metadata.
* **`python -m cli.main vault query <db_path> "<query>"`**
  Queries the ChromaDB vector vault for semantic matches.
* **`python -m cli.main vault diff <id1> <id2>`**
  Compares geometric/semantic drift between two execution capsules.

### Namespace: `keygen`
* **`python -m cli.main keygen generate [--out-dir <dir>]`**
  Generates a new Ed25519 keypair for local signature signing.
* **`python -m cli.main keygen rotate --key-id <id>`**
  Rotates keys and updates references.
* **`python -m cli.main keygen current`**
  Displays pathing and hash info for the active signing key.

---

## 4. 📦 Build & Package

Scaffold prompt templates, compile plan execution matrices, and seal capsules.

### Namespace: `pack`
* **`python -m cli.main pack template-create <name>`**
  Scaffolds a new local template folder.
* **`python -m cli.main pack publish <source_dir> <output_tubz> --version <semver>`**
  Seals a payload into an immutable WORM capsule.
* **`python -m cli.main pack extract <tubz_path> <dest_dir>`**
  Extracts a `.tubz` payload after verifying cryptographic signatures.

### Namespace: `minibuild`
* **`python -m cli.main minibuild run <source_dir> <version>`**
  Compiles a prompt pack directory into an immutable `.tubz` artifact.
* **`python -m cli.main minibuild engine-start [--daemon]`**
  Starts the background change-monitor daemon (records Python source-change
  events and heartbeats; it does not execute builds).

### Namespace: `dag`
* **`python -m cli.main dag compile "<intent>"`**
  Normalizes natural language intent into an acyclic plan DAG.
* **`python -m cli.main dag seal <plan_file> --key <key_path> --out <out_file>`**
  Signs and seals a DAG plan file into a valid execution capsule.
* **`python -m cli.main dag replay <capsule_file>`**
  Executes a sealed capsule to verify deterministic replay capability.

---

## 5. ⚙️ System & Utilities

Automation pipelines, diagnostics, and documentation helpers.

### Namespace: `system`
* **`python -m cli.main system build-pipeline`**
  Executes the global multi-service build pipeline.

### Namespace: `matrix`
* **`python -m cli.main matrix diagnostics`**
  Gathers and logs system integrity diagnostic reports.
* **`python -m cli.main matrix dashboard`**
  Launches a live terminal dashboard displaying system concurrency and ledger height.

### Namespace: `docs`
* **`python -m cli.main docs convert`**
  Converts documents inside the repository from DOCX to TXT formats.
* **`python -m cli.main docs process <src> <dst>`**
  Builds, processes, and formats output documentation.

### Namespace: `minitest`
* **`python -m cli.main minitest run`**
  Executes all pipeline integration tests and outputs signed test reports.
