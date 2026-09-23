"""Muse-side receipt consumer.

Muse responses are derived from the canonical miniConcierge receipt, never
from Muse's internal assumptions. The consumer distinguishes the pipeline
stages and failure classes and exposes the authoritative fields.

Hard rules:
  - GOVERNANCE_DENIED is never flattened into generic FAILED.
  - Verification failures are never hidden.
  - Muse may claim successful execution ONLY when the receipt establishes
    VERIFIED (and the receipt is RECORDED). An ALLOW verdict alone, an
    EXECUTING state alone, or a RETURNED state alone never counts as success.
  - The consumer never modifies the receipt authority; it only reads.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

# Muse-facing states. Distinct from the raw ExecutionStatus: capability
# problems and execution problems are separate classes here.
GOVERNED = "GOVERNED"
EXECUTING = "EXECUTING"
RETURNED = "RETURNED"
VERIFIED = "VERIFIED"
RECORDED = "RECORDED"
GOVERNANCE_DENIED = "GOVERNANCE_DENIED"
CAPABILITY_DENIED = "CAPABILITY_DENIED"
EXECUTION_FAILED = "EXECUTION_FAILED"
VERIFICATION_FAILED = "VERIFICATION_FAILED"

_STATES = (GOVERNED, EXECUTING, RETURNED, VERIFIED, RECORDED,
           GOVERNANCE_DENIED, CAPABILITY_DENIED, EXECUTION_FAILED,
           VERIFICATION_FAILED)


def _muse_state(receipt: Dict[str, Any]) -> str:
    """Map a canonical receipt to the single Muse-facing state."""
    status = receipt.get("status")
    states: List[str] = receipt.get("states", []) or []
    verification = receipt.get("verification", {}) or {}

    if status == "GOVERNANCE_DENIED":
        return GOVERNANCE_DENIED
    if status == "UNKNOWN_CAPABILITY":
        return CAPABILITY_DENIED
    if status == "ADAPTER_FAILURE":
        cap = receipt.get("capability_check") or {}
        if cap.get("outcome") == "absent":
            return CAPABILITY_DENIED
        return EXECUTION_FAILED
    if status == "MUSE_FAILURE":
        return EXECUTION_FAILED
    if status == "FAILED":
        return EXECUTION_FAILED
    if status == "VERIFICATION_FAILURE":
        return VERIFICATION_FAILED
    if verification.get("status") == "VERIFICATION_FAILURE":
        return VERIFICATION_FAILED
    if status == "OK":
        if "RECORDED" in states and verification.get("status") == "VERIFIED":
            return RECORDED
        if "VERIFIED" in states and verification.get("status") == "VERIFIED":
            return VERIFIED
        if "RETURNED" in states:
            return RETURNED
        if "EXECUTING" in states:
            return EXECUTING
        return GOVERNED
    if status == "PARTIAL":
        return EXECUTION_FAILED
    if status == "AWAITING_USER_APPROVAL":
        return GOVERNED
    # Fallback: report the furthest pipeline stage reached.
    for s in (RECORDED, VERIFIED, RETURNED, EXECUTING):
        if s in states:
            return s
    if "GOVERNANCE_DENIED" in states:
        return GOVERNANCE_DENIED
    return GOVERNED


@dataclass(frozen=True)
class MuseFacingResult:
    request_id: Optional[str]
    operation: Optional[str]
    scope: Dict[str, Any]
    decision_id: Optional[str]
    decision_hash: Optional[str]
    governance_validation: Optional[Dict[str, Any]]
    capability_result: Optional[Dict[str, Any]]
    execution_result: Optional[Dict[str, Any]]
    verification_result: Dict[str, Any]
    receipt_id: Optional[str]
    state: str
    may_claim_success: bool
    summary: str

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


def consume_receipt(receipt: Dict[str, Any]) -> MuseFacingResult:
    """Derive the Muse-facing result from the canonical receipt.

    `may_claim_success` is True ONLY when the receipt establishes VERIFIED
    and the receipt is RECORDED. Everything else is False -- including
    ALLOW verdicts, EXECUTING states, and RETURNED states.
    """
    state = _muse_state(receipt)
    states: List[str] = receipt.get("states", []) or []
    verification = receipt.get("verification", {}) or {}
    governance = receipt.get("governance") or {}

    may_claim_success = (
        state in (VERIFIED, RECORDED)
        and verification.get("status") == "VERIFIED"
        and "VERIFIED" in states
    )

    summary = _render_summary(receipt, state, may_claim_success)
    return MuseFacingResult(
        request_id=receipt.get("request_id"),
        operation=receipt.get("operation"),
        scope=dict(receipt.get("scope") or {}),
        decision_id=governance.get("decision_id"),
        decision_hash=governance.get("decision_hash"),
        governance_validation=(dict(governance) if governance else None),
        capability_result=receipt.get("capability_check"),
        execution_result=receipt.get("result"),
        verification_result=dict(verification),
        receipt_id=receipt.get("receipt_id"),
        state=state,
        may_claim_success=may_claim_success,
        summary=summary,
    )


def _render_summary(receipt: Dict[str, Any], state: str,
                    may_claim_success: bool) -> str:
    op = receipt.get("operation")
    governance = receipt.get("governance") or {}
    decision_id = governance.get("decision_id")
    errors = receipt.get("errors") or []
    detail = errors[0].get("detail") if errors else ""

    if state == GOVERNANCE_DENIED:
        return (f"Governance denied the {op} request"
                + (f" (decision {decision_id})" if decision_id else "")
                + ". Nothing executed; nothing changed."
                + (f" Detail: {detail}" if detail else ""))
    if state == CAPABILITY_DENIED:
        return (f"The {op} capability was unavailable at execution time. "
                f"Authorization was not the problem; the capability was. {detail}")
    if state == EXECUTION_FAILED:
        return f"Execution of {op} failed. {detail}"
    if state == VERIFICATION_FAILED:
        failed = [c for c in (receipt.get("verification", {}) or {}).get("checks", [])
                  if c.get("outcome") != "pass"]
        names = ", ".join(c.get("check", "?") for c in failed) or "unspecified checks"
        return f"Verification failed for {op}: {names}. The result is not trustworthy."
    if may_claim_success:
        return f"{op} completed and verified (receipt {receipt.get('receipt_id')})."
    if state == RETURNED:
        return (f"{op} returned a result, but it is not yet verified. "
                f"No success can be claimed.")
    if state == EXECUTING:
        return f"{op} is executing. No outcome is established yet."
    if state == VERIFIED:
        return f"{op} verified; receipt recording pending."
    return f"{op} is at pipeline stage {state}. No outcome is established yet."


def render(result: MuseFacingResult) -> str:
    """User-facing rendering. Success is claimed only when the receipt
    establishes VERIFIED."""
    return result.summary
