# CLI Namespaces Index

Namespace-level usage guidance for miniConcierge.

## Available namespaces

- [pack](pack.md)
- [run](run.md)
- [execution](execution.md)
- [ledger](ledger.md)
- [civ](cave.md)
- [keygen](keygen.md)
- [dag](dag.md)
- [vault](vault.md)
- [audit](audit.md)
- [worker](worker.md)
- [minibuild](minibuild.md)
- [matrix](matrix.md)
- [system](system.md)
- [docs](docs.md)

## Usage conventions

- Always run namespaced commands from the repo root so relative paths resolve correctly.
- Check `docs/cli/reference.md` before troubleshooting; that file is the canonical source of truth for namespace names and command signatures.
- If the CLI reports that a namespace or command is missing, run `python -m cli.main --help` to confirm what Typer has mounted.
