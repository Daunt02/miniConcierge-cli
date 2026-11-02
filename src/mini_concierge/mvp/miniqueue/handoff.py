"""ExecutionHandoff — the bounded execution context (expansion X03).

Implements slice-2 brief items 1–3, 5 (MINIQUEUE-SLICE-002, PROPOSED):
  1. ExecutionHandoff: issued ONLY for a CLAIMED entry with a valid,
     unexpired AuthorizationRecord. CLAIMED -> EXECUTING requires a valid
     handoff (not merely a claim). The handoff is validated, never minted:
     issuance without a backing AuthorizationRecord is refused.
  2. Scope-envelope enforcement: every execution action carries the scope
     envelope; any action outside it is refused with PRED_SCOPE_DRIFT.
  3. Receipt linkage: VERIFIED -> RECEIPTED requires a sealed receipt that
     references handoff_id + authorization_ref + claim holder.
  5. Retry idempotency: a handoff registry keyed by
     (scope_envelope, authorization_ref); a second handoff for the same
     bounded slice + grant is refused as PRED_DUPLICATE_HANDOFF.
  6. miniMuse actor boundary: the intake actor ("miniMuse") may propose /
     revise / reprioritize but may NOT authorize, claim, execute, or mint
     handoffs — refused with PRED_INTAKE_AUTHORITY_ESCALATION. The actor
     string is caller-declared (defense-in-depth, not cryptographic
     identity); the guard is enforced on the MiniQueue service layer.

A handoff is a dict (like ClaimRecord-as-dict in claim.py), stored on the
entry (`entry.handoff`) and in the service's handoff registry. Registry
entries are never deleted: a completed handoff stays as evidence, and
re-execution of the same bounded slice requires a NEW grant (new key).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional
from uuid import uuid4

from .core import GateViolation, QueueEntry, SentinelViolation
from .gate import AuthorizationRecord, validate_authorization


PRED_DUPLICATE_HANDOFF = "PRED_DUPLICATE_HANDOFF"
PRED_SCOPE_DRIFT = "PRED_SCOPE_DRIFT"
PRED_RECEIPT_CHAIN_BROKEN = "PRED_RECEIPT_CHAIN_BROKEN"
PRED_INTAKE_AUTHORITY_ESCALATION = "PRED_INTAKE_AUTHORITY_ESCALATION"
PRED_INVALID_HANDOFF = "PRED_INVALID_HANDOFF"

# The intake-only actor (intake.py). Any governed transition attempted
# under this actor is refused — miniMuse proposes, miniGovern disposes.
INTAKE_ONLY_ACTOR = "miniMuse"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_ts(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def check_not_intake_actor(actor: Optional[str], action: str) -> None:
    """Refuse governed transitions attempted by the intake-only actor."""
    if actor == INTAKE_ONLY_ACTOR:
        raise SentinelViolation(
            PRED_INTAKE_AUTHORITY_ESCALATION,
            f"actor {actor!r} attempted {action}: miniMuse may propose/revise/"
            f"reprioritize, never authorize, claim, execute, or mint handoffs",
        )


def issue_handoff(
    entry: QueueEntry,
    holder: str,
    record: AuthorizationRecord,
    *,
    now: Optional[datetime] = None,
    registry: Optional[dict] = None,
) -> dict[str, Any]:
    """Issue the bounded execution context for a CLAIMED entry.

    Refuses (never mints) when: entry is not CLAIMED; holder does not match
    the claim; the record does not match the entry's authorization_ref; the
    record fails validation (expired / scope drift / self-minted); or the
    (scope_envelope, authorization_ref) key already has a handoff in the
    registry (PRED_DUPLICATE_HANDOFF — retries cannot duplicate a bounded
    slice). Returns the handoff dict; the caller persists it on the entry
    and in the registry.
    """
    now = now or _utcnow()
    check_not_intake_actor(holder, "issue_handoff")
    if entry.state != "CLAIMED":
        raise GateViolation(
            f"handoff requires CLAIMED, got {entry.state} for {entry.entry_id}"
        )
    if entry.claim is None or entry.claim.get("holder") != holder:
        raise SentinelViolation(
            PRED_INVALID_HANDOFF,
            f"handoff holder {holder!r} does not match claim holder "
            f"{(entry.claim or {}).get('holder')!r} for {entry.entry_id}",
        )
    if record.record_id != entry.authorization_ref:
        raise SentinelViolation(
            PRED_INVALID_HANDOFF,
            f"handoff record {record.record_id} does not match the grant "
            f"recorded at AUTHORIZED ({entry.authorization_ref})",
        )
    validate_authorization(record, entry, now=now)
    scope_envelope = record.scope
    key = f"{scope_envelope}|{record.record_id}"
    if registry is not None and key in registry:
        raise SentinelViolation(
            PRED_DUPLICATE_HANDOFF,
            f"handoff already issued for scope {scope_envelope!r} + grant "
            f"{record.record_id} (handoff {registry[key].get('handoff_id')}); "
            f"retries cannot duplicate a bounded slice — re-execution needs "
            f"a NEW grant",
        )
    handoff = {
        "handoff_id": f"HO-{uuid4().hex[:12]}",
        "entry_id": entry.entry_id,
        "holder": holder,
        "authorization_ref": record.record_id,
        "scope_envelope": scope_envelope,
        "capability": entry.capability,
        "issued_at": now.isoformat(),
        # The handoff dies when the grant dies (the grant is the authority).
        "expires_at": record.expires_at,
        "heartbeat_at": now.isoformat(),
    }
    return handoff


def validate_handoff(
    handoff: dict[str, Any],
    entry: QueueEntry,
    *,
    now: Optional[datetime] = None,
    stored_handoff: Optional[dict] = None,
) -> dict[str, Any]:
    """Validate a presented handoff against the entry (never mints).

    Checks: entry is CLAIMED; the presented handoff is the one stored on
    the entry (a hand-crafted handoff never matches); holder matches the
    claim; authorization_ref matches; scope envelope still covers the
    entry's exact slice (PRED_SCOPE_DRIFT on drift); not expired.
    Returns the handoff unchanged on success.
    """
    now = now or _utcnow()
    if entry.state != "CLAIMED":
        raise SentinelViolation(
            PRED_INVALID_HANDOFF,
            f"handoff requires CLAIMED, entry {entry.entry_id} is {entry.state}",
        )
    if stored_handoff is not None and handoff.get("handoff_id") != stored_handoff.get("handoff_id"):
        raise SentinelViolation(
            PRED_INVALID_HANDOFF,
            f"presented handoff {handoff.get('handoff_id')} is not the handoff "
            f"stored on entry {entry.entry_id} (hand-crafted handoffs refused)",
        )
    if handoff.get("entry_id") != entry.entry_id:
        raise SentinelViolation(
            PRED_INVALID_HANDOFF,
            f"handoff {handoff.get('handoff_id')} belongs to entry "
            f"{handoff.get('entry_id')}, not {entry.entry_id}",
        )
    if entry.claim is None or handoff.get("holder") != entry.claim.get("holder"):
        raise SentinelViolation(
            PRED_INVALID_HANDOFF,
            f"handoff holder {handoff.get('holder')!r} does not match claim "
            f"holder {(entry.claim or {}).get('holder')!r}",
        )
    if handoff.get("authorization_ref") != entry.authorization_ref:
        raise SentinelViolation(
            PRED_INVALID_HANDOFF,
            f"handoff authorization_ref {handoff.get('authorization_ref')} does "
            f"not match the entry's {entry.authorization_ref}",
        )
    # Scope-envelope enforcement (brief item 2): the entry must not have
    # drifted outside the envelope since handoff issuance.
    if handoff.get("scope_envelope") != entry.slice_scope:
        raise SentinelViolation(
            PRED_SCOPE_DRIFT,
            f"entry {entry.entry_id} slice {entry.slice_scope!r} is outside "
            f"handoff envelope {handoff.get('scope_envelope')!r} "
            f"(execution beyond the authorized slice refused)",
        )
    if handoff.get("capability") != entry.capability:
        raise SentinelViolation(
            PRED_SCOPE_DRIFT,
            f"entry {entry.entry_id} capability {entry.capability!r} drifted "
            f"from handoff capability {handoff.get('capability')!r}",
        )
    if handoff.get("expires_at") and _parse_ts(handoff["expires_at"]) <= now:
        raise SentinelViolation(
            "PRED_EXPIRED_AUTHORIZATION",
            f"handoff {handoff.get('handoff_id')} expired at "
            f"{handoff.get('expires_at')} (its grant is dead)",
        )
    return handoff


def heartbeat_handoff(
    handoff: dict[str, Any], holder: str, *, now: Optional[datetime] = None
) -> dict[str, Any]:
    """Renew the handoff heartbeat. Only the recorded holder may renew."""
    now = now or _utcnow()
    if handoff.get("holder") != holder:
        raise SentinelViolation(
            PRED_INVALID_HANDOFF,
            f"handoff heartbeat by {holder!r} but handoff held by "
            f"{handoff.get('holder')!r}",
        )
    handoff["heartbeat_at"] = now.isoformat()
    return handoff


def verify_receipt_chain(
    receipt: dict[str, Any],
    entry: QueueEntry,
) -> dict[str, Any]:
    """Verify the receipt closes the handoff chain (brief item 3).

    The receipt must reference the entry's handoff_id, authorization_ref
    (grant), and claim holder. A receipt that does not close this chain is
    rejected. Returns the receipt unchanged on success.
    """
    handoff = entry.handoff or {}
    holder = (entry.claim or {}).get("holder")
    problems = []
    if receipt.get("handoff_id") != handoff.get("handoff_id"):
        problems.append(
            f"handoff_id {receipt.get('handoff_id')!r} != {handoff.get('handoff_id')!r}"
        )
    if receipt.get("grant_id") != entry.authorization_ref:
        problems.append(
            f"grant_id {receipt.get('grant_id')!r} != {entry.authorization_ref!r}"
        )
    if receipt.get("holder") != holder:
        problems.append(f"holder {receipt.get('holder')!r} != {holder!r}")
    if problems:
        raise SentinelViolation(
            PRED_RECEIPT_CHAIN_BROKEN,
            f"receipt {receipt.get('receipt_id')!r} does not close the chain "
            f"for entry {entry.entry_id}: " + "; ".join(problems),
        )
    return receipt
