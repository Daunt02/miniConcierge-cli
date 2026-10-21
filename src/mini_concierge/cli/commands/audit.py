"""Audit commands: behavioral verification of ledgers and capsule drift.

MUSE-COMPLETION-001: these commands previously printed ``[OK]`` verdicts
without performing any verification (false-success facades). Each command
now:

parse -> validate -> invoke real implementation -> capture result
-> verify result -> emit structured result -> return truthful exit code.

Removed: the ``ephemeral`` command. It claimed to validate an "Ephemeral
Validation Ledger (Paradox Locks)"; no such ledger or Paradox Lock registry
exists in the implementation (only a one-line mention in
``docs/MINICONCIERGE_SYSTEM_BIBLE.md``). A command cannot audit a system
that was never built -- the previous ``[OK]`` was fabricated.
"""
import json
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(help="Verify system ledgers, execution matrices, and zero-drift properties")
console = Console()

_INTEGRITY_FIELDS = ("trace_hash", "trace_signature", "integrity_algorithm")


@app.command("matrix")
def matrix_check(
    ledger: str = typer.Option("ledger.json", "--ledger", "-l", help="Ledger JSON file to verify"),
):
    """Verify the signature chain of the execution ledger.

    Every record carrying integrity metadata is verified with
    ``ledger_integrity.verify_ledger_record``; legacy records without
    integrity metadata are reported separately (passthrough, not verified).
    Exit code 0 iff every integrity-bearing record verifies.
    """
    from mini_concierge.cli.core.ledger_integrity import verify_ledger_record

    path = Path(ledger)
    if not path.exists():
        console.print(f"[bold red][ERROR][/bold red] Ledger file not found: {ledger}")
        raise typer.Exit(code=2)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        console.print(f"[bold red][ERROR][/bold red] Cannot read ledger file {ledger}: {e}")
        raise typer.Exit(code=2)

    records = raw if isinstance(raw, list) else [raw]
    verified = 0
    legacy = 0
    failed: list[int] = []
    for i, record in enumerate(records):
        if not isinstance(record, dict):
            failed.append(i)
            continue
        try:
            ok = verify_ledger_record(record)
        except Exception:
            ok = False
        has_integrity = any(f in record for f in _INTEGRITY_FIELDS)
        if ok and has_integrity:
            verified += 1
        elif ok:
            legacy += 1
        else:
            failed.append(i)

    console.print(f"[bold cyan]Ledger:[/bold cyan] {ledger}")
    console.print(f"  records: {len(records)} | signature-verified: {verified} | legacy (unverified): {legacy} | failed: {len(failed)}")
    if failed:
        console.print(f"[bold red][FAIL][/bold red] {len(failed)} record(s) failed verification: indices {failed[:10]}")
        raise typer.Exit(code=1)
    console.print("[bold green][OK][/bold green] All integrity-bearing ledger records verified.")
    if legacy:
        console.print(f"[bold yellow][NOTE][/bold yellow] {legacy} legacy record(s) carry no integrity metadata and were not cryptographically verified.")


@app.command("zero-drift")
def zero_drift(
    capsules: list[str] = typer.Argument(..., help="Sealed capsule JSON file(s) to check"),
    key: str | None = typer.Option(None, "--key", "-k", help="Public key PEM for signature verification"),
    timeout: int = typer.Option(10, "--timeout", help="Per-node replay timeout in seconds"),
):
    """Check sealed capsules for zero-drift compliance.

    For each capsule: verify the Ed25519 capsule signature, replay the DAG
    twice in the HVM sandbox, and compare the canonical replay hashes.
    ``PASS`` requires a valid signature and byte-identical replay hashes.
    Exit code 0 iff every capsule passes.
    """
    from mini_concierge.cli.core.dag_sealer import verify_capsule_signature
    from mini_concierge.cli.core.dag_replay import replay_capsule_event_hash

    table = Table("Capsule", "Signature", "Replay 1", "Replay 2", "Verdict", show_header=True, header_style="bold magenta")
    failures: list[str] = []

    for capsule_file in capsules:
        path = Path(capsule_file)
        verdict = "PASS"
        sig_status = hash1 = hash2 = "-"
        try:
            capsule = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            verdict = f"ERROR: unreadable ({e})"
            failures.append(capsule_file)
            table.add_row(capsule_file, sig_status, hash1, hash2, f"[red]{verdict}[/red]")
            continue
        try:
            sig_ok = verify_capsule_signature(capsule, public_key_path=key)
        except Exception as e:
            sig_ok = False
            verdict = f"ERROR: signature check raised ({e})"
        sig_status = "VALID" if sig_ok else "INVALID"
        if not sig_ok:
            if verdict == "PASS":
                verdict = "FAIL: bad signature"
            failures.append(capsule_file)
            table.add_row(capsule_file, f"[red]{sig_status}[/red]", hash1, hash2, f"[red]{verdict}[/red]")
            continue
        try:
            hash1 = replay_capsule_event_hash(capsule, timeout_per_node=timeout)
            hash2 = replay_capsule_event_hash(capsule, timeout_per_node=timeout)
        except Exception as e:
            verdict = f"ERROR: replay failed ({e})"
            failures.append(capsule_file)
            table.add_row(capsule_file, sig_status, hash1, hash2, f"[red]{verdict}[/red]")
            continue
        if hash1 != hash2:
            verdict = "DRIFT: replay hashes differ"
            failures.append(capsule_file)
            table.add_row(capsule_file, sig_status, hash1[:12], hash2[:12], f"[red]{verdict}[/red]")
        else:
            table.add_row(capsule_file, f"[green]{sig_status}[/green]", hash1[:12], hash2[:12], f"[green]{verdict}[/green]")

    console.print(table)
    if failures:
        console.print(f"[bold red][FAIL][/bold red] {len(failures)} capsule(s) failed zero-drift compliance.")
        raise typer.Exit(code=1)
    console.print("[bold green][OK][/bold green] All capsules satisfy zero-drift compliance.")
