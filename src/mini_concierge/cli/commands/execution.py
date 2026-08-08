import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from mini_concierge.cli.core.hvm_engine import execute_sandboxed, get_forensic_trace

app = typer.Typer(
    rich_markup_mode="rich",
    epilog="[dim]Examples:[/dim]\n  [cyan]execution sandbox my_intent.py[/cyan]\n  [cyan]execution audit-trail run-abc123[/cyan]"
)
console = Console()

@app.command("sandbox")
def sandbox(
    target: str = typer.Argument(..., help="Path to the ALPOmega script to execute"),
    timeout: int = typer.Option(10, "--timeout", "-t", help="Timeout in seconds")
):
    """
    Execute a target script securely within the HVM Sandbox.
    """
    console.print(f"[bold cyan]Initializing HVM Sandbox for target:[/bold cyan] {target}")
    try:
        run_id = execute_sandboxed(target, timeout)
        console.print(f"[bold green][OK][/bold green] Sandbox execution complete. Run ID: [bold yellow]{run_id}[/bold yellow]")
        console.print(f"To view the forensic audit trail, run: [bold]python -m cli.main execution audit-trail {run_id}[/bold]")
    except Exception as e:
        console.print(f"[bold red]HVM Fault:[/bold red] {str(e)}")

@app.command("audit-trail")
def audit_trail(
    run_id: str = typer.Argument(..., help="The Run ID to inspect")
):
    """
    Retrieve and format the forensic trace from the system ledger.
    """
    try:
        trace = get_forensic_trace(run_id)
        
        status = trace.get("status", "UNKNOWN")
        status_color = "green" if status == "COMPLETED" else "red" if status in ("FAILED", "ERROR") else "yellow"
        
        table = Table(title=f"Forensic Trace: {run_id}", show_header=True, header_style="bold magenta")
        table.add_column("Metric")
        table.add_column("Value")
        
        table.add_row("Timestamp", str(trace.get("timestamp")))
        table.add_row("Target", str(trace.get("target")))
        table.add_row("Status", f"[{status_color}]{status}[/{status_color}]")
        table.add_row("Exit Code", str(trace.get("exit_code")))
        table.add_row("Duration", f"{trace.get('duration_sec')}s")
        
        console.print(table)
        
        if trace.get("stdout"):
            console.print(Panel(trace["stdout"], title="STDOUT", border_style="cyan"))
        if trace.get("stderr"):
            console.print(Panel(trace["stderr"], title="STDERR", border_style="red"))
            
    except Exception as e:
        console.print(f"[bold red]Audit Fault:[/bold red] {str(e)}")
