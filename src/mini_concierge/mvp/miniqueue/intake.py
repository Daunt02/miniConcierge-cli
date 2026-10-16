"""miniMuse intake adapter for miniQueue (slice-1, minimal).

The canonical pipeline is miniMuse -> miniMission -> miniQueue (spec §1).
This module is the narrow intake surface: a miniMuse consideration packet
becomes a DISCOVERED entry; `propose()` moves it to PROPOSED. Everything
downstream (ELIGIBLE -> ... ) is governed by core.transition.

miniMuse is intake-only: it never executes, never authorizes. Intake creates
considerations, not permissions.
"""

from __future__ import annotations

from .core import QueueEntry, transition


def intake_packet(
    mission_id: str,
    title: str,
    *,
    slice_id: str | None = None,
    scope_bounded: str | None = None,
    verification_named: str | None = None,
    dependencies: list[str] | None = None,
    priority: float = 0.0,
    source: str = "miniMuse",
) -> QueueEntry:
    """Capture a miniMuse consideration as a DISCOVERED queue entry."""
    return QueueEntry(
        mission_id=mission_id,
        slice_id=slice_id,
        title=title,
        state="DISCOVERED",
        priority=priority,  # advisory only (QI-2)
        scope_bounded=scope_bounded,
        verification_named=verification_named,
        dependencies=list(dependencies or []),
        history=[{"intake_source": source, "note": "miniMuse consideration captured"}],
    )


def propose(entry: QueueEntry, actor: str = "miniMuse") -> QueueEntry:
    """DISCOVERED -> PROPOSED. A proposal is not an approval (spec §4)."""
    return transition(entry, "PROPOSED", actor,
                      reason="staged as a slice proposal awaiting approval")
