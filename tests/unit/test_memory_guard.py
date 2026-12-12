import pytest

from mini_concierge.cli.core.memory_guard import (
    ExecutionState,
    ExecutionStateGuard,
    InvalidStateTransitionError,
    MemoryBarrierViolationError,
    MemoryWriteGuard,
)
from miniHDC.engine import HDCMemory, Hypervector


def test_state_guard_valid_transitions():
    guard = ExecutionStateGuard()
    assert guard.current_state == ExecutionState.IntentReceived

    assert guard.transition_to(ExecutionState.CompilingDAG) == ExecutionState.CompilingDAG
    assert guard.transition_to(ExecutionState.DAGCompiled) == ExecutionState.DAGCompiled
    assert guard.transition_to(ExecutionState.ExecutionStarted) == ExecutionState.ExecutionStarted
    assert guard.transition_to(ExecutionState.NodeExecuting) == ExecutionState.NodeExecuting
    assert guard.transition_to(ExecutionState.NodeCompleted) == ExecutionState.NodeCompleted
    assert guard.transition_to(ExecutionState.VerificationRunning) == ExecutionState.VerificationRunning
    assert guard.transition_to(ExecutionState.Completed) == ExecutionState.Completed


def test_state_guard_invalid_transition():
    guard = ExecutionStateGuard()
    # Cannot jump directly from IntentReceived to NodeCompleted
    with pytest.raises(InvalidStateTransitionError):
        guard.transition_to(ExecutionState.NodeCompleted)


def test_memory_barrier_invariant_i4():
    # Writes blocked during planning / compiling phases
    with pytest.raises(MemoryBarrierViolationError):
        MemoryWriteGuard.assert_write_allowed(ExecutionState.IntentReceived)

    with pytest.raises(MemoryBarrierViolationError):
        MemoryWriteGuard.assert_write_allowed(ExecutionState.CompilingDAG)

    with pytest.raises(MemoryBarrierViolationError):
        MemoryWriteGuard.assert_write_allowed(ExecutionState.DAGCompiled)

    # Writes allowed during ExecutionStarted, NodeExecuting, NodeCompleted, VerificationRunning, Completed
    MemoryWriteGuard.assert_write_allowed(ExecutionState.ExecutionStarted)
    MemoryWriteGuard.assert_write_allowed(ExecutionState.NodeExecuting)
    MemoryWriteGuard.assert_write_allowed(ExecutionState.NodeCompleted)
    MemoryWriteGuard.assert_write_allowed(ExecutionState.VerificationRunning)
    MemoryWriteGuard.assert_write_allowed(ExecutionState.Completed)


def test_pii_scanner():
    clean_text = "This is a standard prompt with no PII."
    assert MemoryWriteGuard.scan_pii(clean_text) == []

    pii_text = "Contact user at john.doe@example.com with SSN 123-45-6789"
    detected = MemoryWriteGuard.scan_pii(pii_text)
    assert "SSN" in detected
    assert "Email" in detected


def test_deduplication():
    mem = HDCMemory(dimension=1024)
    v1 = Hypervector.random(dimension=1024, seed=42)
    mem.insert("existing-1", v1)

    v_dup = Hypervector.random(dimension=1024, seed=42) # Identical vector
    v_diff = Hypervector.random(dimension=1024, seed=99) # Different vector

    assert MemoryWriteGuard.is_duplicate(v_dup, mem, threshold=0.95) is True
    assert MemoryWriteGuard.is_duplicate(v_diff, mem, threshold=0.95) is False
