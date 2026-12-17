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

The queue never mints authority: AuthorizationRecords are constructed from
miniGovern grants (mvp.grants / mvp.admission) and only validated here.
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
    "MiniQueue",
    "select_eligible",
]
