# Namespace: matrix

Omni-Dimensional Deployment Diagnostics.

## Commands

| Command | Purpose |
|---|---|
| `matrix diagnostics` | Run the full system integrity report. |
| `matrix dashboard --refresh <seconds>` | Launch real-time terminal dashboard monitoring matrix health. |

## Example

```bash
python -m cli.main matrix diagnostics
python -m cli.main matrix dashboard --refresh 2
```

## Diagnostic coverage

- Cryptographic Ledger availability & trace counts
- Worker pool configuration
- Spectral gap detection
- HVM Sandbox runtime probe
- Formal verification engine initialization

## Related

- [reference.md](../reference.md#namespace-matrix)
- [workflows/init-health.md](../workflows/init-health.md)
