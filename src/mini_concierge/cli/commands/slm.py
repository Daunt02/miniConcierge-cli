"""
CLI namespace commands for miniSLM (Local Semantic Encoder & Adapter) operations.
"""

import typer
import json
from rich.console import Console
from rich.panel import Panel
from mini_concierge.cli.core.slm_adapter import (
    get_slm_adapter,
    get_slm_health,
    SLMUnavailableError,
)

app = typer.Typer(
    rich_markup_mode="rich",
    epilog="[dim]Examples:[/dim]\n  [cyan]slm encode 'Explain HDC'[/cyan]\n  [cyan]slm insert doc1 'Autonomous agents'[/cyan]\n  [cyan]slm query 'agent orchestration'[/cyan]"
)
console = Console()

@app.command("encode")
def encode_cmd(
    prompt: str = typer.Argument(..., help="Prompt string to encode"),
    seed: int = typer.Option(42, "--seed", "-s", help="Deterministic seed")
):
    """
    Encodes text into a normalized hypervector via miniSLM adapter.

    Requires a loaded miniSLM backend; without one the command reports
    UNAVAILABLE (exit 2) instead of fabricating a vector.
    """
    try:
        adapter = get_slm_adapter()
    except SLMUnavailableError as e:
        console.print(f"[bold red]UNAVAILABLE:[/bold red] {e}")
        raise typer.Exit(code=2)
    res = adapter.encode(prompt, seed=seed)
    console.print(Panel(
        f"Prompt: [yellow]'{prompt}'[/yellow]\n"
        f"Seed: {res['seed']}\n"
        f"Dimension: {res['meta']['dimension']}\n"
        f"Duration: {res['meta']['durationMs']} ms\n"
        f"Sample Vector: {res['vector'][:5]}...",
        title="miniSLM Encode Result",
        border_style="cyan"
    ))

@app.command("insert")
def insert_cmd(
    record_id: str = typer.Argument(..., help="Unique record identifier"),
    prompt: str = typer.Argument(..., help="Prompt content to encode and store"),
    category: str = typer.Option("general", "--category", "-c", help="Category metadata tag")
):
    """
    Encodes prompt and inserts record into miniSLM associative memory.

    Requires a loaded miniSLM backend; without one the command reports
    UNAVAILABLE (exit 2) instead of fabricating an insert.
    """
    try:
        adapter = get_slm_adapter()
    except SLMUnavailableError as e:
        console.print(f"[bold red]UNAVAILABLE:[/bold red] {e}")
        raise typer.Exit(code=2)
    res = adapter.insert(record_id, prompt=prompt, metadata={"category": category})
    console.print(f"[bold green]SUCCESS:[/bold green] Record '{res['id']}' status=[yellow]{res['status']}[/yellow] in {res['meta']['durationMs']}ms")

@app.command("query")
def query_cmd(
    prompt: str = typer.Argument(..., help="Search query string"),
    k: int = typer.Option(5, "--k", "-k", help="Top-K results limit"),
    threshold: float = typer.Option(0.1, "--threshold", "-t", help="Cosine similarity threshold")
):
    """
    Queries miniSLM associative memory for semantically matching records.

    Requires a loaded miniSLM backend; without one the command reports
    UNAVAILABLE (exit 2) instead of fabricating results.
    """
    try:
        adapter = get_slm_adapter()
    except SLMUnavailableError as e:
        console.print(f"[bold red]UNAVAILABLE:[/bold red] {e}")
        raise typer.Exit(code=2)
    res = adapter.query(prompt=prompt, k=k, threshold=threshold)
    items = res["items"]
    console.print(f"[bold cyan]miniSLM Retrieval Results:[/bold cyan] Found {len(items)} items in {res['meta']['durationMs']}ms")
    for i, item in enumerate(items, 1):
        console.print(f"  {i}. ID=[bold yellow]{item['id']}[/bold yellow] Score=[bold green]{item['score']:.4f}[/bold green]")

@app.command("health")
def health_cmd(
    model_id: str = typer.Option("gemma3-1b", "--model", "-m", help="Model id for Gemma3 profile detection")
):
    """
    Inspects miniSLM adapter system health and corpus statistics.

    Reports the truthful backend state: ``status=unavailable`` when no model
    backend is loaded (no fabricated ``runtime=gemma3`` claim).
    """
    health = get_slm_health(model_id=model_id)
    console.print(Panel(json.dumps(health, indent=2), title="miniSLM Health Status", border_style="magenta"))

@app.command("calibrate")
def calibrate_cmd(
    target_drift: float = typer.Option(0.01, "--target-drift", help="Target similarity drift threshold"),
    quantization: str = typer.Option("INT4", "--quantization", help="Quantization strategy for SLM weights"),
    vocab_version: str = typer.Option("1.0.0", "--vocab-version", "-v", help="Frozen vocabulary bundle version (A4)")
):
    """
    Emits a deterministic calibration hash binding the frozen vocabulary
    bundle version and the zero-temperature/top_p=1 determinism pin.

    This command hashes the calibration CONFIGURATION only: the recovered
    miniSLM adapter contract exposes encode/insert/query (no weight-
    calibration API), so no model weights are calibrated here. The status
    line reports the actual backend state -- it never claims "no backend"
    when one is loaded, and never claims weights were calibrated.
    """
    import hashlib
    from mini_concierge.cli.core.slm_adapter import get_slm_health
    from mini_concierge.cli.core.tub_config import TubConfig

    health = get_slm_health()
    backend_loaded = health.get("status") == "available"
    loaded_model = health.get("loaded_model") or "none"

    # Deterministic calibration signature binding the frozen vocab version and
    # the zero-temperature/top_p=1 determinism pin (A4/A5).
    config = TubConfig(gemma_version="gemma3-1b", vocabulary_hash=vocab_version)
    param_hash = hashlib.sha256(
        f"drift={target_drift};quant={quantization};vocab={vocab_version};temp=0;top_p=1".encode()
    ).hexdigest()
    if backend_loaded:
        status = (f"[bold yellow]Deterministic self-calibration (config hash only; "
                  f"backend '{loaded_model}' loaded, but no weight-calibration API "
                  f"exists in the recovered adapter contract -- no weights calibrated)[/bold yellow]")
    else:
        status = (f"[bold yellow]Deterministic self-calibration (config hash only; "
                  f"no model backend loaded, no weights calibrated)[/bold yellow]")
    console.print(Panel(
        f"Target Drift Tolerance: [yellow]{target_drift}[/yellow]\n"
        f"Quantization Mode: [yellow]{quantization}[/yellow]\n"
        f"Vocabulary Bundle Version: [yellow]{vocab_version}[/yellow]\n"
        f"Backend: [yellow]{'loaded (' + loaded_model + ')' if backend_loaded else 'none'}[/yellow]\n"
        f"Config Hash: [green]{config.config_hash()[:16]}[/green]\n"
        f"Calibration Hash: [green]{param_hash[:16]}[/green]\n"
        f"Status: {status}",
        title="miniSLM Self-Calibrate",
        border_style="green"
    ))
