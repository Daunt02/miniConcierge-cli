"""Tappable selector seam for miniClarify (MC-B2).

Selector-only is canonical: every ClarificationRequest renders as a
JSON-serializable selector payload, and every selector tap maps back to a
kernel-bound ClarificationAnswer. There is no free-form path -- S1 §4.2 step 2
stays unbuilt by decision.

Nothing here authorizes. A tap is selection/provenance (R3); answering can
never authorize (kernel invariant).
"""
from __future__ import annotations

import json
from typing import Any, Dict, List

from . import telemetry as _telemetry
from .clarify import (
    ClarificationAnswer,
    ClarificationRequest,
    MiniClarify,
    Resolution,
)

_KERNEL = MiniClarify()

_PAYLOAD_KEYS = ("request_id", "question", "options", "explanation", "reason")


def render_selector(request: ClarificationRequest) -> Dict[str, Any]:
    """Render a ClarificationRequest as a tappable selector payload.

    The payload carries exactly the request's declared options --
    ``option_id`` + ``label`` only. Option values, and anything not declared,
    never appear: options are never invented (R1).
    """
    if request is None:
        raise ValueError("no clarification request to render")
    reason = getattr(request.reason, "value", request.reason)
    payload: Dict[str, Any] = {
        "request_id": request.request_id,
        "question": request.question,
        "options": [
            {"option_id": opt.option_id, "label": opt.label}
            for opt in request.options
        ],
        "explanation": request.explanation,
        "reason": reason,
    }
    json.dumps(payload)  # prove JSON-serializable before handing to a UI
    assert set(payload.keys()) == set(_PAYLOAD_KEYS)
    return payload


def answer_from_tap(request: ClarificationRequest, option_id: str) -> ClarificationAnswer:
    """Map a selector tap to a kernel-bound ClarificationAnswer.

    The tap's option_id must be canonical for this request (R1); anything
    else is rejected. Binding is re-validated by the kernel in resolve_tap.
    """
    if request is None:
        raise ValueError("no clarification request")
    if not any(opt.option_id == option_id for opt in request.options):
        raise ValueError("unknown clarification option")
    return ClarificationAnswer(request_id=request.request_id, option_id=option_id)


def _base_payload(resolution: Resolution) -> Dict[str, Any]:
    request = resolution.request
    return _telemetry.payload_for_request(request, resolution.context)


def resolve_tap(resolution: Resolution, option_id: str) -> Resolution:
    """Answer a selector tap against a live resolution.

    Binds the tap, answers through the kernel, emits telemetry, and returns
    the resulting Resolution. A kernel rejection emits ``answer_rejected``
    and re-raises. A DEFER tap emits ``answer_recorded`` (deferred=True) and
    additionally the dedicated ``deferred`` signal; deferral never resolves.
    """
    request = resolution.request
    if request is None:
        raise ValueError("resolution has no clarification request")
    base = _base_payload(resolution)
    try:
        answer = answer_from_tap(request, option_id)
    except ValueError:
        _telemetry.emit(_telemetry.ANSWER_REJECTED, base)
        raise
    option = next(opt for opt in request.options if opt.option_id == option_id)
    deferred = option.value == "DEFER"
    try:
        result = _KERNEL.answer(resolution, answer)
    except ValueError:
        _telemetry.emit(_telemetry.ANSWER_REJECTED, base)
        raise
    recorded = dict(base)
    recorded["resolved"] = bool(result.resolved)
    recorded["deferred"] = bool(deferred)
    _telemetry.emit(_telemetry.ANSWER_RECORDED, recorded)
    if deferred:
        _telemetry.emit(_telemetry.DEFERRED, recorded)
    return result
