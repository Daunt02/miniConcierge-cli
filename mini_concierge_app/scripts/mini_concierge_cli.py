"""Root entry‑point for the miniConcierge Typer CLI.

This script creates the top‑level Typer app, loads the global configuration,
registers sub‑commands (vault, pack, worker, …), and defines global options.
"""

from __future__ import annotations

import pathlib
import sys
from typing import Optional

import typer
from rich.console import Console
from rich.traceback import install as rich_traceback_install

# Local imports – the package must be importable (editable install or PYTHONPATH)
from mini_concierge.config import GlobalConfig, load_config
from mini_concierge.utils import console, log_event
try:
    from telemetry import log_event as telemetry_log_event
except ImportError:
    telemetry_log_event = None

from mini_concierge.commands import (
    vault_app,
    pack_app,
    worker_app,
    system_app,
    ui_app,
    audit_app,
    reports_app,
    execution_app,
    alpomega_app,
    civ_app,
    minibuild_app,
    docs_app,
    ledger_app,
    scrape_app,
)

# Install nicer tracebacks for developers
rich_traceback_install(show_locals=True)

# ----------------------------------------------------------------------
# Global Typer application
# ----------------------------------------------------------------------
app = typer.Typer(
    name="mini_concierge",
    help="Typed CLI for AI orchestration & governance (miniConcierge).",
    add_completion=False,
)

# Register sub‑apps (namespaces)
app.add_typer(vault_app, name="vault")
app.add_typer(pack_app, name="pack")
app.add_typer(worker_app, name="worker")
app.add_typer(system_app, name="system")
app.add_typer(ui_app, name="ui")
app.add_typer(audit_app, name="audit")
app.add_typer(reports_app, name="reports")
app.add_typer(execution_app, name="execution")
app.add_typer(alpomega_app, name="alpomega")
app.add_typer(civ_app, name="civ")
app.add_typer(minibuild_app, name="minibuild")
app.add_typer(docs_app, name="docs")
app.add_typer(ledger_app, name="ledger")
app.add_typer(scrape_app, name="scrape")


# ----------------------------------------------------------------------
# Root Level Commands
# ----------------------------------------------------------------------
@app.command("init")
def cli_init() -> None:
    """Initialize the local vaults (prompt_vault, miniHDC_vault, scripts)."""
    console.print("[green]Initializing local vaults and scaffolding directories...[/green]")
    
    import os
    os.makedirs("prompt_vault", exist_ok=True)
    os.makedirs("miniHDC_vault", exist_ok=True)
    
    config_file = pathlib.Path("miniconcierge.toml")
    if not config_file.exists():
        with open(config_file, "w", encoding="utf-8") as f:
            f.write('log_level = "INFO"\nledger_path = "ledger.json"\n\n[worker_pool]\nmax_workers = 4\n')
        console.print(f"[green]Scaffolded {config_file}[/green]")
        
    # Write init event to WORM ledger
    from mini_concierge.services.ledger import Ledger
    ledger = Ledger()
    ledger.append("INITIALIZED", {"status": "success"})
    
    console.print("[green]Initialization complete. Workspace ready.[/green]")

@app.command("status")
def status() -> None:
    """Check system status and generated operational logs."""
    console.print("[cyan]System status: OK[/cyan]")
    
    import os
    from mini_concierge.services.ledger import Ledger
    
    prompt_count = len(os.listdir("prompt_vault")) if os.path.exists("prompt_vault") else 0
    vault_count = len(os.listdir("miniHDC_vault")) if os.path.exists("miniHDC_vault") else 0
    
    ledger = Ledger()
    all_events = ledger.read_all()
    last_event = all_events[-1] if all_events else {"event_type": "None", "timestamp": "N/A"}
    
    console.print(f"  Prompt Packs Registered: {prompt_count}")
    console.print(f"  Vault Capsules Archived: {vault_count}")
    console.print(f"  WORM Ledger Length:      {len(all_events)}")
    console.print(f"  Last Logged Event:       [green]{last_event.get('event_type')}[/green] at {last_event.get('timestamp')}")

@app.command("health")
def health() -> None:
    """Run baseline diagnostics for the environment."""
    console.print("[green]Running baseline diagnostics...[/green]")
    
    import os
    from mini_concierge.services.performance_guard import PerformanceGuard
    
    metrics = PerformanceGuard.measure_resource_usage()
    console.print(f"  [cyan]CPU Usage:[/cyan]    {metrics.get('cpuPct')}%")
    console.print(f"  [cyan]Memory Usage:[/cyan] {metrics.get('memoryMb')} MB")
    
    # Check for keys
    private_key_exists = os.path.exists("private.pem")
    console.print(f"  [cyan]Ed25519 Key:[/cyan]  {'[green]REGISTERED[/green]' if private_key_exists else '[yellow]MISSING[/yellow]'}")
    
    # Check ledger file
    ledger_exists = os.path.exists("ledger.json")
    console.print(f"  [cyan]WORM Ledger:[/cyan]  {'[green]ACTIVE[/green]' if ledger_exists else '[yellow]NOT INITIALIZED[/yellow]'}")
    
    console.print("[green]Diagnostics completed.[/green]")



# ----------------------------------------------------------------------
# Global options – injected into every command via the callback
# ----------------------------------------------------------------------
@app.callback()
def global_options(
    ctx: typer.Context,
    verbose: bool = typer.Option(
        False,
        "-v",
        "--verbose",
        help="Enable verbose output (DEBUG level).",
        envvar="MINICONCIERGE_VERBOSE",
    ),
    config: Optional[pathlib.Path] = typer.Option(
        None,
        "--config",
        "-c",
        help="Path to a TOML configuration file (default: ./miniconcierge.toml).",
        envvar="MINICONCIERGE_CONFIG",
    ),
) -> None:
    """
    Global callback executed before any sub‑command.

    It loads the configuration, sets the console log level, and stores the
    configuration in the Typer context for downstream use.
    """
    # If the user only invokes a root command like `init` or `status` directly,
    # we don't necessarily want to fail if the config doesn't exist yet.
    # However, for simplicity in the scaffold, we just try loading it.
    config_path = config or pathlib.Path.cwd() / "miniconcierge.toml"
    try:
        # Avoid crashing on 'init' if miniconcierge.toml does not exist
        if ctx.invoked_subcommand == "init" and not config_path.exists():
            cfg = GlobalConfig()
        else:
            cfg = load_config(config_path)
    except FileNotFoundError:
        # Fallback to defaults if file is missing, or raise an error.
        cfg = GlobalConfig()
    except Exception as exc:
        console.print(f"[bold red]Failed to load config:[/bold red] {exc}")
        raise typer.Exit(code=1)

    # Store config and other globals in the context (`obj`) for later commands
    ctx.obj = {"config": cfg, "verbose": verbose}

    # Adjust console log level
    if verbose:
        console.level = "DEBUG"
        console.print("[green]Verbose mode enabled[/green]")

    # Log the startup event (used by the ledger service)
    log_event("CLI_START", {"config_path": str(config_path), "verbose": verbose})
    if telemetry_log_event:
        telemetry_log_event("CLI_COMMAND", {"subcommand": ctx.invoked_subcommand, "config_path": str(config_path)})



# ----------------------------------------------------------------------
# Main entry point
# ----------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    """
    Run the Typer app.  This tiny wrapper makes the script import‑safe for
    testing (`typer.testing.CliRunner`) and enables a custom exit code.
    """
    try:
        # typer.main exits with SystemExit; capture the code.
        app(argv)
    except SystemExit as exc:
        return exc.code
    # If we get here something unexpected happened
    console.print("[bold red]Unexpected error – exiting with code 1[/bold red]")
    return 1


if __name__ == "__main__":
    sys.exit(main())
