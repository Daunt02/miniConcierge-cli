"""miniClarify → miniQueue handoff adapter (MC-B3).

When a miniClarify Resolution cannot be answered synchronously — a deferred
answer, or a request left unanswered — this pure adapter converts it into a
QueueEntry-conformant dict (miniQueue v0.1 §3 data model) so the clarification
becomes visible, trackable queue work instead of dying silently.

Eligibility: handoff-eligible ⟺ ``resolution.request is not None AND NOT
resolution.resolved``. Fail-closed resolutions with no request (malformed
declaration, forged packet, authorization_action refusal) are NOT eligible:
there is nothing to answer, and their ``fail_closed`` telemetry already fired.

Bounds (load-bearing):
  * ``authorization_ref`` is explicitly None in every produced dict. There is
    no code path that sets it: clarification work is not executable, and this
    adapter cannot mint authority.
  * State is ``DISCOVERED`` only. The adapter never calls ``propose()`` and
    never moves an entry beyond DISCOVERED — proposing is a governed step.
  * Pure function: Resolution in → dict out. No I/O, no queue writes, no store
    access, no miniQueue imports — the caller owns the queue. Output is proven
    JSON-serializable before return (like ``render_selector``).
  * The tappable selector payload (``render_selector``) travels embedded in
    ``history[0]`` so whoever claims the entry can answer it.

Honesty limit: this slice creates queue *visibility* for unanswered
clarifications, not a resolution mechanism — nothing here answers the
question, assigns it, or notifies anyone. A queued clarification that nobody
claims ages silently; staleness detection belongs to miniQueueWatch, out of
scope.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional

from . import telemetry as _telemetry
from .clarify import Resolution
from .selectors import render_selector

_TITLE_PREFIX = "Clarification needed: "


def _truncate(text: Any, limit: int = _telemetry.MAX_STR_CHARS) -> str:
    s = str(text)
    if len(s) > limit:
        return s[: limit - 3] + "..."
    return s


def _reason_value(request: Any) -> Any:
    return getattr(request.reason, "value", request.reason)


def handoff_to_queue(resolution: Resolution) -> Optional[Dict[str, Any]]:
    """Convert an unanswered/unresolved clarification into a queue entry dict.

    Returns a QueueEntry-conformant dict (``state="DISCOVERED"``,
    ``authorization_ref=None``), or None when the resolution is not
    handoff-eligible. Emits ``miniclarify.handoff_enqueued`` for every
    produced dict. Never raises on telemetry; never performs I/O.
    """
    request = resolution.request
    if request is None or bool(resolution.resolved):
        return None
    context = resolution.context
    reason = _reason_value(request)
    entry: Dict[str, Any] = {
        "mission_id": context.mission_id,
        "slice_id": None,
        "title": _TITLE_PREFIX + _truncate(request.question),
        "state": "DISCOVERED",
        "hold": None,
        "priority": 0.0,
        # Explicitly null: clarification work is not executable. No code path
        # in this module assigns anything else to this key.
        "authorization_ref": None,
        "claim": None,
        "dependencies": [],
        "scope_bounded": (
            f"Answer clarification {request.request_id} ({reason}) "
            f"for mission {context.mission_id}"
        ),
        "verification_named": "clarification answered and resolution resolved",
        "history": [
            {
                "intake_source": "miniClarify",
                "request_id": request.request_id,
                "reason": reason,
                "stage": context.stage,
                "selector": render_selector(request),
            }
        ],
    }
    json.dumps(entry)  # prove JSON-serializable before handing to the queue
    _telemetry.emit(
        _telemetry.HANDOFF_ENQUEUED,
        _telemetry.payload_for_request(request, context),
    )
    return entry
