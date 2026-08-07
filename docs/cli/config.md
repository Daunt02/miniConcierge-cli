# Configuration Reference

All CLI configuration sources and their precedence for miniConcierge.

## Resolution order

1. Global options passed to `python -m cli.main`:
   - `--config <path>`
   - `--log-level <level>`
   - `--no-color`
   - `--format <fmt>`
2. `miniconcierge.toml` in the current working directory.
3. Built-in defaults in `cli/main.py`.

If `--config` is passed, it overrides and replaces the default config path.

---

## `miniconcierge.toml` schema

Place this file at your repository root or pass its path with `--config`.

```toml
[paths]
prompt_packs = "prompt_packs"
prompt_vault = "prompt_vault"
ledger_dir = ".system_generated/ledgers"
keys_dir = ".miniconcierge"

[logging]
level = "INFO"
format = "json"   # or "text"
no_color = false

[worker]
concurrency = 8

[civ]
blocklist = [
    "os.system",
    "subprocess.run",
    "os.remove",
    "DROP TABLE",
]

[worker.keys]
current = "rot1"
```

## Global options map

| CLI option | Config key | Description |
|---|---|---|
| `--config` | — | Override the config file path. |
| `--log-level` | `logging.level` | Runtime log level. |
| `--no-color` | `logging.no_color` | Disable colored Rich output. |
| `--format` | — | Requested output shape. |

## Environment variables

| Variable | Purpose | Required |
|---|---|---|
| `MINICONCIERGE_API_TOKEN` | Bearer token for backend authentication. | Yes in production deployments. |
| `MINICONCIERGE_WORKER_KEY` | Path or raw Ed25519 key material used by workers to sign capsules. | Yes when capsules are generated. |

Security note: prefer passing key paths via file reference rather than raw secret material. Do not commit key material or tokens to the repository.

## Default paths

| Purpose | Default | Configurable |
|---|---|---|
| Prompt packs | `prompt_packs` | Yes |
| Vault | `prompt_vault` | Yes |
| Ledger | `.system_generated/ledgers` | Yes |
| Keys | `.miniconcierge` | Yes |

## Verify config is loaded

```bash
python -m cli.main --verbose --log-level DEBUG --format json worker pool-scale up 1
```

If `--verbose` is active, CLI initializes with a visible confirmation line and DEBUG-level structured logs.
