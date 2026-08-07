# CLI Examples & Recipes

1. Publish a patch release and push tag (local tag)

```powershell
python scripts/mini_concierge_cli.py publish v1.0.2
git push origin --tags
```

2. Build vault and open visualizer (if installed)

```powershell
python scripts/mini_concierge_cli.py vault-build
python scripts/mini_concierge_cli.py vault-view v1.0.2
```

3. Run offline compliance checks (dry-run)

```powershell
python scripts/mini_concierge_cli.py hash-pack prompt_packs/v0.0.196_ALPOmega_Interpreter --dry-run
```

4. Extract seals for audit

```powershell
python -c "import json, pathlib; p=pathlib.Path('results/v0.0.196_ALPOmega_Interpreter'); print(list(p.glob('*.result.txt')))
```
