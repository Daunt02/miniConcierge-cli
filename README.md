# miniConcierge CLI

> **Cryptographically sealed, temporally reversible, formally verified autonomous agent orchestration — from your terminal.**

---

## Overview

miniConcierge CLI is a production-grade autonomous agent orchestration framework built on [Typer](https://typer.tiangolo.com/) and [Rich](https://rich.readthedocs.io/). It provides a complete pipeline for sealing, executing, auditing, verifying, scaling, compiling, and diagnosing ALPOmega intent scripts — with every operation producing an immutable cryptographic trace.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                     miniConcierge Orchestration Grid                    │
│                                                                         │
│  Intent Script                                                          │
│       │                                                                 │
│       ▼                                                                 │
│  ┌──────────┐    WORM Seal    ┌──────────┐                              │
│  │   pack   │ ─────────────► │  .tubz   │  Execution Artifact          │
│  └──────────┘                └────┬─────┘                              │
│                                   │                                     │
│                                   ▼                                     │
│  ┌──────────┐  Pre-flight    ┌──────────┐  Forensic   ┌─────────────┐  │
│  │   civ    │ ─────────────► │execution │ ──────────► │   ledger    │  │
│  └──────────┘  Deontic Verify└──────────┘  HVM Trace  └──────┬──────┘  │
│                                                               │         │
│                                                    Rewind/    │         │
│  ┌──────────┐  Compliance    ┌──────────┐  Certify  │         │         │
│  │   civ    │ ◄──────────── │  ledger  │ ◄─────────┘         │         │
│  │audit-exp │  Receipt       └──────────┘                     │         │
│  └──────────┘                                                 │         │
│                                                               │         │
│  ┌──────────┐  Scale/Gaps    ┌──────────┐  Build     ┌───────┘         │
│  │  worker  │                │minibuild │            │                  │
│  └──────────┘                └──────────┘            │                  │
│                                                       ▼                 │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │                    matrix diagnostics                            │  │
│  │         Global Omni-Dimensional Health Sweep                     │  │
│  └──────────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Installation

```bash
python -m venv .venv
# On Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# On Windows cmd:
.\.venv\Scripts\activate.bat
pip install -e ".[dev]"
```

## Requirement quick-check

- Python `>=3.9,<4.0`
- Hatchling build backend
- Rich/Typer/Pydantic/structlog/cryptography dependencies are installed via editable install

Verify install:

```bash
python -m cli.main --help
python -m pytest tests/ -v
```

---

## Command Reference

### `pack` — WORM Capsule Sealing
Seal directories into cryptographically immutable `.tubz` artifacts.

| Command | Description |
|---|---|
| `pack seal <source_dir>` | Seal a directory into a WORM capsule |
| `pack extract <tubz_path>` | Extract a sealed capsule |

```bash
python -m cli.main pack seal ./my_pack
```

---

### `execution` — HVM Sandbox
Execute ALPOmega scripts in a forensically logged, isolated subprocess environment.

| Command | Description |
|---|---|
| `execution sandbox <script>` | Run a script inside the HVM Sandbox |
| `execution audit-trail <run_id>` | Inspect the forensic trace of a specific run |

```bash
python -m cli.main execution sandbox dummy_pack/alpomega_intent.py
python -m cli.main execution audit-trail run-abc123
```

---

### `ledger` — Cryptographic Audit Ledger & Temporal Rewind
Scan execution history and issue cryptographic tombstones to revert chaotic runs.

| Command | Description |
|---|---|
| `ledger status` | Display all execution traces and their temporal state |
| `ledger rewind <run_id>` | Permanently revert a run with a cryptographic tombstone |

```bash
python -m cli.main ledger status
python -m cli.main ledger rewind run-abc123
```

---

### `civ` — ΩΣ-CIV Formal Verification & Compliance
Statically verify scripts before execution and export post-run compliance receipts.

| Command | Description |
|---|---|
| `civ verify <script>` | Run the Deontic Pre-Flight Matrix against a target script |
| `civ audit-export <run_id>` | Generate a signed compliance receipt for a successful run |

```bash
python -m cli.main civ verify my_intent.py
python -m cli.main civ audit-export run-abc123
```

> **Blocked patterns**: `os.system`, `subprocess.*`, `os.remove`, `DROP TABLE`

---

### `worker` — Distributed Worker Pooling & Spectral Introspection
Dynamically scale autonomous execution capacity and detect desynchronized matrix states.

| Command | Description |
|---|---|
| `worker pool-scale <up\|down> <count>` | Adjust the worker concurrency limit |
| `worker introspect` | Scan the ledger for Spectral Gaps |

```bash
python -m cli.main worker pool-scale up 10
python -m cli.main worker introspect
```

---

### `minibuild` — Continuous Build Engine
Compile entire intent environments into sealed TUBz continuous delivery artifacts.

| Command | Description |
|---|---|
| `minibuild run <source_dir> <version>` | Compile a directory into a versioned `.tubz` |
| `minibuild view-tubz <tubz_path>` | Introspect the geometric structure of an artifact |

```bash
python -m cli.main minibuild run ./my_pack 1.0.0
python -m cli.main minibuild view-tubz my_pack_v1.0.0.tubz
```

---

### `matrix` — Omni-Dimensional Deployment Diagnostics
One-command global health sweep across all miniConcierge subsystems.

| Command | Description |
|---|---|
| `matrix diagnostics` | Run the full system integrity report |

```bash
python -m cli.main matrix diagnostics
```

**Checks performed:**
- ✔ Cryptographic Ledger availability & trace counts
- ✔ Worker pool configuration
- ✔ Spectral gap detection (zero desynchronized states)
- ✔ HVM Sandbox runtime probe
- ✔ ΩΣ-CIV engine initialization

---

## Forensic Philosophy

Every execution in miniConcierge is:

1. **Immutable** — traces are written once and never modified
2. **Temporally reversible** — any run can be struck from the active continuum via a cryptographic tombstone without destroying the original audit trail
3. **Formally verifiable** — deontic boundary checks prevent unsafe scripts from ever reaching the sandbox
4. **Compliance-ready** — signed receipts can be exported for external auditors at any time

---

## Running Tests

```bash
python -m pytest tests/ -v
```

37 tests covering all core engines with isolated `tmp_path` fixtures — zero production data touched.

---

## Project Structure

```
miniConcierge-cli/
├── cli/
│   ├── main.py                  # Global Typer router (7 namespaces)
│   ├── commands/
│   │   ├── pack.py
│   │   ├── execution.py
│   │   ├── ledger.py
│   │   ├── civ.py
│   │   ├── worker.py
│   │   ├── minibuild.py
│   │   └── matrix.py
│   └── core/
│       ├── fractal_manager.py   # WORM sealing primitives
│       ├── hvm_engine.py        # HVM Sandbox subprocess isolation
│       ├── rewind_engine.py     # Temporal tombstone generator
│       ├── civ_engine.py        # Deontic verifier & receipt generator
│       ├── worker_engine.py     # Pool scaling & spectral gap detection
│       ├── build_engine.py      # CI/CD TUBz compiler
│       └── matrix_engine.py     # Global diagnostics sweep
├── tests/
│   ├── conftest.py
│   ├── test_rewind_engine.py
│   ├── test_civ_engine.py
│   ├── test_worker_engine.py
│   ├── test_build_engine.py
│   └── test_matrix_engine.py
├── dummy_pack/                  # Example intent scripts
└── .system_generated/
    └── ledgers/                 # Cryptographic forensic traces
```
