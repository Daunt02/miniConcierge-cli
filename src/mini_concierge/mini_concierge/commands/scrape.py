"""Scrape command entry points."""
from __future__ import annotations

import typer
from rich.console import Console

console = Console()
scrape_app = typer.Typer(help="Execute ScrapeAllowed capabilities.")

@scrape_app.command("run")
def run_scrape(
    url: str = typer.Argument(..., help="Target URL to scrape"),
    portal: str = typer.Option("miniConcierge v2.35 ScrapeAllowed + ToolsAllowed", "--portal", help="Portal configuration string")
) -> None:
    """Run an autonomous scrape intent governed by the ScrapeAllowed portal."""
    from mini_concierge.core.orchestrator import Orchestrator
    
    intent = f"Scrape the contents of {url}"
    console.print(f"[blue]Starting scrape intent on {url} using {portal}...[/blue]")
    
    orch = Orchestrator()
    result = orch.run_intent(intent, portal_name=portal)
    
    if result.get("metadata", {}).get("status") == "success":
        console.print(f"[green]Scrape complete![/green] {result}")
    else:
        console.print(f"[bold red]Scrape failed:[/bold red] {result}")
