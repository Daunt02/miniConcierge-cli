"""Startup recovery scan (Mission 02 / C6b).

On boot: load durable state, expire leases, fail-safe anything interrupted
mid-execution (never silently resumed), and report. Covers the §6
"persist and recover" step for process crashes.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from .mission import MissionState, MissionStore, TERMINAL_STATES
from .miniqueue.service import MiniQueue


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def recovery_scan(
    mission_store: MissionStore,
    queue: MiniQueue,
    *,
    now: Optional[datetime] = None,
    actor: str = "miniConcierge-recovery",
) -> dict[str, Any]:
    """Run the full startup recovery scan. Returns the recovery report."""
    now = now or _utcnow()
    report: dict[str, Any] = {
        "at": now.isoformat(),
        "queue": queue.recovery_scan(now=now),
        "missions_interrupted": [],
        "missions_total": 0,
    }
    missions = mission_store.list()
    report["missions_total"] = len(missions)
    for m in missions:
        if m.state == MissionState.EXECUTING:
            mission_store.transition(
                m.mission_id,
                MissionState.FAILED,
                actor,
                reason="interrupted: process boundary crossed without a completion "
                       "receipt; never silently resumed — re-authorization required",
            )
            report["missions_interrupted"].append(m.mission_id)
    report["terminal_missions"] = sum(
        1 for m in mission_store.list() if m.state in TERMINAL_STATES
    )
    return report
