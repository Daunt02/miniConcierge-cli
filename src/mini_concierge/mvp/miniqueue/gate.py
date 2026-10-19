"""miniQueueGate — eligibility / authorization boundary.

Implements MINIQUEUE-v0.1-SPEC.md §§3, 11 and invariants QI-1, QI-2, QI-6.

LOAD-BEARING: this module VALIDATES AuthorizationRecords; it never creates
authority. There is no `issue()` / `mint()` / `grant()` API anywhere in this
package — a record must be constructed externally from a real grant
(Benjamin's verbatim authorization or a miniGovern decision) and only then
validated here. A "queue-issued" record is rejected outright (QI-6).

QI-1: an entry reaches CLAIMED only with a valid, unexpired AuthorizationRecord
      scoped to its exact slice.
QI-2: priority never overrides authorization (enforced structurally: no
      transition consults priority).
QI-6: the queue never mints authority; routing/prioritization/claiming create
      none. Authority enters ONLY via an AuthorizationRecord from the
      authorized granter.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from .core import QueueEntry, SentinelViolation

# The only recognized granters. "miniQueue" is deliberately absent: any record
# claiming the queue granted itself authority is a QI-6 violation.
RECOGNIZED_GRANTERS = frozenset({"Benjamin", "miniGovern"})


@dataclass
class AuthorizationRecord:
    """The bounded grant (spec §3). Constructed from an external grant —
    this package provides no constructor shortcut and no minting API."""

    record_id: str = field(default_factory=lambda: "AUTH-" + uuid4().hex[:12])
    granted_by: str = ""  # must be a RECOGNIZED_GRANTER (QI-6)
    granted_at: str = ""  # ISO-8601
    scope: str = ""  # the EXACT bounded slice, e.g. "KLX-001:design-slice"
    expires_at: str | None = None  # null => no expiry; an expired record is invalid
    source: str = ""  # verbatim quote of the grant / ruling reference

    def to_dict(self) -> dict[str, Any]:
        return {
            "record_id": self.record_id,
            "granted_by": self.granted_by,
            "granted_at": self.granted_at,
            "scope": self.scope,
            "expires_at": self.expires_at,
            "source": self.source,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> AuthorizationRecord:
        return cls(**{k: v for k, v in d.items()
                      if k in ("record_id", "granted_by", "granted_at",
                               "scope", "expires_at", "source")})


def _parse_ts(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def validate_authorization(
    record: AuthorizationRecord,
    entry: QueueEntry,
    *,
    now: datetime | None = None,
) -> AuthorizationRecord:
    """Enforce QI-1 / QI-6 for one entry. Raises SentinelViolation on any
    failure. Returns the record unchanged on success."""
    now = now or datetime.now(timezone.utc)

    # QI-6: the queue never mints authority.
    if record.granted_by not in RECOGNIZED_GRANTERS:
        raise SentinelViolation(
            "PRED_SELF_MINTED_AUTHORITY",
            f"AuthorizationRecord {record.record_id} claims granter "
            f"{record.granted_by!r} — not a recognized granter {sorted(RECOGNIZED_GRANTERS)} "
            f"(QI-6: the queue never mints authority)",
        )
    if not (record.source and record.source.strip()):
        raise SentinelViolation(
            "PRED_SELF_MINTED_AUTHORITY",
            f"AuthorizationRecord {record.record_id} has no source (no verbatim "
            f"quote / ruling ref) — authority without a grant is minted, not received (QI-6)",
        )

    # Expiry: an expired record is not a valid grant (QI-1: "valid, unexpired").
    if record.expires_at:
        if _parse_ts(record.expires_at) <= now:
            raise SentinelViolation(
                "PRED_EXPIRED_AUTHORIZATION",
                f"AuthorizationRecord {record.record_id} expired at {record.expires_at} "
                f"(QI-1: CLAIMED requires a valid, unexpired record)",
            )

    # QI-1: scope must cover the entry's exact slice — no scope drift.
    # A record scopes one bounded slice; a slice-scoped entry requires an exact
    # match. A mission-wildcard record (mission_id:*) covers any slice of that
    # mission — the granter's explicit choice, recorded in the scope string.
    expected = entry.slice_scope  # "mission_id:slice_id" or "mission_id:*"
    scope_ok = (
        record.scope == expected
        or record.scope == f"{entry.mission_id}:*"
    )
    if not scope_ok:
        raise SentinelViolation(
            "PRED_AUTH_SCOPE_DRIFT",
            f"AuthorizationRecord {record.record_id} scopes {record.scope!r} but entry "
            f"{entry.entry_id} is slice {expected!r} "
            f"(QI-1: the record must be scoped to the entry's exact slice)",
        )

    return record
