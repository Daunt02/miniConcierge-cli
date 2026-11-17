"""P0-6 EventLog v2 — Canonical Semantics with Formal Authority Boundary.

This module implements a formally distinct EventEnvelope structure that separates
authoritative replay state (canonical_event) from non-authoritative forensic metadata.

Key invariants:
  1. REPLAYABLE AUTHORITATIVE STATE MUST EXIST IN CANONICAL PAYLOAD
  2. The hash MUST commit to the canonical payload
  3. Non-authoritative metadata MUST NOT determine replayed state
  4. Canonical serialization is deterministic across platforms and processes
  5. Schema versioning ensures historical events remain interpretable

EventEnvelope Structure:
  - protocol_version: Schema version (for forward/backward compatibility)
  - canonical_event: Authoritative state for replay
    - seq: Topological order
    - event_type: Type of event
    - actor: Who triggered it
    - canonical_payload: The actual authoritative data (replayed)
    - payload_hash: SHA-256(canonical_payload via canonical serialization)
    - deterministic: Determinism flag
    - nondeterminism_reason: Why non-deterministic (if applicable)
  - forensic_metadata: Non-authoritative diagnostic info
    - event_id: UUID for tracking
    - timestamp: ISO-8601 time of event
    - trace_id: Correlation ID
    - host_info: Machine/environment info
    - process_info: Process/worker info
    - diagnostic_metadata: Other diagnostic fields

Canonical Serialization Rules:
  1. Use JSON with sort_keys=True, separators=(',', ':')
  2. UTF-8 encoding
  3. No Python repr() or unsafe serialization
  4. No dependency on dictionary insertion order
  5. No platform-specific formatting (e.g., newlines always '\n')
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import socket
import uuid
from collections.abc import Iterator
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

# Protocol version for EventEnvelope schema versioning.
EVENTLOG_PROTOCOL_VERSION = "v2"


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


class CanonicalEvent(BaseModel):
    """Authoritative event state for replay.

    This is the ONLY source of truth for replay. Non-authoritative metadata
    must never influence how this event is replayed or what state it produces.

    Attributes:
        seq: Monotonically increasing topological order index (1-based).
        event_type: Type of event (one of EventType values).
        actor: Emitting actor (validated against ACTORS).
        canonical_payload: The authoritative data to be replayed (dict/Any).
        payload_hash: SHA-256 of canonical_payload via canonical serialization.
        deterministic: Whether this event is deterministic.
        nondeterminism_reason: Reason for non-determinism (if applicable).
    """

    seq: int = Field(..., ge=1, description="Topological order (1-based)")
    event_type: EventType = Field(..., description="Event type")
    actor: str = Field(..., min_length=1, description="Emitting actor")
    canonical_payload: dict[str, Any] = Field(..., description="Authoritative payload for replay")
    payload_hash: str = Field(..., pattern=r"^[a-f0-9]{64}$", description="SHA-256 of canonical_payload")
    deterministic: bool = Field(default=True, description="Determinism flag")
    nondeterminism_reason: Optional[str] = Field(
        default=None,
        description="Why this event is non-deterministic (if deterministic=False)"
    )

    @field_validator("actor")
    @classmethod
    def _validate_actor(cls, v: str) -> str:
        """Actors are validated but not rejected (allows extensibility)."""
        if v not in ACTORS:
            # Known actors are enforced at protocol layer; unknown actors tolerated.
            pass
        return v

    @model_validator(mode='after')
    def _validate_nondeterminism_reason(self) -> CanonicalEvent:
        """If deterministic=False, nondeterminism_reason must be present."""
        if not self.deterministic and not self.nondeterminism_reason:
            raise ValueError("nondeterminism_reason required when deterministic=False")
        if self.deterministic and self.nondeterminism_reason is not None:
            raise ValueError("nondeterminism_reason must be None when deterministic=True")
        return self

    @model_validator(mode='after')
    def _validate_payload_hash(self) -> CanonicalEvent:
        """Validate that payload_hash matches canonical_payload."""
        expected_hash = compute_canonical_hash(self.canonical_payload)
        if self.payload_hash != expected_hash:
            raise ValueError("payload_hash does not match canonical_payload")
        return self

    def to_canonical_dict(self) -> dict[str, Any]:
        """Serialize to a dict for canonical hashing.
        
        This dict MUST serialize identically across platforms and processes.
        Used as the canonical form for hashing and verification.
        """
        return {
            "seq": self.seq,
            "event_type": self.event_type.value,
            "actor": self.actor,
            "canonical_payload": self.canonical_payload,
            "payload_hash": self.payload_hash,
            "deterministic": self.deterministic,
            "nondeterminism_reason": self.nondeterminism_reason,
        }


def _get_host_info() -> dict[str, Any]:
    """Capture machine/environment information."""
    try:
        return {
            "hostname": socket.gethostname(),
            "platform": platform.system(),
            "platform_release": platform.release(),
            "python_version": platform.python_version(),
        }
    except Exception:
        return {}


def _get_process_info() -> dict[str, Any]:
    """Capture process information."""
    try:
        return {
            "pid": os.getpid(),
            "ppid": os.getppid() if hasattr(os, 'getppid') else None,
        }
    except Exception:
        return {}


class ForensicMetadata(BaseModel):
    """Non-authoritative diagnostic metadata.

    This metadata MUST NOT be used to determine replay semantics, state recovery,
    or authoritative hashing. It is purely for diagnostics, correlation, and
    forensic analysis.

    Attributes:
        event_id: UUID v4 for the event (unique identifier).
        timestamp: ISO-8601 UTC timestamp of event creation.
        trace_id: Correlation ID for distributed tracing.
        host_info: Host/machine information.
        process_info: Process/worker information.
        diagnostic_metadata: Additional diagnostic fields.
    """

    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()), description="UUID v4")
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="ISO-8601 UTC timestamp"
    )
    trace_id: Optional[str] = Field(default=None, description="Distributed tracing correlation ID")
    host_info: dict[str, Any] = Field(
        default_factory=_get_host_info,
        description="Machine/environment information"
    )
    process_info: dict[str, Any] = Field(
        default_factory=_get_process_info,
        description="Process/worker information"
    )
    diagnostic_metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Additional diagnostic fields (not replayed)"
    )

    def to_dict(self) -> dict[str, Any]:
        """Serialize forensic metadata."""
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp,
            "trace_id": self.trace_id,
            "host_info": self.host_info,
            "process_info": self.process_info,
            "diagnostic_metadata": self.diagnostic_metadata,
        }


class EventEnvelope(BaseModel):
    """Complete event with formal authority boundary.

    EventEnvelope wraps both the authoritative canonical_event and non-authoritative
    forensic_metadata, making the semantic boundary explicit.

    Attributes:
        protocol_version: Schema version (for versioning and compatibility).
        canonical_event: Authoritative state for replay.
        forensic_metadata: Non-authoritative diagnostic metadata.
    """

    protocol_version: str = Field(
        default=EVENTLOG_PROTOCOL_VERSION,
        description="EventEnvelope schema version"
    )
    canonical_event: CanonicalEvent = Field(..., description="Authoritative event state")
    forensic_metadata: ForensicMetadata = Field(..., description="Non-authoritative metadata")

    def to_dict(self) -> dict[str, Any]:
        """Serialize complete envelope."""
        return {
            "protocol_version": self.protocol_version,
            "canonical_event": self.canonical_event.to_canonical_dict(),
            "forensic_metadata": self.forensic_metadata.to_dict(),
        }


def canonical_serialize(obj: Any) -> str:
    """Deterministic canonical serialization.

    Rules:
      1. Use JSON with sort_keys=True for consistent ordering
      2. Use compact separators to minimize output
      3. Use UTF-8 encoding
      4. Apply strict type handling (default=str for unknown types)
      5. No Python repr() or platform-specific formatting

    Args:
        obj: Object to serialize.

    Returns:
        Canonical JSON string (UTF-8).
    """
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        default=str,  # Fallback for non-JSON-serializable types
    )


def canonical_serialize_bytes(obj: Any) -> bytes:
    """Deterministic canonical serialization to bytes.

    Args:
        obj: Object to serialize.

    Returns:
        Canonical JSON bytes (UTF-8 encoded).
    """
    return canonical_serialize(obj).encode("utf-8")


def compute_canonical_hash(obj: Any) -> str:
    """Compute SHA-256 hash of canonical serialization.

    Args:
        obj: Object to hash.

    Returns:
        Lowercase hexadecimal SHA-256 digest.
    """
    data = canonical_serialize_bytes(obj)
    return hashlib.sha256(data).hexdigest()


def create_event_envelope(
    seq: int,
    event_type: EventType | str,
    actor: str,
    canonical_payload: dict[str, Any],
    deterministic: bool = True,
    nondeterminism_reason: Optional[str] = None,
    trace_id: Optional[str] = None,
    diagnostic_metadata: Optional[dict[str, Any]] = None,
) -> EventEnvelope:
    """Factory to create a new EventEnvelope with computed payload hash.

    Args:
        seq: Sequence number.
        event_type: Event type.
        actor: Emitting actor.
        canonical_payload: Authoritative payload.
        deterministic: Determinism flag.
        nondeterminism_reason: Reason for non-determinism.
        trace_id: Distributed tracing correlation ID.
        diagnostic_metadata: Additional diagnostic fields.

    Returns:
        New EventEnvelope with computed payload_hash.
    """
    payload_hash = compute_canonical_hash(canonical_payload)
    canonical = CanonicalEvent(
        seq=seq,
        event_type=EventType(event_type),
        actor=actor,
        canonical_payload=canonical_payload,
        payload_hash=payload_hash,
        deterministic=deterministic,
        nondeterminism_reason=nondeterminism_reason,
    )
    forensic = ForensicMetadata(
        trace_id=trace_id,
        diagnostic_metadata=diagnostic_metadata or {},
    )
    return EventEnvelope(canonical_event=canonical, forensic_metadata=forensic)


class EventLogV2:
    """Append-only, topologically-ordered execution trace with canonical semantics.

    Invariants:
        - seq strictly monotonically increases
        - Events can only be appended in order
        - Replay consumes only canonical_event fields
        - compute_run_hash produces authoritative chain hash
        - Forensic metadata changes do not change run_hash

    This is the formal EventLog that implements P0-6 semantics.
    """

    def __init__(self, name: str = "default") -> None:
        """Initialize EventLog.

        Args:
            name: Name/identifier for this log.
        """
        self.name = name
        self._events: list[EventEnvelope] = []
        self._next_seq = 1

    @property
    def events(self) -> list[EventEnvelope]:
        """Return copy of events list."""
        return list(self._events)

    def append(
        self,
        event_type: EventType | str,
        actor: str,
        canonical_payload: dict[str, Any],
        deterministic: bool = True,
        nondeterminism_reason: Optional[str] = None,
        trace_id: Optional[str] = None,
        diagnostic_metadata: Optional[dict[str, Any]] = None,
    ) -> EventEnvelope:
        """Append a new event, enforcing monotonic ordering.

        Args:
            event_type: Event type.
            actor: Emitting actor.
            canonical_payload: Authoritative payload.
            deterministic: Determinism flag.
            nondeterminism_reason: Reason for non-determinism.
            trace_id: Distributed tracing ID.
            diagnostic_metadata: Additional diagnostics.

        Returns:
            The appended EventEnvelope.

        Raises:
            ValueError: If sequence validation fails.
        """
        envelope = create_event_envelope(
            seq=self._next_seq,
            event_type=event_type,
            actor=actor,
            canonical_payload=canonical_payload,
            deterministic=deterministic,
            nondeterminism_reason=nondeterminism_reason,
            trace_id=trace_id,
            diagnostic_metadata=diagnostic_metadata,
        )
        self._events.append(envelope)
        self._next_seq += 1
        return envelope

    def append_envelope(self, envelope: EventEnvelope) -> None:
        """Append a pre-built EventEnvelope, re-validating sequence ordering.

        Args:
            envelope: EventEnvelope to append.

        Raises:
            ValueError: If sequence does not match expected.
        """
        expected_seq = self._next_seq
        actual_seq = envelope.canonical_event.seq
        if actual_seq != expected_seq:
            raise ValueError(
                f"EventLog invariant: expected seq={expected_seq}, got {actual_seq}. "
                "EventLog must be topologically ordered."
            )
        self._events.append(envelope)
        self._next_seq += 1

    def compute_run_hash(self) -> str:
        """Compute authoritative run hash: chained SHA-256 over canonical events.

        Only canonical_event is included in the hash. Forensic metadata changes
        do NOT affect run_hash, ensuring deterministic replay semantics.

        Returns:
            Lowercase hexadecimal SHA-256 digest of final chain.
        """
        if not self._events:
            return hashlib.sha256(b"event-log-empty").hexdigest()

        chain = b""
        for envelope in self._events:
            canonical_dict = envelope.canonical_event.to_canonical_dict()
            block = canonical_serialize_bytes(canonical_dict)
            chain = hashlib.sha256(chain + block).hexdigest().encode("utf-8")

        return chain.decode("utf-8")

    def event_log_hash(self) -> str:
        """Alias for compute_run_hash."""
        return self.compute_run_hash()

    def __len__(self) -> int:
        """Return number of events in log."""
        return len(self._events)

    def __iter__(self) -> Iterator[EventEnvelope]:
        """Iterate over events."""
        return iter(self._events)

    def replay_events(self) -> Iterator[CanonicalEvent]:
        """Yield canonical_event fields for replay.

        This is the proper interface for replay: it returns only the authoritative
        event data, excluding all forensic metadata.

        Returns:
            Iterator over CanonicalEvent objects (no forensics).
        """
        for envelope in self._events:
            yield envelope.canonical_event

    def to_dict(self) -> dict[str, Any]:
        """Serialize complete EventLog to dict."""
        return {
            "name": self.name,
            "protocol_version": EVENTLOG_PROTOCOL_VERSION,
            "run_hash": self.compute_run_hash(),
            "events": [envelope.to_dict() for envelope in self._events],
        }

    def to_json(self) -> str:
        """Serialize complete EventLog to JSON."""
        doc = self.to_dict()
        return canonical_serialize(doc)

    @classmethod
    def from_dict(cls, data: dict[str, Any], name: str = "default") -> EventLogV2:
        """Rebuild EventLog from persisted dict, verifying order.

        Args:
            data: Serialized EventLog dict.
            name: Name for this log (overrides data['name'] if provided).

        Returns:
            Reconstructed EventLogV2.

        Raises:
            ValueError: If data is malformed or violates invariants.
        """
        log_name = data.get("name", name)
        log = cls(name=log_name)
        for i, raw_envelope in enumerate(data.get("events", []), start=1):
            envelope = EventEnvelope.model_validate(raw_envelope)
            if envelope.canonical_event.seq != i:
                raise ValueError(
                    f"EventLog invariant: persisted seq mismatch at index {i}, "
                    f"expected seq={i}, got {envelope.canonical_event.seq}"
                )
            log.append_envelope(envelope)
        return log

    def save(self, path: str | Path) -> None:
        """Persist EventLog to file.

        Args:
            path: File path to save to.
        """
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> EventLogV2:
        """Load EventLog from file.

        Args:
            path: File path to load from.

        Returns:
            Loaded EventLogV2.
        """
        p = Path(path)
        data = json.loads(p.read_text(encoding="utf-8"))
        return cls.from_dict(data)
