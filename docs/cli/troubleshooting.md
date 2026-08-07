# Troubleshooting

Common failure modes, causes, and recovery steps.

## Install or run fails with `module not found`

- Cause: the package wasn’t installed in editable mode, or the venv isn’t active.
- Fix:
  1. Activate the virtual environment (`.\.venv\Scripts\Activate.ps1` on Windows).
  2. Re-run `pip install -e .`.
  3. Verify with `python -c "import cli"`; it should not raise.

## HVM sandbox reports HVM Fault

- Cause: the sealed `.tubz` capsule doesn’t contain the expected entrypoint `plugin.py`.
- Fix:
  1. Inspect the capsule with `minibuild view-tubz <path>.tubz`.
  2. If the capsule is corrupted, rebuild with `minibuild run <source_dir> <version>`.

## Ledger or audit files not found

- Cause: no HVM executions have been recorded in `.system_generated/ledgers/`.
- Fix:
  1. Run an execution inside the HVM: `python -m cli.main run execute <tubz>`.
  2. State drifts are only recorded when `hvm.state_drifts > 0`; re-run the same capsule if no drifts occurred.

## Key file missing or permission denied

- Cause: key paths are wrong, or keys were never generated.
- Fix:
  1. Generate keys with `python -m cli.main keygen generate --out-dir .miniconcierge`.
  2. If keys already exist, use `--force` to overwrite or specify the existing path explicitly.

## Signature verification failed (`vault sign-capsule`)

- Cause: the specified `--key` wasn’t used to sign the payload, or the payload was modified after signing.
- Fix:
  1. Re-seal the DAG via `dag seal --key <key_path>`.
  2. If rotating keys, use `python -m cli.main vault sign-capsule <capsule_id> --key <new_key_path>`.

## Node CLI unavailable for `dag` commands

- `node_implementation/dist/cli.js` isn’t present.
- Fix:
  1. Build the Node implementation with `npm run build && npm run dist` from `node_implementation/`.
  2. If Node isn’t installed, the Python fallback paths in `cli/commands/dag.py` automatically engage.
