import typer
import json
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from cli.core.cab_driver import PortalParser

app = typer.Typer(help="Interactive Portal builder and Naming configuration wizard")
console = Console()

@app.command("create")
def create_portal():
    """
    Guides you through creating a canonical Portal configuration interactively.
    """
    console.print(Panel(
        "[bold cyan]miniConcierge CabDriver Portal wizard[/bold cyan]\n"
        "[dim]Design a validated zero-trust capability boundary interactively.[/dim]",
        border_style="cyan"
    ))

    # Prompts
    ver = typer.prompt("Portal Version (e.g. 2.35, 2.32)", default="2.35")
    chat_only = typer.confirm("Is this a ChatOnly portal?", default=True)
    
    web_allowed = False
    tools_allowed = False
    scrape_allowed = False
    
    if not chat_only:
        web_allowed = typer.confirm("Enable WebAccess (WebAllowed)?", default=False)
        tools_allowed = typer.confirm("Enable local tools execution (ToolsAllowed)?", default=False)
        scrape_allowed = typer.confirm("Enable dynamic scraping (ScrapeAllowed)?", default=False)

    # Construct name flags
    flags = []
    if chat_only:
        flags.append("ChatOnly")
    if web_allowed:
        flags.append("WebAllowed")
    if tools_allowed:
        flags.append("ToolsAllowed")
    if scrape_allowed:
        flags.append("ScrapeAllowed")

    canonical_name = f"miniConcierge v{ver} " + " + ".join(flags)
    console.print(f"\n[bold green]Generated Portal Naming String:[/bold green] [yellow]{canonical_name}[/yellow]\n")

    # Run parser and compile config
    try:
        config = PortalParser.parse(canonical_name)
        config_dict = config.to_dict()
        config_hash = config.get_config_hash()

        # Write to portal_config.json
        out_path = Path("portal_config.json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(config_dict, f, indent=2)

        console.print(f"[bold green]✔ Portal Config compiled and written to portal_config.json[/bold green]")
        console.print(f"[bold cyan]Config SHA-256 Hash:[/bold cyan] {config_hash}")
    except Exception as e:
        console.print(f"[bold red]✖ Wizard Compilation Failed:[/bold red] {e}")
        raise typer.Exit(code=1)
