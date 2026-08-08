"""Temporal Rewind Engine — cryptographic tombstone ledger for miniConcierge."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mini_concierge.cli.exceptions import LedgerError

LEDGER_DIR = Path(".system_generated/ledgers")


def execute_temporal_rewind(run_id: str) -> dict[str, Any]:
    """
    Executes a temporal rewind by generating a cryptographic tombstone receipt
    that explicitly marks a specific run_id as REVERTED, ensuring it is
    ignored by downstream vector syncs or system state dependencies.
    """
    trace_path = LEDGER_DIR / f"{run_id}.json"
    revert_path = LEDGER_DIR / f"{run_id}_REVERT.json"

    if not trace_path.exists():
        raise LedgerError(f"Cannot rewind: Run {run_id} does not exist in the ledger.")

    if revert_path.exists():
        raise LedgerError(f"Temporal Paradox Prevented: Run {run_id} has already been reverted.")

    # Load original trace to compute its hash
    with open(trace_path, "r", encoding="utf-8") as f:
        original_trace: dict[str, Any] = json.load(f)

    original_trace_bytes = json.dumps(original_trace, sort_keys=True).encode('utf-8')
    original_hash = hashlib.sha256(original_trace_bytes).hexdigest()

    # Create the tombstone ledger event
    revert_event: dict[str, Any] = {
        "event_type": "TEMPORAL_REVERSION",
        "target_run_id": run_id,
        "original_hash": original_hash,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "status": "REVERTED",
        "rationale": "Explicit user-invoked temporal rewind"
    }

    with open(revert_path, "w", encoding="utf-8") as f:
        json.dump(revert_event, f, indent=2)

    return revert_event


def get_ledger_status() -> list[dict[str, Any]]:
    """
    Scans the ledger directory and returns a summary of all executed runs
    and their current temporal state (Active vs Reverted).
    """
    if not LEDGER_DIR.exists():
        return []

    runs: dict[str, dict[str, Any]] = {}

    # First pass: map base runs
    for filepath in LEDGER_DIR.glob("run-*.json"):
        if "_REVERT" in filepath.name:
            continue

        run_id = filepath.stem
        with open(filepath, "r", encoding="utf-8") as f:
            data: dict[str, Any] = json.load(f)
            runs[run_id] = {
                "run_id": run_id,
                "target": data.get("target", "UNKNOWN"),
                "timestamp": data.get("timestamp"),
                "base_status": data.get("status"),
                "temporal_state": "ACTIVE"
            }

    # Second pass: apply tombstones
    for filepath in LEDGER_DIR.glob("run-*_REVERT.json"):
        with open(filepath, "r", encoding="utf-8") as f:
            revert_data: dict[str, Any] = json.load(f)
            target_id = revert_data.get("target_run_id")
            if target_id in runs:
                runs[target_id]["temporal_state"] = "REVERTED"

    # Sort chronologically by timestamp
    sorted_runs = sorted(runs.values(), key=lambda x: x["timestamp"] or "")
    return sorted_runs
