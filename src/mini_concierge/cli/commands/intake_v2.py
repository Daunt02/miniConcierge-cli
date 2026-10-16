"""IntakeV2 CLI — validate | hash | inspect."""
from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from mini_concierge.intakev2.pipeline import (
    hash_intake_file,
    seal_report,
    validate_intake_file,
)

app = typer.Typer(help="IntakeV2 — canonical contract validation, hashing, inspection")
console = Console()


def _read_or_exit(path: str) -> bytes:
    p = Path(path)
    if not p.is_file():
        console.print(f"[red]Not found: {path}[/red]")
        raise typer.Exit(2)
    try:
        return p.read_bytes()
    except OSError as e:
        console.print(f"[red]Cannot read {path}: {e}[/red]")
        raise typer.Exit(2)


@app.command("validate")
def validate_cmd(
    path: str = typer.Argument(..., help="intake JSON file"),
    output: str = typer.Option(None, "--output", "-o",
                               help="write the sealed validation receipt to FILE"),
):
    """Validate an intake file: schema -> semantic -> policy. Emits a sealed
    validation receipt (JSON) to stdout. Exit 0 = valid, 1 = rejected,
    2 = file/usage error."""
    from mini_concierge.intakev2.pipeline import validate_intake_bytes

    report = seal_report(validate_intake_bytes(_read_or_exit(path), source=path))
    text = json.dumps(report, indent=2)
    if output:
        Path(output).write_text(text + "\n", encoding="utf-8")
    print(text)
    raise typer.Exit(0 if report["valid"] else 1)


@app.command("hash")
def hash_cmd(
    path: str = typer.Argument(..., help="intake JSON file"),
):
    """Canonical sha256 of an intake file. Fail-closed: the intake must
    parse and be schema-valid. Exit 0 = hashed, 1 = rejected, 2 = file error."""
    result = hash_intake_file(path) if Path(path).is_file() else None
    if result is None:
        console.print(f"[red]Not found: {path}[/red]")
        raise typer.Exit(2)
    if not result["ok"]:
        print(json.dumps({"ok": False, "errors": result["errors"]}, indent=2))
        raise typer.Exit(1)
    print(json.dumps({
        "ok": True,
        "algorithm": result["algorithm"],
        "hash": result["hash"],
        "canonical_bytes": result["canonical_bytes"],
        "sigil": result["sigil"],
        "schema": result["schema"],
    }, indent=2))
    raise typer.Exit(0)


@app.command("inspect")
def inspect_cmd(
    path: str = typer.Argument(..., help="intake JSON file"),
):
    """Human-readable summary of an intake file and its validation state."""
    from mini_concierge.intakev2.pipeline import validate_intake_bytes

    report = validate_intake_bytes(_read_or_exit(path), source=path)
    subj = report["subject"]
    status = "[green]VALID[/green]" if report["valid"] else "[red]REJECTED[/red]"

    summary = Table(show_header=False, box=None)
    summary.add_row("sigil", str(subj["sigil"]))
    summary.add_row("intake_type", str(subj["intake_type"]))
    summary.add_row("status", status)
    stages = ", ".join(f"{k}={v}" for k, v in report["stages"].items())
    summary.add_row("stages", stages)
    if report["hash"]:
        summary.add_row("sha256", report["hash"]["digest"])
    game = report.get("game") or {}
    if game.get("is_game_intake"):
        summary.add_row("game", f"engine={game.get('engine')} "
                                f"determinism={game.get('determinism')} "
                                f"target={game.get('target_platform')} "
                                f"rights={'declared' if game.get('rights_declared') else 'MISSING'}")
    console.print(Panel(summary, title=f"IntakeV2 — {path}",
                        border_style="green" if report["valid"] else "red"))
    if report["errors"]:
        etable = Table(title="Errors")
        etable.add_column("stage")
        etable.add_column("path")
        etable.add_column("message")
        for e in report["errors"][:20]:
            etable.add_row(e.get("stage", ""), e.get("path", ""), e.get("message", ""))
        console.print(etable)
        if len(report["errors"]) > 20:
            console.print(f"[dim]… and {len(report['errors']) - 20} more[/dim]")
    raise typer.Exit(0 if report["valid"] else 1)
