# Namespace: execution

Temporal forensics for HVM sandbox runs.

## Commands

| Command | Purpose |
|---|---|
| `execution sandbox <script>` | Execute a script inside the HVM sandbox and assign a run_id. |
| `execution audit-trail <run_id>` | Show sealed forensic trace with exit code, duration, stdout, and stderr. |

## Example

```bash
python -m cli.main execution sandbox dummy_pack/alpomega_intent.py --timeout 20
python -m cli.main execution audit-trail <run_id>
```

## Integration

- Each `sandbox` run records a trace in the Chronological Ledger.
- State drift is recorded using `hvm.virtual_fs` through `ledger.record_execution`.
- `run_id` values returned from `execution sandbox` are also accepted by `ledger rewind`, `civ verify`, and `civ audit-export`.

## Related

- [reference.md](../reference.md#namespace-execution)
- [data-formats/ledger.md](../data-formats/ledger.md)
