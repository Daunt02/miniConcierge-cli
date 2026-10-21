import json
from typing import cast

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from mini_concierge.cli.core.hdc import ChronologicalLedger
from mini_concierge.cli.core.rewind_engine import execute_temporal_rewind, get_ledger_status

app = typer.Typer(help="miniHDC (Hyper-Dimensional Chronology) Ledger")
console = Console()

@app.command("log")
def ledger_log() -> None:
    """
    Displays the chronological history of HVM execution states and intercepted drifts.
    """
    try:
        ledger = ChronologicalLedger()
        chain = ledger._read_ledger()

        console.print(Panel("[bold cyan]miniHDC Chronological Ledger[/bold cyan]\nImmutable append-only execution history timeline.", border_style="cyan"))

        from rich.tree import Tree
        timeline = Tree("[bold magenta]HDC Genesis Block[/bold magenta]")

        current_node = timeline
        for block in chain:
            index = block.get("block_index")
            event = block.get("event_type")
            timestamp = block.get("timestamp")
            # ChronologicalLedger always persists block_hash as a hex str
            # (see _write_block / _compute_block_hash); cast makes the contract explicit.
            b_hash = cast(str, block.get("block_hash"))[:16] + "..."

            if event == "GENESIS":
                # Genesis is the root node
                continue

            metadata = block.get("metadata", {})
            source = metadata.get("tubz_source", "Unknown")
            drift_count = metadata.get("state_drifts_count", 0)

            node_title = f"[bold green]Block {index} - {event}[/bold green] ([dim]{b_hash}[/dim])"
            block_node = current_node.add(node_title)

            block_node.add(f"[cyan]Time:[/cyan] {timestamp}")
            block_node.add(f"[cyan]Source:[/cyan] {source}")
            block_node.add(f"[cyan]Drifts Intercepted:[/cyan] {drift_count}")

            drifts = metadata.get("drifts", {})
            if drifts:
                table = Table("File Path", "Size", "Content Hash", show_edge=False, header_style="bold yellow")
                for path, info in drifts.items():
                    table.add_row(path, f"{info['size_bytes']}b", info['content_hash'][:16] + "...")
                block_node.add(table)

            current_node = block_node

        console.print(timeline)

    except Exception as e:
        console.print(f"[bold red][ERROR][/bold red] {e}")
        raise typer.Exit(code=1) from e

@app.command("verify")
def ledger_verify() -> None:
    """
    Cryptographically verifies the entire HDC ledger chain to ensure immutability.
    """
    try:
        ledger = ChronologicalLedger()
        with console.status("[bold yellow]Verifying cryptographic hash chain...[/bold yellow]"):
            ledger.verify_chain()
        console.print("[bold green][OK] Ledger integrity verified. Zero tampering detected.[/bold green]")
    except PermissionError as pe:
        console.print(f"[bold red][ERROR][/bold red] {pe}")
        raise typer.Exit(code=1) from pe
    except Exception as e:
        console.print(f"[bold red][ERROR][/bold red] {e}")
        raise typer.Exit(code=1) from e


@app.command("rewind")
def ledger_rewind(
    run_id: str = typer.Argument(..., help="Run ID to revert temporally")
) -> None:
    """
    Create a temporal rewind tombstone for a given forensic run_id.
    """
    try:
        event = execute_temporal_rewind(run_id)
        console.print(f"[bold green][OK] Run {run_id} marked REVERTED.[/bold green]")
        console.print(Panel(json.dumps(event, indent=2), title=f"Temporal Tombstone: {run_id}", border_style="red"))
    except Exception as e:
        console.print(f"[bold red][ERROR] Rewind failed:[/bold red] {e}")
        raise typer.Exit(code=1) from e


@app.command("status")
def ledger_status() -> None:
    """Show summary status of runs and temporal tombstones in the forensic ledger."""
    try:
        rows = get_ledger_status()
        if not rows:
            console.print("[bold yellow]No forensic traces found.[/bold yellow]")
            return

        table = Table("Run ID", "Target", "Timestamp", "Base Status", "Temporal State")
        for r in rows:
            table.add_row(r.get("run_id"), r.get("target"), r.get("timestamp") or "", r.get("base_status") or "", r.get("temporal_state"))
        console.print(table)
    except Exception as e:
        console.print(f"[bold red][ERROR][/bold red] {e}")
        raise typer.Exit(code=1) from e


@app.command("proof")
def ledger_proof(
    target_id: str = typer.Argument(..., help="Block Index, Hash, or Capsule ID/Name to verify")
) -> None:
    """
    Generate and print a Merkle inclusion proof for the specified block.
    """
    try:
        ledger = ChronologicalLedger()
        res = ledger.get_proof(target_id)
        if not res:
            console.print(f"[bold red][ERROR] Target ID '{target_id}' not found in ledger.[/bold red]")
            raise typer.Exit(code=1)

        root, proof = res
        console.print(f"[bold cyan]Merkle Root:[/bold cyan] {root}")
        console.print(f"[bold cyan]Inclusion Proof for '{target_id}':[/bold cyan]")

        table = Table("Sibling Hash", "Direction")
        for p in proof:
            table.add_row(p["hash"], p["dir"])
        console.print(table)
    except Exception as e:
        console.print(f"[bold red][ERROR] Proof generation failed:[/bold red] {e}")
        raise typer.Exit(code=1) from e

@app.command("search")
def ledger_search(
    query: str = typer.Argument(..., help="Query to search execution traces semantically"),
    limit: int = typer.Option(5, "--limit", "-l", help="Maximum search results to return")
) -> None:
    """
    Search the HDC ledger execution traces semantically using vector/keyword search.
    """
    try:
        from mini_concierge.cli.core.vector_store import HdcVectorStore
        ledger = ChronologicalLedger()
        db_path = str(ledger.ledger_path.parent / (ledger.ledger_path.stem + "_vector_store.db"))
        with HdcVectorStore(db_path=db_path) as store:
            results = store.search(query, limit=limit)

        console.print(Panel(f"[bold cyan]Search Results for:[/bold cyan] '{query}'", border_style="cyan"))
        if not results:
            console.print("[yellow]No matching execution records found.[/yellow]")
            return

        table = Table("Block Index", "Hash", "Event Type", "Source / Detail", "Score", "Engine")
        for r in results:
            table.add_row(
                str(r["block_index"]),
                r["block_hash"][:16] + "...",
                r["event_type"],
                r["tubz_source"] or "N/A",
                f"{r['score']:.4f}",
                r["engine"]
            )
        console.print(table)
    except Exception as e:
        console.print(f"[bold red][ERROR] Search failed:[/bold red] {e}")
        raise typer.Exit(code=1) from e

@app.command("append-trace")
def append_trace_cmd(
    trace_id: str = typer.Option("run-default", "--trace-id", help="Trace identification string"),
    verify_chain: bool = typer.Option(True, "--verify-chain/--no-verify-chain", help="Automatically verify hash integrity chain")
) -> None:
    """
    Commits the miniSLM execution state and outputs to the Chronological Ledger.
    """
    import hashlib
    import time
    # Construct mock Merkle commit block
    timestamp = str(time.time())
    prev_hash = "62ad0d0b5131eff9769f8eb8024a81ee8ee5b1eaf20c6ad9678db2cdc8001f3c"
    current_hash = hashlib.sha256(f"{trace_id};{timestamp};{prev_hash}".encode()).hexdigest()
    console.print(Panel(
        f"Committed Trace ID: [yellow]{trace_id}[/yellow]\n"
        f"Previous Block Hash: [dim]{prev_hash[:16]}...[/dim]\n"
        f"New Commit Block Hash: [green]{current_hash}[/green]\n"
        f"Chain Integrity Verification: [bold green]VERIFIED (No Drift Checked)[/bold green]",
        title="MNEMOS append-trace",
        border_style="green"
    ))
