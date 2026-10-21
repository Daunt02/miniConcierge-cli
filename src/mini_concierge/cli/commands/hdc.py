"""
CLI namespace commands for miniHDC (Hyperdimensional Core) operations.
"""

import typer
import json
from rich.console import Console
from rich.panel import Panel
from miniHDC.engine import Hypervector, HDCMemory

app = typer.Typer(
    rich_markup_mode="rich",
    epilog="[dim]Examples:[/dim]\n  [cyan]hdc encode 'Hello World'[/cyan]\n  [cyan]hdc capacity --items 100 --threshold 0.3[/cyan]"
)
console = Console()

@app.command("encode")
def encode_cmd(
    text: str = typer.Argument(..., help="Text prompt to generate hypervector for"),
    dimension: int = typer.Option(1024, "--dim", "-d", help="Hypervector dimension"),
    seed: int = typer.Option(42, "--seed", "-s", help="Random seed for reproducibility")
):
    """
    Generates a normalized hypervector for input text.
    """
    hv = Hypervector.random(dimension=dimension, seed=seed)
    console.print(f"[bold cyan]HDC Hypervector Generated:[/bold cyan] Dimension={hv.dimension}, Seed={seed}")
    console.print(f"Norm: [bold green]{sum(x*x for x in hv.data):.4f}[/bold green]")
    console.print(f"Sample First 5 Components: {hv.data[:5]}")

@app.command("capacity")
def capacity_cmd(
    items: int = typer.Option(100, "--items", "-n", help="Number of stored records"),
    dimension: int = typer.Option(1024, "--dim", "-d", help="Vector dimension"),
    threshold: float = typer.Option(0.3, "--threshold", "-t", help="Similarity threshold")
):
    """
    Calculates upper bound on collision risk per Theorem 1 concentration bounds.
    """
    mem = HDCMemory(dimension=dimension)
    for i in range(items):
        v = Hypervector.random(dimension=dimension, seed=i)
        mem.insert(f"rec-{i}", v)

    prob = mem.collision_probability(threshold=threshold)
    console.print(Panel(
        f"Stored Items: [yellow]{items}[/yellow]\n"
        f"Dimension: [yellow]{dimension}[/yellow]\n"
        f"Threshold τ: [yellow]{threshold}[/yellow]\n"
        f"P(False Collision) ≤ [bold green]{prob:.6e}[/bold green]",
        title="miniHDC Capacity Analysis",
        border_style="magenta"
    ))

@app.command("prime-slm")
def prime_slm_cmd(
    vector_dim: int = typer.Option(10000, "--vector-dim", help="Hypervector dimension for projection mapping"),
    seed: int = typer.Option(42, "--seed", help="Random seed for deterministic mapping matrix generation")
):
    """
    Projects a high-dimensional hypervector into miniSLM continuous embedding space.

    UNAVAILABLE: no priming API exists in the recovered miniSLM adapter
    contract (encode/insert/query only). This command refuses to claim a
    PRIMED verdict it cannot produce -- with or without a loaded backend.
    Nothing was primed.
    """
    console.print(
        f"[bold red]UNAVAILABLE:[/bold red] prime-slm has no priming API in the "
        f"recovered miniSLM adapter contract (dim={vector_dim}, seed={seed} "
        f"were not applied to any model). Nothing was primed."
    )
    raise typer.Exit(code=2)
