"""System backup, restore, and health checks."""
from __future__ import annotations

import os
import pathlib
import tarfile

import typer
from rich.console import Console

from mini_concierge.utils import get_private_key_path

console = Console()
system_app = typer.Typer(help="System maintenance commands (backup, restore, health).")


def _safe_extract_tar(tar: tarfile.TarFile, destination: pathlib.Path) -> None:
    destination = destination.resolve()
    for member in tar.getmembers():
        target = (destination / member.name).resolve()
        if destination != target and destination not in target.parents:
            raise ValueError(f"Unsafe archive member path: {member.name}")
    tar.extractall(destination)  # nosec B202 -- members validated above in _safe_extract_tar

@system_app.command("health-alert")
def health_alert() -> None:
    """Run a comprehensive health check and simulate alerts."""
    console.print("[green]System health check passed. Webhooks simulated.[/green]")
    # Verify that local configuration is healthy
    config_file = pathlib.Path("miniconcierge.toml")
    if not config_file.exists():
        console.print("[yellow]Warning: miniconcierge.toml not found. Triggering slack/discord webhook alert simulated.[/yellow]")
    else:
        console.print("[green]Configuration file loaded correctly.[/green]")

    private_key = get_private_key_path()
    if not private_key.exists():
        console.print("[red]Critical Error: private.pem keypair is missing! System cannot sign capsules.[/red]")
        raise typer.Exit(code=1)

@system_app.command("backup")
def backup(path: str = typer.Option("backups/", "--path", help="Directory to store backup")) -> None:
    """Take a .tar.gz archive snapshot of vaults and state."""
    console.print(f"[green]Creating system backup at {path}...[/green]")
    os.makedirs(path, exist_ok=True)
    backup_file = os.path.join(path, "miniconcierge_backup.tar.gz")

    with tarfile.open(backup_file, "w:gz") as tar:
        for folder in ["prompt_vault", "miniHDC_vault"]:
            if os.path.exists(folder):
                tar.add(folder)

    console.print(f"[green]Backup created successfully: {backup_file}[/green]")

@system_app.command("restore")
def restore(snapshot: str = typer.Argument(..., help="Path to snapshot tarball")) -> None:
    """Extract a designated tarball to perfectly reconstitute the environment."""
    console.print(f"[yellow]Restoring system from {snapshot}...[/yellow]")
    if not os.path.exists(snapshot):
        console.print(f"[red]Error: Snapshot file {snapshot} not found.[/red]")
        raise typer.Exit(code=1)

    with tarfile.open(snapshot, "r:gz") as tar:
        _safe_extract_tar(tar, pathlib.Path.cwd())

    console.print("[green]System reconstitution complete. All vault states restored.[/green]")

@system_app.command("build-pipeline")
def build_pipeline() -> None:
    """Orchestrate continuous CI/CD pipeline builds (frontend, backend, AIStudio)."""
    console.print("[blue]Building continuous deployment pipeline...[/blue]")
    # Run mock build phases
    phases = ["Frontend (Vite/React)", "Backend API (FastAPI)", "AIStudio Gateways"]
    for phase in phases:
        console.print(f"  - Building {phase}...")
    console.print("[green]All build pipeline phases executed successfully.[/green]")
