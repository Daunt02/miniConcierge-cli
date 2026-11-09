"""Vendored miniQueue engine (Mission 02 / C5a).

PROVENANCE: core, gate, claim, ledger, intake are byte-identical copies of
~/workspace/miniQueue/slice-1/miniqueue/ (declared canonical by Benjamin
2026-10-07 ~02:44 CDT; slice-1 ACCEPTED 2026-10-07 ~03:00; 28/28 tests
VERIFIED per slice-1/RECEIPT.md), EXCEPT core.py which carries three additive
MVP-M02 envelope fields (capability, payload, expires_at — optional with
defaults, clearly marked inline; no verified behavior changed).

Not vendored: store.py (ADAPT — no locking/atomicity; replaced by service.py
below), authority.py (authority-freshness slice; available follow-on, not on
the MVP critical path).

X03 (miniQueue consolidation): R-2 claim-path revalidation
(`revalidate.py` — fresh admit against the live GrantLedger, atomically
with the claim) and the slice-2 brief's ExecutionHandoff + retry registry +
receipt-chain + failure/expiry rules (`handoff.py`, service-layer
enforcement). The queue never mints authority: AuthorizationRecords are
constructed from miniGovern grants (mvp.grants / mvp.admission) and only
validated here.
"""

from .core import (
    QueueEntry,
    InvalidTransition,
    GateViolation,
    SentinelViolation,
    STATES,
    HOLD_STATES,
    TRANSITIONS,
    EXECUTION_STATES,
    transition,
    set_hold,
    clear_hold,
)
from .gate import AuthorizationRecord, validate_authorization
from .claim import ClaimRecord, claim_entry, heartbeat, expire_leases, lease_expired
from .ledger import Ledger
from .intake import intake_packet, propose
from .revalidate import (
    PRED_REVOKED_AUTHORIZATION,
    PRED_INVALID_AUTHORIZATION,
    revalidate_grant_for_claim,
)
from .handoff import (
    PRED_DUPLICATE_HANDOFF,
    PRED_SCOPE_DRIFT,
    PRED_RECEIPT_CHAIN_BROKEN,
    PRED_INTAKE_AUTHORITY_ESCALATION,
    PRED_INVALID_HANDOFF,
    INTAKE_ONLY_ACTOR,
    issue_handoff,
    validate_handoff,
    heartbeat_handoff,
    verify_receipt_chain,
)
from .service import MiniQueue, select_eligible

__all__ = [
    "QueueEntry",
    "InvalidTransition",
    "GateViolation",
    "SentinelViolation",
    "STATES",
    "HOLD_STATES",
    "TRANSITIONS",
    "EXECUTION_STATES",
    "transition",
    "set_hold",
    "clear_hold",
    "AuthorizationRecord",
    "validate_authorization",
    "ClaimRecord",
    "claim_entry",
    "heartbeat",
    "expire_leases",
    "lease_expired",
    "Ledger",
    "intake_packet",
    "propose",
    "PRED_REVOKED_AUTHORIZATION",
    "PRED_INVALID_AUTHORIZATION",
    "revalidate_grant_for_claim",
    "PRED_DUPLICATE_HANDOFF",
    "PRED_SCOPE_DRIFT",
    "PRED_RECEIPT_CHAIN_BROKEN",
    "PRED_INTAKE_AUTHORITY_ESCALATION",
    "PRED_INVALID_HANDOFF",
    "INTAKE_ONLY_ACTOR",
    "issue_handoff",
    "validate_handoff",
    "heartbeat_handoff",
    "verify_receipt_chain",
    "MiniQueue",
    "select_eligible",
]
