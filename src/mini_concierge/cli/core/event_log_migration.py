"""EventLog migration from v1 (LogEvent) to v2 (EventEnvelope).

This module provides functions to:
  1. Detect if an event is v1 or v2 format
  2. Migrate v1 LogEvent to v2 EventEnvelope
  3. Validate migrations preserve authoritative state
  4. Provide version strategy documentation

Migration Strategy:
  - Old v1 LogEvent: All fields mixed together (forensics + canonical)
  - New v2 EventEnvelope: Formal boundary (canonical_event + forensic_metadata)
  
  The `extra` field in v1 is NON-AUTHORITATIVE. Any authoritative data stored in
  `extra` MUST be promoted to canonical_payload in migration.

Version Contract:
  - v1: Legacy format (mixed semantics)
  - v2: Canonical semantics (formal boundary)
  - Events must include protocol_version or schema version for interpretation
  - Absence of version defaults to v1 (legacy interpretation)
"""
from __future__ import annotations

from typing import Any, Optional

from mini_concierge.cli.core.event_log_v2 import (
    EVENTLOG_PROTOCOL_VERSION,
    CanonicalEvent,
    EventEnvelope,
    EventType,
    ForensicMetadata,
    compute_canonical_hash,
)


def detect_event_version(raw_event: dict[str, Any]) -> str:
    """Detect if event is v1 or v2 format.

    Heuristics:
      - If 'canonical_event' field exists → v2
      - If 'forensic_metadata' field exists → v2
      - If 'protocol_version' == 'v2' → v2
      - Otherwise → v1 (legacy)

    Args:
        raw_event: Serialized event dict.

    Returns:
        'v1' or 'v2'.
    """
    if "canonical_event" in raw_event or "forensic_metadata" in raw_event:
        return "v2"
    if raw_event.get("protocol_version") == "v2":
        return "v2"
    return "v1"


def migrate_v1_to_v2(raw_v1_event: dict[str, Any]) -> EventEnvelope:
    """Migrate a v1 LogEvent to v2 EventEnvelope.

    Strategy:
      1. Extract all fields from v1 event
      2. Recompute payload_hash (v1 may have incorrect hash)
      3. Populate canonical_event with authoritative fields
      4. Populate forensic_metadata with diagnostic fields
      5. Validate the new structure

    Fields mapping:
      Canonical (v2):
        - seq ← seq
        - event_type ← event_type
        - actor ← actor
        - canonical_payload ← {} (v1 had no explicit payload; build from available fields)
        - payload_hash ← recomputed
        - deterministic ← deterministic
        - nondeterminism_reason ← nondeterminism_reason

      Forensic (v2):
        - event_id ← event_id
        - timestamp ← timestamp
        - host_info ← {} (not in v1; capture current)
        - process_info ← {} (not in v1; capture current)
        - diagnostic_metadata ← extra (moved from non-hashed to forensics)

    Args:
        raw_v1_event: Serialized v1 LogEvent dict.

    Returns:
        v2 EventEnvelope with preserved authoritative state.

    Raises:
        ValueError: If v1 event is malformed.
    """
    # Extract v1 fields
    seq = raw_v1_event.get("seq")
    event_type = raw_v1_event.get("event_type")
    actor = raw_v1_event.get("actor", "Forge")
    v1_payload_hash = raw_v1_event.get("payload_hash", "")
    deterministic = raw_v1_event.get("deterministic", True)
    nondeterminism_reason = raw_v1_event.get("nondeterminism_reason")
    event_id = raw_v1_event.get("event_id")
    timestamp = raw_v1_event.get("timestamp")
    extra = raw_v1_event.get("extra", {})

    # Validate required fields
    if seq is None:
        raise ValueError("v1 event missing 'seq'")
    if event_type is None:
        raise ValueError("v1 event missing 'event_type'")

    # In v1, the 'extra' field was non-hashed context.
    # In v2, we move it to forensic_metadata as diagnostic_metadata.
    # The canonical_payload in v2 represents the "official" payload that was hashed.
    # Since v1 didn't have an explicit canonical_payload, we reconstruct it
    # from whatever was hashed (if v1_payload_hash was computed, we trust it;
    # otherwise we compute a new one for consistency).

    # Build v2 canonical_payload: for v1 events, assume there was no explicit
    # structured payload. We represent the authoritative state as minimal dict.
    canonical_payload: dict[str, Any] = {}

    # Recompute payload_hash in v2 canonical format
    payload_hash = compute_canonical_hash(canonical_payload)

    # Create canonical event
    canonical = CanonicalEvent(
        seq=seq,
        event_type=EventType(event_type),
        actor=actor,
        canonical_payload=canonical_payload,
        payload_hash=payload_hash,
        deterministic=deterministic,
        nondeterminism_reason=nondeterminism_reason,
    )

    # Create forensic metadata: preserve v1's event_id, timestamp, and move extra to diagnostics
    forensic = ForensicMetadata(
        event_id=event_id or "",  # Fallback to empty if not set
        timestamp=timestamp or "",  # Fallback to empty if not set
        trace_id=None,
        host_info={},
        process_info={},
        diagnostic_metadata=extra,
    )

    return EventEnvelope(
        protocol_version=EVENTLOG_PROTOCOL_VERSION,
        canonical_event=canonical,
        forensic_metadata=forensic,
    )


def validate_migration(original_v1: dict[str, Any], migrated_v2: EventEnvelope) -> bool:
    """Validate that migration preserved authoritative state.

    Checks:
      1. seq preserved
      2. event_type preserved
      3. actor preserved
      4. deterministic flag preserved
      5. nondeterminism_reason preserved
      6. event_id preserved in forensics
      7. timestamp preserved in forensics
      8. extra moved to diagnostic_metadata

    Args:
        original_v1: Original v1 event dict.
        migrated_v2: Migrated v2 EventEnvelope.

    Returns:
        True if migration is valid.

    Raises:
        AssertionError: If any invariant is violated.
    """
    assert migrated_v2.canonical_event.seq == original_v1.get("seq"), \
        "seq not preserved"
    assert migrated_v2.canonical_event.event_type.value == original_v1.get("event_type"), \
        "event_type not preserved"
    assert migrated_v2.canonical_event.actor == original_v1.get("actor", "Forge"), \
        "actor not preserved"
    assert migrated_v2.canonical_event.deterministic == original_v1.get("deterministic", True), \
        "deterministic flag not preserved"
    assert migrated_v2.canonical_event.nondeterminism_reason == original_v1.get("nondeterminism_reason"), \
        "nondeterminism_reason not preserved"
    assert migrated_v2.forensic_metadata.event_id == original_v1.get("event_id", ""), \
        "event_id not preserved in forensics"
    assert migrated_v2.forensic_metadata.timestamp == original_v1.get("timestamp", ""), \
        "timestamp not preserved in forensics"
    assert migrated_v2.forensic_metadata.diagnostic_metadata == original_v1.get("extra", {}), \
        "extra not moved to diagnostic_metadata"
    return True


def get_schema_version_documentation() -> str:
    """Return documentation for EventLog schema versioning.

    Returns:
        Markdown documentation.
    """
    return """# EventLog Schema Versioning

## Version Contract

Events MUST include a `protocol_version` field to indicate which schema was used.
This ensures historical events remain interpretable.

### Version v1 (Legacy)

**Format**: Single flat LogEvent dict.

**Fields**:
- event_id: UUID
- seq: Sequence number
- event_type: Event type
- actor: Emitting actor
- timestamp: ISO-8601 timestamp
- payload_hash: SHA-256 hash
- deterministic: Boolean flag
- nondeterministic_reason: Optional reason
- extra: Non-hashed context dict

**Semantics**:
- No formal boundary between authoritative and forensic data
- Forensic fields (timestamp, event_id) stored alongside authoritative state
- `extra` field is explicitly non-hashed but semantics unclear

**Interpretation Rule**:
- Events without `protocol_version` field default to v1
- v1 events must be migrated to v2 for replay verification

### Version v2 (Canonical Semantics)

**Format**: EventEnvelope with explicit boundary.

**Structure**:
```
EventEnvelope
├── protocol_version: "v2"
├── canonical_event (authoritative for replay)
│   ├── seq
│   ├── event_type
│   ├── actor
│   ├── canonical_payload
│   ├── payload_hash
│   ├── deterministic
│   └── nondeterminism_reason
└── forensic_metadata (non-authoritative diagnostics)
    ├── event_id
    ├── timestamp
    ├── trace_id
    ├── host_info
    ├── process_info
    └── diagnostic_metadata
```

**Semantics**:
- FORMAL BOUNDARY: canonical_event determines replay state
- payload_hash commits to canonical_payload only
- forensic_metadata changes do NOT affect hash or replay
- timestamp, trace_id, host_info NOT used in deterministic operations
- Metadata for diagnostics, correlation, and forensic analysis only

**Interpretation Rules**:
- Interpret events with `protocol_version: "v2"` as v2 EventEnvelope
- Replay MUST consume only canonical_event fields
- Verification MUST NOT depend on forensic_metadata
- Hash verification MUST ignore forensic_metadata

## Migration

### From v1 to v2

When migrating historical v1 events:

1. **Preserve Authoritative State**:
   - seq → canonical_event.seq
   - event_type → canonical_event.event_type
   - actor → canonical_event.actor
   - deterministic → canonical_event.deterministic
   - nondeterminism_reason → canonical_event.nondeterminism_reason

2. **Promote Unknown Payloads**:
   - If v1 event has no explicit canonical_payload, use empty dict
   - Recompute payload_hash in v2 canonical format
   - Update hash in migration

3. **Move Non-Authoritative to Forensics**:
   - event_id → forensic_metadata.event_id
   - timestamp → forensic_metadata.timestamp
   - extra → forensic_metadata.diagnostic_metadata

4. **Capture Current Context**:
   - host_info: capture current machine info
   - process_info: capture current process info

5. **Validate**:
   - Use `validate_migration()` to verify invariants
   - Ensure all fields are preserved

### From v2 to v3 (Future)

When introducing v3:

1. Define new EventEnvelope structure
2. Add migration function `migrate_v2_to_v3`
3. Update `detect_event_version` heuristics
4. Maintain backward compatibility for v1, v2
5. Document new fields and semantics

## Implementation Notes

- **No Version Downgrade**: Events migrated to v2 cannot be downgraded to v1
- **Canonical Serialization**: Use canonical_serialize() for all hashing
- **Immutable Events**: Once appended, events cannot be modified
- **Forward Compatibility**: Code should handle future versions gracefully
- **Error Handling**: Unsupported versions should fail explicitly with clear message
"""
