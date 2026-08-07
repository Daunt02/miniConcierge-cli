# miniConcierge CLI Reference

This document provides a canonical command taxonomy for the miniConcierge CLI.

## Global Options
* `--verbose, -v`: Enable verbose output (DEBUG level).
* `--config, -c`: Path to a TOML configuration file (default: `./miniconcierge.toml`).

## Command Groups
### `vault`
Manage secure vault storage and credentials.
* `build`: Build the vault from local secrets.
* `view`: View contents of the vault.

### `pack`
Manage prompt packs.
* `hash`: Compute Blake3/SHA-256 hash.
* `publish`: Publish a prompt pack after validation.

### `worker`
Manage background workers.
* `scale`: Scale the worker pool to a specific count.

### `system`
System maintenance commands.
* `health`: Run a comprehensive health check.

### `ui`
UI synchronization commands.
* `sync`: Sync state to the web UI.

### `audit`
Auditing and compliance reports.
* `run`: Run compliance checks (FSIS, EDFT, FLRT).
