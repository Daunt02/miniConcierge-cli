# miniConcierge CLI — Overview

This document describes the unified `miniConcierge` command-line interface (CLI) used to manage sandboxed execution, cryptographic auditing, zero-drift verification, build/packaging, and system diagnostic operations.

## Entrypoint

The CLI is the `miniConcierge` console script, installed from the repo root:

```bash
pip install -e .
miniConcierge [OPTIONS] COMMAND [ARGS]...
```

The script entry point is `mini_concierge.cli_main:app` (`src/mini_concierge/cli_main.py`, re-exporting the Typer app from `src/mini_concierge/cli/main.py`). Without installing, run it from the repo root as `PYTHONPATH=src python -m mini_concierge.cli_main ...`.

For general help and details on functional command groupings, run:

```bash
miniConcierge --help
```

---

## Command Categories

The CLI suite organizes all 27 namespaces into 6 functional categories:

### 1. ⚡ Core Sandbox & Execution
Manage holographic sandbox execution and worker lifecycle.
- **`run`**: Holographic Virtual Machine (HVM) Sandbox Execution.
- **`execution`**: isolated sandbox command execution and temporal forensics.
- **`worker`**: distributed worker pooling and grid introspection.

### 2. 🛡️ Audit & Verification
Ensure zero-drift execution, formal verifications, and compliance.
- **`ledger`**: cryptographic hash chains and temporal rewind tombstones.
- **`audit`**: zero-drift guarantees and matrix execution consistency.
- **`civ`**: formal verifications (ΩΣ-CIV) and compliance report exports.

### 3. 🔒 Configuration & Security
Cryptographic keys and secure vault indexing.
- **`vault`**: miniHDC secure vault management, queries, vector sync, and diffs.
- **`keygen`**: Ed25519 worker key rotations and lifecycle.

### 4. 📦 Build & Package
Scaffold, compile, and seal prompt packs.
- **`pack`**: scaffolds, hashes, extracts, and verifies prompt packs.
- **`minibuild`**: continuous build engine for immutable `.tubz` matrices.
- **`dag`**: builds and cryptographically seals plan DAGs.

### 5. ⚙️ System & Utilities
Diagnostic reporting and background automation.
- **`docs`**: processes docs and schedules conversions.
- **`system`**: handles repository-wide continuous integration pipelines.
- **`matrix`**: system diagnostic metrics and terminal health dashboards.
- **`hdc`**: capacity bounds and raw hypervector operations.
- **`slm`**: local semantic encoder/adapter operations.
- **`minitest`**: integration test runner and WORM sealing verify.

### 6. 🧩 Extended Namespaces
Registered namespaces not grouped above (run `miniConcierge <namespace> --help` for details; descriptions from the registered help strings).
- **`sentinel`**: SENTINEL Telemetry Engine & Live Watch Inspector.
- **`portal`**: interactive Portal builder and naming configuration wizard.
- **`dossier`**: high-resolution dossiers, interactive/non-interactive updates.
- **`cab`**: CabDriver routing, education, portal boundary and MiniSLM help.
- **`tubz`**: CabDriver binary TUBz asset management.
- **`forge`**: artifact builder + deliverable compiler.
- **`intake-v2`**: canonical contract validation, hashing, inspection.
- **`mission`**: durable mission runs over the S1 governed lifecycle.
- **`revenue`**: revenue acquisition corridor: opportunity → mission → receipt.
- **`tokens`**: SENTINEL token metric machine: budget, usage ledger, governance, receipts.

---

## Quickstart

1. **Check System Diagnostics:**
   ```bash
   miniConcierge matrix diagnostics
   ```

2. **Scaffold a new Prompt Pack:**
   ```bash
   miniConcierge pack template-create my-pack
   ```

3. **Verify Zero-Drift Compliance:**
   ```bash
   miniConcierge audit zero-drift
   ```

## Support & Troubleshooting

- See `CLI_REFERENCE.md` for a full command and options dictionary.
- If you notice unexpected failures, verify you have generated Ed25519 keys with `miniConcierge keygen generate`.
