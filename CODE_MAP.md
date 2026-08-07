# Code Structure Map

`cli/main.py`
- global Typer router
- registers all command namespaces via `app.add_typer(...)`
- exposes `--config`, `--verbose`, `--log-level`, `--no-color`, `--format`

`cli/commands`
- `pack.py`: prompt-pack hash, publish, extract, verify, run
- `run.py`: HVM execution via `cli.core.hvm.HolographicVirtualMachine`
- `execution.py`: sandbox execution and forensic trace retrieval
- `ledger.py`: ChronologicalLedger read + rewind
- `civ.py`: ALPOmega C0-C4 gates, DIGESTCAPSULE generation
- `keygen.py`: Ed25519 key generation and keystore ops
- `dag.py`: DAG compile, seal, lint, replay
- `vault.py`: ChromaDB-backed vault UI, capsule signing, diffs
- `audit.py`: ephemeral/matrix/zero-drift checks
- `worker.py`: pool scaling, spectral introspection, worker audit logs
- `minibuild.py`: TUBz compile and inspect
- `matrix.py`: live dashboard and full diagnostics
- `system_cmd.py`: repository build orchestration
- `docs_cmd.py`: documentation copy/conversion operations

`cli/core`
- `fractal_manager.py`: WORM seal and extraction
- `hvm.py`, `hvm_engine.py`: HVM sandbox execution and forensics
- `dag_sealer.py`: capsule signing and verification
- `dag_replay.py`: replay execution of sealed DAG capsules
- `dag_ir.py`: DAG model and validation
- `dag_compiler.py`: compile NL intents into execution DAGs
- `rewind_engine.py`: temporal tombstone generation and status
- `crypto.py`: key generation, key registration, signature logic
- `worker_engine.py`: worker pool scaling and spectral gap checks
- `build_engine.py`: sealed artifact compilation and insight
- `matrix_engine.py`: health sweep and consolidated matrix state

`tests/`
- `test_rewind_engine.py`, `test_civ_engine.py`, `test_worker_engine.py`, `test_build_engine.py`, `test_matrix_engine.py`
- `unit/test_crypto.py`
- `test_key_rotation.py`, `test_vault_resign.py`, `test_dag_replay_cli.py`, `test_dag_replay_integration.py`, `test_dag_sealer.py`, `test_hvm_harden.py`, `test_end_to_end.py`

`cli/logging_cfg.py`
- configures structured logging from CLI options
