# Initialize + Health Workflow

Use this workflow to provision a fresh miniConcierge environment.

## Steps

1. Install the package and enter the repo root.

2. Create and activate a virtual environment.

3. Initialize local vaults and environment.

```bash
python -m cli.main init
python -m cli.main status
python -m cli.main health
```

4. Generate or rotate keys.

```bash
python -m cli.main keygen generate --out-dir .miniconcierge
python -m cli.main keygen rotate --key-id rot1 --set-current
python -m cli.main keygen current
```

5. Run the global diagnostics sweep.

```bash
python -m cli.main matrix diagnostics
```

## Verification

Confirm health shows `FULLY OPERATIONAL` or diagnoses subsystems requiring remediation before pack execution.

## Related

- [pack-lifecycle.md](pack-lifecycle.md)
- [deterministic-execution.md](deterministic-execution.md)
