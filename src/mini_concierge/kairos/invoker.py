"""Reflex invocation interface: the ReflexInvoker protocol + test double.

The routing layer constructs the Reflex Prompt bundle and invokes
the reflex model through this protocol (MINIHDC-HARDEN-001 slice
011, determination D-011-5). The generative miniSLM does not exist
in the public tree (miniSLM/ was deleted by the G4 publish; the
surviving slm_adapter surface is an encoder/associative-memory
surface, not a reflex generator), so this slice ships the protocol
and ONE implementation: ``DeterministicTestInvoker``, a labeled test
double with scripted outcomes and configurable latency. Building a
generative miniSLM, recreating miniSLM/, wiring slm_adapter.py as
the invoker, and triggering the macro-orchestrator on action 5 are
out of scope for this slice (011 proposal §7).
"""

import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Callable, Optional, Protocol, Union

from .reflex import ReflexBundle


@dataclass(frozen=True)
class ReflexOutcome:
    """The result of one reflex invocation.

    ``action`` is the reflex action token (0-5, bundle pack) when the
    invoker yielded one in time, else None. ``yielded`` is True only
    when the action arrived inside both the invoker's policy timeout
    (Pi, 12 ms) and the loop's hard deadline (T0 + 20 ms) —
    whichever binds first ends the invocation (011 proposal §5).
    """

    action: Optional[int]
    yielded: bool
    elapsed_ms: float


class ReflexInvoker(Protocol):
    """The reflex-model invocation contract.

    Implementations receive the bundle and the loop's hard deadline
    (``deadline_ns``, a ``time.perf_counter_ns`` timestamp) and must
    return a ReflexOutcome. An implementation must not report
    ``yielded=True`` for an action produced after the earlier of its
    policy timeout (bundle Pi) and ``deadline_ns``; the loop
    independently re-checks the deadline and treats a late yield as
    not yielded (never a late reflex).
    """

    def invoke(self, bundle: ReflexBundle, deadline_ns: int) -> ReflexOutcome:
        ...


class DeterministicTestInvoker:
    """TEST DOUBLE — a scripted stand-in for the reflex model.

    This is NOT miniSLM. It does not evaluate the bundle's decision
    rules as a model would; it returns scripted action tokens after
    a configurable latency, so tests can exercise the loop's budget,
    fallback, and macro-handoff paths deterministically — including
    latencies past the deadline, which yield nothing.

    ``actions`` is one action token (used for every call), a
    sequence of tokens (consumed in order; the last repeats), or a
    callable taking the bundle and returning a token. ``latency_ms``
    is a fixed latency, a per-call sequence (last repeats), or a
    callable taking the bundle. Latency is real (the invoker sleeps,
    capped at the deadline), so timing behavior is honest.
    """

    def __init__(
        self,
        actions: Union[int, Sequence[int], Callable[[ReflexBundle], int]] = 1,
        latency_ms: Union[float, Sequence[float], Callable[[ReflexBundle], float]] = 1.0,
    ):
        self._actions = actions
        self._latency_ms = latency_ms
        self._call_index = 0
        self.calls: list[ReflexBundle] = []

    def _next_action(self, bundle: ReflexBundle) -> int:
        if callable(self._actions):
            action = self._actions(bundle)
        elif isinstance(self._actions, int):
            action = self._actions
        else:
            seq = list(self._actions)
            if not seq:
                raise ValueError("DeterministicTestInvoker: empty action script")
            action = seq[min(self._call_index, len(seq) - 1)]
        if not isinstance(action, int) or isinstance(action, bool) or not 0 <= action <= 5:
            raise ValueError(
                f"DeterministicTestInvoker: scripted action must be an int "
                f"in 0..5, got {action!r}"
            )
        return action

    def _next_latency_ms(self, bundle: ReflexBundle) -> float:
        if callable(self._latency_ms):
            latency = float(self._latency_ms(bundle))
        elif isinstance(self._latency_ms, (int, float)):
            latency = float(self._latency_ms)
        else:
            seq = [float(x) for x in self._latency_ms]
            if not seq:
                raise ValueError("DeterministicTestInvoker: empty latency script")
            latency = seq[min(self._call_index, len(seq) - 1)]
        if latency < 0:
            raise ValueError(
                f"DeterministicTestInvoker: latency must be >= 0, got {latency!r}"
            )
        return latency

    def invoke(self, bundle: ReflexBundle, deadline_ns: int) -> ReflexOutcome:
        started_ns = time.perf_counter_ns()
        self.calls.append(bundle)
        action = self._next_action(bundle)
        latency_ms = self._next_latency_ms(bundle)
        self._call_index += 1

        policy_timeout_ms = float(bundle.pi.get("timeout_ms", 12))
        # Sleep the scripted latency, but never past the hard deadline:
        # a real invoker aborted at the deadline stops there.
        remaining_ms = max(0.0, (deadline_ns - time.perf_counter_ns()) / 1e6)
        time.sleep(min(latency_ms, remaining_ms) / 1000.0)

        elapsed_ms = (time.perf_counter_ns() - started_ns) / 1e6
        yielded = (
            latency_ms <= policy_timeout_ms
            and time.perf_counter_ns() <= deadline_ns
        )
        return ReflexOutcome(
            action=action if yielded else None,
            yielded=yielded,
            elapsed_ms=elapsed_ms,
        )
