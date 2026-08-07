# miniConcierge CLI — Overview

This document describes the live `miniConcierge` command-line interface, its setup, and where to find help.

## Installation

```bash
git clone https://github.com/your-org/miniConcierge-cli.git
cd miniConcierge-cli
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# Windows cmd
.\.venv\Scripts\activate.bat
pip install -e .
```

## Entrypoints

- Primary entrypoint: `python -m cli.main`
- All module commands are accessed through the `Typer` router mounted in `cli/main.py`.
- Windows users can also invoke the Node.js deterministic execution CLI when `node_implementation/dist/cli.js` exists.

## Verification

```bash
python -m pytest tests/ -v
```

## Quick links

- Getting started: [getting-started.md](getting-started.md)
- Command reference: [reference.md](reference.md)
- Troubleshooting: [troubleshooting.md](troubleshooting.md)
- Namespaces: [namespaces/](namespaces/)
- Workflows: [workflows/](workflows/)
- Data formats: [data-formats/](data-formats/)
- Security: [security/](security/)
- Deployment: [deployment.md](../deployment.md)
