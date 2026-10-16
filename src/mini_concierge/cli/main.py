from __future__ import annotations

import sys
sys.stdout.reconfigure(encoding='utf-8')

from typing import Optional

import typer
from rich.console import Console

import mini_concierge.cli.logging_cfg as logging_cfg
from mini_concierge.cli.core.exceptions import ConfigError

_VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})

# Import namespace commands
from mini_concierge.cli.commands import pack
from mini_concierge.cli.commands import run
from mini_concierge.cli.commands import ledger
from mini_concierge.cli.commands import civ
from mini_concierge.cli.commands import execution
from mini_concierge.cli.commands import worker
from mini_concierge.cli.commands import minibuild
from mini_concierge.cli.commands import matrix
from mini_concierge.cli.commands import keygen
from mini_concierge.cli.commands import dag
from mini_concierge.cli.commands import vault
from mini_concierge.cli.commands import audit
from mini_concierge.cli.commands import docs_cmd
from mini_concierge.cli.commands import system_cmd
try:
    from mini_concierge.cli.commands import hdc
except ImportError:  # pragma: no cover
    hdc = None  # type: ignore[assignment]
    # hdc command unavailable; will be omitted from CLI
from mini_concierge.cli.commands import slm
from mini_concierge.cli.commands import sentinel
from mini_concierge.cli.commands import portal
from mini_concierge.cli.commands import minitest
from mini_concierge.cli.commands import dossier
from mini_concierge.cli.commands import cab
from mini_concierge.cli.commands import tubz_cmd
from mini_concierge.cli.commands import forge
from mini_concierge.cli.commands import intake_v2
from mini_concierge.cli.commands import mission as mission_cmd
from mini_concierge.cli.commands import revenue as revenue_cmd
from mini_concierge.cli.commands import tokens as tokens_cmd
from mini_concierge.cli.commands import mvp  # noqa: E402 — follows this file's intentional import-after-sys-setup pattern



import click
from typer.core import TyperGroup

class CategorizedGroup(TyperGroup):
    def format_help(self, ctx: click.Context, formatter: click.HelpFormatter) -> None:
        from rich.console import Console
        from rich.panel import Panel
        from rich.table import Table
        from mini_concierge.cli.core.cab_driver import CabDriverEducator

        console = Console()
        console.print()
        
        # Display the CabDriver Educator Panel
        console.print(CabDriverEducator.generate_guidance_panel("CLI Help Invitation"))
        console.print()

        console.print(Panel.fit(
            "[bold cyan]miniConcierge CLI Suite[/bold cyan]\n"
            "[dim]Hyper-Dimensional Deterministic Orchestrator[/dim]",
            border_style="cyan"
        ))

        console.print("\n[bold]Usage:[/bold] [green]python -m cli.main[/green] [cyan][OPTIONS] COMMAND [ARGS]...[/cyan]\n")

        # Global Options Table
        opt_table = Table(title="Global Options", show_header=True, header_style="bold magenta", box=None)
        opt_table.add_column("Option", style="cyan")
        opt_table.add_column("Type/Value", style="green")
        opt_table.add_column("Description", style="dim")

        for param in self.get_params(ctx):
            if isinstance(param, click.Option):
                opts = ", ".join(param.opts)
                opt_type = param.metavar or (param.type.name if param.type else "FLAG")
                opt_table.add_row(opts, opt_type, param.help or "")

        console.print(opt_table)
        console.print()

        # Command Categories
        categories = {
            "⚡ Core Sandbox & Execution": ["run", "execution", "worker", "mission", "revenue"],
            "🛡️ Audit & Verification": ["ledger", "audit", "civ", "dossier", "intake-v2"],
            "🔍 Observability & Telemetry": ["sentinel", "tokens"],
            "🔒 Configuration & Security": ["vault", "keygen"],
            "📦 Build & Package": ["pack", "minibuild", "dag", "portal", "forge", "tubz"],
            "⚙️ System & Utilities": ["docs", "system", "matrix", "hdc", "slm", "minitest"]
        }

        # Get all subcommands
        subcommands = {cmd_name: self.get_command(ctx, cmd_name) for cmd_name in self.list_commands(ctx)}

        for cat_name, cmd_list in categories.items():
            cat_table = Table(show_header=True, header_style="bold yellow", box=None)
            cat_table.add_column("Command Namespace", style="bold cyan", width=25)
            cat_table.add_column("Description", style="white")

            for cmd_name in cmd_list:
                cmd_obj = subcommands.get(cmd_name)
                if cmd_obj:
                    cat_table.add_row(cmd_name, cmd_obj.help or "")

            console.print(Panel(cat_table, title=cat_name, title_align="left", border_style="dim"))
            console.print()

        console.print("[dim]Use 'python -m cli.main <command> --help' for details on specific commands.[/dim]\n")

app = typer.Typer(
    name="miniConcierge",
    help="miniConcierge CLI Suite: Hyper-Dimensional Deterministic Orchestrator",
    add_completion=False,
    cls=CategorizedGroup
)
console = Console()

# Mount namespaces — each group registered exactly once
app.add_typer(pack.app,       name="pack",       help="Manage Prompt Packs, WORM Capsules, and TUBz extraction")
app.add_typer(run.app,        name="run",         help="Holographic Virtual Machine (HVM) Sandbox Execution")
app.add_typer(ledger.app,     name="ledger",      help="Cryptographic Audit Ledger and Temporal Rewind Engine")
app.add_typer(civ.app,        name="civ",         help="Formal Verification Layer (ΩΣ-CIV) and Compliance")
app.add_typer(keygen.app,     name="keygen",      help="Manage Ed25519 cryptographic keys")
app.add_typer(dag.app,        name="dag",         help="Manage planning DAG graphs and compliance sealing")
app.add_typer(vault.app,      name="vault",       help="Manage secure vault storage, vector syncs, and compliance diffs")
app.add_typer(audit.app,      name="audit",       help="Verify system ledgers, execution matrices, and zero-drift properties")
app.add_typer(docs_cmd.app,   name="docs",        help="Manage repository documentation builds and scheduling")
app.add_typer(system_cmd.app, name="system",      help="Control repository-wide continuous integration build pipelines")
app.add_typer(execution.app,  name="execution",   help="HVM Sandbox execution and Temporal Forensics")
app.add_typer(worker.app,     name="worker",      help="Distributed Worker Pooling and Spectral Introspection")
app.add_typer(minibuild.app,  name="minibuild",   help="Continuous Build Engine for sealed TUBz Execution Matrices")
app.add_typer(matrix.app,     name="matrix",      help="Omni-Dimensional Matrix Deployment Diagnostics")
if hdc is not None:
    app.add_typer(hdc.app,        name="hdc",         help="Hyperdimensional Core hypervector operations and capacity bounds")
app.add_typer(slm.app,        name="slm",         help="Local Semantic Encoder and Adapter surface operations")
app.add_typer(minitest.app,   name="minitest",    help="Pipeline integration test suite and auditable WORM sealing")
app.add_typer(sentinel.app,   name="sentinel",    help="SENTINEL Telemetry Engine & Live Watch Inspector")
app.add_typer(portal.app,     name="portal",      help="Interactive Portal builder and Naming configuration wizard")
app.add_typer(dossier.app,    name="dossier",     help="Manage high-resolution Dossiers and perform interactive/non-interactive updates")
app.add_typer(cab.app,        name="cab",         help="CabDriver: routing, education, portal boundary and MiniSLM help")
app.add_typer(tubz_cmd.app,   name="tubz",        help="CabDriver Binary TUBz Asset Management")
app.add_typer(forge.app,      name="forge",       help="Forge — Artifact Builder + Deliverable Compiler (canonical ArtifactType→Adapter→Renderer→Verified Deliverable)")
app.add_typer(intake_v2.app,  name="intake-v2",   help="IntakeV2 — canonical contract validation, hashing, inspection")
app.add_typer(mission_cmd.app, name="mission",    help="Durable mission runs: create/inspect/run/replay/verify over the S1 governed lifecycle")
app.add_typer(revenue_cmd.app, name="revenue",    help="Direct revenue acquisition corridor: opportunity→mission→receipt")
app.add_typer(tokens_cmd.app,  name="tokens",     help="SENTINEL token metric machine: configured budget, usage ledger, governance, receipts, replay")
app.add_typer(mvp.app,        name="mvp",         help="MVP reference-mission operator path (Mission 02 UI/CLI slice)")


# Global states
state: dict[str, object] = {
    "verbose": False,
    "config": None,
    "format": "rich",
    "no_color": False,
}


@app.callback()
def main(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose logging context"),
    config: Optional[str] = typer.Option(None, "--config", "-c", help="Path to miniconcierge.toml overrides"),
    log_level: str = typer.Option(
        "INFO",
        "--log-level",
        help="Set logging level",
        case_sensitive=False,
        show_choices=True,
        metavar="[DEBUG|INFO|WARNING|ERROR|CRITICAL]",
    ),
    log_file: Optional[str] = typer.Option(
        None,
        "--log-file",
        help="Write structured JSON logs to this file (also: MINICONCIERGE_LOG_FILE)",
        envvar="MINICONCIERGE_LOG_FILE",
    ),
    no_color: bool = typer.Option(False, "--no-color", help="Disable Rich color output"),
    output_format: str = typer.Option(
        "rich",
        "--format",
        help="Output format",
        case_sensitive=False,
        show_choices=True,
        metavar="[rich|json|yaml|plain]",
    ),
) -> None:
    """
    miniConcierge CLI Suite
    """
    # Validate log level before configuring logging
    if log_level.upper() not in _VALID_LOG_LEVELS:
        Console().print(
            f"[bold red][ERROR] Invalid --log-level {log_level!r}. "
            f"Choose from: {', '.join(sorted(_VALID_LOG_LEVELS))}[/bold red]"
        )
        raise typer.Exit(code=2)

    logging_cfg.configure(level=log_level.upper(), log_file=log_file)

    if verbose:
        console.print("[dim]Verbose mode enabled.[/dim]")

    state["verbose"] = verbose
    state["config"] = config
    state["format"] = output_format
    state["no_color"] = no_color


if __name__ == "__main__":
    app()
