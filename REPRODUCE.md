# Reproduce: publish + vault-build (exact commands)

These are the exact commands used during development to reproduce publish and vault build runs.

1. Ensure a clean working tree

```powershell
git status --porcelain
```

2. Hash the pack and publish (example: `v1.0.1`)

```powershell
python scripts/mini_concierge_cli.py hash-pack prompt_packs/v0.0.196_ALPOmega_Interpreter
python scripts/mini_concierge_cli.py publish v1.0.1
```

3. Build the vault and run validators

```powershell
python scripts/mini_concierge_cli.py vault-build
```

4. Inspect results and seals

```powershell
ls results\v0.0.196_ALPOmega_Interpreter
type results\v0.0.196_ALPOmega_Interpreter\ALPOMEGA_196_Spec.result.txt
```

Notes

- The `publish` command updates `version_manifest.json` and archives the pack to `prompt_vault/{version}`.
- The `vault-build` produces `miniHDC_vault/reports/hdc_report_<timestamp>.md` and per-prompt sealed outputs.
