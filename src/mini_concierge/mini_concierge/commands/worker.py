"""Background worker operations."""
from __future__ import annotations

import typer
from rich.console import Console
import pathlib
import os
import json

console = Console()
worker_app = typer.Typer(help="Manage background workers and execution scaling.")

@worker_app.command("pool-scale")
def pool_scale(
    direction: str = typer.Argument(..., help="up or down"),
    target: int = typer.Argument(..., help="Target worker count")
) -> None:
    """Scale the worker pool to a specific count (up/down target)."""
    console.print(f"[yellow]Scaling workers {direction} to {target}...[/yellow]")
    
    # Load and edit miniconcierge.toml if it exists
    config_file = pathlib.Path("miniconcierge.toml")
    if config_file.exists():
        with open(config_file, "r", encoding="utf-8") as f:
            lines = f.readlines()
        new_lines = []
        replaced = False
        for line in lines:
            if "max_workers" in line or "target_workers" in line:
                new_lines.append(f"max_workers = {target}\n")
                replaced = True
            else:
                new_lines.append(line)
        if not replaced:
            new_lines.append(f"\n[worker_pool]\nmax_workers = {target}\n")
        with open(config_file, "w", encoding="utf-8") as f:
            f.writelines(new_lines)
            
    # Append event to WORM ledger
    from mini_concierge.mini_concierge.services.ledger import Ledger
    ledger = Ledger()
    ledger.append("WORKER_POOL_SCALED", {
        "direction": direction,
        "target": target
    })
    console.print(f"[green]Successfully scaled worker pool {direction} to {target} workers.[/green]")

@worker_app.command("audit-log")
def audit_log(tail: int = typer.Option(50, "--tail", help="Number of lines to tail")) -> None:
    """Tail the internal daemon WORM event logs."""
    console.print(f"[yellow]Tailing last {tail} lines of worker audit log...[/yellow]")
    
    from mini_concierge.mini_concierge.services.ledger import Ledger
    ledger = Ledger()
    
    entries = []
    # Support both general ledger and WORM sealer vault ledger
    vault_ledger_path = pathlib.Path("miniHDC_vault") / "ledger.json"
    if vault_ledger_path.exists():
        with open(vault_ledger_path, "r", encoding="utf-8") as f:
            try:
                ledger_data = json.load(f)
                for rec in ledger_data:
                    entries.append(rec.get("entry", rec))
            except Exception:
                pass
                
    # Also read standard ledger
    entries.extend(ledger.read_all())
    
    # Sort entries by timestamp if possible
    try:
        entries.sort(key=lambda x: x.get("timestamp", ""))
    except Exception:
        pass
        
    for entry in entries[-tail:]:
        console.print(f"[cyan]{entry.get('timestamp', '')}[/cyan] - [green]{entry.get('event_type', entry.get('type', 'EVENT'))}[/green]: {entry.get('payload', entry)}")

@worker_app.command("process-node")
def process_node(
    step_id: str = typer.Argument(..., help="Node ID (e.g. n1)"),
    action: str = typer.Argument(..., help="Action (e.g. scrape:fetch)"),
    url: str = typer.Argument(..., help="Target URL")
) -> None:
    """Process a single pipeline node in the worker via the Sentinel C3 check."""
    from mini_concierge.mini_concierge.core.sentinel import SentinelC3, SentinelPolicyException
    from mini_concierge.mini_concierge.core.sealer import VaultSealer
    from mini_concierge.mini_concierge.adapters.scrape import ScrapeAdapter
    
    # Normally these are singletons/managed by dependency injection
    sentinel = SentinelC3()
    sealer = VaultSealer()
    adapter = ScrapeAdapter(sentinel, sealer)
    
    console.print(f"[blue]Worker processing step {step_id}: {action} on {url}...[/blue]")
    try:
        if action == "scrape:fetch":
            result = adapter.execute_fetch(step_id, url)
            console.print(f"[green]Success: {result}[/green]")
        else:
            console.print(f"[red]Unknown action: {action}[/red]")
    except SentinelPolicyException as e:
        console.print(f"[bold red]Sentinel Policy Exception: {e}[/bold red]")
        raise typer.Exit(code=1)

