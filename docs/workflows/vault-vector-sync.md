# Vector Vault Workflow

Use this workflow to sync, query, inspect, and maintain the miniConcierge vault.

## 1. Build the vault index

```bash
python -m cli.main vault build
```

## 2. List vault capsules

```bash
python -m cli.main vault list
```

## 3. Inspect capsules

```bash
python -m cli.main vault view
python -m cli.main vault validate
```

## 4. Sync ChromaDB-backed vector vault

```bash
python -m cli.main vault sync ./results/ingestion ./results/vector_vault
```

## 5. Query the vector vault for top-K matches

```bash
python -m cli.main vault query ./results/vector_vault "How does the formal verifier work?" --k 5
```

## 6. Export a vault pack

```bash
python -m cli.main vault export 1.0.0 ./export
python -m cli.main vault diff ./prompt_vault/pack_v0.9.0.tubz ./prompt_vault/pack_v1.0.0.tubz
```

## Related

- [pack lifecycle](pack-lifecycle.md)
- [TUBz data format](../../data-formats/tubz.md)
- [storage reference](../../data-formats/storage.md)
