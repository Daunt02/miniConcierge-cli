# miniConcierge CLI — Overview

This document describes the unified `miniConcierge` command-line interface (CLI) used to manage sandboxed execution, cryptographic auditing, zero-drift verification, build/packaging, and system diagnostic operations.

## Entrypoint

The primary CLI entrypoint is `cli/main.py`. You can execute it via:

```bash
python -m cli.main [OPTIONS] COMMAND [ARGS]...
```

For general help and details on functional command groupings, run:

```bash
python -m cli.main --help
```

---

## Command Categories

The CLI suite organizes all 17 namespaces into 5 functional categories:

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

---

## Quickstart

1. **Check System Diagnostics:**
   ```bash
   python -m cli.main matrix diagnostics
   ```

2. **Scaffold a new Prompt Pack:**
   ```bash
   python -m cli.main pack template-create my-pack
   ```

3. **Verify Zero-Drift Compliance:**
   ```bash
   python -m cli.main audit zero-drift
   ```

## Support & Troubleshooting

- See `CLI_REFERENCE.md` for a full command and options dictionary.
- If you notice unexpected failures, verify you have generated Ed25519 keys with `python -m cli.main keygen generate`.
