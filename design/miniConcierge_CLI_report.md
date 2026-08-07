# miniConcierge CLI Command Surface & miniBuild Report

This report documents the command surface of the unified `miniConcierge` command-line interface (CLI) tool (`scripts/mini_concierge_cli.py`) and lists all subcommand namespaces and commands available in the ecosystem.

---

## 1. Subcommand Namespaces Overview

The `miniConcierge` CLI uses Typer and Rich to group commands into isolated, logical sub-applications:

| Namespace | Sub-App Variable | Purpose |
| :--- | :--- | :--- |
| **(Root)** | `app` | Setup operations, tags listing, and overall workspace status. |
| **`vault`** | `vault_app` | Managing capsules and archival exports in `prompt_vault`. |
| **`pack`** | `pack_app` | Generating manifests, executing versions, and publishing packs. |
| **`minibuild`** | `minibuild_app` | Deterministic pipeline compilation, hypervectors, and C4 seals. |
| **`docs`** | `docs_app` | Document parsing, text conversions, and scheduling loops. |
| **`worker`** | `worker_app` | Launching background process runners and monitoring spectral gaps. |
| **`ledger`** | `ledger_app` | running and verifying cryptographic transactions. |
| **`alpomega`** | `alpo_app` | Registering ALPOmega runtime schedules and runs. |
| **`reports`** | `reports_app` | Compiling digests and generating TUbs reports. |
| **`system`** | `system_app` | System-wide rollouts, upgrade DAGs, and Gemma 3 runs. |

---

## 2. Command Cheat Sheet

### Root Level
* **`init`**: Initialize repositories folders and commits.
  ```powershell
  python scripts/mini_concierge_cli.py init
  ```
* **`status`**: Inspect latest commits and logs.
  ```powershell
  python scripts/mini_concierge_cli.py status
  ```
* **`health`**: Generate health reports.
  ```powershell
  python scripts/mini_concierge_cli.py health
  ```
* **`tag <version>`**: Tag versioned assets in Git.
  ```powershell
  python scripts/mini_concierge_cli.py tag v1.0.10
  ```

---

### Namespace: `vault`
* **`list`**: List archived prompt packs.
  ```powershell
  python scripts/mini_concierge_cli.py vault list
  ```
* **`export <version> <dest>`**: Copy capsules to target folder.
  ```powershell
  python scripts/mini_concierge_cli.py vault export v1.0.10 C:\Backup
  ```
* **`build`**: Rebuild and validate miniHDC capsules.
  ```powershell
  python scripts/mini_concierge_cli.py vault build
  ```
* **`view`**: Launch relationship graphs in default browser.
  ```powershell
  python scripts/mini_concierge_cli.py vault view
  ```

---

### Namespace: `pack`
* **`hash <version>`**: Calculate and manifest pack directories.
  ```powershell
  python scripts/mini_concierge_cli.py pack hash v1.0.10
  ```
* **`verify <version>`**: Confirm directory matches manifest hashes.
  ```powershell
  python scripts/mini_concierge_cli.py pack verify v1.0.10
  ```
* **`run <version>`**: Execute mock LLM scans.
  ```powershell
  python scripts/mini_concierge_cli.py pack run v1.0.10
  ```
* **`publish <version>`**: Full publish pipeline.
  ```powershell
  python scripts/mini_concierge_cli.py pack publish v1.0.10
  ```

---

### Namespace: `minibuild` (New)
* **`run <version>`**: Runs the deterministic miniBuild pipeline for the specified version.
  ```powershell
  python scripts/mini_concierge_cli.py minibuild run v1.0.10
  ```
  * *Parameters*: `version` (required)
  * *Output*: Compiles prompts topologically, processes hyperdimensional sliding windows, runs interpreter, seals signed capsule at `results/<version>/minibuild_capsules.json`.
* **`status <version>`**: Displays the signature and seal details of compiled capsules.
  ```powershell
  python scripts/mini_concierge_cli.py minibuild status v1.0.10
  ```
  * *Output*: Prints status, timestamp, node steps size, and Blake3/SHA256 signature chain root.

---

## 3. miniBuild Pipeline Integration Log

All successful executions of the `minibuild run` pipeline append transaction receipts to `miniHDC_vault/ledger.json` using a backward-hash chain to guarantee tamper-resistance.

```
+-----------------------------------------------------------+
| WORM Receipt                                              |
+-----------------------------------------------------------+
| - timestamp: "2026-06-08T23:48:19.943174Z"                |
| - tag: "MINIBUILD_SEALED_v1.0.10"                         |
| - hash: "38a66dd7c880cc05d04833572b7317cf255bb8f0d1e93..."|
| - details: "Deterministic miniBuild pipeline run sealed. |
|            Total nodes: 10, Total tokens: 4500."          |
| - prevEntryHash: "9032ab8cd12a9efb88219abfce..."         |
+-----------------------------------------------------------+
```
