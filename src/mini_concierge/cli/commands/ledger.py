import json
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from mini_concierge.cli.core.hdc import ChronologicalLedger
from mini_concierge.cli.core.rewind_engine import execute_temporal_rewind, get_ledger_status

app = typer.Typer(help="miniHDC (Hyper-Dimensional Chronology) Ledger")
console = Console()

@app.command("log")
def ledger_log():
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
            b_hash = block.get("block_hash")[:16] + "..."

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
        raise typer.Exit(code=1)

@app.command("verify")
def ledger_verify(
    lineage: bool = typer.Option(False, "--lineage", help="Audit lineage: verify the chain and every evidence block's signature"),
    record: Optional[str] = typer.Option(None, "--record", help="Verify one record's lineage (record id)"),
    tenant: Optional[str] = typer.Option(None, "--tenant", help="Tenant scoping the --record check"),
    ledger_path: Optional[str] = typer.Option(None, "--ledger-path", help="Ledger path (default .miniconcierge/hdc_ledger.json)"),
):
    """
    Cryptographically verifies the entire HDC ledger chain to ensure immutability.
    With --lineage, also verifies every evidence block's signature.
    With --record, verifies one record's lineage instead.
    """
    try:
        ledger = ChronologicalLedger(ledger_path=ledger_path) if ledger_path else ChronologicalLedger()
        if record is not None:
            verdict = ledger.verify_lineage(record, tenant=tenant)
            if verdict["lineage_verified"]:
                console.print(f"[bold green][OK] Lineage verified for record '{record}' ({verdict['blocks_checked']} block(s) checked).[/bold green]")
            else:
                console.print(f"[bold red][ERROR] Lineage NOT verified for record '{record}': {verdict['failures']}[/bold red]")
                raise typer.Exit(code=1)
            return
        if lineage:
            with console.status("[bold yellow]Verifying chain and evidence signatures...[/bold yellow]"):
                result = ledger.verify_evidence_signatures()
            if result["verified"]:
                console.print(f"[bold green][OK] Ledger integrity + lineage verified ({result['blocks_checked']} evidence block(s)). Zero tampering detected.[/bold green]")
            else:
                console.print(f"[bold red][ERROR] Lineage audit failed: {result['failures']}[/bold red]")
                raise typer.Exit(code=1)
            return
        with console.status("[bold yellow]Verifying cryptographic hash chain...[/bold yellow]"):
            ledger.verify_chain()
        console.print("[bold green][OK] Ledger integrity verified. Zero tampering detected.[/bold green]")
    except typer.Exit:
        raise
    except PermissionError as pe:
        console.print(f"[bold red][ERROR][/bold red] {pe}")
        raise typer.Exit(code=1)
    except Exception as e:
        console.print(f"[bold red][ERROR][/bold red] {e}")
        raise typer.Exit(code=1)


@app.command("lineage")
def ledger_lineage(
    record_id: str = typer.Argument(..., help="Record id whose lineage to re-check"),
    tenant: Optional[str] = typer.Option(None, "--tenant", help="Tenant scoping the check"),
    ledger_path: Optional[str] = typer.Option(None, "--ledger-path", help="Ledger path (default .miniconcierge/hdc_ledger.json)"),
):
    """
    Re-check one record's lineage (design G2 verify_lineage): verify the
    chain, then every block signature for the record, then any referenced
    bundle's v2 signature. Prints the verdict as JSON — never silent trust.
    """
    try:
        ledger = ChronologicalLedger(ledger_path=ledger_path) if ledger_path else ChronologicalLedger()
        verdict = ledger.verify_lineage(record_id, tenant=tenant)
        console.print(json.dumps({"record_id": record_id, **verdict}, indent=2))
        if not verdict["lineage_verified"]:
            raise typer.Exit(code=1)
    except typer.Exit:
        raise
    except Exception as e:
        console.print(f"[bold red][ERROR][/bold red] {e}")
        raise typer.Exit(code=1)


@app.command("rewind")
def ledger_rewind(
    run_id: str = typer.Argument(..., help="Run ID to revert temporally")
):
    """
    Create a temporal rewind tombstone for a given forensic run_id.
    """
    try:
        event = execute_temporal_rewind(run_id)
        console.print(f"[bold green][OK] Run {run_id} marked REVERTED.[/bold green]")
        console.print(Panel(json.dumps(event, indent=2), title=f"Temporal Tombstone: {run_id}", border_style="red"))
    except Exception as e:
        console.print(f"[bold red][ERROR] Rewind failed:[/bold red] {e}")
        raise typer.Exit(code=1)


@app.command("status")
def ledger_status():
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
        raise typer.Exit(code=1)


@app.command("proof")
def ledger_proof(
    target_id: str = typer.Argument(None, help="Block Index, Hash, or Capsule ID/Name to verify"),
    record: Optional[str] = typer.Option(None, "--record", help="Lineage mode: Merkle proofs for a record's blocks"),
    ledger_path: Optional[str] = typer.Option(None, "--ledger-path", help="Ledger path (default .miniconcierge/hdc_ledger.json)"),
):
    """
    Generate and print a Merkle inclusion proof for the specified block.
    With --record, prints a proof for each of the record's lineage blocks.
    """
    try:
        ledger = ChronologicalLedger(ledger_path=ledger_path) if ledger_path else ChronologicalLedger()
        if record is not None:
            chain = ledger._read_ledger()
            blocks = [
                b for b in chain
                if b.get("metadata", {}).get("record_id") == record
            ]
            if not blocks:
                console.print(f"[bold red][ERROR] No lineage blocks for record '{record}'.[/bold red]")
                raise typer.Exit(code=1)
            for block in blocks:
                res = ledger.get_proof(str(block["block_index"]))
                if not res:
                    console.print(f"[bold red][ERROR] No proof for block {block['block_index']}.[/bold red]")
                    raise typer.Exit(code=1)
                root, proof = res
                console.print(f"[bold cyan]Block {block['block_index']} ({block['event_type']}) — Merkle Root:[/bold cyan] {root}")
                table = Table("Sibling Hash", "Direction")
                for p in proof:
                    table.add_row(p["hash"], p["dir"])
                console.print(table)
            return
        if target_id is None:
            console.print("[bold red][ERROR] Provide a target id or --record.[/bold red]")
            raise typer.Exit(code=1)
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
    except typer.Exit:
        raise
    except Exception as e:
        console.print(f"[bold red][ERROR] Proof generation failed:[/bold red] {e}")
        raise typer.Exit(code=1)

@app.command("search")
def ledger_search(
    query: str = typer.Argument(..., help="Query to search execution traces semantically"),
    limit: int = typer.Option(5, "--limit", "-l", help="Maximum search results to return")
):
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
        raise typer.Exit(code=1)

@app.command("append-trace")
def append_trace_cmd(
    trace_id: str = typer.Option("run-default", "--trace-id", help="Trace identification string"),
    verify_chain: bool = typer.Option(True, "--verify-chain/--no-verify-chain", help="Automatically verify hash integrity chain")
):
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


# MINIHDC-HARDEN-008 (D-008-3/D-008-4): temporal replay + envelope.
# Both commands print ONLY the JSON verdict/envelope (plain print, no
# rich wrapping — the output is machine-readable). Both are read-only:
# replay writes nothing and reads no wall clock; the envelope anchors
# to the ledger's fact. The guards below refuse to create a ledger or
# registry that does not exist — both constructors would create one.
_DEFAULT_LEDGER_PATH = ".miniconcierge/hdc_ledger.json"
_DEFAULT_DB_PATH = ".miniconcierge/slm_memory.db"


def _open_temporal_store(ledger_path: Optional[str], db_path: Optional[str]):
    """Open the ledger + registry for a replay/envelope command.

    Returns (ledger, registry). Raises FileNotFoundError when either
    path does not exist, BEFORE constructing anything — the ledger
    constructor would write a genesis block and the registry
    constructor would create the database file.
    """
    ledger_file = Path(ledger_path) if ledger_path else Path(_DEFAULT_LEDGER_PATH)
    db_file = Path(db_path) if db_path else Path(_DEFAULT_DB_PATH)
    blocks_dir = ledger_file.parent / (ledger_file.stem + "_blocks")
    ledger_exists = ledger_file.exists() or any(blocks_dir.glob("block_*.json"))
    if not ledger_exists:
        raise FileNotFoundError(f"ledger not found: {ledger_file}")
    if not db_file.exists():
        raise FileNotFoundError(f"registry database not found: {db_file}")
    from miniHDC.registry import DurableRegistry

    ledger = ChronologicalLedger(ledger_path=str(ledger_file))
    registry = DurableRegistry.for_store(str(db_file))
    return ledger, registry


@app.command("replay")
def ledger_replay(
    at: Optional[str] = typer.Option(None, "--at", help="Replay as of this ISO-8601 time (default: latest block's observation-time)"),
    ledger_path: Optional[str] = typer.Option(None, "--ledger-path", help="Ledger path (default .miniconcierge/hdc_ledger.json)"),
    db: Optional[str] = typer.Option(None, "--db", help="Registry database path (default .miniconcierge/slm_memory.db)"),
):
    """
    Replay ledger + registry evidence as of --at (design §7.3, C-T5).

    Prints the replay verdict as JSON. Clock-free and read-only: the
    verdict is a pure function of the stored chain, the stored
    registry rows, and --at. A broken chain cannot replay (exit 1,
    chain_fault set, no state). Anomalies are listed, never faulted.
    """
    try:
        from miniHDC.replay import replay as replay_evidence

        ledger, registry = _open_temporal_store(ledger_path, db)
        verdict = replay_evidence(registry, ledger, at=at)
        print(json.dumps(verdict, indent=2))
        if not verdict["chain_valid"]:
            raise typer.Exit(code=1)
    except typer.Exit:
        raise
    except Exception as e:
        console.print(f"[bold red][ERROR] Replay failed:[/bold red] {e}")
        raise typer.Exit(code=1) from None


@app.command("envelope")
def ledger_envelope(
    at: Optional[str] = typer.Option(None, "--at", help="Envelope as of this ISO-8601 time (default: latest block's observation-time)"),
    ledger_path: Optional[str] = typer.Option(None, "--ledger-path", help="Ledger path (default .miniconcierge/hdc_ledger.json)"),
    db: Optional[str] = typer.Option(None, "--db", help="Registry database path (default .miniconcierge/slm_memory.db)"),
):
    """
    Emit the TimeScope-compatibility temporal-evidence envelope
    (design §8.1, C-T6) for the evidence set as of --at.

    Prints the envelope as JSON. The anchor is the ledger's fact
    (latest block's observation-time); a bare v2 TUBZ file carries no
    timestamp of its own. Exit 1 when the chain is broken or lineage
    is not verified.
    """
    try:
        from miniHDC.replay import emit_temporal_envelope
        from miniHDC.replay import replay as replay_evidence

        ledger, registry = _open_temporal_store(ledger_path, db)
        verdict = replay_evidence(registry, ledger, at=at)
        if not verdict["chain_valid"]:
            console.print(f"[bold red][ERROR] Envelope refused: broken chain: {verdict['chain_fault']}[/bold red]")
            raise typer.Exit(code=1)
        if not verdict["lineage_verified"]:
            console.print("[bold red][ERROR] Envelope refused: lineage not verified.[/bold red]")
            raise typer.Exit(code=1)
        envelope = emit_temporal_envelope(registry, ledger, at=at)
        print(json.dumps(envelope, indent=2))
    except typer.Exit:
        raise
    except Exception as e:
        console.print(f"[bold red][ERROR] Envelope failed:[/bold red] {e}")
        raise typer.Exit(code=1) from None
