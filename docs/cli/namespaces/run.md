# Namespace: run

Holographic Virtual Machine sandbox execution.

## Purpose

Run sealed `.tubz` capsules inside an isolated subprocess while recording state drifts and ledger traces.

## Commands

| Command | Purpose |
|---|---|
| `run execute <tubz_path>` | Launch the HVM sandbox and execute the default `plugin.py` plugin. |

Use `--entrypoint` to run a different entry file inside the extracted capsule.

## Workflow

```bash
python -m cli.main minibuild run ./dummy_pack 0.1.0
python -m cli.main run execute prompt_vault/pack_v0.1.0.tubz
```

## State drifts

If `hvm.state_drifts > 0`, the ledgers and console report intercepted drifts and file sizes. When zero state drifts occur, the host remains uncorrupted and the ledger reports no interception.

## Related

- [reference.md](../reference.md#namespace-run)
- [execution namespace](../namespaces/execution.md)
- [data-formats/ledger.md](../data-formats/ledger.md)
