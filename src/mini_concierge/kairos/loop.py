"""The 20 ms reflex loop driver (KairosBus tick loop, library form).

Frame-driven ticks implementing the whitepaper §3.2 enforcement
shape (Tick() at T0; kappa computed; if the compound trigger fires,
the reflex model is invoked; if by T0 + 20 ms nothing has yielded,
abort to Silence or a pre-cached Backchannel). Budget enforcement
is by measurement: a decision (or decision + invocation) completing
after T0 + 20 ms yields the fallback outcome, never a late reflex
(011 proposal I5, T-C-9/T-C-10).

Pacing: ``pace=False`` by default (tests and regression runs are
unpaced); ``pace=True`` sleeps to the 20 ms cadence for live use. A
busy SpinWait is not implemented — Python has no SpinWait and the
whitepaper's pseudocode is C#-shaped; the pacing is stated plainly
rather than imitated. No daemon, no CLI command: the loop is a
library (D-011-7).
"""

import json
import logging
import time
import uuid
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from miniHDC.engine import Hypervector

from . import kappa as kappa_mod
from .evidence import (
    EvidenceRecord,
    EvidenceSink,
    JsonlEvidenceSink,
)
from .invoker import ReflexInvoker, ReflexOutcome
from .reflex import (
    Outcome,
    ReflexConfig,
    build_reflex_bundle,
    evaluate_decision,
)
from .telemetry import (
    InvalidFrameError,
    TelemetryFeeder,
    TelemetryFrame,
    _Unset,
    validate_frame,
)

logger = logging.getLogger("mini_concierge.kairos")

#: The loop budget: 20 ms (whitepaper :165-169). Configurable per
#: loop for testing; the evidence record carries the budget in force.
DEFAULT_BUDGET_MS = 20.0

#: Stop reasons reported in RunSummary.
STOP_FEEDER_EXHAUSTED = "feeder-exhausted"
STOP_MAX_TICKS = "max-ticks"
STOP_MACRO_HANDOFF = "macro-handoff"
STOP_STOPPED = "stopped"


@dataclass
class RunSummary:
    """The result of one loop run."""

    run_id: str
    ticks: int
    outcomes: Counter[str]
    stopped_reason: str
    decision_cost: dict[str, float]
    full_tick_cost: dict[str, float]
    evidence_write_cost: dict[str, float]
    records: list[EvidenceRecord] = field(default_factory=list)


def _stats(samples_ms: list[float]) -> dict[str, float]:
    if not samples_ms:
        return {"mean_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0, "n": 0}
    ordered = sorted(samples_ms)
    n = len(ordered)
    import math

    p95 = ordered[min(n - 1, int(math.ceil(0.95 * n)) - 1)]
    return {
        "mean_ms": sum(ordered) / n,
        "p95_ms": p95,
        "max_ms": ordered[-1],
        "n": n,
    }


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ReflexLoop:
    """The KairosBus reflex loop: evaluate, invoke, emit, record.

    Construction resolves the configuration once (ReflexConfig),
    logs every effective value with its source (contract §4.2,
    T-C-7), and requires a non-empty topic (Relevance is undefined
    without one — a configuration-class error, raised loudly here,
    not a per-frame invalidity). ``cached_backchannel`` is the
    pre-cached Backchannel emitted on an invoker timeout when the
    trigger fired; unset, the fallback is Silence (§11.6 settled:
    content not presumed).
    """

    def __init__(
        self,
        config: Optional[ReflexConfig] = None,
        *,
        topic_tokens: Sequence[str],
        sink: Optional[EvidenceSink] = None,
        budget_ms: float = DEFAULT_BUDGET_MS,
        pace: bool = False,
        cached_backchannel: Optional[str] = None,
        clock: Callable[[], datetime] = _utc_now,
        on_outcome: Optional[Callable[[EvidenceRecord], None]] = None,
    ):
        self.config = config if config is not None else ReflexConfig()
        if budget_ms <= 0:
            raise ValueError(f"budget_ms must be > 0, got {budget_ms!r}")
        self.budget_ms = float(budget_ms)
        self.pace = pace
        self.cached_backchannel = cached_backchannel
        self._clock = clock
        self._on_outcome = on_outcome
        if sink is None:
            sink = JsonlEvidenceSink(Path.cwd() / "kairos-reflex-evidence.jsonl")
        self.sink = sink
        self._stop_requested = False
        self._last_write_ms = 0.0
        self._topic_tokens: list[str] = []
        self._topic_vector: Hypervector
        self.set_topic(topic_tokens)
        logger.info(
            "kairos reflex loop constructed: %s; budget_ms=%s; pace=%s; "
            "cached_backchannel=%s",
            self.config.describe(),
            self.budget_ms,
            self.pace,
            "configured" if cached_backchannel is not None else "none (Silence)",
        )

    def set_topic(self, topic_tokens: Sequence[str]) -> None:
        """Set the topic in force (loop state; callable between ticks)."""
        tokens = list(topic_tokens)
        if not tokens:
            raise ValueError(
                "topic_tokens must be non-empty: Relevance is undefined "
                "without a topic"
            )
        self._topic_tokens = tokens
        self._topic_vector = kappa_mod.superposition(tokens)

    @property
    def topic_tokens(self) -> list[str]:
        return list(self._topic_tokens)

    def stop(self) -> None:
        """Request the loop to stop after the current tick."""
        self._stop_requested = True

    def run(
        self,
        feeder: TelemetryFeeder,
        invoker: ReflexInvoker,
        max_ticks: Optional[int] = None,
        run_id: Optional[str] = None,
    ) -> RunSummary:
        """Run ticks until the feeder ends, max_ticks, MACRO_HANDOFF,
        or stop(). Returns a RunSummary with per-tick evidence records
        and measured costs (decision, full tick, evidence write)."""
        run_id = run_id or uuid.uuid4().hex
        self._stop_requested = False
        records: list[EvidenceRecord] = []
        outcomes: Counter[str] = Counter()
        decision_times: list[float] = []
        tick_times: list[float] = []
        write_times: list[float] = []
        tracked_v_prev: Optional[float] = None
        stopped_reason = STOP_FEEDER_EXHAUSTED
        tick = 0

        for item in feeder.frames():
            if max_ticks is not None and tick >= max_ticks:
                stopped_reason = STOP_MAX_TICKS
                break
            if self._stop_requested:
                stopped_reason = STOP_STOPPED
                break

            record, tracked_v_prev = self._tick(
                item=item,
                invoker=invoker,
                run_id=run_id,
                tick=tick,
                tracked_v_prev=tracked_v_prev,
            )
            records.append(record)
            outcomes[record.outcome] += 1
            decision_times.append(record.decision_elapsed_ms)
            tick_times.append(record.elapsed_ms)
            write_times.append(self._last_write_ms)
            tick += 1

            if record.outcome == Outcome.MACRO_HANDOFF.value:
                stopped_reason = STOP_MACRO_HANDOFF
                break
            if self.pace:
                self._pace_to_cadence(record)

        return RunSummary(
            run_id=run_id,
            ticks=tick,
            outcomes=outcomes,
            stopped_reason=stopped_reason,
            decision_cost=_stats(decision_times),
            full_tick_cost=_stats(tick_times),
            evidence_write_cost=_stats(write_times),
            records=records,
        )

    # -- one tick --------------------------------------------------------

    def _tick(
        self,
        item: object,
        invoker: ReflexInvoker,
        run_id: str,
        tick: int,
        tracked_v_prev: Optional[float],
    ) -> tuple[EvidenceRecord, Optional[float]]:
        t0_ns = time.perf_counter_ns()
        event_time = self._clock().isoformat()
        budget_ns = int(self.budget_ms * 1e6)
        deadline_ns = t0_ns + budget_ns
        config = self.config

        frame, raw_frame, invalid_reason = self._normalize(item)
        if frame is not None and invalid_reason is None:
            invalid_reason = validate_frame(frame)

        if invalid_reason is not None or frame is None:
            elapsed_ms = (time.perf_counter_ns() - t0_ns) / 1e6
            record = EvidenceRecord(
                run_id=run_id,
                tick=tick,
                event_time=event_time,
                outcome=Outcome.INVALID_FRAME.value,
                kappa=None,
                threshold=config.kappa_threshold.value,
                threshold_source=config.kappa_threshold.source,
                velocity_drop_fraction=config.velocity_drop_fraction.value,
                velocity_floor=config.velocity_floor.value,
                stress_min=config.stress_min.value,
                gate_ok=None,
                velocity_ok=None,
                stress_ok=None,
                v_t=frame.v_t if frame is not None else None,
                v_prev=(
                    None
                    if frame is None or isinstance(frame.v_prev, _Unset)
                    else frame.v_prev
                ),
                stress=frame.stress if frame is not None else None,
                activity=frame.activity if frame is not None else None,
                tokens=list(frame.tokens) if frame is not None else [],
                topic_tokens=list(self._topic_tokens),
                invoker_action=None,
                invoker_yielded=None,
                invoker_elapsed_ms=None,
                elapsed_ms=elapsed_ms,
                decision_elapsed_ms=elapsed_ms,
                budget_ms=self.budget_ms,
                fallback=False,
                reason=f"invalid frame: {invalid_reason}",
                scenario_id=frame.scenario_id if frame is not None else None,
                frame_index=frame.frame_index if frame is not None else None,
                frame_vector=[],
                raw_frame=raw_frame,
            )
            self._emit_and_record(record)
            # An invalid frame does not advance the tracked velocity:
            # its v is not a trustworthy telemetry value.
            return record, tracked_v_prev

        # Topic adoption: a frame carrying topic tokens sets the
        # topic in force for its tick (recorded in evidence).
        if frame.topic_tokens is not None and list(frame.topic_tokens) != self._topic_tokens:
            self.set_topic(frame.topic_tokens)

        # Resolve v_prev: frame-provided wins; else the tracked value.
        if isinstance(frame.v_prev, _Unset):
            v_prev = tracked_v_prev
        else:
            v_prev = frame.v_prev

        decision = evaluate_decision(frame, v_prev, self._topic_vector, config)
        decision_elapsed_ms = (time.perf_counter_ns() - t0_ns) / 1e6

        invoker_outcome: Optional[ReflexOutcome] = None
        fallback = False
        if decision_elapsed_ms > self.budget_ms and decision.fired:
            # The trigger fired but the decision completed late: the
            # reflex is suppressed by timing (fallback, §5).
            outcome = self._fallback_outcome(decision.fired)
            fallback = True
            reason = (
                f"decision over budget ({decision_elapsed_ms:.3f} ms > "
                f"{self.budget_ms} ms); fallback, never a late reflex"
            )
        elif decision_elapsed_ms > self.budget_ms:
            # A late non-firing decision yields Silence (§5: the
            # backchannel clause conditions on the trigger firing;
            # a late "no" is still a no). The overrun is recorded in
            # the timing evidence.
            outcome = Outcome.SILENCE
            reason = (
                f"compound trigger did not fire (decision over budget: "
                f"{decision_elapsed_ms:.3f} ms > {self.budget_ms} ms)"
            )
        elif decision.fired:
            bundle = build_reflex_bundle(frame, v_prev, decision, config, tick)
            invoker_outcome = invoker.invoke(bundle, deadline_ns)
            if invoker_outcome.yielded and time.perf_counter_ns() <= deadline_ns:
                if invoker_outcome.action == 5:
                    outcome = Outcome.MACRO_HANDOFF
                    reason = "invoker action 5 (MACRO_HANDOFF); loop stops"
                else:
                    outcome = Outcome.REFLEX
                    reason = f"invoker action {invoker_outcome.action}"
            else:
                outcome = self._fallback_outcome(decision.fired)
                fallback = True
                reason = (
                    "invoker did not yield inside the deadline; "
                    "fallback, never a late reflex"
                )
        else:
            outcome = Outcome.SILENCE
            reason = "compound trigger did not fire"

        elapsed_ms = (time.perf_counter_ns() - t0_ns) / 1e6
        record = EvidenceRecord(
            run_id=run_id,
            tick=tick,
            event_time=event_time,
            outcome=outcome.value,
            kappa=decision.kappa,
            threshold=config.kappa_threshold.value,
            threshold_source=config.kappa_threshold.source,
            velocity_drop_fraction=config.velocity_drop_fraction.value,
            velocity_floor=config.velocity_floor.value,
            stress_min=config.stress_min.value,
            gate_ok=decision.gate_ok,
            velocity_ok=decision.velocity_ok,
            stress_ok=decision.stress_ok,
            v_t=frame.v_t,
            v_prev=v_prev,
            stress=frame.stress,
            activity=frame.activity,
            tokens=list(frame.tokens),
            topic_tokens=list(self._topic_tokens),
            invoker_action=(
                invoker_outcome.action if invoker_outcome is not None else None
            ),
            invoker_yielded=(
                invoker_outcome.yielded if invoker_outcome is not None else None
            ),
            invoker_elapsed_ms=(
                invoker_outcome.elapsed_ms if invoker_outcome is not None else None
            ),
            elapsed_ms=elapsed_ms,
            decision_elapsed_ms=decision_elapsed_ms,
            budget_ms=self.budget_ms,
            fallback=fallback,
            reason=reason,
            scenario_id=frame.scenario_id,
            frame_index=frame.frame_index,
            frame_vector=list(decision.frame_vector.data),
            raw_frame=None,
        )
        self._emit_and_record(record)
        return record, frame.v_t

    def _normalize(
        self, item: object
    ) -> tuple[Optional[TelemetryFrame], Optional[dict[str, Any]], Optional[str]]:
        """Normalize a feeder item to (frame, raw_frame, invalid_reason)."""
        if isinstance(item, TelemetryFrame):
            return item, None, None
        if isinstance(item, Mapping):
            try:
                frame = TelemetryFrame.from_mapping(item)
            except InvalidFrameError as exc:
                return None, _json_safe(item), exc.reason
            return frame, None, None
        return (
            None,
            None,
            f"frame is not a TelemetryFrame or mapping: {type(item).__name__}",
        )

    def _fallback_outcome(self, fired: bool) -> Outcome:
        if fired and self.cached_backchannel is not None:
            return Outcome.FALLBACK_BACKCHANNEL
        return Outcome.FALLBACK_SILENCE

    def _emit_and_record(self, record: EvidenceRecord) -> None:
        """Emit the outcome, then write evidence before the next tick.

        A write failure stops the loop loudly (EvidenceWriteError
        propagates out of run()): evidence loss is never silent.
        """
        if self._on_outcome is not None:
            self._on_outcome(record)
        started_ns = time.perf_counter_ns()
        self.sink.write(record)
        self._last_write_ms = (time.perf_counter_ns() - started_ns) / 1e6

    def _pace_to_cadence(self, record: EvidenceRecord) -> None:
        # Sleep the remainder of the tick's budget window (no busy
        # spin): live cadence is one tick per budget period.
        remaining_ms = self.budget_ms - record.elapsed_ms
        if remaining_ms > 0:
            time.sleep(remaining_ms / 1000.0)


def _json_safe(mapping: Mapping[str, Any]) -> dict[str, Any]:
    safe: dict[str, Any] = {}
    for key, value in mapping.items():
        try:
            json.dumps(value)
            safe[str(key)] = value
        except (TypeError, ValueError):
            safe[str(key)] = repr(value)
    return safe
