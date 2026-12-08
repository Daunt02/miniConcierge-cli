"""Operator review/close — backend functions (Mission 02 / C8).

The §6 "Review and close" step as backend functions over the mission store:
the operator inspects outcome, provenance, failures, and remaining work,
then operator-signed close transitions the lifecycle. CLI commands are
deferred (UI/CLI exposure is a separate follow-on authorization).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Optional

from mini_concierge.cli.core import crypto as _crypto

from .grants import _env_keys
from .mission import MissionRecord, MissionState, MissionStore, transition_mission


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


_REMAINING_WORK: dict[MissionState, list[str]] = {
    MissionState.CREATED: ["plan: emit a PROPOSED plan artifact"],
    MissionState.PLANNED: ["authorize: operator issues a grant"],
    MissionState.AUTHORIZED: ["execute: admit + schedule + invoke"],
    MissionState.EXECUTING: ["verify: run verify_evidence"],
    MissionState.VERIFIED: ["review and close"],
    MissionState.CLOSED: [],
    MissionState.FAILED: ["diagnose failure; re-authorization required to retry"],
    MissionState.CANCELLED: [],
}


def get_review(mission_id: str, store: MissionStore) -> dict[str, Any]:
    """Operator review surface: outcome, provenance, failures, remaining work."""
    rec = store.get(mission_id)
    failures = [
        h for h in rec.history
        if h.get("to") == MissionState.FAILED.value
    ]
    outcome: Optional[str] = None
    if rec.state == MissionState.VERIFIED:
        outcome = f"verified (ref: {rec.refs.get('verification_ref')})"
    elif rec.state == MissionState.CLOSED:
        outcome = "closed"
    elif rec.state == MissionState.FAILED:
        outcome = f"failed: {(failures[-1].get('reason') if failures else 'unknown')}"
    return {
        "mission_id": rec.mission_id,
        "title": rec.title,
        "state": rec.state.value,
        "outcome": outcome,
        "provenance": {
            "plan_ref": rec.refs.get("plan_ref"),
            "grant_refs": rec.refs.get("grant_refs", []),
            "admission_refs": rec.refs.get("admission_refs", []),
            "receipt_refs": rec.refs.get("receipt_refs", []),
            "verification_ref": rec.refs.get("verification_ref"),
        },
        "failures": failures,
        "remaining_work": _REMAINING_WORK[rec.state],
        "history": rec.history,
    }


def close_mission(
    mission_id: str,
    operator: str,
    store: MissionStore,
    *,
    private_key_pem: Optional[str] = None,
    reason: Optional[str] = None,
) -> MissionRecord:
    """Operator-signed close. Requires VERIFIED state; the operator's
    signature over the canonical close bytes is recorded in history."""
    rec = store.get(mission_id)
    if rec.state != MissionState.VERIFIED:
        raise ValueError(
            f"close requires VERIFIED state, mission {mission_id!r} is {rec.state.value}"
        )
    close_doc = {
        "mission_id": mission_id,
        "action": "close",
        "operator": operator,
        "at": _utcnow(),
        "verification_ref": rec.refs.get("verification_ref"),
    }
    canonical = json.dumps(close_doc, sort_keys=True, separators=(",", ":")).encode("utf-8")
    with _env_keys(private_key_pem, None):
        signature = _crypto.sign_payload(canonical)
    close_doc["signature"] = signature
    rec.refs["close_receipt"] = close_doc
    transition_mission(rec, MissionState.CLOSED, operator, reason or "operator reviewed and closed")
    rec.history[-1]["close_signature"] = signature
    store.put(rec)
    return rec
