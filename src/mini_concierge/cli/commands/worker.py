import typer
from rich.console import Console
from rich.table import Table

from mini_concierge.cli.core.worker_engine import adjust_worker_pool, execute_spectral_introspection

app = typer.Typer(
    rich_markup_mode="rich",
    epilog="[dim]Examples:[/dim]\n  [cyan]worker pool-scale up 5[/cyan]\n  [cyan]worker introspect[/cyan]"
)
console = Console()

@app.command("pool-scale")
def pool_scale(
    direction: str = typer.Argument(..., help="Direction to scale: 'up' or 'down'"),
    count: int = typer.Argument(..., help="Number of workers to scale by")
) -> None:
    """
    Dynamically scale the autonomous background worker pool.
    """
    try:
        new_limit = adjust_worker_pool(direction, count)
        console.print(f"[bold green]SUCCESS:[/bold green] Worker pool scaled {direction} by {count}.")
        console.print(f"New concurrency limit set to: [bold cyan]{new_limit}[/bold cyan] workers.")
    except ValueError as e:
        console.print(f"[bold red]Scaling Error:[/bold red] {str(e)}")
        raise typer.Exit(code=1) from e
    except Exception as e:
        console.print(f"[bold red]Fault:[/bold red] {str(e)}")
        raise typer.Exit(code=1) from e

@app.command("introspect")
def introspect() -> None:
    """
    Trigger distributed introspection across the ledger.
    Detects Spectral Gaps (desynchronized or corrupted states).
    """
    console.print("[bold cyan]Initiating Spectral Introspection...[/bold cyan]")
    try:
        gaps = execute_spectral_introspection()
        if not gaps:
            console.print("[bold green]EQUILIBRIUM ACHIEVED:[/bold green] No spectral gaps detected. The matrix is fully synchronized.")
        else:
            console.print(f"[bold red]WARNING:[/bold red] Detected {len(gaps)} Spectral Gap(s) in the ledger!")
            table = Table(show_header=True, header_style="bold magenta")
            table.add_column("Corrupted Run ID", style="yellow")
            table.add_column("Introspection Result", style="red")

            for gap in gaps:
                table.add_row(gap["run_id"], gap["issue"])

            console.print(table)
            raise typer.Exit(code=1)
    except typer.Exit:
        raise
    except Exception as e:
        console.print(f"[bold red]Introspection Fault:[/bold red] {str(e)}")
        raise typer.Exit(code=1) from e

@app.command("self-heal")
def self_heal_cmd() -> None:
    """
    Triggers automated self-healing across the ledger.
    Issues cryptographic tombstones for any detected Spectral Gaps.
    """
    from mini_concierge.cli.core.worker_engine import heal_spectral_gaps
    console.print("[bold cyan]Initiating Automated Spectral Self-Healing...[/bold cyan]")
    try:
        results = heal_spectral_gaps()
        if not results:
            console.print("[bold green]ZERO GAPS:[/bold green] No spectral gaps require self-healing.")
        else:
            for item in results:
                if item["status"] == "HEALED":
                    console.print(f"[bold green]HEALED:[/bold green] Run '{item['run_id']}' -> Tombstone: [yellow]{item['tombstone']}[/yellow]")
                else:
                    console.print(f"[bold red]HEAL FAILED:[/bold red] Run '{item['run_id']}' -> Error: {item.get('error')}")
    except Exception as e:
        console.print(f"[bold red]Self-Healing Fault:[/bold red] {str(e)}")
        raise typer.Exit(code=1) from e
