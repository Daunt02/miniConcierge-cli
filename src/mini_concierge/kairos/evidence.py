"""Temporal evidence recording for the Kairos reflex path.

Every reflex tick records kappa, the threshold in force (with its
source), the trigger legs, and the outcome, in a form a later replay
can read (009 implementation contract §4.4, falsifier test T-C-8;
the 007 boundary: kappa is recorded as evidence, thresholds are
applied by the consuming mechanism — this module is the consuming
mechanism's record). The threshold is temporal evidence, not ambient
configuration: the record carries the value in force at the tick.

Sinks (MINIHDC-HARDEN-001 slice 011, determination D-011-8):
``JsonlEvidenceSink`` (append-only JSONL; the default) and
``RegistryEvidenceSink`` (writes through the existing
``miniHDC.registry.DurableRegistry`` interface unchanged — tenant
"kairos", namespace "kairos.reflex" — so records replay through the
existing ``as_of_state`` / ``replay()`` machinery). Evidence is
written after the outcome is emitted and before the next tick; a
write failure stops the loop loudly (EvidenceWriteError) — evidence
loss is never silent.

``reconstruct_outcomes`` is the replay reader: it recomputes kappa
from the recorded tokens/activity/v and topic, re-applies the
trigger at the recorded threshold and parameters, and reconstructs
each tick's outcome — timing outcomes (fallbacks) from the recorded
timing evidence, decisions from the recorded frame evidence.
"""

import json
import math
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, Protocol, Union

from . import kappa as kappa_mod
from .reflex import Outcome, ReflexConfig, kappa_gate, stress_condition, velocity_condition
from .telemetry import UNITS_BASIS, TelemetryFrame, validate_frame

if TYPE_CHECKING:
    from miniHDC.registry import DurableRegistry


class EvidenceWriteError(RuntimeError):
    """An evidence write failed; the loop stops loudly (D-011-8)."""


@dataclass
class EvidenceRecord:
    """One tick's temporal evidence.

    Carries everything a later replay needs: the frame's raw
    telemetry (v_t, v_prev, stress, activity, tokens), the topic in
    force, kappa, the threshold + velocity/stress parameters in
    force with sources, the three leg values, the outcome, the
    invoker result, and the timing facts (elapsed, budget, fallback
    flag). For invalid frames, kappa and the legs are None and
    ``reason`` carries the rejection; ``raw_frame`` preserves the
    frame as received (for mapping-fed invalid frames).
    """

    run_id: str
    tick: int
    event_time: str
    outcome: str
    kappa: Optional[float]
    threshold: float
    threshold_source: str
    velocity_drop_fraction: float
    velocity_floor: float
    stress_min: float
    gate_ok: Optional[bool]
    velocity_ok: Optional[bool]
    stress_ok: Optional[bool]
    v_t: Optional[float]
    v_prev: Optional[float]
    stress: Optional[float]
    activity: Optional[float]
    tokens: list[str]
    topic_tokens: list[str]
    invoker_action: Optional[int]
    invoker_yielded: Optional[bool]
    invoker_elapsed_ms: Optional[float]
    elapsed_ms: float
    decision_elapsed_ms: float
    budget_ms: float
    fallback: bool
    reason: str
    units_basis: str = UNITS_BASIS
    scenario_id: Optional[str] = None
    frame_index: Optional[int] = None
    frame_vector: list[float] = field(default_factory=list)
    raw_frame: Optional[dict[str, Any]] = None

    def to_mapping(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> "EvidenceRecord":
        return cls(**dict(mapping))


class EvidenceSink(Protocol):
    """Where evidence records go. ``write`` must raise on failure."""

    def write(self, record: EvidenceRecord) -> None:
        ...


class JsonlEvidenceSink:
    """Append-only JSONL evidence sink (the default, D-011-8)."""

    def __init__(self, path: Union[str, Path]) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Open in append mode once; each write appends one line and
        # flushes, so a stopped loop leaves a complete prefix.
        self._handle = open(self.path, "a", encoding="utf-8")

    def write(self, record: EvidenceRecord) -> None:
        try:
            self._handle.write(json.dumps(record.to_mapping()) + "\n")
            self._handle.flush()
        except OSError as exc:
            raise EvidenceWriteError(
                f"JSONL evidence write failed for tick {record.tick}: {exc}"
            ) from exc

    def close(self) -> None:
        try:
            self._handle.close()
        except OSError:
            pass


class RegistryEvidenceSink:
    """Evidence sink writing through DurableRegistry, unchanged.

    One registry record per tick: tenant "kairos", namespace
    "kairos.reflex", record_id f"{run_id}/tick-{tick:06d}",
    record_json = {"vector": frame-vector data, "metadata":
    {"eventTime": ..., "insertedAt": ..., ...evidence fields}}.
    The registry validates the temporal metadata fail-loud before
    any write (008); records read back through as_of_state() /
    replay() unchanged.
    """

    TENANT = "kairos"
    NAMESPACE = "kairos.reflex"

    def __init__(self, registry: "DurableRegistry") -> None:
        self.registry = registry

    def write(self, record: EvidenceRecord) -> None:
        metadata = record.to_mapping()
        vector = metadata.pop("frame_vector")
        metadata["eventTime"] = record.event_time
        metadata["insertedAt"] = datetime.now(timezone.utc).isoformat()
        record_json = json.dumps({"vector": vector, "metadata": metadata})
        try:
            self.registry.insert_record(
                tenant=self.TENANT,
                record_id=f"{record.run_id}/tick-{record.tick:06d}",
                record_json=record_json,
                namespace=self.NAMESPACE,
            )
        except Exception as exc:
            raise EvidenceWriteError(
                f"registry evidence write failed for tick {record.tick}: {exc}"
            ) from exc


def read_jsonl_evidence(path: Union[str, Path]) -> list[EvidenceRecord]:
    """Read a JSONL evidence file back into records (replay input)."""
    records = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(EvidenceRecord.from_mapping(json.loads(line)))
    return records


def records_from_registry_state(
    state: Mapping[str, Mapping[str, Mapping[str, Any]]],
    tenant: str = RegistryEvidenceSink.TENANT,
) -> list[EvidenceRecord]:
    """Extract evidence records from an as_of_state/replay state dict."""
    records = []
    for _record_id, entry in sorted(state.get(tenant, {}).items()):
        metadata = dict(entry.get("metadata") or {})
        # The registry's temporal keys ride alongside the evidence
        # fields in metadata; they are not EvidenceRecord fields.
        metadata.pop("eventTime", None)
        metadata.pop("insertedAt", None)
        metadata["frame_vector"] = list(entry.get("vector") or [])
        records.append(EvidenceRecord.from_mapping(metadata))
    records.sort(key=lambda r: (r.run_id, r.tick))
    return records


def _config_from_record(record: EvidenceRecord) -> ReflexConfig:
    """Rebuild the config in force at a recorded tick (explicit values)."""
    return ReflexConfig(
        kappa_threshold=record.threshold,
        velocity_drop_fraction=record.velocity_drop_fraction,
        velocity_floor=record.velocity_floor,
        stress_min=record.stress_min,
        env={},
    )


def reconstruct_outcome(record: EvidenceRecord) -> Outcome:
    """Reconstruct one tick's outcome from its evidence record.

    Decisions are recomputed from the recorded frame evidence
    (kappa from tokens/activity/v and topic; legs at the recorded
    parameters; gate at the recorded threshold). Timing outcomes
    are reconstructed from the recorded timing evidence: a recorded
    fallback is reconstructed when the recorded elapsed time
    exceeded the recorded budget (decision over budget) or the
    invoker did not yield inside the deadline. Invalid frames are
    reconstructed by re-validating the recorded frame.
    """
    if record.outcome == Outcome.INVALID_FRAME.value:
        frame = _frame_from_record(record)
        if frame is None or validate_frame(frame) is not None:
            return Outcome.INVALID_FRAME
        raise ValueError(
            f"tick {record.tick}: recorded INVALID_FRAME but the "
            "recorded frame validates; evidence is inconsistent"
        )

    frame = _frame_from_record(record)
    if frame is None:
        raise ValueError(f"tick {record.tick}: no frame evidence to replay")
    config = _config_from_record(record)
    topic_vector = kappa_mod.superposition(record.topic_tokens)
    kappa_value, _ = kappa_mod.kappa_for_frame(
        frame.activity, frame.v_t, frame.tokens, topic_vector
    )
    if record.kappa is None or not math.isclose(
        kappa_value, record.kappa, rel_tol=0.0, abs_tol=1e-12
    ):
        raise ValueError(
            f"tick {record.tick}: recomputed kappa {kappa_value!r} does "
            f"not match recorded kappa {record.kappa!r} within 1e-12"
        )
    gate_ok = kappa_gate(kappa_value, config)
    velocity_ok = velocity_condition(frame.v_t, record.v_prev, config)
    stress_ok = stress_condition(frame.stress, config)
    if (gate_ok, velocity_ok, stress_ok) != (
        record.gate_ok,
        record.velocity_ok,
        record.stress_ok,
    ):
        raise ValueError(
            f"tick {record.tick}: recomputed legs "
            f"{(gate_ok, velocity_ok, stress_ok)} do not match recorded "
            f"legs {(record.gate_ok, record.velocity_ok, record.stress_ok)}"
        )
    fired = gate_ok and velocity_ok and stress_ok

    recorded = Outcome(record.outcome)
    if recorded in (Outcome.FALLBACK_SILENCE, Outcome.FALLBACK_BACKCHANNEL):
        # A fallback is reconstructed from the timing evidence: the
        # trigger fired and the decision overran the budget, or the
        # invoker did not yield inside the deadline. A fallback
        # without a fired trigger is inconsistent evidence (a late
        # non-firing decision yields SILENCE, §5).
        decision_overran = record.decision_elapsed_ms > record.budget_ms
        invoker_late = record.invoker_yielded is False
        if not fired:
            raise ValueError(
                f"tick {record.tick}: recorded {recorded.value} but the "
                "recomputed trigger did not fire"
            )
        if not (decision_overran or invoker_late):
            raise ValueError(
                f"tick {record.tick}: recorded fallback but timing "
                "evidence shows neither an over-budget decision nor a "
                "late invoker"
            )
        return recorded
    if not fired:
        if recorded is not Outcome.SILENCE:
            raise ValueError(
                f"tick {record.tick}: trigger did not fire but recorded "
                f"outcome is {recorded.value}"
            )
        return Outcome.SILENCE
    # Fired, in budget: the invoker's recorded action decides.
    if record.invoker_yielded is not True or record.invoker_action is None:
        raise ValueError(
            f"tick {record.tick}: trigger fired but no yielded invoker "
            "action is recorded"
        )
    if record.invoker_action == 5:
        return Outcome.MACRO_HANDOFF
    return Outcome.REFLEX


def _frame_from_record(record: EvidenceRecord) -> Optional[TelemetryFrame]:
    if record.v_t is None or record.stress is None or record.activity is None:
        return None
    return TelemetryFrame(
        v_t=record.v_t,
        stress=record.stress,
        activity=record.activity,
        tokens=tuple(record.tokens),
        v_prev=record.v_prev,
        topic_tokens=tuple(record.topic_tokens),
        scenario_id=record.scenario_id,
        frame_index=record.frame_index,
    )


def reconstruct_outcomes(
    records: Iterable[EvidenceRecord],
) -> list[tuple[int, Outcome]]:
    """Reconstruct every recorded outcome (tick, outcome), in order."""
    return [(record.tick, reconstruct_outcome(record)) for record in records]
