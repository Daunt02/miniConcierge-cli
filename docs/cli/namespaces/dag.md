# Namespace: dag

Planning DAG graph operations and compliance sealing.

## Commands

| Command | Purpose |
|---|---|
| `dag lint <portal>` | Validate structural ceilings and portal configurations. |
| `dag compile <intent>` | Compile natural language objective into a plan DAG. |
| `dag seal <plan_file>` | Seal the plan into a cryptographically signed capsule. |
| `dag replay <capsule_file>` | Verify drift limits via Forensic Replay Engine. |

## Lifecycle

```bash
python -m cli.main dag lint my-portal
python -m cli.main dag compile "Extract metrics" --out plan.json --portal my-portal
python -m cli.main dag seal plan.json --key .miniconcierge/rot1/private.pem --out SealedCapsule.json
python -m cli.main dag replay SealedCapsule.json --key .miniconcierge/rot1/public.pem
```

## Fallback behavior

- The `dag compile`, `dag seal`, and `dag replay` commands fall back to local Python paths when the Node.js implementation is absent or `node` is not on PATH.
- Node.js paths are used automatically when `node_implementation/dist/cli.js` exists and `node` is installed.

## Related

- [reference.md](../reference.md#namespace-dag)
- [data-formats/capsule.md](../data-formats/capsule.md)
