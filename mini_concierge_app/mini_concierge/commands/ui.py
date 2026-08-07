"""UI synchronization commands."""
from __future__ import annotations

import typer
from rich.console import Console
import json

console = Console()
ui_app = typer.Typer(help="Synchronize CLI actions with the web UI.")

@ui_app.command("sync-state")
def sync_state() -> None:
    """Sync state to the web UI by generating a WebSocket-ready JSON payload."""
    console.print("[blue]Synchronizing state to the UI...[/blue]")
    
    from mini_concierge.services.performance_guard import PerformanceGuard
    metrics = PerformanceGuard.measure_resource_usage()
    
    state = {
        "event": "STATE_SYNC",
        "cpuPct": metrics.get("cpuPct"),
        "memoryMb": metrics.get("memoryMb"),
        "status": "HEALTHY",
        "timestamp": "2026-06-25T00:00:00Z"
    }
    
    # Write to a temporary file simulating websocket frame
    with open("ui_state_sync.json", "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
        
    console.print("[green]UI sync payload written successfully to ui_state_sync.json[/green]")
    console.print(json.dumps(state, indent=2))

