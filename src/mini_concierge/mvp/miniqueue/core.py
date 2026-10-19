"""miniQueueCore — QueueEntry lifecycle state machine.

Implements MINIQUEUE-v0.1-SPEC.md §3 (data model) and §4 (lifecycle).

Lifecycle (spec §4):
    DISCOVERED -> PROPOSED -> ELIGIBLE -> QUEUED -> READY -> AUTHORIZED -> CLAIMED -> EXECUTING
                                                                                  |-- BLOCKED
                                                                                  |-- PAUSED
                                                                                  |-- FAILED
                                                                                  +-- COMPLETED -> VERIFIED -> RECEIPTED -> ARCHIVED

Orthogonal holding conditions (never execution states): WAITING, CONFLICT_REVIEW,
HUMAN_REVIEW. A hold blocks movement INTO the execution path
{AUTHORIZED, CLAIMED, EXECUTING}; it never grants anything.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

STATES = frozenset({
    "DISCOVERED", "PROPOSED", "ELIGIBLE", "QUEUED", "READY", "AUTHORIZED",
    "CLAIMED", "EXECUTING", "COMPLETED", "VERIFIED", "RECEIPTED", "ARCHIVED",
    "BLOCKED", "PAUSED", "FAILED",
})

# Orthogonal holding conditions — never execution states (spec §4).
HOLD_STATES = frozenset({"WAITING", "CONFLICT_REVIEW", "HUMAN_REVIEW"})

# States that constitute the execution path (holds block entry into these).
EXECUTION_STATES = frozenset({"AUTHORIZED", "CLAIMED", "EXECUTING"})

# Allowed transitions (spec §4 transition rules). Terminal: FAILED, ARCHIVED.
TRANSITIONS: dict[str, frozenset[str]] = {
    "DISCOVERED": frozenset({"PROPOSED"}),
    "PROPOSED": frozenset({"ELIGIBLE", "BLOCKED", "PAUSED", "FAILED"}),
    "ELIGIBLE": frozenset({"QUEUED", "BLOCKED", "PAUSED", "FAILED"}),
    "QUEUED": frozenset({"READY", "BLOCKED", "PAUSED", "FAILED"}),
    "READY": frozenset({"AUTHORIZED", "BLOCKED", "PAUSED", "FAILED"}),
    "AUTHORIZED": frozenset({"CLAIMED", "QUEUED", "BLOCKED", "PAUSED", "FAILED"}),
    "CLAIMED": frozenset({"EXECUTING", "QUEUED", "BLOCKED", "PAUSED", "FAILED"}),
    "EXECUTING": frozenset({"COMPLETED", "BLOCKED", "PAUSED", "FAILED"}),
    "COMPLETED": frozenset({"VERIFIED", "BLOCKED", "FAILED"}),
    "VERIFIED": frozenset({"RECEIPTED", "BLOCKED", "FAILED"}),
    "RECEIPTED": frozenset({"ARCHIVED"}),
    # QI-5: BLOCKED preserves the entry and its authorization; recovery is
    # BLOCKED -> QUEUED (re-queue) with authorization_ref intact — never a
    # silent resume into execution. FAILED is terminal: a fresh entry must be
    # forked (miniQueueFork, later slice), never silently revived.
    "BLOCKED": frozenset({"QUEUED"}),
    "PAUSED": frozenset({"QUEUED"}),
    "FAILED": frozenset(),
    "ARCHIVED": frozenset(),
}


class InvalidTransition(Exception):
    """Raised when a transition is not in the lifecycle graph."""


class GateViolation(Exception):
    """Raised when a transition is structurally legal but gated (authorization,
    hold, well-formedness, evidence, or dependency rule blocks it)."""


class SentinelViolation(GateViolation):
    """Named-predicate finding with evidence (spec §9, mirroring SENTINEL
    boundary resolutions). predicate names: PRED_DOUBLE_CLAIM,
    PRED_AUTH_SCOPE_DRIFT, PRED_EXECUTION_WITHOUT_AUTH,
    PRED_DEPENDENCY_UNRECEIPTED, PRED_LEASE_ABUSE,
    PRED_SELF_MINTED_AUTHORITY, PRED_EXPIRED_AUTHORIZATION."""

    def __init__(self, predicate: str, evidence: str):
        super().__init__(f"[{predicate}] {evidence}")
        self.predicate = predicate
        self.evidence = evidence


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class QueueEntry:
    """One unit of active work (spec §3). entry_id is opaque — never parsed
    for authority."""

    entry_id: str = field(default_factory=lambda: uuid4().hex)
    mission_id: str = ""
    slice_id: str | None = None
    title: str = ""
    state: str = "DISCOVERED"
    hold: str | None = None  # orthogonal: None | WAITING | CONFLICT_REVIEW | HUMAN_REVIEW
    priority: float = 0.0  # advisory only (spec §6 / QI-2: never a permission)
    authorization_ref: str | None = None  # null => NOT executable
    claim: dict[str, Any] | None = None  # ClaimRecord as dict; single holder (QI-3)
    dependencies: list[str] = field(default_factory=list)  # entry_ids that must be RECEIPTED first
    scope_bounded: str | None = None  # well-formedness: bounded scope statement
    verification_named: str | None = None  # well-formedness: named verification check
    history: list[dict[str, Any]] = field(default_factory=list)  # append-only transitions
    # Slice-2 (MINIQUEUE-AUTHORITY-FRESHNESS-001) additive fields. Optional
    # with defaults: old persisted entries load unchanged.
    authority_snapshot: dict[str, Any] | None = None  # spec §3 snapshot; null => currency unconfirmable
    terminal: bool = False  # terminal mission/slice marker (R-7 versioning deferred)
    # MVP-M02 (C5a) additive work-item envelope. Optional with defaults:
    # entries persisted without these fields load unchanged. The envelope
    # carries what the §6 reference mission's schedule step needs: which
    # admitted capability to invoke, with what payload, by when.
    capability: str | None = None  # subsystem capability this work item invokes
    payload: dict[str, Any] = field(default_factory=dict)  # input payload for the capability
    expires_at: str | None = None  # ISO-8601 work-item deadline; null => no deadline
    # X03 (miniQueue consolidation) additive fields. Optional with defaults:
    # entries persisted without these fields load unchanged.
    handoff: dict[str, Any] | None = None  # ExecutionHandoff dict (slice-2 brief #1); null => none issued
    forked_from: str | None = None  # entry_id this entry was forked from on requeue; null => original

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> QueueEntry:
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    @property
    def slice_scope(self) -> str:
        """The exact bounded slice this entry represents — the string an
        AuthorizationRecord.scope must match for QI-1."""
        return f"{self.mission_id}:{self.slice_id or '*'}"


def _append_history(entry: QueueEntry, to_state: str, actor: str, reason: str | None) -> None:
    entry.history.append({
        "ts": _utcnow(),
        "from": entry.state,
        "to": to_state,
        "actor": actor,
        "reason": reason,
    })


def _well_formed(entry: QueueEntry) -> bool:
    """PROPOSED -> ELIGIBLE requires a well-formed slice: bounded scope and a
    named verification (spec §4)."""
    return bool(entry.scope_bounded and entry.scope_bounded.strip()
                and entry.verification_named and entry.verification_named.strip())


def transition(
    entry: QueueEntry,
    to_state: str,
    actor: str,
    *,
    reason: str | None = None,
    authorization_record: Any = None,
    claim: dict[str, Any] | None = None,
    evidence: dict[str, Any] | None = None,
    receipt_ref: str | None = None,
    lookup: Any = None,
    now: datetime | None = None,
) -> QueueEntry:
    """Move an entry along the lifecycle, enforcing every gate.

    authorization_record: an AuthorizationRecord (gate.py) — REQUIRED for
        READY -> AUTHORIZED and re-validated for AUTHORIZED -> CLAIMED (QI-1).
    claim: a ClaimRecord dict — REQUIRED for AUTHORIZED -> CLAIMED (QI-3).
    evidence: REQUIRED attestations — EXECUTING -> COMPLETED needs
        evidence["completion_attestation"]; COMPLETED -> VERIFIED needs
        evidence["independent_verification"].
    receipt_ref: REQUIRED sealed receipt for VERIFIED -> RECEIPTED.
    lookup: callable(entry_id) -> QueueEntry — REQUIRED for AUTHORIZED -> CLAIMED
        to verify dependencies are RECEIPTED (spec §8 / miniQueueFlow).
    now: injectable clock for tests.
    """
    from . import gate as _gate  # deferred: gate imports core types only at call time

    if to_state not in STATES:
        raise InvalidTransition(f"unknown state {to_state!r}")

    from_state = entry.state

    # QI-3 early: a re-claim attempt on an already-claimed entry is a named
    # sentinel violation, not a generic invalid transition (spec §5: double-claim
    # is a sentinel violation).
    if to_state == "CLAIMED" and from_state == "CLAIMED":
        raise SentinelViolation(
            "PRED_DOUBLE_CLAIM",
            f"entry {entry.entry_id} already claimed by "
            f"{(entry.claim or {}).get('holder', '?')}",
        )

    if to_state not in TRANSITIONS[from_state]:
        raise InvalidTransition(f"{from_state} -> {to_state} is not a lifecycle transition")

    # Holds: orthogonal conditions block entry into the execution path (spec §4).
    if entry.hold is not None and to_state in EXECUTION_STATES:
        raise GateViolation(
            f"entry {entry.entry_id} is under hold {entry.hold}: "
            f"transition into {to_state} refused (a hold never outranks into execution)"
        )

    if to_state in ("BLOCKED", "PAUSED", "FAILED") and not (reason and reason.strip()):
        raise GateViolation(f"{from_state} -> {to_state} requires a reason record")

    if to_state == "ELIGIBLE" and not _well_formed(entry):
        raise GateViolation(
            f"PROPOSED -> ELIGIBLE requires a well-formed slice "
            f"(bounded scope + named verification); entry {entry.entry_id} is malformed"
        )

    if to_state == "AUTHORIZED":
        if authorization_record is None:
            raise SentinelViolation(
                "PRED_EXECUTION_WITHOUT_AUTH",
                f"READY -> AUTHORIZED for {entry.entry_id} with no AuthorizationRecord "
                f"(QI-1: no execution without authorization)",
            )
        _gate.validate_authorization(authorization_record, entry, now=now)
        entry.authorization_ref = authorization_record.record_id

    if to_state == "CLAIMED":
        # QI-1: re-validate the authorization at claim time (grant may have expired).
        if entry.authorization_ref is None or authorization_record is None:
            raise SentinelViolation(
                "PRED_EXECUTION_WITHOUT_AUTH",
                f"AUTHORIZED -> CLAIMED for {entry.entry_id} with no AuthorizationRecord "
                f"(QI-1: an entry reaches CLAIMED only with a valid, unexpired AuthorizationRecord)",
            )
        _gate.validate_authorization(authorization_record, entry, now=now)
        if authorization_record.record_id != entry.authorization_ref:
            raise SentinelViolation(
                "PRED_AUTH_SCOPE_DRIFT",
                f"claim-time AuthorizationRecord {authorization_record.record_id} does not match "
                f"the grant recorded at AUTHORIZED ({entry.authorization_ref})",
            )
        # QI-3: exactly one holder; double-claim is a sentinel violation.
        if entry.claim is not None:
            raise SentinelViolation(
                "PRED_DOUBLE_CLAIM",
                f"entry {entry.entry_id} already claimed by {entry.claim.get('holder')}",
            )
        if claim is None or not claim.get("holder"):
            raise GateViolation("AUTHORIZED -> CLAIMED requires exactly one holder (QI-3)")
        # spec §8: dependencies must be RECEIPTED before movement into execution.
        if lookup is None:
            raise GateViolation("claim requires a lookup to verify dependencies are RECEIPTED")
        for dep_id in entry.dependencies:
            dep = lookup(dep_id)
            if dep is None or dep.state != "RECEIPTED":
                raise SentinelViolation(
                    "PRED_DEPENDENCY_UNRECEIPTED",
                    f"entry {entry.entry_id} depends on {dep_id} "
                    f"(state={(dep.state if dep else 'MISSING')}); must be RECEIPTED first",
                )
        entry.claim = dict(claim)

    if to_state == "EXECUTING" and entry.claim is None:
        # Structural invariant: EXECUTING is only reachable via CLAIMED.
        raise GateViolation(f"CLAIMED -> EXECUTING with no claim on record for {entry.entry_id}")

    if to_state == "COMPLETED":
        if not (evidence or {}).get("completion_attestation"):
            raise GateViolation(
                f"EXECUTING -> COMPLETED requires the executor's completion attestation "
                f"(entry {entry.entry_id})"
            )

    if to_state == "VERIFIED":
        if not (evidence or {}).get("independent_verification"):
            raise GateViolation(
                f"COMPLETED -> VERIFIED requires independent verification "
                f"(entry {entry.entry_id})"
            )

    if to_state == "RECEIPTED":
        if not (receipt_ref and receipt_ref.strip()):
            raise GateViolation(
                f"VERIFIED -> RECEIPTED requires a sealed receipt (entry {entry.entry_id})"
            )

    # QI-4: releasing a claim returns the entry to the queue, claim cleared.
    if to_state == "QUEUED" and from_state == "CLAIMED":
        entry.claim = None

    _append_history(entry, to_state, actor, reason)
    entry.state = to_state
    return entry


def set_hold(entry: QueueEntry, hold: str, actor: str, reason: str) -> QueueEntry:
    """Apply an orthogonal holding condition (spec §4). Holds are never
    execution states and never grant anything."""
    if hold not in HOLD_STATES:
        raise InvalidTransition(f"{hold!r} is not a holding condition")
    if not (reason and reason.strip()):
        raise GateViolation("setting a hold requires a reason record")
    entry.hold = hold
    entry.history.append({"ts": _utcnow(), "hold_set": hold, "actor": actor, "reason": reason})
    return entry


def clear_hold(entry: QueueEntry, actor: str, reason: str) -> QueueEntry:
    """Clear a holding condition — returns the entry to the queue flow; the
    entry does NOT resume into execution silently (no transition is performed)."""
    if entry.hold is None:
        raise GateViolation(f"entry {entry.entry_id} has no hold to clear")
    if not (reason and reason.strip()):
        raise GateViolation("clearing a hold requires a reason record")
    cleared = entry.hold
    entry.hold = None
    entry.history.append({"ts": _utcnow(), "hold_cleared": cleared, "actor": actor, "reason": reason})
    return entry
