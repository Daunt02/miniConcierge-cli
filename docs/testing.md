# Testing Guide

How to run and extend miniConcierge tests across unit and integration test suites.

## Location

All tests live in `tests/` and run with `python -m pytest tests/ -v`.

## Test families

| File | Focus |
|---|---|
| `unit/test_crypto.py` | Cryptographic helpers and key operations |
| `test_key_rotation.py` | Key rotation behavior |
| `test_vault_resign.py` | Re-signing capsules and signature history |
| `test_dag_sealer.py` | DAG sealing and signature verification |
| `test_dag_replay_cli.py` | DAG replay values at the command boundary |
| `test_dag_replay_integration.py` | End-to-end DAG replay |
| `test_hvm_harden.py` | HVM sandbox hardening expectations |
| `test_rewind_engine.py` | Temporal tombstone creation and status |
| `test_civ_engine.py` | Phase 4 validation and compliance receipts |
| `test_worker_engine.py` | Pool scaling and spectral introspection |
| `test_build_engine.py` | TUBz compile + inspect |
| `test_matrix_engine.py` | Global diagnostics logic and matrix state |
| `test_end_to_end.py` | Cross-namespace integration scenarios |

## Run pattern

```bash
python -m pytest tests/ -v
```

Use `-k` to target a subset:

```bash
python -m pytest tests/ -k test_key_rotation -v
```

## Fixtures

Tests use `tmp_path` fixtures to avoid touching production `prompt_vault/`, `.system_generated/ledgers/`, or `.miniconcierge/` paths. Test artifacts are scoped to `tmp_path` and pytest caches.

## Adding tests for new commands

1. Create a new test under `tests/unit/` for pure unit coverage or `tests/` for integration coverage.
2. Use `tmp_path` for any filesystem-dependent behavior; ensure the test never writes to `prompt_vault/` or `.system_generated/`.
3. Add explicit markers if the test needs manual review or environment-specific dependencies.
