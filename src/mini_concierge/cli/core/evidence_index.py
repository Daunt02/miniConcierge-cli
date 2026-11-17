"""MC-D3 EvidenceIndex — B-tree index over TUB_WRITE events.

The EvidenceIndex provides fast, logarithmic lookup of all TUB writes keyed by
``(tenant_id, tub_id)``. It is the retrieval surface over the EventLog for the
deterministic L1-cache replay path: given a tenant and tub id, the index yields
the signed ``TUB_WRITE`` event (and its config hash) that produced the vector.

The index is *derived* from the EventLog (never an independent source of truth)
so that a rebuild from the EventLog can reconstruct the index exactly.
"""
from __future__ import annotations

import bisect
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class EvidenceEntry:
    """A single indexed TUB_WRITE evidence record.

    Attributes:
        tenant_id: Tenant namespace the write belongs to.
        tub_id: Identifier of the Token-Unit-Box.
        event_seq: EventLog ``seq`` of the TUB_WRITE event.
        event_id: EventLog ``event_id`` of the TUB_WRITE event.
        config_hash: TUB config hash captured at write time.
        payload_hash: SHA-256 of the canonical event payload.
    """

    tenant_id: str
    tub_id: str
    event_seq: int
    event_id: str
    config_hash: str = ""
    payload_hash: str = ""


class EvidenceIndex:
    """Append-only B-tree index over TUB_WRITE events.

    Ordering is by ``(tenant_id, tub_id, event_seq)`` so that repeated writes
    to the same tub form a contiguous, time-ordered run within a tenant.
    Queries are O(log N) via :func:`bisect`.
    """

    def __init__(self) -> None:
        self._entries: List[Tuple[str, str, int, EvidenceEntry]] = []
        self._tenants: Dict[str, int] = {}

    # -- mutation ---------------------------------------------------------
    def add(self, entry: EvidenceEntry) -> None:
        """Insert an evidence entry, preserving tuple ordering."""
        key = (entry.tenant_id, entry.tub_id, entry.event_seq)
        pos = bisect.bisect_right(
            self._entries, key, key=lambda item: (item[0], item[1], item[2])
        )
        self._entries.insert(pos, key + (entry,))
        self._tenants[entry.tenant_id] = self._tenants.get(entry.tenant_id, 0) + 1

    # -- queries ----------------------------------------------------------
    def query(
        self, tenant_id: str, tub_id: Optional[str] = None
    ) -> List[EvidenceEntry]:
        """Return all TUB_WRITE evidence for a tenant (optionally a tub)."""
        if tub_id is None:
            lo = (tenant_id, "", -1)
            hi = (tenant_id, "\uffff", 1 << 62)
        else:
            lo = (tenant_id, tub_id, -1)
            hi = (tenant_id, tub_id, 1 << 62)
        start = bisect.bisect_left(
            self._entries, lo, key=lambda item: (item[0], item[1], item[2])
        )
        end = bisect.bisect_right(
            self._entries, hi, key=lambda item: (item[0], item[1], item[2])
        )
        return [e for (_, _, _, e) in self._entries[start:end]]

    def get_latest(
        self, tenant_id: str, tub_id: str
    ) -> Optional[EvidenceEntry]:
        """Return the most recent evidence entry for a (tenant, tub)."""
        results = self.query(tenant_id, tub_id)
        return results[-1] if results else None

    def all_entries(self) -> Iterator[EvidenceEntry]:
        """Iterate all evidence entries in canonical order."""
        for (_, _, _, e) in self._entries:
            yield e

    def tenant_count(self, tenant_id: str) -> int:
        """Number of TUB writes recorded for a tenant."""
        return self._tenants.get(tenant_id, 0)

    def __len__(self) -> int:
        return len(self._entries)

    # -- serialization / replay ------------------------------------------
    def to_dicts(self) -> List[Dict[str, Any]]:
        """Serialize all entries as plain dicts (for persistence / replay)."""
        return [
            {
                "tenant_id": e.tenant_id,
                "tub_id": e.tub_id,
                "event_seq": e.event_seq,
                "event_id": e.event_id,
                "config_hash": e.config_hash,
                "payload_hash": e.payload_hash,
            }
            for e in self.all_entries()
        ]

    @classmethod
    def from_dicts(cls, rows: List[Dict[str, Any]]) -> EvidenceIndex:
        """Rebuild an index from serialized dicts (deterministic replay)."""
        idx = cls()
        for row in rows:
            idx.add(EvidenceEntry(**row))
        return idx
