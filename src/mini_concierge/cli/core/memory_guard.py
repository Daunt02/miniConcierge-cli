"""
Memory Write Guard & Execution State Machine Enforcement Layer
Enforces Invariant I4 (Memory Write Barrier) and PII/Deduplication protections
per SYSTEM_CONTRACT.md Sections 6, 17, 19.
"""

import re
from enum import Enum
from typing import Dict, List, Set

from miniHDC.engine import HDCMemory, Hypervector

# SGI-002 assurance label: EXPERIMENTAL. This guard has live callers
# (lifecycle.py, orchestrator.py) but no independent verification record;
# consumers must not treat its state machine as a proven enforcement
# boundary until labeled PRODUCTION by a verification slice.
ASSURANCE_LABEL = "EXPERIMENTAL"


class ExecutionState(str, Enum):
    IntentReceived = "IntentReceived"
    CompilingDAG = "CompilingDAG"
    DAGCompiled = "DAGCompiled"
    ExecutionStarted = "ExecutionStarted"
    NodeExecuting = "NodeExecuting"
    NodeCompleted = "NodeCompleted"
    NodeFailed = "NodeFailed"
    VerificationRunning = "VerificationRunning"
    Completed = "Completed"
    Terminated = "Terminated"


# Allowed state transitions per SYSTEM_CONTRACT.md Section 1.1
ALLOWED_TRANSITIONS: Dict[ExecutionState, Set[ExecutionState]] = {
    ExecutionState.IntentReceived: {ExecutionState.CompilingDAG, ExecutionState.Terminated},
    ExecutionState.CompilingDAG: {ExecutionState.DAGCompiled, ExecutionState.Terminated},
    ExecutionState.DAGCompiled: {ExecutionState.ExecutionStarted, ExecutionState.Terminated},
    ExecutionState.ExecutionStarted: {ExecutionState.NodeExecuting, ExecutionState.Terminated},
    ExecutionState.NodeExecuting: {ExecutionState.NodeCompleted, ExecutionState.NodeFailed, ExecutionState.Terminated},
    ExecutionState.NodeCompleted: {ExecutionState.NodeExecuting, ExecutionState.VerificationRunning, ExecutionState.Terminated},
    ExecutionState.NodeFailed: {ExecutionState.VerificationRunning, ExecutionState.Terminated},
    ExecutionState.VerificationRunning: {ExecutionState.Completed, ExecutionState.Terminated},
    ExecutionState.Completed: set(),
    ExecutionState.Terminated: set(),
}


class ExecutionStateGuard:
    """
    Enforces forward-moving state machine transitions.
    Recursion or illegal state backtracking is strictly prohibited.
    """

    def __init__(self, initial_state: ExecutionState = ExecutionState.IntentReceived):
        self.current_state = initial_state
        self.history: List[ExecutionState] = [initial_state]

    def transition_to(self, target_state: ExecutionState) -> ExecutionState:
        allowed = ALLOWED_TRANSITIONS.get(self.current_state, set())
        if target_state not in allowed:
            raise InvalidStateTransitionError(
                f"Illegal state transition from '{self.current_state.value}' to '{target_state.value}'. "
                f"Allowed transitions: {[s.value for s in allowed]}"
            )
        self.current_state = target_state
        self.history.append(target_state)
        return self.current_state


class InvalidStateTransitionError(PermissionError):
    """Raised when an illegal execution state machine transition is attempted."""
    pass


class MemoryBarrierViolationError(PermissionError):
    """Raised when a memory write is attempted outside allowed execution phases (Invariant I4)."""
    pass


class MemoryWriteGuard:
    """
    Enforces Invariant I4 (Memory Write Barrier) and PII/Deduplication protections.
    """

    PII_PATTERNS = {
        "SSN": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
        "Email": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b"),
        "CreditCard": re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
        "SecretKey": re.compile(r"(?i)(api[_-]?key|secret[_-]?key|password|bearer\s+[A-Za-z0-9._~+/-]+=*)"),
    }

    @staticmethod
    def assert_write_allowed(state: ExecutionState) -> None:
        """
        Invariant I4 — Memory Write Barrier:
        Memory writes are ONLY allowed if ExecutionState == NodeCompleted or VerificationRunning or Completed.
        Any write attempt during IntentReceived, CompilingDAG, DAGCompiled, NodeExecuting is rejected.
        """
        allowed_write_states = {
            ExecutionState.ExecutionStarted,
            ExecutionState.NodeExecuting,
            ExecutionState.NodeCompleted,
            ExecutionState.VerificationRunning,
            ExecutionState.Completed
        }
        if state not in allowed_write_states:
            raise MemoryBarrierViolationError(
                f"Invariant I4 Violation: Memory writes are prohibited during phase '{state.value}'. "
                f"Writes are strictly reserved for Execution, Verification, or Post-processing phases."
            )

    @classmethod
    def scan_pii(cls, text: str) -> List[str]:
        """
        Scans input string for sensitive PII/secrets.
        Returns list of detected PII type labels.
        """
        detected = []
        for pii_type, pattern in cls.PII_PATTERNS.items():
            if pattern.search(text):
                detected.append(pii_type)
        return detected

    @staticmethod
    def is_duplicate(vector: Hypervector, memory: HDCMemory, threshold: float = 0.95) -> bool:
        """
        Deduplication Check: Returns True if cosine similarity > threshold (0.95) to an existing record.
        """
        matches = memory.query(vector, k=1, threshold=threshold)
        return len(matches) > 0
