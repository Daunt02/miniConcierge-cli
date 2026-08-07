"""ALPOmega runtime integration."""
from __future__ import annotations

import typer
from rich.console import Console

console = Console()
alpomega_app = typer.Typer(help="ALPOmega runtime integration and execution.")

@alpomega_app.command("run")
def run(intent: str = typer.Argument(..., help="The intent to execute as an ALPOmega DAG")) -> None:
    """Run an ALPOmega DAG inside the runtime."""
    console.print(f"[bold blue]Starting ALPOmega runtime for intent: '{intent}'...[/bold blue]")
    
    from mini_concierge.core.orchestrator import Orchestrator
    
    orch = Orchestrator()
    result = orch.run_intent(intent)
    
    if result.get("metadata", {}).get("status") == "success":
        console.print(f"[bold green]Success![/bold green] Sealed capsule generated at: {result.get('capsule')}")
    else:
        console.print(f"[bold red]Failed![/bold red] {result.get('result')}")
        console.print(result.get("metadata", {}).get("error", ""))
