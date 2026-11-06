# Getting Started with miniConcierge CLI v3.0

Welcome to miniConcierge CLI v3.0. This release transitions the monorepo into a production-ready, deterministic, and cryptographically auditable system.

---

## 1. Core Architecture Overview

The system is designed around the following security and validation pillars:
- **TPM Sealed Data Encryption Key (DEK):** Protects local credentials using TPM wrapping with a secure software fallback.
- **C0–C4 Deontic Compliance Gates:** Ensures all executed plans satisfy structural, permissions, resource, and execution invariants.
- **Abstract Execution Machine (AEM):** Reduces expressions under deterministic step semantics with parallel sorting and seed extraction.
- **Merkle Ledger:** Backs the append-only block chain ledger with binary Merkle Trees for cryptographically verifiable inclusion proofs.

---

## 2. Setting Up the Cryptographic Vault (TPM)

These commands use the `miniConcierge` console script — install it once from the repo root with `pip install -e .`.

Initialize a new local credentials vault with automated TPM key wrapping:

```bash
# 1. Initialize vault and generate a new TPM-sealed DEK
miniConcierge vault init

# 2. Add credentials safely into the vault
miniConcierge vault put API_KEY "super-secret-token"

# 3. Read credential values back transparently
miniConcierge vault get API_KEY
```

If a hardware TPM is not present or accessible, the engine automatically falls back to standard software Fernet key derivation using your user-defined `MINICONCIERE_VAULT_PASSWORD` or `MINICONCIERE_VAULT_KEY` environment variables.

> **Spelling note:** the `MINICONCIERE_` spelling above is what the code reads for the vault variables — keep it verbatim. The codebase uses both `MINICONCIERE_*` (vault, logging, workers, sandbox, telemetry) and `MINICONCIERGE_*` (data root, key passphrase, log file) spellings; match the exact variable name, not the "correct" spelling.

---

## 3. C0–C4 Compliance Gates

All DAG plans are validated through five sequential checkpoint gates:
- **C0 (Intake):** Structural schema check and Deontic policy enforcement (rejects forbidden actions like `DROP` or `remove`).
- **C1 (Integrity):** Structural depth ($\le 3$), maximum nodes ($\le 25$), and maximum fan-out ($\le 3$) check.
- **C2 (Budget):** CPU, memory, and token budget validation.
- **C3 (Execute):** Dispatch safety and isolation verification.
- **C4 (Finalize):** Attaches digital signature and seals the compliant capsule.

If any gate validation fails, the engine aborts execution and generates a signed `ErrorReceipt` detailing the failure.

---

## 4. Merkle WORM Ledger Inclusion Proofs

To query and verify that a specific execution run or capsule is present in the append-only ledger:

```bash
# Generate and display a Merkle inclusion proof for a target block or plugin source
miniConcierge ledger proof my_plugin.tubz
```

Output format example:
```text
Merkle Root: a3d6b6e4e83bf68c2f1f0a203ba3028d7a1262ab0b0373ff25d2c204c356e8fe
Inclusion Proof for 'my_plugin.tubz':
┌──────────────────────────────────────────────────────────────────┬───────────┐
│ Sibling Hash                                                     │ Direction │
├──────────────────────────────────────────────────────────────────┼───────────┤
│ c3f890e0b3bf1a98cd4a98402db3028d7a1262ab0b0373ff25d2c204c356e8d1 │ left      │
└──────────────────────────────────────────────────────────────────┴───────────┘
```

---

## 5. Verification and Testing

You can run the full test suite to verify the soundness and correct integration of all modules:

```bash
# Run pytest with coverage checks
python -m pytest tests/
```
