"""
tokens.py — SENTINEL token metric machine CLI.

Governed token-budget/telemetry substrate. Every command is backed by a real
capability in ``mini_concierge.cli.core.token_ledger``; nothing here is
naming symmetry.

NOTE: ``ingest --from`` reads a LOCAL JSON file only. It performs no
network access and no external calls. Synthetic fixtures are always labeled
SYNTHETIC and are never merged into actual runtime totals.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from mini_concierge.cli.core import token_ledger as T

app = typer.Typer(
    help="SENTINEL token metric machine: configured budget, usage ledger, "
    "governance, receipts, replay (distinct from the Kairos telemetry "
    "'sentinel' engine)",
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


def _fmt_num(value) -> str:
    if value is None:
        return "NO_USAGE_DATA"
    if isinstance(value, float):
        if value.is_integer():
            value = int(value)
        else:
            return f"{value:,.2f}"
    return f"{value:,}"


def _fmt_pct(value) -> str:
    if value is None:
        return "NO_USAGE_DATA"
    return f"{value * 100:.2f}%"


# ---------------------------------------------------------------------------
# init / ingest
# ---------------------------------------------------------------------------


@app.command("init")
def init(
    store: str = typer.Option(DEFAULT_STORE, "--store", help="Store directory"),
    budget_total: int = typer.Option(
        T.DEFAULT_BUDGET_TOTAL, "--budget-total", help="Configured budget (tokens)"
    ),
    force: bool = typer.Option(
        False, "--force", help="Replace an existing budget configuration"
    ),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """Initialize the token budget configuration artifact.

    The budget is USER_CONFIGURED: operator configuration, never a
    provider-reported balance.
    """
    try:
        config = T.init_budget(store, budget_total=budget_total, force=force)
    except Exception as exc:
        _fail(str(exc))
    _emit(
        {
            "budget_id": config["budget_id"],
            "budget_total": config["budget_total"],
            "budget_source": config["budget_source"],
            "measurement_start": config["measurement_start"],
            "note": "budget_source=USER_CONFIGURED: configuration, not telemetry",
        },
        json_output,
    )


@app.command("ingest")
def ingest(
    from_file: str = typer.Option(
        ..., "--from", help="LOCAL JSON file: object or list of usage receipts"
    ),
    store: str = typer.Option(DEFAULT_STORE, "--store", help="Store directory"),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """Append usage receipts from a local JSON file (no network calls)."""
    try:
        raw = json.loads(Path(from_file).read_text(encoding="utf-8"))
    except Exception as exc:
        _fail(f"cannot load receipts: {exc}")
    raws = raw if isinstance(raw, list) else [raw]
    stored = []
    try:
        for item in raws:
            if not isinstance(item, dict):
                raise ValueError("each receipt must be a JSON object")
            fields = dict(item)
            usage_id = fields.pop("usage_id", None)
            receipt = T.new_usage_receipt(**fields)
            if usage_id:
                receipt["usage_id"] = usage_id
            stored.append(T.append_usage(store, receipt))
    except ValueError as exc:
        _fail(str(exc))
    _emit(
        {
            "ingested": [
                {
                    "usage_id": r["usage_id"],
                    "measurement_source": r["measurement_source"],
                    "total_tokens": r.get("total_tokens"),
                }
                for r in stored
            ]
        },
        json_output,
    )


# ---------------------------------------------------------------------------
# status / ledger
# ---------------------------------------------------------------------------


@app.command("status")
def status(
    store: str = typer.Option(DEFAULT_STORE, "--store", help="Store directory"),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """Compact trust state for the token budget."""
    view = T.ledger_view(store)
    trust = T.trust_view(store)
    payload = {
        "budget_total": view["budget_total"],
        "budget_source": view["budget_source"],
        "consumed": view["consumed"],
        "remaining": view["remaining"],
        "utilization": view["utilization"],
        "governance": view["governance"],
        "governance_decision": view["governance_decision"],
        "trust": trust,
    }
    if json_output:
        _emit(payload, True)
        return
    table = Table(title="SENTINEL token status", show_header=False)
    table.add_row("Budget", _fmt_num(view["budget_total"]))
    table.add_row("Source", str(view["budget_source"] or "NO_BUDGET_CONFIG"))
    table.add_row("Consumed", _fmt_num(view["consumed"]))
    table.add_row("Remaining", _fmt_num(view["remaining"]))
    table.add_row("Utilization", _fmt_pct(view["utilization"]))
    table.add_row("Governance", str(view["governance"]))
    table.add_row("Decision", str(view["governance_decision"]))
    table.add_row("Measurement", str(trust["measurement_integrity"]))
    table.add_row("Source quality", str(trust["source_quality"]))
    table.add_row("Projection", str(trust["projection_confidence"]))
    table.add_row("Lineage", "COMPLETE" if trust["lineage_complete"] else "INCOMPLETE")
    table.add_row("Replayable", "YES" if trust["replayable"] else "NO")
    console.print(table)


@app.command("ledger")
def ledger(
    store: str = typer.Option(DEFAULT_STORE, "--store", help="Store directory"),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """Render the full token ledger."""
    view = T.ledger_view(store)
    if json_output:
        _emit(view, True)
        return
    proj = view["projected_exhaustion"] or "PROJECTION_UNAVAILABLE"
    lines = [
        "TOKEN LEDGER",
        "══════════════════════════════════════",
        f"Budget              {_fmt_num(view['budget_total']):>15}",
        f"Source              {str(view['budget_source'] or 'NO_BUDGET_CONFIG'):>15}",
        f"Consumed            {_fmt_num(view['consumed']):>15}",
        f"Remaining           {_fmt_num(view['remaining']):>15}",
        f"Utilization         {_fmt_pct(view['utilization']):>15}",
        "",
        "Burn Rate",
        f"  Per second        {_fmt_num(view['burn_rate_tokens_per_second']):>15}",
        f"  Hourly            {_fmt_num(view['velocity']['tokens_per_hour']):>15}",
        f"  Daily             {_fmt_num(view['velocity']['tokens_per_day']):>15}",
        f"  7-Day             {_fmt_num(view['velocity']['tokens_per_7d']):>15}",
        f"  30-Day            {_fmt_num(view['velocity']['tokens_per_30d']):>15}",
        "",
        "Projection",
        f"  Exhaustion        {proj:>15}",
        f"  Status            {view['projection_status']:>15}",
        "",
        "Governance",
        f"  State             {view['governance']:>15}",
        f"  Decision          {view['governance_decision']:>15}",
        f"  Velocity          {view['velocity_state']:>15}",
        "",
        "Integrity",
        f"  Measurement       {view['measurement_status']:>15}",
        f"  Lineage           {'COMPLETE' if view['lineage_complete'] else 'INCOMPLETE':>15}",
        f"  Replayable        {'YES' if view['replayable'] else 'NO':>15}",
        "══════════════════════════════════════",
    ]
    console.print(Panel("\n".join(lines), title="token ledger"))


# ---------------------------------------------------------------------------
# usage / velocity / projection / governance
# ---------------------------------------------------------------------------


@app.command("usage")
def usage(
    store: str = typer.Option(DEFAULT_STORE, "--store", help="Store directory"),
    source: Optional[str] = typer.Option(None, "--source", help="Filter by source"),
    mission: Optional[str] = typer.Option(None, "--mission", help="Filter by mission"),
    include_synthetic: bool = typer.Option(
        False, "--include-synthetic", help="Include SYNTHETIC fixtures"
    ),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """List usage receipts."""
    receipts = T.read_usage(
        store,
        sources=[source] if source else None,
        include_synthetic=include_synthetic,
        mission_id=mission,
    )
    _emit({"count": len(receipts), "receipts": receipts}, json_output)


@app.command("velocity")
def velocity(
    store: str = typer.Option(DEFAULT_STORE, "--store", help="Store directory"),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """Token velocity across aggregation windows."""
    view = T.ledger_view(store)
    _emit(
        {
            "velocity": view["velocity"],
            "burn_rate_tokens_per_second": view["burn_rate_tokens_per_second"],
            "velocity_state": view["velocity_state"],
        },
        json_output,
    )


@app.command("projection")
def projection(
    store: str = typer.Option(DEFAULT_STORE, "--store", help="Store directory"),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """Exhaustion projection (null when insufficient history)."""
    view = T.ledger_view(store)
    _emit(
        {
            "projected_exhaustion": view["projected_exhaustion"],
            "projection_status": view["projection_status"],
            "remaining": view["remaining"],
            "burn_rate_tokens_per_second": view["burn_rate_tokens_per_second"],
        },
        json_output,
    )


@app.command("governance")
def governance(
    store: str = typer.Option(DEFAULT_STORE, "--store", help="Store directory"),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """Governance evaluation: thresholds, velocity anomaly, runaway findings."""
    budget = T.load_budget(store)
    agg = T.aggregate(store)
    gov = T.govern(agg, budget)
    anomalies = T.detect_anomalies(T.read_usage(store), budget or {})
    payload = {**gov, "anomalies": anomalies}
    if json_output:
        _emit(payload, True)
        return
    console.print(
        Panel(
            f"State: {gov['budget_state']}\n"
            f"Velocity: {gov['velocity_state']}\n"
            f"Decision: {gov['decision']} (advisory only)\n"
            f"Anomalies: {len(anomalies)}",
            title="token governance",
        )
    )
    for a in anomalies:
        console.print(
            f"  - {a['anomaly_id']} [{a['detection_rule']}] "
            f"observed={a['observed_value']} threshold={a['threshold']} "
            f"-> {a['recommended_governance_action']}"
        )


# ---------------------------------------------------------------------------
# receipts / replay
# ---------------------------------------------------------------------------


@app.command("receipts")
def receipts(
    store: str = typer.Option(DEFAULT_STORE, "--store", help="Store directory"),
    build: bool = typer.Option(False, "--build", help="Build a new metric receipt"),
    mission_id: Optional[str] = typer.Option(None, "--mission-id"),
    run_id: Optional[str] = typer.Option(None, "--run-id"),
    verify: Optional[str] = typer.Option(
        None, "--verify", help="Verify a receipt by ID"
    ),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """List, build, or verify metric receipts."""
    paths = T._ensure_layout(store)
    if verify:
        path = paths["receipts"] / f"{verify}.json"
        if not path.is_file():
            _fail(f"receipt not found: {verify}")
        result = T.verify_receipt(json.loads(path.read_text(encoding="utf-8")))
        _emit(result, json_output)
        return
    if build:
        receipt = T.build_receipt(store, mission_id=mission_id, run_id=run_id)
        _emit(
            {
                "receipt_id": receipt["receipt_id"],
                "integrity_hash": receipt["integrity_hash"],
                "signature_status": receipt["signature_status"],
            },
            json_output,
        )
        return
    ids = sorted(p.stem for p in paths["receipts"].glob("*.json"))
    _emit({"count": len(ids), "receipt_ids": ids}, json_output)


@app.command("replay")
def replay(
    store: str = typer.Option(DEFAULT_STORE, "--store", help="Store directory"),
    receipt_id: str = typer.Option(..., "--receipt-id", help="Receipt to replay"),
    json_output: bool = typer.Option(False, "--json", help="Emit raw JSON output"),
) -> None:
    """Deterministically replay a metric receipt from its pinned inputs."""
    paths = T._ensure_layout(store)
    path = paths["receipts"] / f"{receipt_id}.json"
    if not path.is_file():
        _fail(f"receipt not found: {receipt_id}")
    receipt = json.loads(path.read_text(encoding="utf-8"))
    result = T.replay(store, receipt)
    _emit(result, json_output)
