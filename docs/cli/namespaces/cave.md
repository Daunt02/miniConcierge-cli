# Namespace: cave

Formal verification and compliance export for temporal execution traces.

Note: this namespace is mounted as `civ` in the codebase.

## Commands

| Command | Purpose |
|---|---|
| `cave chat <intent>` | Translate NL intent into a sealed DIGESTCAPSULE. |
| `cave verify <target_run_id>` | Run Phase 4 mathematical/deontic validation on a trace. |
| `cave audit-export <target_run_id>` | Export a signed compliance receipt. |

## Workflow

```bash
python -m cli.main cave chat "Extract metrics and analyze trends"
python -m cli.main cave verify run-abc123
python -m cli.main cave audit-export run-abc123
```

## Related

- [reference.md](../reference.md#namespace-civ)
- [data-formats/capsule.md](../data-formats/capsule.md)
- [security/key-lifecycle.md](../security/key-lifecycle.md)
