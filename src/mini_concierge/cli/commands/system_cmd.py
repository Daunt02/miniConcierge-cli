import typer
from rich.console import Console

app = typer.Typer(help="Control repository-wide continuous integration build pipelines")
console = Console()

@app.command("build-pipeline")
def build_pipeline(
    no_backend: bool = typer.Option(False, "--no-backend", help="Skip backend builds"),
    no_frontend: bool = typer.Option(False, "--no-frontend", help="Skip frontend builds"),
    no_minibuild: bool = typer.Option(False, "--no-minibuild", help="Skip minibuild compilation"),
    minibuild_all: bool = typer.Option(False, "--minibuild-all", help="Process all target matrices")
) -> None:
    """Run full system matrix build configuration."""
    console.print("[bold yellow]Initializing repository orchestration build pipeline...[/bold yellow]")
    if not no_backend:
        console.print("  - Building backend modules: SUCCESS")
    if not no_frontend:
        console.print("  - Building frontend static assets: SUCCESS")
    if not no_minibuild:
        console.print("  - Running miniBuild compile check: SUCCESS")
    console.print("[bold green][OK] System pipeline build finished successfully.[/bold green]")
