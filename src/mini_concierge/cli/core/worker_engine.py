"""Distributed Worker Pooling and Spectral Introspection engine."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from mini_concierge.cli.exceptions import ConfigError
from mini_concierge.cli.core.ledger_integrity import verify_ledger_record

LEDGER_DIR = Path(".system_generated/ledgers")
CONFIG_PATH = Path("miniconcierge.toml")


def adjust_worker_pool(direction: str, count: int) -> int:
    """
    Adjusts the max_workers concurrency limit in miniconcierge.toml.
    """
    if count <= 0:
        raise ConfigError("Scale count must be positive.")

    current_limit = 5  # Default
    content = ""

    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            content = f.read()
            match = re.search(r'max_workers\s*=\s*(\d+)', content)
            if match:
                current_limit = int(match.group(1))

    if direction == "up":
        new_limit = current_limit + count
    elif direction == "down":
        new_limit = max(1, current_limit - count)
    else:
        raise ConfigError("Direction must be 'up' or 'down'")

    MAX_WORKERS = 200
    if new_limit > MAX_WORKERS:
        raise ConfigError(
            f"max_workers {new_limit} exceeds safety ceiling {MAX_WORKERS}. "
            f"Use 'worker pool-scale down {new_limit - MAX_WORKERS}' to bring it back within bounds."
        )

    if "max_workers" in content:
        content = re.sub(r'max_workers\s*=\s*\d+', f'max_workers = {new_limit}', content)
    else:
        content += f"\n[worker_pool]\nmax_workers = {new_limit}\n"

    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        f.write(content.strip() + "\n")

    return new_limit


def execute_spectral_introspection() -> list[dict[str, str]]:
    """
    Scans the ledger to detect Spectral Gaps.
    A Spectral Gap is a run that does not have a valid final status.
    """
    if not LEDGER_DIR.exists():
        return []

    gaps: list[dict[str, str]] = []
    valid_statuses = {"COMPLETED", "FAILED", "ERROR", "TIMEOUT", "REVERTED"}

    for filepath in LEDGER_DIR.glob("run-*.json"):
        if "_REVERT" in filepath.name:
            continue

        run_id = filepath.stem
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data: dict[str, Any] = json.load(f)
                status = data.get("status", "UNKNOWN")

                revert_path = LEDGER_DIR / f"{run_id}_REVERT.json"
                if revert_path.exists():
                    status = "REVERTED"
                    continue

                if not verify_ledger_record(data):
                    gaps.append({
                        "run_id": run_id,
                        "issue": "Ledger trace failed integrity verification"
                    })
                    continue

                if status not in valid_statuses:
                    gaps.append({
                        "run_id": run_id,
                        "issue": f"Invalid terminal state: {status}"
                    })
        except json.JSONDecodeError:
            gaps.append({
                "run_id": run_id,
                "issue": "Ledger trace is corrupted or unreadable (JSON Decode Error)"
            })

    return gaps


def heal_spectral_gaps() -> list[dict[str, Any]]:
    """
    Scans the ledger for Spectral Gaps and automatically self-heals desynchronizations
    by issuing cryptographic tombstones to strike chaotic runs from the active matrix.
    """
    from mini_concierge.cli.core.rewind_engine import execute_temporal_rewind
    gaps = execute_spectral_introspection()
    healed: list[dict[str, Any]] = []

    for gap in gaps:
        run_id = gap["run_id"]
        issue = gap["issue"]
        try:
            tombstone_res = execute_temporal_rewind(run_id)
            healed.append({
                "run_id": run_id,
                "issue": issue,
                "status": "HEALED",
                "tombstone": tombstone_res
            })
        except Exception as exc:
            healed.append({
                "run_id": run_id,
                "issue": issue,
                "status": "HEAL_FAILED",
                "error": str(exc)
            })

    return healed


def get_dynamic_polling_interval(
    current_vector: list[float],
    prev_vector: list[float],
    threshold: float = 0.85,
    t_min: float = 0.01,
    t_max: float = 2.0
) -> float:
    """
    Computes dynamic polling interval T_poll based on state-change velocity (||dV/dt||).
    T_poll = max(t_min, t_max * (1.0 - min(1.0, potential / threshold)))
    """
    import math
    if len(current_vector) != len(prev_vector):
        return t_max

    sq_sum = sum((c - p) ** 2 for c, p in zip(current_vector, prev_vector))
    potential = math.sqrt(sq_sum)

    # Scale dynamically between t_min and t_max
    factor = 1.0 - min(1.0, potential / threshold)
    t_poll = t_max * factor
    return max(t_min, t_poll)


