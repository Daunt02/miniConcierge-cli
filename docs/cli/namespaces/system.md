# Namespace: system

Repository-wide build pipeline and integration commands.

## Commands

| Command | Purpose |
|---|---|
| `system build-pipeline` | Run the repository-wide build pipeline. |

## Options

| Option | Purpose |
|---|---|
| `--no-backend` | Skip backend builds. |
| `--no-frontend` | Skip frontend builds. |
| `--no-minibuild` | Skip miniBuild compilation. |
| `--minibuild-all` | Process all target matrices. |

## Suggestions

```bash
python -m cli.main system build-pipeline --minibuild-all
python -m cli.main system build-pipeline --no-frontend --minibuild-all
```

## Related

- [reference.md](../reference.md#namespace-system)
- [deployment.md](../deployment.md)
