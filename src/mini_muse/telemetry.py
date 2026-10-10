"""Thin SENTINEL telemetry emitter for miniClarify seams.

Follows the ``mini_concierge.sentinel.chat_stream`` pattern: observe-only,
non-blocking, never raises, bounded payloads. Telemetry never governs, never
mutates, never blocks a seam -- emit failures are swallowed.

Payload discipline (hard bound): only ids / reasons / counts / modes /
resolved flags. NEVER option values, labels, questions, or full contexts.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Dict, Optional

MAX_STR_CHARS = 240

# Event types in the miniClarify namespace.
REQUEST_ISSUED = "miniclarify.request_issued"
ANSWER_RECORDED = "miniclarify.answer_recorded"
ANSWER_REJECTED = "miniclarify.answer_rejected"
FAIL_CLOSED = "miniclarify.fail_closed"
DEFERRED = "miniclarify.deferred"
HANDOFF_ENQUEUED = "miniclarify.handoff_enqueued"

# The only payload keys that may ever be emitted.
_ALLOWED_KEYS = frozenset({
    "mission_id",
    "stage",
    "request_id",
    "reason",
    "option_count",
    "mode",
    "resolved",
    "deferred",
})

_SinkFn = Callable[[str, Dict[str, Any]], None]
_sink: Optional[_SinkFn] = None


def set_sink(fn: Optional[_SinkFn]) -> None:
    """Inject an alternate sink (tests). Pass None to restore the default."""
    global _sink
    _sink = fn


def _default_sink(event_type: str, payload: Dict[str, Any]) -> None:
    """Emit through the existing telemetry JSONL event log (best effort)."""
    from telemetry import log_event  # repo-root package; lazy like chat_stream

    log_event(event_type, payload)


def _truncate(value: str) -> str:
    if len(value) > MAX_STR_CHARS:
        return value[: MAX_STR_CHARS - 3] + "..."
    return value


def _enum_value(value: Any) -> Any:
    return getattr(value, "value", value)


def _sanitize(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Keep only allowed keys with JSON-primitive values. Drop the rest."""
    clean: Dict[str, Any] = {}
    for key, value in (payload or {}).items():
        if key not in _ALLOWED_KEYS or value is None:
            continue
        if isinstance(value, bool):
            clean[key] = value
        elif isinstance(value, (int, float)):
            # Guard the one non-JSON-safe float case; emit() swallows anyway.
            if isinstance(value, float) and value != value:  # NaN
                continue
            clean[key] = value
        elif isinstance(value, str):
            clean[key] = _truncate(value)
        # Anything else (mappings, lists, objects, option values) is dropped:
        # payloads carry ids/reasons/counts/modes/flags only.
    return clean


def emit(event_type: str, payload: Dict[str, Any]) -> None:
    """Emit a telemetry event. Never raises; never blocks the caller."""
    try:
        clean = _sanitize(payload)
        json.dumps(clean)  # prove serializable before handing to the sink
        sink = _sink if _sink is not None else _default_sink
        sink(event_type, clean)
    except Exception:
        pass  # telemetry must never break the seam


def payload_for_request(request: Any, context: Any,
                        option_count: Optional[int] = None) -> Dict[str, Any]:
    """Build a sanitized payload from a live request + its context."""
    payload: Dict[str, Any] = {
        "mission_id": getattr(context, "mission_id", None),
        "stage": getattr(context, "stage", None),
        "mode": _enum_value(getattr(context, "mode", None)),
    }
    if request is not None:
        payload["request_id"] = getattr(request, "request_id", None)
        payload["reason"] = _enum_value(getattr(request, "reason", None))
        options = getattr(request, "options", None)
        count = option_count if option_count is not None else (
            len(options) if options is not None else None)
        payload["option_count"] = count
    return _sanitize(payload)


def emit_for_resolution(resolution: Any) -> Any:
    """Emit request_issued / fail_closed for a seam Resolution.

    Returns the resolution unchanged. Never raises.
    """
    try:
        request = resolution.request
        payload = payload_for_request(request, resolution.context)
        if request is None:
            payload["resolved"] = bool(resolution.resolved)
            emit(FAIL_CLOSED, payload)
        else:
            emit(REQUEST_ISSUED, payload)
    except Exception:
        pass
    return resolution
