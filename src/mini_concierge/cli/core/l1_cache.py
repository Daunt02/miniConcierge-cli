"""MC-D4/D5 miniSLM L1 Cache — Deterministic Rebuild from EventLog.

miniSLM acts as a pure, replay-able L1 cache. The authoritative in-memory
state is reconstructed exclusively from the immutable EventLog ``TUB_WRITE``
events — never from a side-channel mutation file. This module provides:

- A read path that consults the EventLog for authoritative TUB state.
- A deterministic rebuild function that replays all ``TUB_WRITE`` events and
  reconstructs the state (vectors + config hashes) byte-identically.
- A drift check that compares a rebuilt state against an expected state and,
  on mismatch, produces a typed :class:`DriftPoint` (MEMORY).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from mini_concierge.cli.core.event_log import EventLog, EventType, LogEvent
from mini_concierge.cli.core.drift_point import DriftCategory, DriftPoint
from mini_concierge.cli.core.evidence_index import EvidenceEntry, EvidenceIndex


@dataclass
class TubRecord:
    """A single TUB record reconstructed from the EventLog.

    Attributes:
        tenant_id: Tenant namespace.
        tub_id: Token-Unit-Box id.
        vector: The hypervector values (bytes/list).
        config_hash: TUB config hash captured at write time.
        event_seq: EventLog seq of the write that produced this record.
    """

    tenant_id: str
    tub_id: str
    vector: Any
    config_hash: str
    event_seq: int

    def state_hash(self) -> str:
        """Canonical SHA-256 of this record for byte-identical comparison."""
        raw = json.dumps(
            {
                "tenant_id": self.tenant_id,
                "tub_id": self.tub_id,
                "vector": list(self.vector) if not isinstance(self.vector, bytes) else self.vector.hex(),
                "config_hash": self.config_hash,
                "event_seq": self.event_seq,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()


class L1Cache:
    """In-memory miniSLM L1 cache derived from the EventLog.

    The cache is a *projection* of the EventLog: its state can be rebuilt by
    replaying ``TUB_WRITE`` events. It never mutates the EventLog.
    """

    def __init__(self) -> None:
        self._records: Dict[str, TubRecord] = {}
        self._index = EvidenceIndex()
        self._event_log: Optional[EventLog] = None

    def attach_event_log(self, event_log: EventLog) -> None:
        """Attach the authoritative EventLog for reads/rebuild."""
        self._event_log = event_log

    def record_put(
        self,
        tenant_id: str,
        tub_id: str,
        vector: Any,
        config_hash: str,
        event: LogEvent,
    ) -> None:
        """Record a TUB write (from a TUB_WRITE event)."""
        record = TubRecord(
            tenant_id=tenant_id,
            tub_id=tub_id,
            vector=vector,
            config_hash=config_hash,
            event_seq=event.seq,
        )
        self._records[(tenant_id, tub_id)] = record
        self._index.add(
            EvidenceEntry(
                tenant_id=tenant_id,
                tub_id=tub_id,
                event_seq=event.seq,
                event_id=event.event_id,
                config_hash=config_hash,
                payload_hash=event.payload_hash,
            )
        )

    def get(self, tenant_id: str, tub_id: str) -> Optional[TubRecord]:
        """Authoritative read: consult in-memory projection (from EventLog)."""
        return self._records.get((tenant_id, tub_id))

    def rebuild_from_eventlog(self, event_log: EventLog) -> int:
        """Rebuild the L1 cache state from the EventLog.

        Replays every ``TUB_WRITE`` event in topological order and reconstructs
        the state. Returns the number of records rebuilt. This is the
        deterministic bootstrap path — the cache is fully derived from the
        EventLog and never reads a side-channel file.
        """
        self._records.clear()
        self._index = EvidenceIndex()
        count = 0
        for event in event_log.replay_events():
            if event.event_type != EventType.TUB_WRITE:
                continue
            payload = event.extra  # TUB_WRITE payload carried in extra
            tenant_id = payload.get("tenant_id", "default")
            tub_id = payload.get("tub_id", "")
            if not tub_id:
                continue
            vector = payload.get("hv")
            config_hash = payload.get("config_hash", "")
            self.record_put(tenant_id, tub_id, vector, config_hash, event)
            count += 1
        return count

    def state_hash(self) -> str:
        """Canonical hash of the whole L1 cache state (for drift comparison)."""
        parts = {}
        for key, rec in sorted(self._records.items()):
            parts[key[0] + ":" + key[1]] = rec.state_hash()
        raw = json.dumps(parts, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def evidence_index(self) -> EvidenceIndex:
        return self._index

    def __len__(self) -> int:
        return len(self._records)


def rebuild_state_from_eventlog(event_log: EventLog) -> L1Cache:
    """Convenience wrapper: build an L1 cache and rebuild it from the EventLog."""
    cache = L1Cache()
    cache.attach_event_log(event_log)
    cache.rebuild_from_eventlog(event_log)
    return cache


def compare_states(expected: L1Cache, actual: L1Cache) -> List[DriftPoint]:
    """Compare two L1 cache states, returning typed MEMORY DriftPoints.

    A drift is flagged when a record present in ``expected`` is missing or
    differs in ``actual`` (or vice versa). Non-empty drift points indicate a
    deterministic-replay violation.
    """
    drifts: List[DriftPoint] = []
    expected_hash = expected.state_hash()
    actual_hash = actual.state_hash()
    if expected_hash == actual_hash:
        return drifts

    drifts.append(
        DriftPoint(
            category=DriftCategory.MEMORY,
            artifact_path="memory/l1_cache",
            expected_hash=expected_hash,
            actual_hash=actual_hash,
            nondeterminism_source="eventlog_replay",
        )
    )

    # Report per-record discrepancies for forensics.
    expected_keys = {
        (r.tenant_id, r.tub_id): r for r in expected._records.values()
    }
    actual_keys = {
        (r.tenant_id, r.tub_id): r for r in actual._records.values()
    }
    for key in sorted(expected_keys):
        e = expected_keys[key]
        a = actual_keys.get(key)
        if a is None or a.state_hash() != e.state_hash():
            drifts.append(
                DriftPoint(
                    category=DriftCategory.MEMORY,
                    artifact_path=f"memory/l1_cache/{key[0]}/{key[1]}",
                    expected_hash=e.state_hash(),
                    actual_hash=a.state_hash() if a else "",
                    nondeterminism_source="eventlog_replay",
                )
            )
    return drifts
