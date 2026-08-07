# Getting Started

Complete setup and first-run guide for miniConcierge CLI.

## Prerequisites

- Python 3.11+ (3.13 tested in repo)
- Git
- Node.js 18+ (optional, for deterministic DAG compilation and replay)

## Set up a virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

## Install the toolchain

```bash
pip install -e .
```

## Initialize vaults and environment

```bash
python -m cli.main init
python -m cli.main health
```

## Create your first keys

```bash
python -m cli.main keygen generate --out-dir .miniconcierge
python -m cli.main keygen rotate --key-id rot1 --set-current
python -m cli.main keygen current
```

## Seal and execute your first pack

1. Build a TUBz from a prompt pack directory

```bash
python -m cli.main minibuild run ./dummy_pack 0.1.0
```

2. Inspect the sealed capsule geometry

```bash
python -m cli.main minibuild view-tubz prompt_vault/pack_v0.1.0.tubz
```

3. Run the sealed capsule in the HVM sandbox

```bash
python -m cli.main run execute prompt_vault/pack_v0.1.0.tubz
```

4. Inspect the forensic trace

```bash
python -m cli.main execution audit-trail <run_id>
```

5. Run the global diagnostics sweep

```bash
python -m cli.main matrix diagnostics
```

## Next steps

- See the [reference.md](reference.md) for all namespaces and commands.
- Follow a workflow in [workflows/](../workflows/).
