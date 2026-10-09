from __future__ import annotations

import sys
sys.stdout.reconfigure(encoding="utf-8")

from typing import Optional

import typer
from rich.console import Console

import mini_concierge.cli.logging_cfg as logging_cfg
from mini_concierge.cli.commands import aistudio
from mini_concierge.cli.commands import (
    audit, cab, civ, dag, docs_cmd, dossier, execution, forge, keygen,
    ledger, matrix, minibuild, minitest, pack, portal, run, sentinel, slm,
    system_cmd, tubz_cmd, vault, worker,
)
try:
    from mini_concierge.cli.commands import hdc
except ImportError:  # pragma: no cover
    hdc = None  # type: ignore[assignment]

_VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})

app = typer.Typer(
    name="miniConcierge",
    help="miniConcierge CLI Suite: Hyper-Dimensional Deterministic Orchestrator",
    add_completion=False,
)
console = Console()

for command, name in (
    (pack.app, "pack"), (run.app, "run"), (ledger.app, "ledger"),
    (civ.app, "civ"), (keygen.app, "keygen"), (dag.app, "dag"),
    (vault.app, "vault"), (audit.app, "audit"), (docs_cmd.app, "docs"),
    (system_cmd.app, "system"), (execution.app, "execution"),
    (worker.app, "worker"), (minibuild.app, "minibuild"),
    (matrix.app, "matrix"), (slm.app, "slm"), (minitest.app, "minitest"),
    (sentinel.app, "sentinel"), (portal.app, "portal"),
    (dossier.app, "dossier"), (cab.app, "cab"), (tubz_cmd.app, "tubz"),
    (forge.app, "forge"), (aistudio.app, "aistudio"),
):
    app.add_typer(command, name=name)

if hdc is not None:
    app.add_typer(hdc.app, name="hdc")

state: dict[str, object] = {
    "verbose": False,
    "config": None,
    "format": "rich",
    "no_color": False,
}


@app.callback()
def main(
    verbose: bool = typer.Option(False, "--verbose", "-v"),
    config: Optional[str] = typer.Option(None, "--config", "-c"),
    log_level: str = typer.Option("INFO", "--log-level"),
    log_file: Optional[str] = typer.Option(
        None, "--log-file", envvar="MINICONCIERGE_LOG_FILE"
    ),
    no_color: bool = typer.Option(False, "--no-color"),
    output_format: str = typer.Option("rich", "--format"),
) -> None:
    """miniConcierge CLI Suite."""
    if log_level.upper() not in _VALID_LOG_LEVELS:
        Console().print(
            f"[bold red][ERROR] Invalid --log-level {log_level!r}[/bold red]"
        )
        raise typer.Exit(code=2)
    logging_cfg.configure(level=log_level.upper(), log_file=log_file)
    state.update(
        verbose=verbose,
        config=config,
        format=output_format,
        no_color=no_color,
    )


if __name__ == "__main__":
    app()
