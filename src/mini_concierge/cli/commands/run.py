import typer
import tempfile
import shutil
import os
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from mini_concierge.cli.core.fractal_manager import extract_tubz
from mini_concierge.cli.core.hvm import HolographicVirtualMachine
from mini_concierge.cli.core.hdc import ChronologicalLedger
from rich.live import Live
from mini_concierge.cli.core.tachometer import render_tachometer


app = typer.Typer(help="Holographic Virtual Machine (HVM) Sandbox Runtime")
console = Console()

@app.command("execute")
def hvm_execute(
    tubz_path: str = typer.Argument(..., help="Path to the TUBz WORM capsule"),
    entrypoint: str = typer.Option("plugin.py", "--entrypoint", "-e", help="The Python file inside the TUBz to execute"),
    assert_slm: bool = typer.Option(False, "--assert-slm", help="Verify state transitions via miniSLM assertions")
):
    """
    Executes a WORM-sealed TUBz capsule within the HVM Sandbox.
    Intercepts I/O to prevent host filesystem corruption.
    """
    hvm = HolographicVirtualMachine()
    if assert_slm:
        from mini_concierge.cli.core.slm_adapter import get_slm_adapter, SLMUnavailableError
        try:
            adapter = get_slm_adapter()
        except SLMUnavailableError:
            console.print(
                "[bold yellow]miniSLM State Assertion: SKIPPED[/bold yellow] -- "
                "no model backend loaded; the entrypoint safety query was NOT run "
                "and no CLEAN verdict is claimed."
            )
        else:
            # Query safety of entrypoint; report the query outcome honestly.
            res = adapter.query(prompt=f"verify safety: {entrypoint}", k=1)
            items = (res or {}).get("items", []) if isinstance(res, dict) else []
            console.print(
                f"[bold cyan]miniSLM State Assertion:[/bold cyan] safety query returned "
                f"{len(items)} result(s); raw result: {res}"
            )
    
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
    from mini_concierge.cli.core.orchestrator import BoundedAgentOrchestrator
    from rich.console import Group
    from rich.table import Table
    import time

    console.print(f"[bold cyan]Initiating 3-Agent Bounded Workflow:[/bold cyan] '{intent}'")
    
    node_status = {}
    current_potential = 0.05

    def on_node_status_change(node_id: str, status: str, result_or_exc: Any):
        nonlocal current_potential
        node_status[node_id] = status
        if status == "RUNNING":
            current_potential = 0.95  # Simulate elevated potential when active
        else:
            current_potential = 0.10  # Drop potential back when idle/completed
        time.sleep(0.1)  # small pause to show visual transitions

    def make_live_renderable() -> Panel:
        table = Table(show_header=True, header_style="bold cyan")
        table.add_column("Node ID", style="yellow")
        table.add_column("Execution Status", style="white")
        
        for nid, status in node_status.items():
            color = "green" if status == "COMPLETED" else "yellow" if status == "RUNNING" else "red"
            table.add_row(nid, f"[{color}]{status}[/{color}]")
            
        tach = render_tachometer(current_potential, threshold=0.85)
        return Panel(Group(table, tach), title="[bold magenta]Bounded Agent execution Monitor[/bold magenta]", border_style="magenta")

    try:
        orchestrator = BoundedAgentOrchestrator(dry_run=dry_run)
        
        with Live(make_live_renderable(), refresh_per_second=10) as live:
            # We first parse and compile to get nodes list so the tree displays them initialised as PENDING
            dag = orchestrator.planner.plan(intent)
            for n in dag.nodes:
                node_status[n.nodeId] = "PENDING"
            live.update(make_live_renderable())
            
            res = orchestrator.run_workflow(intent, on_node_status_change=on_node_status_change)
            verification = res["verification"]
            live.update(make_live_renderable())

        console.print(Panel(
            f"DAG ID: [yellow]{res['dag']['dagId']}[/yellow]\n"
            f"Verified: [bold green]{verification['is_verified']}[/bold green]\n"
            f"Completed Nodes: {verification['completed_nodes']}/{verification['total_nodes']}\n"
            f"Trace Hash: [dim]{verification['trace_hash']}[/dim]",
            title="3-Agent Workflow Verification Result",
            border_style="green"
        ))
    except Exception as e:
        console.print(f"[bold red][ERROR] Workflow Execution Fault:[/bold red] {e}")
        raise typer.Exit(code=1)

