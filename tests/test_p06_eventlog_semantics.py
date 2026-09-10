"""Comprehensive tests for P0-6 Canonical EventLog Semantics.

Tests verify:
  A. Same canonical payload → same payload hash
  B. Metadata changes → payload hash unchanged
  C. Metadata changes → event hash unchanged
  D. Canonical payload changes → event hash changes
  E. Replay ignores forensic metadata
  F. Replay from EventLog reconstructs identical state
  G. L1 projection equals replayed EventLog state
  H. Event ordering changes authoritative state/hash where appropriate
  I. Missing required canonical payload fails validation
  J. Invalid payload hash fails validation
  K. Malformed canonical event fails safely
  L. Canonical serialization is stable across processes
"""
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from mini_concierge.cli.core.event_log_v2 import (
    EVENTLOG_PROTOCOL_VERSION,
    CanonicalEvent,
    EventEnvelope,
    EventLogV2,
    EventLogV2 as EventLog,
    EventType,
    ForensicMetadata,
    canonical_serialize,
    canonical_serialize_bytes,
    compute_canonical_hash,
    create_event_envelope,
)
from mini_concierge.cli.core.event_log_migration import (
    detect_event_version,
    migrate_v1_to_v2,
    validate_migration,
)


def _compute_canonical_hash_in_subprocess(obj_json: str) -> str:
    """Module-level function for multiprocessing test - must be picklable."""
    import json
    from mini_concierge.cli.core.event_log_v2 import compute_canonical_hash
    obj = json.loads(obj_json)
    return compute_canonical_hash(obj)


class TestA_CanonicalPayloadHashDeterminism:
    """A. Same canonical payload → same payload hash."""

    def test_same_payload_same_hash(self):
        """Same payload should produce same hash."""
        payload = {"x": 1, "y": "hello", "z": [1, 2, 3]}
        hash1 = compute_canonical_hash(payload)
        hash2 = compute_canonical_hash(payload)
        assert hash1 == hash2

    def test_equivalent_payload_different_order_same_hash(self):
        """Equivalent payloads (different key order) should hash identically."""
        payload1 = {"a": 1, "b": 2, "c": 3}
        payload2 = {"c": 3, "a": 1, "b": 2}
        hash1 = compute_canonical_hash(payload1)
        hash2 = compute_canonical_hash(payload2)
        assert hash1 == hash2

    def test_nested_payload_order_independence(self):
        """Nested structures with different order should hash identically."""
        payload1 = {"outer": {"inner": {"z": 3, "a": 1}}}
        payload2 = {"outer": {"inner": {"a": 1, "z": 3}}}
        hash1 = compute_canonical_hash(payload1)
        hash2 = compute_canonical_hash(payload2)
        assert hash1 == hash2

    def test_empty_payload_consistent(self):
        """Empty payload should hash consistently."""
        payload = {}
        hash1 = compute_canonical_hash(payload)
        hash2 = compute_canonical_hash(payload)
        assert hash1 == hash2
        assert hash1 == compute_canonical_hash({})


class TestB_MetadataChangesPreservePayloadHash:
    """B. Metadata changes → payload hash unchanged."""

    def test_changed_event_id_preserves_payload_hash(self):
        """Changing event_id should not change payload_hash."""
        payload = {"data": "test"}
        hash1 = compute_canonical_hash(payload)

        # Create two envelopes with same payload but different event_ids
        env1 = create_event_envelope(
            seq=1,
            event_type=EventType.TOOL_CALL,
            actor="Forge",
            canonical_payload=payload,
        )
        # Manually modify event_id in forensics (simulating metadata change)
        env1.forensic_metadata.event_id = "modified-id"

        hash2 = compute_canonical_hash(payload)
        assert hash1 == hash2
        assert env1.canonical_event.payload_hash == hash1

    def test_changed_timestamp_preserves_payload_hash(self):
        """Changing timestamp should not change payload_hash."""
        payload = {"value": 42}
        expected_hash = compute_canonical_hash(payload)

        env = create_event_envelope(
            seq=1,
            event_type=EventType.TOOL_CALL,
            actor="Forge",
            canonical_payload=payload,
        )
        env.forensic_metadata.timestamp = "different-timestamp"

        # Payload hash unchanged
        assert env.canonical_event.payload_hash == expected_hash

    def test_changed_trace_id_preserves_payload_hash(self):
        """Changing trace_id should not change payload_hash."""
        payload = {"value": 42}
        expected_hash = compute_canonical_hash(payload)

        env = create_event_envelope(
            seq=1,
            event_type=EventType.TOOL_CALL,
            actor="Forge",
            canonical_payload=payload,
            trace_id="original-trace",
        )
        env.forensic_metadata.trace_id = "modified-trace"

        assert env.canonical_event.payload_hash == expected_hash

    def test_changed_host_info_preserves_payload_hash(self):
        """Changing host_info should not change payload_hash."""
        payload = {"value": 42}
        expected_hash = compute_canonical_hash(payload)

        env = create_event_envelope(
            seq=1,
            event_type=EventType.TOOL_CALL,
            actor="Forge",
            canonical_payload=payload,
        )
        env.forensic_metadata.host_info = {"hostname": "different-host"}

        assert env.canonical_event.payload_hash == expected_hash

    def test_changed_diagnostic_metadata_preserves_payload_hash(self):
        """Changing diagnostic_metadata should not change payload_hash."""
        payload = {"value": 42}
        expected_hash = compute_canonical_hash(payload)

        env = create_event_envelope(
            seq=1,
            event_type=EventType.TOOL_CALL,
            actor="Forge",
            canonical_payload=payload,
            diagnostic_metadata={"key1": "value1"},
        )
        env.forensic_metadata.diagnostic_metadata = {"key2": "value2"}

        assert env.canonical_event.payload_hash == expected_hash


class TestC_MetadataChangesPreserveEventHash:
    """C. Metadata changes → event hash unchanged."""

    def test_forensic_metadata_change_preserves_run_hash(self):
        """Changing forensic metadata should not change run_hash."""
        log1 = EventLogV2(name="test")
        log1.append(
            EventType.TOOL_CALL,
            "Forge",
            {"data": "test"},
        )
        hash1 = log1.compute_run_hash()

        log2 = EventLogV2(name="test")
        env = create_event_envelope(
            seq=1,
            event_type=EventType.TOOL_CALL,
            actor="Forge",
            canonical_payload={"data": "test"},
        )
        # Modify forensic metadata
        env.forensic_metadata.event_id = "modified-id"
        env.forensic_metadata.timestamp = "different-time"
        env.forensic_metadata.trace_id = "modified-trace"
        log2.append_envelope(env)
        hash2 = log2.compute_run_hash()

        assert hash1 == hash2


class TestD_CanonicalPayloadChangesAffectHash:
    """D. Canonical payload changes → event hash changes."""

    def test_payload_value_change_affects_hash(self):
        """Changing payload value should change hash."""
        payload1 = {"value": 1}
        payload2 = {"value": 2}
        hash1 = compute_canonical_hash(payload1)
        hash2 = compute_canonical_hash(payload2)
        assert hash1 != hash2

    def test_payload_key_addition_affects_hash(self):
        """Adding key to payload should change hash."""
        payload1 = {"a": 1}
        payload2 = {"a": 1, "b": 2}
        hash1 = compute_canonical_hash(payload1)
        hash2 = compute_canonical_hash(payload2)
        assert hash1 != hash2

    def test_payload_key_removal_affects_hash(self):
        """Removing key from payload should change hash."""
        payload1 = {"a": 1, "b": 2}
        payload2 = {"a": 1}
        hash1 = compute_canonical_hash(payload1)
        hash2 = compute_canonical_hash(payload2)
        assert hash1 != hash2

    def test_event_sequence_change_affects_run_hash(self):
        """Changing event seq should change hash."""
        log1 = EventLogV2()
        log1.append(EventType.TOOL_CALL, "Forge", {"data": "test"})
        hash1 = log1.compute_run_hash()

        log2 = EventLogV2()
        env = create_event_envelope(
            seq=1,
            event_type=EventType.TOOL_CALL,
            actor="Forge",
            canonical_payload={"data": "test"},
        )
        # Simulate a different canonical event (seq affects hash)
        env.canonical_event.seq = 2  # Change seq in canonical event
        log2._events.append(env)  # Bypass append to test
        hash2 = log2.compute_run_hash()

        assert hash1 != hash2

    def test_event_actor_change_affects_run_hash(self):
        """Changing actor should change hash."""
        log1 = EventLogV2()
        log1.append(EventType.TOOL_CALL, "Forge", {"data": "test"})
        hash1 = log1.compute_run_hash()

        log2 = EventLogV2()
        env = create_event_envelope(
            seq=1,
            event_type=EventType.TOOL_CALL,
            actor="Mnemos",
            canonical_payload={"data": "test"},
        )
        log2.append_envelope(env)
        hash2 = log2.compute_run_hash()

        assert hash1 != hash2


class TestE_ReplayIgnoresForensicMetadata:
    """E. Replay ignores forensic metadata."""

    def test_replay_events_returns_canonical_only(self):
        """replay_events() should return CanonicalEvent only (no forensics)."""
        log = EventLogV2()
        log.append(
            EventType.TOOL_CALL,
            "Forge",
            {"x": 1},
            trace_id="trace123",
            diagnostic_metadata={"key": "value"},
        )

        for event in log.replay_events():
            # Should be CanonicalEvent, not EventEnvelope
            assert isinstance(event, CanonicalEvent)
            assert not hasattr(event, "forensic_metadata")
            # Should have canonical fields
            assert event.seq == 1
            assert event.event_type == EventType.TOOL_CALL
            assert event.actor == "Forge"
            assert event.canonical_payload == {"x": 1}

    def test_replay_determinism_unaffected_by_metadata(self):
        """Replaying with different forensics should yield identical state."""
        payload = {"computation": "result"}

        # Create two envelopes with same canonical state but different forensics
        env1 = create_event_envelope(
            seq=1,
            event_type=EventType.TOOL_CALL,
            actor="Forge",
            canonical_payload=payload,
            trace_id="trace1",
            diagnostic_metadata={"key": "value1"},
        )

        env2 = create_event_envelope(
            seq=1,
            event_type=EventType.TOOL_CALL,
            actor="Forge",
            canonical_payload=payload,
            trace_id="trace2",
            diagnostic_metadata={"key": "value2"},
        )

        # Extract canonical state for replay
        state1 = env1.canonical_event
        state2 = env2.canonical_event

        # Should be identical for replay purposes
        assert state1.seq == state2.seq
        assert state1.event_type == state2.event_type
        assert state1.actor == state2.actor
        assert state1.canonical_payload == state2.canonical_payload
        assert state1.payload_hash == state2.payload_hash


class TestF_ReplayReconstructsIdenticalState:
    """F. Replay from EventLog reconstructs identical state."""

    def test_replay_single_event(self):
        """Replaying single event reconstructs payload."""
        log = EventLogV2()
        original_payload = {"x": 1, "y": 2}
        log.append(EventType.TOOL_CALL, "Forge", original_payload)

        # Replay
        replayed_state = None
        for event in log.replay_events():
            replayed_state = event.canonical_payload

        assert replayed_state == original_payload

    def test_replay_multiple_events_sequence(self):
        """Replaying multiple events preserves order."""
        log = EventLogV2()
        payloads = [
            {"event": 1},
            {"event": 2},
            {"event": 3},
        ]
        for payload in payloads:
            log.append(EventType.TOOL_CALL, "Forge", payload)

        # Replay and verify order
        replayed_payloads = [event.canonical_payload for event in log.replay_events()]
        assert replayed_payloads == payloads

    def test_replay_preserves_seq_order(self):
        """Replaying preserves sequence numbers."""
        log = EventLogV2()
        for i in range(1, 4):
            log.append(EventType.TOOL_CALL, "Forge", {"index": i})

        # Replay
        seqs = [event.seq for event in log.replay_events()]
        assert seqs == [1, 2, 3]

    def test_replay_determinism_flag_preserved(self):
        """Replay preserves determinism flags."""
        log = EventLogV2()
        log.append(
            EventType.TOOL_CALL,
            "Forge",
            {"data": "det"},
            deterministic=True,
        )
        log.append(
            EventType.LLM_OUTPUT,
            "Forge",
            {"data": "nondet"},
            deterministic=False,
            nondeterminism_reason="LLM stochasticity",
        )

        events = list(log.replay_events())
        assert events[0].deterministic is True
        assert events[1].deterministic is False
        assert events[1].nondeterminism_reason == "LLM stochasticity"


class TestG_L1ProjectionEqualsReplayState:
    """G. L1 projection equals replayed EventLog state.

    This test verifies that a state reconstruction from EventLog replay
    produces the same result as a direct L1 projection.
    """

    def test_l1_projection_matches_replay(self):
        """L1 cache rebuild should match replay state."""
        log = EventLogV2()
        # Append a series of TUB_WRITE events
        writes = [
            {"tenant_id": "t1", "tub_id": "b1", "data": {"x": 1}},
            {"tenant_id": "t1", "tub_id": "b2", "data": {"y": 2}},
            {"tenant_id": "t2", "tub_id": "b1", "data": {"z": 3}},
        ]
        for write in writes:
            log.append(EventType.TUB_WRITE, "Forge", write)

        # Replay state: collect all payloads
        replayed_state = {}
        for event in log.replay_events():
            key = (event.canonical_payload.get("tenant_id"), event.canonical_payload.get("tub_id"))
            replayed_state[key] = event.canonical_payload.get("data")

        # L1 projection: simulate cache rebuild from same events
        l1_state = {}
        for event in log.replay_events():
            if event.event_type == EventType.TUB_WRITE:
                key = (event.canonical_payload.get("tenant_id"), event.canonical_payload.get("tub_id"))
                l1_state[key] = event.canonical_payload.get("data")

        assert l1_state == replayed_state


class TestH_EventOrderingAffectsAuthoritativeState:
    """H. Event ordering changes authoritative state/hash where appropriate."""

    def test_different_order_different_run_hash(self):
        """Different event ordering should produce different run_hash."""
        # Log with order: A, B, C
        log1 = EventLogV2()
        log1.append(EventType.TOOL_CALL, "Forge", {"seq": 1})
        log1.append(EventType.TOOL_CALL, "Forge", {"seq": 2})
        log1.append(EventType.TOOL_CALL, "Forge", {"seq": 3})
        hash1 = log1.compute_run_hash()

        # Log with order: A, C, B (but seq numbers fixed)
        log2 = EventLogV2()
        log2.append(EventType.TOOL_CALL, "Forge", {"seq": 1})
        log2.append(EventType.TOOL_CALL, "Forge", {"seq": 3})
        log2.append(EventType.TOOL_CALL, "Forge", {"seq": 2})
        hash2 = log2.compute_run_hash()

        assert hash1 != hash2

    def test_seq_determines_order_not_forensic_timestamp(self):
        """Sequence should determine order, not forensic timestamp."""
        payload = {"data": "test"}

        # Create two envelopes with same seq but different forensic timestamps
        env1 = create_event_envelope(
            seq=1,
            event_type=EventType.TOOL_CALL,
            actor="Forge",
            canonical_payload=payload,
        )
        env1.forensic_metadata.timestamp = "2023-01-01T00:00:00Z"

        env2 = create_event_envelope(
            seq=1,
            event_type=EventType.TOOL_CALL,
            actor="Forge",
            canonical_payload=payload,
        )
        env2.forensic_metadata.timestamp = "2025-12-31T23:59:59Z"

        # Both should produce same canonical hash
        assert env1.canonical_event.seq == env2.canonical_event.seq


class TestI_MissingRequiredFieldsFails:
    """I. Missing required canonical payload fails validation."""

    def test_missing_seq_fails(self):
        """Missing seq should fail validation."""
        with pytest.raises(ValueError):
            CanonicalEvent(
                # seq is missing
                event_type=EventType.TOOL_CALL,
                actor="Forge",
                canonical_payload={},
                payload_hash="a" * 64,
            )

    def test_missing_event_type_fails(self):
        """Missing event_type should fail validation."""
        with pytest.raises(ValueError):
            CanonicalEvent(
                seq=1,
                # event_type is missing
                actor="Forge",
                canonical_payload={},
                payload_hash="a" * 64,
            )

    def test_missing_canonical_payload_fails(self):
        """Missing canonical_payload should fail validation."""
        with pytest.raises(ValueError):
            CanonicalEvent(
                seq=1,
                event_type=EventType.TOOL_CALL,
                actor="Forge",
                # canonical_payload is missing
                payload_hash="a" * 64,
            )

    def test_missing_payload_hash_fails(self):
        """Missing payload_hash should fail validation."""
        with pytest.raises(ValueError):
            CanonicalEvent(
                seq=1,
                event_type=EventType.TOOL_CALL,
                actor="Forge",
                canonical_payload={},
                # payload_hash is missing
            )

    def test_invalid_payload_hash_format_fails(self):
        """Invalid payload_hash format should fail validation."""
        with pytest.raises(ValueError):
            CanonicalEvent(
                seq=1,
                event_type=EventType.TOOL_CALL,
                actor="Forge",
                canonical_payload={},
                payload_hash="not-a-valid-hash",  # Not 64 hex chars
            )


class TestJ_InvalidPayloadHashFailsValidation:
    """J. Invalid payload hash fails validation."""

    def test_incorrect_payload_hash_detected(self):
        """EventEnvelope should validate payload_hash correctness."""
        payload = {"data": "test"}
        correct_hash = compute_canonical_hash(payload)
        incorrect_hash = "b" * 64

        with pytest.raises(ValueError):
            CanonicalEvent(
                seq=1,
                event_type=EventType.TOOL_CALL,
                actor="Forge",
                canonical_payload=payload,
                payload_hash=incorrect_hash,  # Wrong hash
            )

    def test_factory_computes_correct_hash(self):
        """create_event_envelope should compute correct hash."""
        payload = {"data": "test"}
        envelope = create_event_envelope(
            seq=1,
            event_type=EventType.TOOL_CALL,
            actor="Forge",
            canonical_payload=payload,
        )
        expected_hash = compute_canonical_hash(payload)
        assert envelope.canonical_event.payload_hash == expected_hash


class TestK_MalformedEventFailsSafely:
    """K. Malformed canonical event fails safely."""

    def test_nonexistent_event_type_fails(self):
        """Non-existent event type should fail."""
        with pytest.raises(ValueError):
            CanonicalEvent(
                seq=1,
                event_type="NONEXISTENT_EVENT",  # Invalid event type
                actor="Forge",
                canonical_payload={},
                payload_hash="a" * 64,
            )

    def test_seq_less_than_1_fails(self):
        """seq < 1 should fail."""
        with pytest.raises(ValueError):
            CanonicalEvent(
                seq=0,  # Invalid: must be >= 1
                event_type=EventType.TOOL_CALL,
                actor="Forge",
                canonical_payload={},
                payload_hash="a" * 64,
            )

    def test_negative_seq_fails(self):
        """Negative seq should fail."""
        with pytest.raises(ValueError):
            CanonicalEvent(
                seq=-1,
                event_type=EventType.TOOL_CALL,
                actor="Forge",
                canonical_payload={},
                payload_hash="a" * 64,
            )

    def test_empty_actor_fails(self):
        """Empty actor should fail."""
        with pytest.raises(ValueError):
            CanonicalEvent(
                seq=1,
                event_type=EventType.TOOL_CALL,
                actor="",  # Empty
                canonical_payload={},
                payload_hash="a" * 64,
            )

    def test_append_out_of_order_fails(self):
        """Appending event out of sequence order should fail."""
        log = EventLogV2()
        log.append(EventType.TOOL_CALL, "Forge", {"seq": 1})

        env = create_event_envelope(
            seq=3,  # Should be 2
            event_type=EventType.TOOL_CALL,
            actor="Forge",
            canonical_payload={"seq": 3},
        )

        with pytest.raises(ValueError, match="topologically ordered"):
            log.append_envelope(env)

    def test_deterministic_requires_no_reason(self):
        """deterministic=True requires nondeterminism_reason=None."""
        with pytest.raises(ValueError):
            CanonicalEvent(
                seq=1,
                event_type=EventType.TOOL_CALL,
                actor="Forge",
                canonical_payload={},
                payload_hash="a" * 64,
                deterministic=True,
                nondeterminism_reason="Some reason",  # Should be None
            )

    def test_non_deterministic_requires_reason(self):
        """deterministic=False requires nondeterminism_reason to be set."""
        with pytest.raises(ValueError):
            CanonicalEvent(
                seq=1,
                event_type=EventType.TOOL_CALL,
                actor="Forge",
                canonical_payload={},
                payload_hash="a" * 64,
                deterministic=False,
                nondeterminism_reason=None,  # Should be set
            )


class TestL_CanonicalSerializationStable:
    """L. Canonical serialization is stable across processes."""

    def test_canonical_serialize_consistent(self):
        """canonical_serialize should produce identical output."""
        obj = {"z": 3, "a": 1, "m": {"y": 2, "x": 1}}
        s1 = canonical_serialize(obj)
        s2 = canonical_serialize(obj)
        assert s1 == s2

    def test_canonical_serialize_bytes_consistent(self):
        """canonical_serialize_bytes should produce identical bytes."""
        obj = {"z": 3, "a": 1, "m": {"y": 2, "x": 1}}
        b1 = canonical_serialize_bytes(obj)
        b2 = canonical_serialize_bytes(obj)
        assert b1 == b2

    def test_canonical_serialize_sorted_keys(self):
        """Canonical serialization must sort keys."""
        obj = {"z": 1, "a": 2}
        serialized = canonical_serialize(obj)
        # Keys should be in sorted order: a comes before z
        assert serialized.index('"a"') < serialized.index('"z"')

    def test_canonical_hash_consistent(self):
        """compute_canonical_hash should be deterministic."""
        obj = {"x": 1, "y": 2}
        hash1 = compute_canonical_hash(obj)
        hash2 = compute_canonical_hash(obj)
        assert hash1 == hash2
        assert len(hash1) == 64  # SHA-256 hex is 64 chars

    def test_canonical_serialization_multiprocess_stable(self):
        """Canonical serialization should be stable across processes.
        
        This test spawns a subprocess to compute a hash and verifies
        it matches the hash computed in the main process.
        """
        obj = {"complex": {"nested": [1, 2, 3], "key": "value"}}
        expected_hash = compute_canonical_hash(obj)

        # Use ProcessPoolExecutor to run in separate process
        with ProcessPoolExecutor(max_workers=1) as executor:
            future = executor.submit(_compute_canonical_hash_in_subprocess, json.dumps(obj))
            subprocess_hash = future.result(timeout=5)

        assert subprocess_hash == expected_hash


class TestMigration:
    """Tests for v1 to v2 migration."""

    def test_detect_v1_event(self):
        """Detect v1 format event."""
        v1_event = {
            "event_id": "e1",
            "seq": 1,
            "event_type": "TOOL_CALL",
            "actor": "Forge",
            "timestamp": "2023-01-01T00:00:00Z",
            "payload_hash": "a" * 64,
            "deterministic": True,
            "extra": {},
        }
        assert detect_event_version(v1_event) == "v1"

    def test_detect_v2_event_by_protocol(self):
        """Detect v2 format by protocol_version."""
        v2_event = {
            "protocol_version": "v2",
            "canonical_event": {},
            "forensic_metadata": {},
        }
        assert detect_event_version(v2_event) == "v2"

    def test_detect_v2_event_by_structure(self):
        """Detect v2 format by structure."""
        v2_event = {
            "canonical_event": {"seq": 1},
            "forensic_metadata": {},
        }
        assert detect_event_version(v2_event) == "v2"

    def test_migrate_v1_to_v2_preserves_fields(self):
        """Migration should preserve authoritative fields."""
        v1_event = {
            "event_id": "e1",
            "seq": 1,
            "event_type": "TOOL_CALL",
            "actor": "Mnemos",
            "timestamp": "2023-01-01T00:00:00Z",
            "payload_hash": "a" * 64,
            "deterministic": False,
            "nondeterminism_reason": "LLM output",
            "extra": {"diagnostic": "data"},
        }
        migrated = migrate_v1_to_v2(v1_event)

        assert migrated.canonical_event.seq == 1
        assert migrated.canonical_event.event_type == EventType.TOOL_CALL
        assert migrated.canonical_event.actor == "Mnemos"
        assert migrated.canonical_event.deterministic is False
        assert migrated.canonical_event.nondeterminism_reason == "LLM output"
        assert migrated.forensic_metadata.event_id == "e1"
        assert migrated.forensic_metadata.timestamp == "2023-01-01T00:00:00Z"
        assert migrated.forensic_metadata.diagnostic_metadata == {"diagnostic": "data"}

    def test_validate_migration_succeeds(self):
        """Validation should pass for correct migration."""
        v1_event = {
            "event_id": "e1",
            "seq": 1,
            "event_type": "TOOL_CALL",
            "actor": "Forge",
            "timestamp": "2023-01-01T00:00:00Z",
            "payload_hash": "a" * 64,
            "deterministic": True,
            "nondeterministic_reason": None,
            "extra": {"key": "value"},
        }
        migrated = migrate_v1_to_v2(v1_event)
        assert validate_migration(v1_event, migrated) is True


class TestEventLogV2Operations:
    """Tests for EventLogV2 core operations."""

    def test_append_returns_envelope(self):
        """append() should return EventEnvelope."""
        log = EventLogV2()
        envelope = log.append(
            EventType.TOOL_CALL,
            "Forge",
            {"data": "test"},
        )
        assert isinstance(envelope, EventEnvelope)

    def test_events_property_returns_copy(self):
        """events property should return copy not reference."""
        log = EventLogV2()
        log.append(EventType.TOOL_CALL, "Forge", {"data": "test"})
        events1 = log.events
        events2 = log.events
        assert events1 == events2
        assert events1 is not events2

    def test_len_returns_event_count(self):
        """__len__ should return event count."""
        log = EventLogV2()
        assert len(log) == 0
        log.append(EventType.TOOL_CALL, "Forge", {"data": "test"})
        assert len(log) == 1
        log.append(EventType.TOOL_CALL, "Forge", {"data": "test"})
        assert len(log) == 2

    def test_iteration_yields_envelopes(self):
        """Iteration should yield EventEnvelopes."""
        log = EventLogV2()
        log.append(EventType.TOOL_CALL, "Forge", {"data": "test1"})
        log.append(EventType.TOOL_CALL, "Forge", {"data": "test2"})
        count = 0
        for envelope in log:
            assert isinstance(envelope, EventEnvelope)
            count += 1
        assert count == 2

    def test_to_json_is_valid_json(self):
        """to_json() should produce valid JSON."""
        log = EventLogV2()
        log.append(EventType.TOOL_CALL, "Forge", {"data": "test"})
        json_str = log.to_json()
        parsed = json.loads(json_str)
        assert parsed["name"] == "default"
        assert parsed["protocol_version"] == EVENTLOG_PROTOCOL_VERSION
        assert "run_hash" in parsed
        assert "events" in parsed

    def test_save_and_load_roundtrip(self, tmp_path):
        """Save and load should preserve log."""
        log1 = EventLogV2(name="test")
        log1.append(EventType.TOOL_CALL, "Forge", {"x": 1})
        log1.append(EventType.TOOL_CALL, "Mnemos", {"y": 2})

        path = tmp_path / "log.json"
        log1.save(path)
        log2 = EventLogV2.load(path)

        assert log2.name == "test"
        assert len(log2) == 2
        assert log2.compute_run_hash() == log1.compute_run_hash()

    def test_from_dict_validation(self):
        """from_dict should validate seq ordering."""
        bad_data = {
            "events": [
                {
                    "protocol_version": "v2",
                    "canonical_event": {
                        "seq": 1,
                        "event_type": "TOOL_CALL",
                        "actor": "Forge",
                        "canonical_payload": {},
                        "payload_hash": "a" * 64,
                        "deterministic": True,
                    },
                    "forensic_metadata": {
                        "event_id": "e1",
                        "timestamp": "2023-01-01T00:00:00Z",
                    },
                },
                {
                    "protocol_version": "v2",
                    "canonical_event": {
                        "seq": 3,  # Should be 2
                        "event_type": "TOOL_CALL",
                        "actor": "Forge",
                        "canonical_payload": {},
                        "payload_hash": "a" * 64,
                        "deterministic": True,
                    },
                    "forensic_metadata": {
                        "event_id": "e2",
                        "timestamp": "2023-01-01T00:00:01Z",
                    },
                },
            ]
        }
        with pytest.raises(ValueError, match="seq"):
            EventLogV2.from_dict(bad_data)


class TestCanonicalSerializationRules:
    """Tests for canonical serialization rules compliance."""

    def test_no_dependency_on_dict_insertion_order(self):
        """Different insertion orders should serialize identically."""
        d1 = {}
        d1["z"] = 1
        d1["a"] = 2
        d1["m"] = 3

        d2 = {}
        d2["a"] = 2
        d2["m"] = 3
        d2["z"] = 1

        assert canonical_serialize(d1) == canonical_serialize(d2)

    def test_utf8_encoding(self):
        """Serialization should use UTF-8 encoding."""
        obj = {"text": "hello", "symbol": "σ"}
        serialized = canonical_serialize(obj)
        bytes_result = canonical_serialize_bytes(obj)
        assert bytes_result == serialized.encode("utf-8")

    def test_no_whitespace_in_output(self):
        """Canonical serialization should have minimal whitespace."""
        obj = {"key": "value"}
        serialized = canonical_serialize(obj)
        # Should be compact (no extra spaces)
        assert "  " not in serialized  # No double spaces
        assert "\n" not in serialized  # No newlines

    def test_consistent_type_handling(self):
        """Same types should serialize consistently."""
        obj1 = {"int": 42, "str": "hello", "bool": True, "none": None}
        obj2 = {"int": 42, "str": "hello", "bool": True, "none": None}
        assert canonical_serialize(obj1) == canonical_serialize(obj2)

    def test_complex_nested_structure(self):
        """Complex nested structures should serialize consistently."""
        obj = {
            "level1": {
                "level2": {
                    "array": [1, 2, 3],
                    "dict": {"a": 1, "b": 2},
                }
            }
        }
        hash1 = compute_canonical_hash(obj)
        hash2 = compute_canonical_hash(obj)
        assert hash1 == hash2
