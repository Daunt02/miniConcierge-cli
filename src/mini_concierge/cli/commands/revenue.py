"""
revenue.py — direct revenue acquisition corridor CLI.

Every command is backed by a real capability in
``mini_concierge.cli.core.revenue``; nothing here is naming symmetry.

NOTE: ``scan --from`` reads a LOCAL JSON file only.  It performs no
network access and no external calls — the file format is an object or a
list of opportunity descriptors.  No real buyer is ever contacted by any
command in this namespace.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from mini_concierge.cli.core import mission as M
from mini_concierge.cli.core import revenue as R
from mini_concierge.cli.core.mission_store import MissionStore

app = typer.Typer(
    help="Direct revenue acquisition corridor: opportunity→mission→receipt",
    rich_markup_mode="rich",
)
console = Console()

DEFAULT_STORE = ".miniconcierge-store"


def _emit(payload: dict, json_output: bool) -> None:
    if json_output:
        print(json.dumps(payload, indent=2))
    else:
        console.print_json(json.dumps(payload, indent=2))


def _fail(message: str) -> None:
    console.print(f"[bold red]error:[/bold red] {message}")
    raise typer.Exit(code=1)


@app.command("scan")
def scan(
    from_file: str = typer.Option(
        ..., "--from",
        help="LOCAL JSON file: object or list of opportunity descriptors "
             "(no network, no external calls)"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Intake opportunity descriptors from a local JSON file (DRY-RUN)."""
    try:
        raw = json.loads(Path(from_file).read_text(encoding="utf-8"))
    except Exception as exc:
        _fail(f"cannot load descriptors: {exc}")
    descriptors = raw if isinstance(raw, list) else [raw]
    try:
        opps = R.scan_opportunities(descriptors, store)
    except ValueError as exc:
        _fail(str(exc))
    _emit({
        "intaked": [
            {"opportunity_id": o["id"], "status": o["status"]} for o in opps
        ],
        "count": len(opps),
    }, json_output)


@app.command("inspect")
def inspect_opp(
    opp_id: str = typer.Argument(..., help="Opportunity id (OPP-<ULID>)"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Show an opportunity record."""
    opp = MissionStore(store).get_opportunity(opp_id)
    if opp is None:
        _fail(f"unknown opportunity_id {opp_id!r}")
    _emit(opp, json_output)


@app.command("qualify")
def qualify(
    opp_id: str = typer.Argument(..., help="Opportunity id (OPP-<ULID>)"),
    key_path: Optional[str] = typer.Option(
        None, "--key-path", help="Path to Ed25519 private key for C4 sealing"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Run the SENTINEL pass and C0-C4 governance; QUALIFIED or REJECTED."""
    try:
        result = R.qualify_opportunity(opp_id, store, key_path=key_path)
    except ValueError as exc:
        _fail(str(exc))
    opp = result["opportunity"]
    govern = next(s for s in result["sentinel"] if s["stage"] == "GOVERN")
    _emit({
        "opportunity_id": opp_id,
        "status": opp["status"],
        "commercial_class": opp["commercial_class"],
        "class_rationale": opp["class_rationale"],
        "governance_decision": govern["evidence"]["decision"],
        "gates": govern["evidence"]["gates"],
        "sentinel_stages": [
            {"stage": s["stage"], "status": s["status"],
             "detail": s["detail"]} for s in result["sentinel"]
        ],
    }, json_output)


@app.command("propose")
def propose(
    opp_id: str = typer.Argument(..., help="Opportunity id (OPP-<ULID>)"),
    key_path: Optional[str] = typer.Option(
        None, "--key-path", help="Path to Ed25519 private key for signing"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Build the signed proposal artifact (status → PROPOSED)."""
    try:
        result = R.propose_opportunity(opp_id, store, key_path=key_path)
    except ValueError as exc:
        _fail(str(exc))
    art = result["artifact"]
    _emit({
        "opportunity_id": opp_id,
        "status": result["opportunity"]["status"],
        "artifact_id": art["artifact_id"],
        "sha256": art["sha256"],
        "signature": art["signature"],
        "key_fingerprint": art["key_fingerprint"],
    }, json_output)


@app.command("authorize")
def authorize(
    opp_id: str = typer.Argument(..., help="Opportunity id (OPP-<ULID>)"),
    by: str = typer.Option(..., "--by", help="Authorizing invoker"),
    scope: str = typer.Option("revenue:execute", "--scope",
                              help="Authorization scope"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Create + authorize the revenue mission (status → AUTHORIZED)."""
    try:
        result = R.authorize_opportunity(opp_id, by, store, scope=scope)
    except ValueError as exc:
        _fail(str(exc))
    _emit({
        "opportunity_id": opp_id,
        "status": result["opportunity"]["status"],
        "mission_id": result["mission"]["mission_id"],
        "authorization_reference": result["authorization"]["authorization_reference"],
        "scope": result["authorization"]["scope"],
    }, json_output)


@app.command("link")
def link(
    opp_id: str = typer.Argument(..., help="Opportunity id (OPP-<ULID>)"),
    run_id: str = typer.Argument(..., help="Run id (INTAKE-<ULID>)"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Verify a run's lineage and link it to the opportunity (fail-closed).

    Nine governance checks run before any state change.  Re-linking the
    same (opportunity, run) pair is an idempotent no-op; linking a
    conflicting run is refused.
    """
    try:
        result = R.verify_and_link_run(opp_id, run_id, store)
    except ValueError as exc:
        _emit({"linked": False, "opportunity_id": opp_id, "run_id": run_id,
               "reason": str(exc)}, json_output)
        raise typer.Exit(code=2)
    _emit(result, json_output)


@app.command("ledger")
def ledger(
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Read-only revenue ledger: pipeline vs contracted vs received.

    Computed from store reads only; never writes.  Pipeline value is
    EXPECTED, not received.
    """
    _emit(R.compute_ledger(store), json_output)


@app.command("metrics")
def metrics(
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Commercial funnel metrics from real store reads.

    Rates are "UNAVAILABLE" when the denominator is zero — never a
    fabricated 0%.
    """
    _emit(R.compute_metrics(store), json_output)


@app.command("readiness")
def readiness(
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Deterministic first-real-opportunity readiness check.

    Returns READY, READY_WITH_EXTERNAL_BOUNDARIES, or BLOCKED.  Payment
    receipt capability is an external boundary by design.
    """
    _emit(R.compute_readiness(store), json_output)


@app.command("verify")
def verify(
    opp_id: str = typer.Argument(..., help="Opportunity id (OPP-<ULID>)"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Independently verify the opportunity's linked run (honest if none)."""
    opp = MissionStore(store).get_opportunity(opp_id)
    if opp is None:
        _fail(f"unknown opportunity_id {opp_id!r}")
    run_id = opp.get("run_id")
    if not run_id:
        _emit({
            "opportunity_id": opp_id,
            "status": opp["status"],
            "run_id": None,
            "verified": False,
            "reason": "no executed run linked to this opportunity yet",
        }, json_output)
        raise typer.Exit(code=2)
    result = M.verify_run_integrity(store_dir=store, run_id=run_id)
    _emit(result, json_output)
    if not result["ok"]:
        raise typer.Exit(code=2)


@app.command("history")
def history(
    opp_id: str = typer.Argument(..., help="Opportunity id (OPP-<ULID>)"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Show opportunity → mission → authorizations → runs → receipts lineage."""
    try:
        lin = R.opportunity_lineage(opp_id, store)
    except ValueError as exc:
        _fail(str(exc))
    opp = lin["opportunity"]
    _emit({
        "opportunity_id": opp["id"],
        "status": opp["status"],
        "commercial_class": opp["commercial_class"],
        "artifact_id": opp.get("artifact_id"),
        "mission": lin["mission"],
        "runs": lin["runs"],
        "artifact_manifest": lin["artifact"],
        "registry_event_count": len(lin["registry_events"]),
        "opportunity_history": opp.get("history", []),
    }, json_output)
