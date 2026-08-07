import typer
import tempfile
import shutil
import os
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from cli.core.fractal_manager import extract_tubz
from cli.core.hvm import HolographicVirtualMachine
from cli.core.hdc import ChronologicalLedger

app = typer.Typer(help="Holographic Virtual Machine (HVM) Sandbox Runtime")
console = Console()

@app.command("execute")
def hvm_execute(
    tubz_path: str = typer.Argument(..., help="Path to the TUBz WORM capsule"),
    entrypoint: str = typer.Option("plugin.py", "--entrypoint", "-e", help="The Python file inside the TUBz to execute")
):
    """
    Executes a WORM-sealed TUBz capsule within the HVM Sandbox.
    Intercepts I/O to prevent host filesystem corruption.
    """
    hvm = HolographicVirtualMachine()
    
    with tempfile.TemporaryDirectory() as temp_dir:
        try:
            # 1. Verify WORM seal and extract the geometry to a safe temp space
            with console.status("[bold yellow]HVM: Verifying WORM seal and initializing quantum state...[/bold yellow]"):
                extract_tubz(tubz_path, temp_dir)
            
            entry_path = Path(temp_dir) / entrypoint
            if not entry_path.exists():
                console.print(f"[bold red][ERROR] Entrypoint {entrypoint} not found in TUBz payload.[/bold red]")
                raise typer.Exit(code=1)
                
            code_payload = entry_path.read_text(encoding='utf-8')
            
            # 2. Execute within HVM context
            console.print(Panel(f"Executing [bold cyan]{tubz_path}[/bold cyan] -> [bold yellow]{entrypoint}[/bold yellow] in HVM Sandbox", border_style="green"))
            
            # Switch cwd to the temp_dir so relative imports or reads work
            original_cwd = os.getcwd()
            os.chdir(temp_dir)
            
            try:
                hvm.execute_plugin(code_payload, {"__name__": "__main__", "__inproc__": True})
            finally:
                os.chdir(original_cwd)
                
            console.print("\n[bold green][OK] Execution completed inside HVM.[/bold green]")
            
            # 3. Report state drift
            if hvm.state_drifts > 0:
                console.print(f"[bold yellow]WARNING: {hvm.state_drifts} state drift(s) intercepted.[/bold yellow]")
                table = Table("Virtual File Path", "Intercepted Content Size", title="Holographic File System State")
                for path, content in hvm.virtual_fs.items():
                    table.add_row(str(path), f"{len(content)} bytes")
                console.print(table)
                
                # Push state drifts to miniHDC ledger
                ledger = ChronologicalLedger()
                ledger.record_execution(tubz_path, hvm.virtual_fs)
                console.print("[bold cyan]miniHDC:[/bold cyan] State drifts securely recorded to Chronological Ledger.")
            else:
                console.print("[bold green]Zero state drifts detected. Host remains uncorrupted.[/bold green]")
                
        except Exception as e:
            console.print(f"[bold red][ERROR] HVM Execution Fault:[/bold red] {e}")
            raise typer.Exit(code=1)

@app.command("workflow")
def run_workflow_cmd(
    intent: str = typer.Argument(..., help="Natural language intent string"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Simulate execution without modifying state")
):
    """
    Executes a bounded 3-Agent workflow (Planner -> Executor -> Verifier).
    """
    from cli.core.orchestrator import BoundedAgentOrchestrator
    console.print(f"[bold cyan]Initiating 3-Agent Bounded Workflow:[/bold cyan] '{intent}'")
    try:
        orchestrator = BoundedAgentOrchestrator(dry_run=dry_run)
        res = orchestrator.run_workflow(intent)
        verification = res["verification"]
        
        console.print(Panel(
            f"DAG ID: [yellow]{res['dag']['dagId']}[/yellow]\n"
            f"Verified: [bold green]{verification['is_verified']}[/bold green]\n"
            f"Completed Nodes: {verification['completed_nodes']}/{verification['total_nodes']}\n"
            f"Trace Hash: [dim]{verification['trace_hash']}[/dim]",
            title="3-Agent Workflow Verification",
            border_style="magenta"
        ))
    except Exception as e:
        console.print(f"[bold red][ERROR] Workflow Execution Fault:[/bold red] {e}")
        raise typer.Exit(code=1)
