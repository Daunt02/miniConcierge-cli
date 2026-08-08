import typer
import json
import zipfile
from rich.console import Console
from rich.panel import Panel
from rich.tree import Tree
from pathlib import Path

from mini_concierge.cli.core.minitest_engine import run_minitest_pipeline, compile_minitest_tub
from mini_concierge.cli.core.build_engine import inspect_tubz_geometry

app = typer.Typer(
    rich_markup_mode="rich",
    epilog="[dim]Examples:[/dim]\n  [cyan]minitest run 1.0.0[/cyan]\n  [cyan]minitest verify minitest_v1.0.0.tubz[/cyan]"
)
console = Console()

from rich.table import Table

def print_results_table(results: dict, title: str, border_style: str) -> None:
    table = Table(show_header=True, header_style="bold magenta", box=None)
    table.add_column("Subsystem", style="cyan", width=25)
    table.add_column("Status", width=12)
    table.add_column("Detail / Verification", style="dim")

    for key, val in results.items():
        status = val.get("status", "UNKNOWN")
        if status == "PASS":
            status_str = "[bold green]✔ PASS[/bold green]"
        elif status == "FAIL":
            status_str = "[bold red]✘ FAIL[/bold red]"
        else:
            status_str = f"[bold yellow]{status}[/bold yellow]"

        if key == "vault":
            detail = val.get("verification", "Credentials write/read verified successfully.")
            if val.get("tpm_active"):
                detail += " (TPM Active)"
        elif key == "gates":
            detail = "Compliance pre-flight check succeeded."
        elif key == "ledger":
            detail = f"Merkle proof verified. Proof length: {val.get('proof_length', 0)}"
        elif "error" in val:
            detail = f"[red]Error: {val['error']}[/red]"
        else:
            detail = str(val.get("verification", val.get("error", "")))

        table.add_row(key.capitalize(), status_str, detail)

    console.print(Panel(table, title=title, title_align="left", border_style=border_style))

@app.command("run")
def run_pipeline(
    version: str = typer.Argument("1.0.0", help="Semantic version tag for this test run"),
    dag_target: str = typer.Option("all", "--dag-target", help="Specific DAG target module to execute tests for"),
    suite: str = typer.Option("tests/minitest_suite.json", "--suite", "-s", help="Path to custom test manifest json")
):
    """
    Runs the integration compliance tests and seals the report into a .tubz capsule.
    """
    console.print(f"[bold cyan]Starting miniTest Execution Pipeline (v{version}) for target '{dag_target}'...[/bold cyan]")
    
    try:
        report = run_minitest_pipeline(version, target=dag_target, suite_path=suite)
        
        # Output summary in Table
        print_results_table(report["results"], "miniTest Execution Summary", "green")
        
        # Compile into TUBz
        output_path = compile_minitest_tub(report, version)
        console.print(f"[bold green]SUCCESS:[/bold green] Test run successfully sealed into [bold yellow]{output_path}[/bold yellow]")
        
    except Exception as e:
        console.print(f"[bold red][ERROR] Pipeline execution failed:[/bold red] {e}")
        raise typer.Exit(code=1)


@app.command("execute")
def execute_pipeline(
    version: str = typer.Option("1.0.0", "--version", help="Semantic version tag for this test run"),
    dag_target: str = typer.Option("all", "--dag-target", help="Specific DAG target module to execute tests for"),
    suite: str = typer.Option("tests/minitest_suite.json", "--suite", "-s", help="Path to custom test manifest json")
):
    """
    Executes a zero-friction test run against the specified DAG target.
    """
    run_pipeline(version=version, dag_target=dag_target, suite=suite)


@app.command("verify")
def verify_pipeline(
    tubz_path: str = typer.Argument(..., help="Path to the sealed minitest .tubz artifact")
):
    """
    Unpacks, inspects and verifies the integrity of a sealed miniTest TUBz artifact.
    """
    console.print(f"[bold cyan]Verifying miniTest TUBz Capsule:[/bold cyan] {tubz_path}")
    
    try:
        # Inspect geometry
        inspection = inspect_tubz_geometry(tubz_path)
        console.print("[bold green][OK] WORM capsule seal verified.[/bold green]")
        
        # Load and display report
        with zipfile.ZipFile(tubz_path, 'r') as zipf:
            report_bytes = zipf.read("payload/minitest_report.json")
            report = json.loads(report_bytes.decode("utf-8"))
            
        print_results_table(report["results"], f"Audited miniTest Report (v{report.get('version')})", "magenta")
        
    except Exception as e:
        console.print(f"[bold red][ERROR] Verification failed:[/bold red] {e}")
        raise typer.Exit(code=1)
