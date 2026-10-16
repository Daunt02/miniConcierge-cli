"""miniGit command surface -- Typer CLI over the miniGit authority.

Thin delegation only: every command constructs a MiniGitAuthority bound
to the repository and invokes exactly one authority operation.  There is
no code path here that touches git directly.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import typer
from rich.console import Console

from mini_concierge.cli.core.minigit import (
    MiniGitAuthority,
    MiniGitError,
    save_receipt,
)

app = typer.Typer(help="miniGit: governed Git mutation authority")
console = Console()


def _authority(repo: str, mission_id: str) -> MiniGitAuthority:
    return MiniGitAuthority(repo_path=repo, mission_id=mission_id)


def _emit(result: dict[str, Any], receipt: dict[str, Any], receipt_path: str | None) -> None:
    if receipt_path:
        save_receipt(receipt, receipt_path)
        console.print(f"[dim]receipt -> {receipt_path}[/dim]")
    console.print(f"[bold]{receipt['state']}[/bold] {receipt['operation']}")
    console.print_json(json.dumps(result, indent=2))


def _handle(fn: Callable[[], tuple[dict[str, Any], dict[str, Any]]],
            receipt_path: str | None) -> None:
    try:
        result, receipt = fn()
    except MiniGitError as exc:
        if receipt_path:
            save_receipt(exc.receipt, receipt_path)
        console.print(f"[bold red]{exc.receipt['state']}[/bold red] "
                      f"{exc.receipt['operation']}: {exc}")
        raise typer.Exit(code=2) from exc
    _emit(result, receipt, receipt_path)


@app.command("status")
def status(
    repo: str = typer.Option(".", "--repo", help="Repository path"),
    mission_id: str = typer.Option("unspecified", "--mission"),
    receipt_path: str | None = typer.Option(None, "--receipt"),
) -> None:
    """Read-only repository status via the miniGit authority."""
    _handle(lambda: _authority(repo, mission_id).status(), receipt_path)


@app.command("branch")
def branch(
    name: str | None = typer.Argument(None, help="Branch name to create"),  # noqa: B008 — idiomatic typer pattern (cf. cab.py, sentinel.py)
    create: bool = typer.Option(False, "--create", help="Create the branch"),
    repo: str = typer.Option(".", "--repo", help="Repository path"),
    mission_id: str = typer.Option("unspecified", "--mission"),
    receipt_path: str | None = typer.Option(None, "--receipt"),
) -> None:
    """List branches, or create one, via the miniGit authority."""
    _handle(lambda: _authority(repo, mission_id).branch(name=name, create=create),
            receipt_path)


@app.command("stage")
def stage(
    paths: list[str] = typer.Argument(..., help="Paths to stage"),  # noqa: B008 — idiomatic typer pattern
    repo: str = typer.Option(".", "--repo", help="Repository path"),
    mission_id: str = typer.Option("unspecified", "--mission"),
    receipt_path: str | None = typer.Option(None, "--receipt"),
) -> None:
    """Stage paths via the miniGit authority."""
    _handle(lambda: _authority(repo, mission_id).stage(paths), receipt_path)


@app.command("commit")
def commit(
    message: str = typer.Option(..., "-m", "--message", help="Commit message"),
    repo: str = typer.Option(".", "--repo", help="Repository path"),
    mission_id: str = typer.Option("unspecified", "--mission"),
    receipt_path: str | None = typer.Option(None, "--receipt"),
) -> None:
    """Commit the staged index via the miniGit authority."""
    _handle(lambda: _authority(repo, mission_id).commit(message), receipt_path)


@app.command("tag")
def tag(
    name: str = typer.Argument(..., help="Tag name"),
    message: str | None = typer.Option(None, "-m", "--message"),
    repo: str = typer.Option(".", "--repo", help="Repository path"),
    mission_id: str = typer.Option("unspecified", "--mission"),
    receipt_path: str | None = typer.Option(None, "--receipt"),
) -> None:
    """Create a version tag via the miniGit authority."""
    _handle(lambda: _authority(repo, mission_id).tag(name, message), receipt_path)


@app.command("integrate")
def integrate(
    source: str = typer.Argument(..., help="Source branch to merge"),
    strategy: str = typer.Option("no-ff", "--strategy",
                                help="no-ff | ff-only"),
    repo: str = typer.Option(".", "--repo", help="Repository path"),
    mission_id: str = typer.Option("unspecified", "--mission"),
    receipt_path: str | None = typer.Option(None, "--receipt"),
) -> None:
    """Merge a branch into the current one via the miniGit authority."""
    _handle(lambda: _authority(repo, mission_id).integrate(source, strategy),
            receipt_path)


@app.command("push")
def push(
    remote: str = typer.Option("origin", "--remote"),
    ref: str | None = typer.Option(None, "--ref",
                                     help="Ref to push (default: current branch)"),
    repo: str = typer.Option(".", "--repo", help="Repository path"),
    mission_id: str = typer.Option("unspecified", "--mission"),
    receipt_path: str | None = typer.Option(None, "--receipt"),
) -> None:
    """Push via the miniGit authority (never force)."""
    _handle(lambda: _authority(repo, mission_id).push(remote, ref), receipt_path)


if __name__ == "__main__":
    app()
