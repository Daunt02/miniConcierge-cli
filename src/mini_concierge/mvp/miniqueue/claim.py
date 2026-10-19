"""miniQueueClaim / miniQueueLease — claim and lease protocol.

Implements MINIQUEUE-v0.1-SPEC.md §7 and invariant QI-4:

  1. The highest-priority READY+AUTHORIZED entry whose dependencies are
     RECEIPTED may be claimed (selection itself is a later slice — miniQueueRouter;
     here: the claim primitive).
  2. Claim: holder registers a ClaimRecord with a bounded lease
     (default: one slice, wall-clock bound).
  3. Heartbeat: holder renews; missed heartbeat past grace -> lease expires ->
     entry returns to QUEUED, expiry receipted (QI-4).
  4. On completion the claim is consumed by the EXECUTING -> COMPLETED path
     (the claim stays on the entry through EXECUTING as the holder record).

QI-3 (single holder) is enforced in core.transition; this module owns the
lease lifecycle.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from .core import QueueEntry, SentinelViolation, transition

if TYPE_CHECKING:
    from .ledger import Ledger

DEFAULT_LEASE_SECONDS = 4 * 3600  # one slice, wall-clock bound (spec §7 default)
HEARTBEAT_GRACE_SECONDS = 15 * 60  # grace past last heartbeat before expiry


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class ClaimRecord:
    entry_id: str = ""
    holder: str = ""
    claimed_at: str = ""  # ISO-8601
    lease_seconds: int = DEFAULT_LEASE_SECONDS  # time bound
    resource_bound: str | None = None  # resource bound, e.g. "1 slice / no subprocess"
    heartbeat_at: str = ""  # ISO-8601, last renewal

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ClaimRecord:
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


def _parse_ts(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def claim_entry(
    entry: QueueEntry,
    holder: str,
    *,
    authorization_record: Any = None,
    lookup: Any = None,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    resource_bound: str | None = None,
    actor: str | None = None,
    now: datetime | None = None,
) -> ClaimRecord:
    """AUTHORIZED -> CLAIMED for exactly one holder. All QI-1/QI-3/dependency
    checks run inside core.transition; the claim is created here."""
    now = now or _utcnow()
    if not (holder and holder.strip()):
        raise SentinelViolation("PRED_LEASE_ABUSE", "claim requires a named holder")
    if lease_seconds <= 0:
        raise SentinelViolation("PRED_LEASE_ABUSE", "lease must be a positive duration (QI-4)")
    record = ClaimRecord(
        entry_id=entry.entry_id,
        holder=holder,
        claimed_at=now.isoformat(),
        lease_seconds=lease_seconds,
        resource_bound=resource_bound,
        heartbeat_at=now.isoformat(),
    )
    transition(
        entry, "CLAIMED", actor or holder,
        authorization_record=authorization_record,
        claim=record.to_dict(),
        lookup=lookup,
        now=now,
    )
    return record


def heartbeat(entry: QueueEntry, holder: str, *, now: datetime | None = None) -> QueueEntry:
    """Renew the lease heartbeat. Only the recorded holder may renew."""
    now = now or _utcnow()
    if entry.claim is None:
        raise SentinelViolation("PRED_LEASE_ABUSE",
                                f"heartbeat for unclaimed entry {entry.entry_id}")
    if entry.claim.get("holder") != holder:
        raise SentinelViolation(
            "PRED_LEASE_ABUSE",
            f"heartbeat by {holder!r} but claim is held by {entry.claim.get('holder')!r}",
        )
    entry.claim["heartbeat_at"] = now.isoformat()
    entry.history.append({"ts": now.isoformat(), "heartbeat": holder, "actor": holder})
    return entry


def lease_expired(entry: QueueEntry, *, now: datetime | None = None,
                  grace_seconds: int = HEARTBEAT_GRACE_SECONDS) -> bool:
    """True when the lease is exhausted: wall-clock bound passed AND no
    heartbeat within grace (spec §7 step 3)."""
    now = now or _utcnow()
    if entry.claim is None:
        return False
    claimed_at = _parse_ts(entry.claim["claimed_at"])
    heartbeat_at = _parse_ts(entry.claim.get("heartbeat_at") or entry.claim["claimed_at"])
    lease_end = claimed_at + timedelta(seconds=int(entry.claim.get("lease_seconds", 0)))
    return now > lease_end and (now - heartbeat_at).total_seconds() > grace_seconds


def expire_leases(entries: list[QueueEntry], *, now: datetime | None = None,
                  ledger: Ledger | None = None) -> list[str]:
    """Sweep CLAIMED entries; expired leases return to QUEUED with an expiry
    receipt (QI-4). Returns the entry_ids that expired. Ledger, when given,
    records each expiry."""
    now = now or _utcnow()
    expired = []
    for entry in entries:
        if entry.state == "CLAIMED" and lease_expired(entry, now=now):
            holder = entry.claim.get("holder") if entry.claim else "?"
            transition(entry, "QUEUED", "miniQueueLease",
                       reason=f"lease expired for holder {holder}; returned to QUEUED (QI-4)")
            expired.append(entry.entry_id)
            if ledger is not None:
                ledger.append(entry, "CLAIMED", "QUEUED", "miniQueueLease",
                              reason=f"lease expiry receipt: holder {holder} "
                                     f"missed heartbeat past grace; claim released")
    return expired
