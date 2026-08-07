# Namespace: vault

Manage secure vault storage, vector syncs, and compliance capsule operations.

## Commands

| Command | Purpose |
|---|---|
| `vault list` | List prompt packs inside the vault. |
| `vault export <version> <destination>` | Export a specific pack to a folder. |
| `vault build` | Trigger the miniHDC vault build index sequence. |
| `vault view` | Display contents of vault capsules. |
| `vault validate` | Validate all vault capsules against manifest signatures. |
| `vault sync <src> <dst>` | Build the ChromaDB vector vault from ingestion matrices. |
| `vault query <vault> <query>` | Query the vector vault for top-K results. |
| `vault sign-capsule <capsule_id>` | Re-sign a capsule for key rotation. |
| `vault diff <id1> <id2>` | Compute semantic & hash diffs between two capsules. |
| `vault verify-history <capsule_id>` | Verify the historical signatures recorded in a capsule. |

## Examples

```bash
python -m cli.main vault list
python -m cli.main vault export 1.0.0 ./exported_pack
python -m cli.main vault query ./results/vector_vault "How does the formal verifier work?" --k 5
python -m cli.main vault sign-capsule capsule.json --key new_private.pem
```

## Notes

- `vault list`, `vault view`, and `vault validate` read from the `prompt_vault/` directory and report missing or invalid capsules gracefully.
- `sign-capsule` and `verify-history` operate on sealed capsule JSON and require readable key files for signature verification.

## Related

- [reference.md](../reference.md#namespace-vault)
- [data-formats/storage.md](../data-formats/storage.md)
- [workflows/vault-vector-sync.md](../workflows/vault-vector-sync.md)
