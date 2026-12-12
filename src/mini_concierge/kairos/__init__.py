"""KairosBus/FLRT reflex module (MINIHDC-HARDEN-001 slice 011).

The conversational reflex path: telemetry frames in, EDFT kappa
(whitepaper :157) evaluated against the compound trigger (kappa gate
+ velocity leg + stress leg), the Reflex Prompt bundle invoked
through a ReflexInvoker, every tick recorded as temporal evidence.

The threshold constant ``KAIROS_REFLEX_KAPPA_THRESHOLD`` lives in
``reflex.py`` (the reflex routing layer) with the adopted default
0.56 (010 calibration + delivery acceptance). This package consumes
that default; it does not re-decide it. SENTINEL's kappa and
thresholds are a different surface and are never read here.
"""

from .evidence import (
    EvidenceRecord,
    EvidenceSink,
    EvidenceWriteError,
    JsonlEvidenceSink,
    RegistryEvidenceSink,
    read_jsonl_evidence,
    reconstruct_outcome,
    reconstruct_outcomes,
    records_from_registry_state,
)
from .invoker import DeterministicTestInvoker, ReflexInvoker, ReflexOutcome
from .kappa import (
    E_DIALOGUE_SCALE,
    compute_kappa,
    kappa_for_frame,
    measure_kappa_cost,
    superposition,
)
from .loop import DEFAULT_BUDGET_MS, ReflexLoop, RunSummary
from .reflex import (
    KAIROS_REFLEX_KAPPA_THRESHOLD,
    KAIROS_REFLEX_STRESS_MIN,
    KAIROS_REFLEX_VELOCITY_DROP_FRACTION,
    KAIROS_REFLEX_VELOCITY_FLOOR,
    ConfigError,
    Decision,
    Outcome,
    ReflexBundle,
    ReflexConfig,
    build_reflex_bundle,
    evaluate_decision,
    kappa_gate,
    stress_condition,
    velocity_condition,
)
from .telemetry import (
    CorpusFeeder,
    InvalidFrameError,
    ScriptedFeeder,
    TelemetryFeeder,
    TelemetryFrame,
    validate_frame,
)

__all__ = [
    "KAIROS_REFLEX_KAPPA_THRESHOLD",
    "KAIROS_REFLEX_STRESS_MIN",
    "KAIROS_REFLEX_VELOCITY_DROP_FRACTION",
    "KAIROS_REFLEX_VELOCITY_FLOOR",
    "ConfigError",
    "CorpusFeeder",
    "Decision",
    "DeterministicTestInvoker",
    "E_DIALOGUE_SCALE",
    "EvidenceRecord",
    "EvidenceSink",
    "EvidenceWriteError",
    "InvalidFrameError",
    "JsonlEvidenceSink",
    "Outcome",
    "ReflexBundle",
    "ReflexConfig",
    "ReflexInvoker",
    "ReflexLoop",
    "ReflexOutcome",
    "RegistryEvidenceSink",
    "RunSummary",
    "ScriptedFeeder",
    "TelemetryFeeder",
    "TelemetryFrame",
    "build_reflex_bundle",
    "compute_kappa",
    "evaluate_decision",
    "kappa_for_frame",
    "kappa_gate",
    "measure_kappa_cost",
    "read_jsonl_evidence",
    "reconstruct_outcome",
    "reconstruct_outcomes",
    "records_from_registry_state",
    "stress_condition",
    "superposition",
    "validate_frame",
    "velocity_condition",
    "DEFAULT_BUDGET_MS",
]
