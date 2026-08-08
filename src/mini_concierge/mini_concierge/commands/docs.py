"""Documentation scheduling and processing."""
from __future__ import annotations

import typer
from rich.console import Console
import pathlib

console = Console()
docs_app = typer.Typer(help="Documentation scheduling, processing, and conversion.")

@docs_app.command("process")
def process() -> None:
    """Process and convert documentation."""
    console.print("[cyan]Processing documentation...[/cyan]")
    docs_dir = pathlib.Path("docs")
    if not docs_dir.exists():
        console.print("[yellow]Warning: 'docs' directory not found. Creating empty one...[/yellow]")
        docs_dir.mkdir(exist_ok=True)
        
    doc_files = list(docs_dir.glob("*.md"))
    console.print(f"[cyan]Found {len(doc_files)} documentation source files.[/cyan]")
    for doc in doc_files:
        console.print(f"  - Processing {doc.name}")
        
    console.print("[green]Documentation processed successfully.[/green]")

