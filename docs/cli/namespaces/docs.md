# Namespace: docs

Documentation automation operations.

## Commands

| Command | Purpose |
|---|---|
| `docs schedule` | Schedule docs processing every 30 minutes. |
| `docs process <src> <dst>` | Process documentation folder. |
| `docs convert` | Convert DOCX to TXT formats. |

## Examples

```bash
python -m cli.main docs schedule
python -m cli.main docs process ./content ./docs/build
python -m cli.main docs convert
```

## Related

- [reference.md](../reference.md#namespace-docs)
