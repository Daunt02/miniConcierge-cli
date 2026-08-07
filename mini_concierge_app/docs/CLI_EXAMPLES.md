# CLI Examples

Here are some real-world runnable recipes using the miniConcierge Typer CLI.

## 1. Hash a Prompt Pack
```bash
python scripts/mini_concierge_cli.py pack hash ./bundles/my_prompt_pack.yaml
```

## 2. Publish with Governance Hooks
```bash
python scripts/mini_concierge_cli.py --verbose pack publish ./bundles/my_prompt_pack.yaml
```

## 3. Worker Pool Scaling
```bash
python scripts/mini_concierge_cli.py worker scale 5
```

## 4. Run Security Audit
```bash
python scripts/mini_concierge_cli.py audit run
```
