# miniConcierge Command-Line Interface (CLI): Canonical Command Reference & Operational Manual

## 1. Introduction

The **miniConcierge CLI** is the primary administrative tool for managing, sealing, and verifying deterministic execution pipelines. It is designed to act as a secure gatekeeper, enabling systems engineers, compliance leads, and automated CI/CD runners to interact with the **Content-Addressed Vault** without relying on a graphical user interface.

Every tool invocation parses, verifies, and outputs strict schemas, maintaining the **five checkpoints (C0 through C4)**. This manual provides detailed explanations, production-grade reference implementations, standard configurations, and automation scripts to run the CLI across diverse enterprise infrastructures.

---

## 2. Command Architecture & Global Configurations

The CLI expects a centralized config layout stored in the project workspace as `miniConcierge.json`. Below is the complete configuration schema for the runtime environment.

### 2.1 The Global Configuration Schema (`miniConcierge.json`)
```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "GlobalCliConfig",
  "type": "object",
  "required": ["vault_root", "schema_root", "default_portal", "compliance_profile", "sentinel"],
  "properties": {
    "vault_root": { "type": "string", "default": "./vault/" },
    "schema_root": { "type": "string", "default": "./schemas/" },
    "default_portal": { "type": "string", "default": "miniConcierge v2.35 ChatOnly + ToolsAllowed" },
    "compliance_profile": {
      "type": "object",
      "required": ["risk_threshold", "block_unnotarized_adapters", "max_cost_warning_usd"],
      "properties": {
        "risk_threshold": { "type": "string", "enum": ["Low", "Moderate", "High"] },
        "block_unnotarized_adapters": { "type": "boolean", "default": true },
        "max_cost_warning_usd": { "type": "number", "minimum": 0.0 }
      }
    },
    "sentinel": {
      "type": "object",
      "required": ["quorum_member_count", "required_signature_algorithm"],
      "properties": {
        "quorum_member_count": { "type": "integer", "minimum": 1 },
        "required_signature_algorithm": { "type": "string", "default": "Ed25519" }
      }
    }
  }
}
```

---

## 3. Rigorous CLI Reference Code: `miniConcierge.js` & Monorepo Package

The miniConcierge CLI is implemented as a production-grade TypeScript package located at `packages/cli` in the monorepo. It leverages AJV schema validations, robust cryptographic Ed25519 signing from the Node `crypto` library, structured logs mapping to `stderr` via `pino`, and transactional file locking via `proper-lockfile` to ensure safe concurrent operations.

### 3.1 The TypeScript Package Architecture

The CLI is split into key functional modules to support testability, performance, and compliance:
- **`logger.ts`**: Implements JSON-structured logging via `pino` to `stderr`, keeping standard stdout outputs clean for machine parsing.
- **`hash.ts`**: Uses `json-stable-stringify` and custom rules to implement deterministic canonical JSON serializations (RFC 8785 compliant).
- **`config.ts`**: Automatically loads `miniConcierge.json` configurations and validates them using `ajv` schemas.
- **`signature.ts`**: Handles Ed25519 cryptographic signatures and key verification using Node's native `crypto` module.
- **`ledger.ts`**: Provides file-locked transaction append operations and Merkle tree root computations.
- **`commands/`**: Contains sub-commands (`lint.ts`, `compile.ts`, `seal.ts`, `replay.ts`) exported as pure async functions.

### 3.2 Standard CLI Wrapper Code (`scripts/miniConcierge.js`)

Existing scripts and automated runbooks invoke the CLI via `node scripts/miniConcierge.js`. Below is the wrapper script routing all parameters to the compiled TypeScript output:

```javascript
#!/usr/bin/env node

/**
 * miniConcierge CLI - Deterministic Execution Control
 * Reference wrapper for the compiled TypeScript CLI implementation.
 */
const path = require('path');

// Execute compiled CLI package
require(path.join(__dirname, '..', 'packages', 'cli', 'dist', 'cli.js'));
```

---

## 4. Subcommand In-Depth Operational Specifications

Every command operates inside a closed cryptographic state. Below are the precise processing steps and options for each CLI method.

### 4.1 Linter Pipeline (`miniConcierge lint`)
Before any natural language request reaches the model, the linter must compile the **Portal Security Contract**. This ensures that even if an LLM is compromised by a prompt injection attack, the underlying runtime will ignore commands requesting unauthorized resources.

#### Input Contract Arguments
The portal configuration string follows a hardware-like capability specification structure:
`miniConcierge v<version> <Flag1> + <Flag2> + ...`

Supported structural flags include:
- `ChatOnly` — Hard-locks execution to textual outputs. Real system adapter interactions are bypassed and simulated.
- `WebAllowed` — Instantiates network socket bindings inside adapters, allowing external fetches.
- `ToolsAllowed` — Permits read/write/transact executions inside local system scopes.
- `ScrapeAllowed` — Specifically allows automated content harvesting and text parsing.

---

### 4.2 Compiler Pipeline (`miniConcierge compile`)
Translates intent declarations into Directed Acyclic Graphs. The compiler validates Checkpoints C0 through C2.

```
                  +-----------------------------------+
                  |  Input Intent & Constraint Rules  |
                  +-----------------------------------+
                                    |
                                    v
                  +-----------------------------------+
                  |  Checkpoint C0: Schema Checking   |
                  +-----------------------------------+
                                    |
                                    v
                  +-----------------------------------+
                  |  Checkpoint C1: Dependency Graph  |
                  +-----------------------------------+
                                    |
                                    v
                  +-----------------------------------+
                  |  Checkpoint C2: Cost Allocations  |
                  +-----------------------------------+
                                    |
                                    v
                  +-----------------------------------+
                  |   Emitted PlanGraph JSON File     |
                  +-----------------------------------+
```

---

### 4.3 Sealer Pipeline (`miniConcierge seal`)
During long-running processes (agile operations spanning multiple hours), it is critical to seal intermediates. The `seal` command reads execution progress, canonicalizes all inputs, and commits them.

#### Merkle Sealing Mathematics
Let $H(x)$ be the SHA-256 hash of document $x$. The sealed capsule hash $H_{\text{capsule}}$ is evaluated as:
$$H_{\text{capsule}} = H\Big( H(\text{IntakeV2}) \mathbin{\Vert} H(\text{PlanGraph}) \mathbin{\Vert} H(\text{ReceiptLedger}) \mathbin{\Vert} H(\text{EvidenceLedger}) \Big)$$

This ensures that any modification to a single node within the receipt ledger instantly alters $H_{\text{capsule}}$, rendering the entire capsule invalid.

---

## 5. Enterprise Automation Configurations

To execute nightly audits, systems administrators set up scheduled automation scripts.

### 5.1 Bash Nightly Verification Script (`verify_ledger.sh`)
```bash
#!/usr/bin/env bash

set -euo pipefail

VAULT_DIR="./vault/capsules"
DRIFT_LOG="./logs/audit_drift_report.log"

mkdir -p "$(dirname "$DRIFT_LOG")"

echo "🚀 Starting scheduled miniConcierge forensic ledger audit..."
date -u

if [ ! -d "$VAULT_DIR" ]; then
  echo "❌ Error: Vault directory does not exist: $VAULT_DIR"
  exit 1
fi

drift_detected=0

for capsule_dir in "$VAULT_DIR"/*; do
  if [ -d "$capsule_dir" ]; then
    capsule_file="$capsule_dir/capsule.json"
    if [ -f "$capsule_file" ]; then
      echo "Auditing Capsule: $(basename "$capsule_dir")..."
      if ! node scripts/miniConcierge.js replay "$capsule_file" >> "$DRIFT_LOG" 2>&1; then
        echo "🔴 ALARM: Cryptographic drift detected in $(basename "$capsule_dir")!"
        drift_detected=1
      fi
    fi
  fi
done

if [ "$drift_detected" -eq 1 ]; then
  echo "❌ Audit Failed: Mismatched Merkle chains discovered. Review $DRIFT_LOG."
  exit 2
else
  echo "🟢 Verification Success: All ledger chains verified with zero drift."
  exit 0
fi
```

---

### 5.2 Windows PowerShell Automation Script (`verify_ledger.ps1`)
```powershell
# scheduled_forensic_audit.ps1
# Runs forensic checkups on Windows systems.

$VaultDir = ".\vault\capsules"
$LogPath = ".\logs\powershell_drift_audit.log"

New-Item -ItemType Directory -Force -Path (Split-Path $LogPath -Parent) | Out-Null

Write-Host "🚀 Launching scheduled miniConcierge Merkle lineage audit..." -ForegroundColor Cyan
Get-Date -Format u

if (-not (Test-Path $VaultDir)) {
    Write-Error "❌ Error: Vault directory not found at $VaultDir"
    Exit 1
}

$DriftFound = $false

Get-ChildItem -Path $VaultDir -Directory | ForEach-Object {
    $CapsuleFile = Join-Path $_.FullName "capsule.json"
    if (Test-Path $CapsuleFile) {
        Write-Host "Auditing Capsule: $($_.Name)..." -ForegroundColor Yellow
        
        # Invoke CLI replay
        & node scripts/miniConcierge.js replay $CapsuleFile | Out-File -FilePath $LogPath -Append -Encoding utf8
        
        if ($LASTEXITCODE -ne 0) {
            Write-Host "🔴 ALARM: Hash drift detected inside Capsule $($_.Name)!" -ForegroundColor Red
            $DriftFound = $true
        }
    }
}

if ($DriftFound) {
    Write-Host "❌ Verification Failure: Ledger drift detected. Consult $LogPath." -ForegroundColor Red
    Exit 2
} else {
    Write-Host "🟢 Verification Success: All hashes match Merkle roots perfectly." -ForegroundColor Green
    Exit 0
}
```

---

## 6. Exit Codes Reference Table

The miniConcierge CLI operates with strict exit codes, enabling automated systems (such as GitHub Actions or Jenkins pipelines) to halt deployments when compliance boundaries are violated.

| Code | Label | Cause / Remediation |
|---|---|---|
| **`0`** | **NOMINAL** | Successful verification. All structural schemas and cryptographic signatures passed without drift. |
| **`1`** | **GOVERNANCE_FAULT** | Parsing or checkpoint validation failed. Check if portal name matches regex, input formats are valid, or maximum budget is exceeded. |
| **`2`** | **INTEGRITY_DRIFT** | Merkle root mismatch during replay. A file in the Content-Addressed Vault has been modified or corrupted. |
| **`3`** | **SIGNATURE_MISMATCH** | At least one Ed25519 cryptographic signature fails verification. |
| **`4`** | **FILE_IO_ERROR** | Unable to read or write plans, capsules, keys, or configurations due to permissions or missing files. |
| **`5`** | **CONFIG_ERROR** | The global configuration file `miniConcierge.json` is missing or fails schema validation. |
| **`127`** | **COMMAND_NOT_FOUND** | Specified subcommand is invalid or missing. Run `node scripts/miniConcierge.js --help`. |
| **`128`** | **SYSTEM_ERROR** | Fallback for uncaught exceptions or system-level issues. |
