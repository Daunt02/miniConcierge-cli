# Prompt Pack Lifecycle Workflow

Use this workflow to author, hash, sign, publish, and verify a prompt pack with miniConcierge.

## 1. Scaffold a template pack

```bash
python -m cli.main pack template-create my-awesome-pack
```

## 2. Author prompts

Edit the template’s prompt files in `prompt_packs/my-awesome-pack/`.

## 3. Compute the geometry hash

```bash
python -m cli.main pack hash ./prompt_packs/my-awesome-pack
```

## 4. Verify the manifest hash before execution

```bash
python -m cli.main pack verify 1.0.0
```

## 5. Compile into a sealed TUBz artifact

```bash
python -m cli.main minibuild run ./prompt_packs/my-awesome-pack 1.0.0
python -m cli.main minibuild view-tubz prompt_vault/pack_v1.0.0.tubz
```

## 6. Execute locally inside the HVM sandbox

```bash
python -m cli.main run execute prompt_vault/pack_v1.0.0.tubz --entrypoint plugin.py
```

## 7. Inspect forensic trace and ledger

```bash
python -m cli.main execution audit-trail <run_id>
python -m cli.main ledger status
```

## 8. Publish to the vault

```bash
python -m cli.main pack publish ./prompt_packs/my-awesome-pack prompt_vault/pack_v1.0.0.tubz --version 1.0.0
python -m cli.main vault list
python -m cli.main vault view
```

## Related

- [initialization workflow](init-health.md)
- [deterministic execution](deterministic-execution.md)
- [TUBz data format](../../data-formats/tubz.md)
