# Deployment Guide

Use this guide to deploy miniConcierge in a development or CI-backed environment.

## Local development

1. Clone the repo and install dependencies

```bash
git clone https://github.com/your-org/miniConcierge-cli.git
cd miniConcierge-cli
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

2. Initialize vaults and baseline state

```bash
python -m cli.main init
python -m cli.main health
python -m cli.main keygen generate --out-dir .miniconcierge
python -m cli.main matrix diagnostics
```

3. Optional: build the optional Node.js implementation for `dag compile` and `dag seal`

```bash
cd node_implementation
npm install
npm run build
npm run dist
```

## CI/CD deployment

Use the built-in system pipeline command in automation:

```bash
python -m cli.main system build-pipeline --minibuild-all
```

Recommended CI gates:
- `python -m pytest tests/ -v`
- `python -m cli.main matrix diagnostics` must exit `0` (`FULLY OPERATIONAL`)
- `pack verify` for each artifact that will be archived
- `dag replay --key <public_key>` for every sealed capsule

## Service startup checklist

- [ ] `python -m cli.main matrix diagnostics` shows no CRITICAL checks
- [ ] Current signing key exists and is readable (`keygen current`)
- [ ] `.miniconcierge/` is excluded from shared artifact exports
- [ ] Ledger directory `.system_generated/ledgers/` is writable
- [ ] Backend authentication token configured if UI/backend integration is active

## Directory layout recommendation

```text
miniConcierge-cli/
├── prompt_packs/
├── prompt_vault/
├── .system_generated/ledgers/
└── keys outside repo for production
```

Never store `.miniconcierge/` inside a repository that is cloned, forked, or shared across machines.
