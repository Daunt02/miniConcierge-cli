# Namespace: audit

System audit and zero-drift checks across ledgers, matrices, and capsules.

## Commands

| Command | Purpose |
|---|---|
| `audit ephemeral` | Validate Ephemeral Validation Ledger (Paradox Locks). |
| `audit matrix` | Validate Immutable Execution Matrix signature chain. |
| `audit zero-drift` | Check all new capsules for zero-drift compliance. |

## Examples

```bash
python -m cli.main audit ephemeral
python -m cli.main audit matrix
python -m cli.main audit zero-drift
```

## Integration

- These checks are also included in `python -m cli.main matrix diagnostics`.
- Use `audit ephemeral` and `audit matrix` before promotion to production environments.

## Related

- [reference.md](../reference.md#namespace-audit)
- [data-formats/ledger.md](../data-formats/ledger.md)
