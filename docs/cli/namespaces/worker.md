# Namespace: worker

Distributed worker pooling and spectral introspection commands.

## Commands

| Command | Purpose |
|---|---|
| `worker pool-scale <up\|down> <target>` | Scale worker concurrency. |
| `worker introspect` | Run distributed introspection across the grid. |
| `worker run [version]` | Process a worker payload. |
| `worker spectral` | Start the Spectral Gap analysis daemon. |
| `worker audit-log` | Inspect live worker daemon logs. |
| `worker sync-start` | Start the Omni-Dimensional Synchronization Swarm. |

## Examples

```bash
python -m cli.main worker pool-scale up 10
python -m cli.main worker introspect
python -m cli.main worker audit-log --tail
```

## Notes

- `pool-scale` accepts integer targets and enforces minimum/maximum bounds via `cli/core/worker_engine.py`.
- `introspect` reports detected spectral gaps and will exit non-zero when gaps are present.

## Related

- [reference.md](../reference.md#namespace-worker)
- [security/hardening.md](../security/hardening.md)
