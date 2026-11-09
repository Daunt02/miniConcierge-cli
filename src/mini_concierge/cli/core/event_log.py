"""MC-090 EventLog — Canonical Execution Trace.

Replaces the ambiguous "transcript hash" with a typed, append-only,
canonicalized execution stream. The EventLog hash becomes the authoritative
run hash. Replay uses the EventLog as the source of truth.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Iterator
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator

from mini_concierge.cli.core.drift_point import DriftCategory


class EventType(str, Enum):
    """Allowed EventLog event types."""
    PLAN_PROPOSAL = "PLAN_PROPOSAL"
    TOOL_CALL = "TOOL_CALL"
    TOOL_RESULT = "TOOL_RESULT"
    LLM_OUTPUT = "LLM_OUTPUT"
    CHECKPOINT_DECISION = "CHECKPOINT_DECISION"
    BUDGET_TICK = "BUDGET_TICK"
    EVIDENCE_ADD = "EVIDENCE_ADD"
    POLICY_COMPILE = "POLICY_COMPILE"
    QUORUM_DECISION = "QUORUM_DECISION"
    TUB_WRITE = "TUB_WRITE"


# Well-known governance actors (per UM-2.36 §2.2).
ACTORS = frozenset({"Σ", "Sigma", "Mnemos", "Aster", "Lumen", "Null", "Quorum", "Forge"})


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class LogEvent(BaseModel):
    """A single canonical EventLog entry.

    Attributes:
        event_id: UUID v4 for the event.
        seq: Monotonically increasing topological order index.
        event_type: One of RequestEventType.values.
        actor: Emitting actor.
        timestamp: Logical clock timestamp (ISO-8601).
        payload_hash: SHA-256 of the canonical event payload.
        deterministic: Flag.
        nondeterministic_reason: Populated when ``deterministic`` is False.
        extra: Arbitrary supplementary context (excluded from payload hash by default).
    """

    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()), min_length=1)
    seq: int = Field(..., ge=1)
    event_type: EventType
    actor: str = "Forge"
    timestamp: str = Field(default_factory=_utc_now_iso)
    payload_hash: str = Field("", min_length=0, max_length=64)
    deterministic: bool = True
    nondeterministic_reason: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict, description="Supplemental, non-hashed context")

    @field_validator("actor")
    @classmethod
    def _validate_actor(cls, v: str) -> str:
        if v not in ACTORS:
            # Allow arbitrary actors but flag; the canonical governance actors
            # are enforced at the protocol layer. Unknown actors are tolerated
            # for extensibility, not excluded.
            return v
        return v

    @classmethod
    def create(
        cls,
        seq: int,
        event_type: EventType | str,
        actor: str,
        payload: Any,
        deterministic: bool = True,
        nondeterministic_reason: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> LogEvent:
        """Construct an event and compute its canonical payload hash."""
        payload_hash = _hash_payload(payload)
        return cls(
            seq=seq,
            event_type=EventType(event_type),
            actor=actor,
            payload_hash=payload_hash,
            deterministic=deterministic,
            nondeterministic_reason=nondeterministic_reason,
            extra=extra or {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "seq": self.seq,
            "event_type": self.event_type.value,
            "actor": self.actor,
            "timestamp": self.timestamp,
            "payload_hash": self.payload_hash,
            "deterministic": self.deterministic,
            "nondeterministic_reason": self.nondeterministic_reason,
            "extra": self.extra,
        }


def _hash_payload(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class EventLog:
    """Append-only, topologically-ordered execution trace.

    Invariants:
        - ``seq`` strictly monotonically increases.
        - ``compute_run_hash`` produces a canonical chained hash over all events
          (the authoritative run hash).
        - Replay iterates events in insertion order (source of truth).
    """

    def __init__(self, name: str = "default") -> None:
        self.name = name
        self._events: list[LogEvent] = []
        self._next_seq = 1

    @property
    def events(self) -> list[LogEvent]:
        return list(self._events)

    def append(
        self,
        event_type: EventType | str,
        actor: str,
        payload: Any,
        deterministic: bool = True,
        nondeterministic_reason: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> LogEvent:
        """Append a new event, enforcing monotonic ordering."""
        ev = LogEvent.create(
            seq=self._next_seq,
            event_type=event_type,
            actor=actor,
            payload=payload,
            deterministic=deterministic,
            nondeterministic_reason=nondeterministic_reason,
            extra=extra or {},
        )
        self._events.append(ev)
        self._next_seq += 1
        return ev

    def append_event(self, event: LogEvent) -> None:
        """Append a pre-built LogEvent, re-validating sequence ordering."""
        if event.seq != self._next_seq:
            raise ValueError(
                f"EventLog invariant: expected seq={self._next_seq}, got {event.seq}. "
                "EventLog must be topologically ordered."
            )
        self._events.append(event)
        self._next_seq += 1

    def compute_run_hash(self) -> str:
        """Authoritative run hash: chained SHA-256 over canonical event encodings."""
        prev = b""
        for ev in self._events:
            block = json.dumps(ev.to_dict(), sort_keys=True, separators=(",", ":")).encode("utf-8")
            prev = hashlib.sha256(prev + block).digest()
        return prev.hex() if self._events else hashlib.sha256(b"event-log-empty").hexdigest()

    def event_log_hash(self) -> str:
        """Alias to authoritative run hash."""
        return self.compute_run_hash()

    def __len__(self) -> int:
        return len(self._events)

    def __iter__(self) -> Iterator[LogEvent]:
        return iter(self._events)

    def replay_events(self) -> Iterator[LogEvent]:
        """Replay yields events in strict topological (insertion) order."""
        return iter(self._events)

    def to_json(self) -> str:
        """Serialized EventLog document for persistence / sealing."""
        doc = {
            "name": self.name,
            "run_hash": self.compute_run_hash(),
            "events": [ev.to_dict() for ev in self._events],
        }
        return json.dumps(doc, indent=2, sort_keys=True)

    @classmethod
    def from_dict(cls, data: dict[str, Any], name: str = "default") -> EventLog:
        """Rebuild an EventLog from a persisted dict, verifying order."""
        log = cls(name=name)
        for i, raw in enumerate(data.get("events", []), start=1):
            ev = LogEvent.model_validate(raw)
            if ev.seq != i:
                raise ValueError(f"EventLog invariant: persisted seq mismatch at index {i}.")
            log.append_event(ev)
        return log

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> EventLog:
        p = Path(path)
        return cls.from_dict(json.loads(p.read_text(encoding="utf-8")))


# Convenience: map a drift category to the closest EventType for logging.
DRIFT_TO_EVENT_TYPE: dict[DriftCategory, EventType] = {
    DriftCategory.DOM: EventType.TOOL_RESULT,
    DriftCategory.CONTENT: EventType.TOOL_RESULT,
    DriftCategory.ORDER: EventType.TOOL_RESULT,
    DriftCategory.TOOL: EventType.TOOL_RESULT,
    DriftCategory.MEMORY: EventType.TUB_WRITE,
    DriftCategory.BUDGET: EventType.BUDGET_TICK,
    DriftCategory.POLICY: EventType.POLICY_COMPILE,
    DriftCategory.SCHEMA: EventType.CHECKPOINT_DECISION,
}

