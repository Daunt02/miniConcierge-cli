import typer
from pathlib import Path
from mini_concierge.core.history_simulator import HistorySimulator
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.tree import Tree
import json
from mini_concierge.cli.core.build_engine import (
    compile_tubz_artifact,
    inspect_tubz_geometry,
    start_daemon,
    stop_daemon,
    get_daemon_status
)

app = typer.Typer(
    rich_markup_mode="rich",
    epilog="[dim]Examples:[/dim]\n  [cyan]minibuild run ./my_pack 1.0.0[/cyan]\n  [cyan]minibuild daemon-start ./my_pack[/cyan]\n  [cyan]minibuild daemon-status[/cyan]"
)
console = Console()

@app.command("run")
def run(
    source_dir: str = typer.Argument(..., help="Path to the directory to compile"),
    version: str = typer.Argument(..., help="Semantic version tag (e.g. 1.0.0)"),
    audit_latency: bool = typer.Option(False, "--audit-latency", help="Audit miniSLM latency during build process")
):
    """
    Compiles a source directory into a sealed WORM TUBz capsule (one-shot build).
    """
    console.print(f"[bold cyan]Initiating miniBuild Compiler for:[/bold cyan] {source_dir} @ v{version}")
    try:
        result = compile_tubz_artifact(source_dir, version)
        console.print(f"[bold green]SUCCESS:[/bold green] Artifact compiled in {result['build_duration_sec']}s")
        console.print(f"Output File: [bold yellow]{result['output_path']}[/bold yellow]")
        if audit_latency:
            import time
            from mini_concierge.cli.core.slm_adapter import get_slm_adapter, SLMUnavailableError
            try:
                adapter = get_slm_adapter()
            except SLMUnavailableError as e:
                console.print(f"[bold yellow]LATENCY AUDIT SKIPPED:[/bold yellow] {e}")
            else:
                start_t = time.perf_counter()
                adapter.encode("audit test", seed=42)
                lat = (time.perf_counter() - start_t) * 1000.0
                if lat > 15.0:
                    console.print(f"[bold red]LATENCY AUDIT FAILED:[/bold red] Reflex latency {lat:.2f}ms exceeds 15ms target budget.")
                    raise Exception("Latency budget violated")
                console.print(f"[bold green]LATENCY AUDIT PASSED:[/bold green] Reflex latency {lat:.2f}ms conforms to 15ms target.")
    except Exception as e:
        console.print(f"[bold red]Compiler Fault:[/bold red] {str(e)}")
        raise typer.Exit(code=1)

@app.command("view-tubz")
def view_tubz(
    tubz_path: str = typer.Argument(..., help="Path to the compiled .tubz artifact")
):
    """
    Introspects the geometric poetry of a TUBz artifact natively.
    """
    console.print(f"[bold cyan]Introspecting TUBz Geometry:[/bold cyan] {tubz_path}")
    try:
        inspection = inspect_tubz_geometry(tubz_path)
        manifest = inspection["manifest"]
        
        # Display Manifest Panel
        manifest_panel = Panel(
            json.dumps(manifest, indent=2), 
            title="TUB_MANIFEST.json", 
            border_style="magenta"
        )
        console.print(manifest_panel)
        
        # Display Geometric Tree
        tree = Tree(f"[bold yellow]{tubz_path}[/bold yellow]")
        
        for path in inspection["geometry"]:
            tree.add(f"[dim]{path}[/dim]")
            
        console.print(tree)

        # Display Hypervector Geometry statistics
        h_vec = inspection.get("hypervector")
        if h_vec:
            positives = sum(1 for x in h_vec if x > 0)
            negatives = sum(1 for x in h_vec if x < 0)
            # Create a string representation of the first 32 dimensions (+ and - signs)
            visual_slice = "".join("+" if val > 0 else "-" for val in h_vec[:64])
            
            hv_summary = (
                f"[bold cyan]Dimensions:[/bold cyan] {len(h_vec)}\n"
                f"[bold cyan]Superposition Distribution:[/bold cyan] {positives} (+1), {negatives} (-1)\n"
                f"[bold cyan]Vector Fingerprint (first 64d):[/bold cyan] [yellow]{visual_slice}[/yellow]..."
            )
            console.print(Panel(hv_summary, title="Hyperdimensional Sequence Vector (TUBz Geometry)", border_style="cyan"))
        
    except Exception as e:
        console.print(f"[bold red]Introspection Fault:[/bold red] {str(e)}")
        raise typer.Exit(code=1)

@app.command("daemon-start")
def daemon_start_cmd(
    source_dir: str = typer.Option("./", "--source", "-s", help="Source directory to monitor"),
    interval: int = typer.Option(30, "--interval", "-i", help="Poll interval in seconds")
):
    """
    Starts background change-monitoring daemon (records file-change events; does not execute builds).
    """
    state = start_daemon(source_dir, interval)
    console.print(f"[bold green]Change-Monitor Daemon Started:[/bold green] PID {state['pid']} monitoring '{source_dir}'")

@app.command("daemon-stop")
def daemon_stop_cmd():
    """
    Stops the background change-monitoring daemon.
    """
    state = stop_daemon()
    console.print(f"[bold yellow]Change-Monitor Daemon Stopped:[/bold yellow] PID {state.get('pid')}")

@app.command("daemon-status")
def daemon_status_cmd():
    """
    Displays current change-monitor daemon status (PID liveness is verified).
    """
    state = get_daemon_status()
    console.print(Panel(json.dumps(state, indent=2), title="Change-Monitor Daemon Status", border_style="cyan"))

# --------------------------------------------
# New simulate-history command
# --------------------------------------------
@app.command("simulate-history")
def simulate_history(
    c_level: int = typer.Option(4, "--c-level", "-c", help="Recursion depth (0‑4). 0=current only, 4=up to four ancestors."),
    interval: int = typer.Option(60, "--interval", "-i", help="Polling interval in seconds (0 = run once and exit)."),
    output_dir: Path = typer.Option(Path("generated_builds"), "--output-dir", "-o", help="Directory to store simulation artefacts.")
) -> None:
    """Periodically scan the HDC ledger and simulate builds via miniSLM.

    The command walks the local ledger, extracts original prompts, sends them to miniSLM,
    and writes a JSON artefact containing block index, timestamp, original prompt,
    and generated code.
    """
    try:
        from mini_concierge.core.history_simulator import HistorySimulator
    except ModuleNotFoundError as exc:
        console.print("[bold red]History simulation is unavailable:[/bold red] missing core.history_simulator")
        raise typer.Exit(code=1) from exc

    output_dir.mkdir(parents=True, exist_ok=True)
    simulator = HistorySimulator(c_level=c_level, output_dir=output_dir)
    simulator.run(interval)

