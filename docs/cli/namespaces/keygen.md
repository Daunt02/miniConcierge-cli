# Namespace: keygen

Manage Ed25519 cryptographic keys.

## Commands

| Command | Purpose |
|---|---|
| `keygen generate` | Generate a new keypair and write `private.pem` and `public.pem`. |
| `keygen show [key_path]` | Display contents of a public or private key file. |
| `keygen rotate` | Generate a new keypair, register it under a key id, optionally set as current. |
| `keygen current` | Show the active key id and paths. |

## Examples

```bash
python -m cli.main keygen generate --out-dir .miniconcierge
python -m cli.main keygen show .miniconcierge/public.pem
python -m cli.main keygen current
```

## Key record path

The current key and all rotated keys are tracked in `.miniconcierge/keys.json`.

## Related

- [security/key-lifecycle.md](../security/key-lifecycle.md)
