# 6. Implementation – Open-Source Core

This section details the practical implementation of the Typer-augmented CLI, drawing directly from the `mini_concierge_app` scaffold. We examine the core open-source technologies (Typer, Pydantic, Rich) that enable type-safe, observable AI execution.

## 6.1 The Application Skeleton

The Typer application is structured hierarchically. Rather than grouping all commands into a massive, unreadable script, Typer allows developers to build independent sub-applications (namespaces) and attach them to a central root. This structure allows LLM agents to logically traverse the tool hierarchy.

Consider the primary entry point `scripts/mini_concierge_cli.py`:

```python
import typer
from mini_concierge.commands import vault_app, pack_app, worker_app

# The Root Application
app = typer.Typer(
    name="mini_concierge",
    help="Typed CLI for AI orchestration & governance.",
    add_completion=False,
)

# Registering Namespaces (Sub-apps)
app.add_typer(vault_app, name="vault")
app.add_typer(pack_app, name="pack")
app.add_typer(worker_app, name="worker")

if __name__ == "__main__":
    app()
```

By segmenting commands into namespaces like `vault`, `pack`, and `worker`, an AI agent can quickly isolate the domain it needs to interact with, reducing context-window bloat when querying the CLI for available tools.

## 6.2 Typed Argument Validation

Typer's most powerful feature is its seamless integration with standard Python type hints. Below is an example of the `pool-scale` command from the `worker` namespace, demonstrating how Typer enforces constraints natively:

```python
@worker_app.command("pool-scale")
def pool_scale(
    direction: str = typer.Argument(..., help="up or down"),
    target: int = typer.Argument(..., help="Target worker count")
) -> None:
    """Scale the worker pool to a specific count (up/down target)."""
    if direction not in ("up", "down"):
        console.print("[red]Direction must be 'up' or 'down'[/red]")
        raise typer.Exit(code=1)
        
    console.print(f"[yellow]Scaling workers {direction} to {target}...[/yellow]")
    # Implementation logic...
```

If an LLM attempts to execute `mini_concierge_cli.py worker pool-scale fast 10.5`, Typer intercepts the execution instantly. It rejects the float `10.5` because it violates the `int` constraint, returning a structured error to the LLM indicating exactly which parameter failed.

## 6.3 Global Callbacks and Configuration

AI agents frequently require global context (e.g., overriding a WORM ledger path, enabling verbose logging). Typer facilitates this through global callbacks. A callback is executed *before* any sub-command runs, making it the perfect location to parse global configurations and inject context.

```python
@app.callback()
def global_options(
    ctx: typer.Context,
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose output."),
    config: Optional[pathlib.Path] = typer.Option(None, "--config", "-c"),
) -> None:
    """Global callback executed before any sub-command."""
    
    # Resolve configuration file location
    config_path = config or pathlib.Path.cwd() / "miniconcierge.toml"
    
    # Load typed Pydantic global configuration
    cfg = load_config(config_path)
    
    # Inject config into the context for downstream commands
    ctx.obj = {"config": cfg, "verbose": verbose}

    if verbose:
        console.level = "DEBUG"
        console.print("[green]Verbose mode enabled[/green]")
```

This global engine (powered by Python 3.11+ `tomllib` and `pydantic`) ensures that every tool in the CLI operates with the exact same understanding of the environment state. 

## 6.4 Rich-Based UX and Telemetry

While type safety protects the input, **Rich** supercharges the output. Rich provides advanced console rendering, including colorized text, Markdown support, and dynamic progress bars. For an LLM, rendering data in structured tables or explicit Markdown (rather than raw strings) significantly improves the AI's ability to parse and understand the results of its actions.

By replacing standard `print()` statements with `console.print()`, developers instantly gain an observability pipeline that benefits both human operators debugging the system and AI agents recursively reading the standard output stream.
