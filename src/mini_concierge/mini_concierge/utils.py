"""Utility helpers shared across the CLI."""
from __future__ import annotations

import datetime as dt
import json
import pathlib
from collections.abc import Mapping
from typing import Any

from rich.console import Console
from rich.table import Table

# ----------------------------------------------------------------------
# Global Rich console – configured in the entry point
# ----------------------------------------------------------------------
console: Console = Console(highlighter=None, markup=True)
err_console: Console = Console(highlighter=None, markup=True, stderr=True)


# ----------------------------------------------------------------------
# Minimal event logger – writes JSON lines to the ledger (or stdout in dev)
# ----------------------------------------------------------------------
def log_event(event_type: str, payload: Mapping[str, Any] | None = None) -> None:
    """
    Write a JSON‑encoded event to the ledger file defined in the global config.
    Propagates traceId and spanId and appends [E]/[I]/[H] provenance tagging (Items 13 & 15).
    """
    import uuid
    timestamp = dt.datetime.now(dt.timezone.utc).isoformat()

    payload_dict = dict(payload or {})

    # 1. Propagate or generate traceId and spanId (Item 13)
    trace_id = payload_dict.get("traceId") or str(uuid.uuid4())
    span_id = payload_dict.get("spanId") or str(uuid.uuid4())[:16]

    payload_dict["traceId"] = trace_id
    payload_dict["spanId"] = span_id

    # 2. Add Provenance tag (Item 15)
    # E = Evidence (State validation/Execution traces/Integrity check)
    # I = Intent (DAG planning/normalization)
    # H = Heuristics (Performance metrics/Warnings/Diagnostics)
    prov = "E"
    if "plan" in event_type.lower() or "intent" in event_type.lower():
        prov = "I"
    elif "perf" in event_type.lower() or "warn" in event_type.lower() or "health" in event_type.lower():
        prov = "H"

    entry = {
        "timestamp": timestamp,
        "event_type": event_type,
        "provenance": prov,
        "payload": payload_dict
    }

    # Retrieve the ledger path from the current CLI context, if available.
    # ``click.get_current_context(silent=True)`` returns the active Context or None.
    # If the context is missing (e.g., during unit tests), we fall back to stdout.
    try:
        from click import get_current_context

        ctx = get_current_context(silent=True)
        cfg = ctx.obj.get("config") if ctx and ctx.obj else None
        ledger_path: pathlib.Path = cfg.ledger_path if cfg else pathlib.Path("ledger.json")
    except Exception:  # pragma: no cover
        ledger_path = pathlib.Path("ledger.json")

    try:
        with ledger_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError as exc:
        err_console.print(f"[red]Failed to write ledger entry:[/red] {exc}")


# ----------------------------------------------------------------------
# Simple pretty‑printer helpers (optional)
# ----------------------------------------------------------------------
def pretty_table(title: str, rows: list[tuple[str, Any]]) -> None:
    """
    Render a two‑column table with *title* and a list of ``(label, value)`` rows.
    """
    table = Table(title=title, show_header=False, box=None)
    table.add_column("Key", style="cyan", no_wrap=True)
    table.add_column("Value", style="magenta")
    for key, value in rows:
        table.add_row(str(key), str(value))
    console.print(table)
