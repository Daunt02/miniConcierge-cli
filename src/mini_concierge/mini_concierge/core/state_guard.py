"""State Transition Guard enforcing allowed transitions in the runtime lifecycle."""
from __future__ import annotations
from enum import Enum
from typing import Dict, Set

class State(Enum):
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

class ExecutionStateGuard:
    """Explicit guard for state transition policies on the execution engine."""
    
    ALLOWED_TRANSITIONS: Dict[State, Set[State]] = {
        State.IntentReceived: {State.CompilingDAG, State.Terminated},
        State.CompilingDAG: {State.DAGCompiled, State.Terminated},
        State.DAGCompiled: {State.ExecutionStarted, State.Terminated},
        State.ExecutionStarted: {State.NodeExecuting, State.Terminated},
        State.NodeExecuting: {State.NodeCompleted, State.NodeFailed, State.Terminated},
        State.NodeCompleted: {State.NodeExecuting, State.VerificationRunning, State.Terminated},
        State.NodeFailed: {State.Terminated},
        State.VerificationRunning: {State.Completed, State.Terminated},
        State.Completed: set(),
        State.Terminated: set()
    }

    def __init__(self, initial_state: State = State.IntentReceived):
        self.current_state = initial_state

    def transition_to(self, new_state: State) -> None:
        """Verify and perform transition, raising exception on invalid flow."""
        allowed = self.ALLOWED_TRANSITIONS.get(self.current_state, set())
        if new_state not in allowed:
            raise InvalidStateTransitionException(
                f"Illegal state transition from {self.current_state.value} to {new_state.value}"
            )
        self.current_state = new_state

class InvalidStateTransitionException(Exception):
    """Raised when an invalid state transition is attempted."""
    pass
