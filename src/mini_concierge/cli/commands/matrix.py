import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from mini_concierge.cli.core.matrix_engine import run_global_diagnostics

app = typer.Typer(
    rich_markup_mode="rich",
    epilog="[dim]Examples:[/dim]\n  [cyan]matrix diagnostics[/cyan]\n  [cyan]matrix dashboard[/cyan]"
)
console = Console()

STATUS_COLORS = {
    "ONLINE": "bold green",
    "NOMINAL": "bold green",
    "WARNING": "bold yellow",
    "OFFLINE": "bold red",
    "CRITICAL": "bold red",
    "DEGRADED": "bold red",
    "FULLY OPERATIONAL": "bold green",
    "NOMINAL WITH WARNINGS": "bold yellow",
}

STATUS_ICONS = {
    "ONLINE": "[green]✔[/green]",
    "NOMINAL": "[green]✔[/green]",
    "WARNING": "[yellow]⚠[/yellow]",
    "OFFLINE": "[red]✘[/red]",
    "CRITICAL": "[red]✘[/red]",
}

@app.command("diagnostics")
def diagnostics() -> None:
    """
    Execute a global Omni-Dimensional health sweep across all miniConcierge subsystems.
    """
    console.print("\n[bold cyan]Initializing Omni-Dimensional Matrix Diagnostics...[/bold cyan]\n")

    try:
        result = run_global_diagnostics()
        checks = result["checks"]
        matrix_state = result["matrix_state"]
        timestamp = result["timestamp"]

        # Build diagnostic table
        table = Table(
            title="miniConcierge Matrix Integrity Report",
            header_style="bold magenta",
            show_lines=True
        )
        table.add_column("Subsystem", style="cyan", min_width=28)
        table.add_column("Status", min_width=10)
        table.add_column("Detail", style="dim")

        for check in checks:
            icon = STATUS_ICONS.get(check["status"], "?")
            status_color = STATUS_COLORS.get(check["status"], "white")
            table.add_row(
                check["subsystem"],
                f"{icon} [{status_color}]{check['status']}[/{status_color}]",
                check["detail"]
            )

        console.print(table)

        # Overall matrix banner
        state_color = STATUS_COLORS.get(matrix_state, "white")
        banner_text = Text(justify="center")
        banner_text.append(f"MATRIX STATE: {matrix_state}", style=state_color)
        banner_text.append(f"\n{timestamp}", style="dim")

        border_style = "green" if matrix_state == "FULLY OPERATIONAL" else (
            "yellow" if "WARNING" in matrix_state else "red"
        )

        console.print(Panel(banner_text, border_style=border_style, padding=(1, 4)))

        if matrix_state != "FULLY OPERATIONAL":
            raise typer.Exit(code=1)

    except typer.Exit:
        raise
    except Exception as e:
        console.print(f"[bold red]Diagnostic Fault:[/bold red] {str(e)}")
        raise typer.Exit(code=1) from e


@app.command("dashboard")
def dashboard(
    refresh: float = typer.Option(
        2.0, "--refresh", "-r", help="Refresh interval in seconds"
    )
) -> None:
    """
    Launch a real-time, interactive terminal dashboard monitoring matrix health.
    """
    from mini_concierge.cli.core.dashboard_engine import start_dashboard_loop
    start_dashboard_loop(refresh_interval=refresh)

