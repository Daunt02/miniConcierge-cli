"""Reflex routing layer: threshold constant, configuration, trigger, bundle.

This is the reflex routing layer of the KairosBus/FLRT module
(MINIHDC-HARDEN-001 slice 011): it holds the single definition of
``KAIROS_REFLEX_KAPPA_THRESHOLD`` (009 implementation contract §2),
resolves the one configuration surface (§4), evaluates the production
compound trigger (011 proposal §5, adopting the 010 M4 measurement
trigger exactly), and constructs the Reflex Prompt bundle
``kairos.reflex.v1.0.0`` (bundle pack K_B model).

The threshold gates EDFT kappa only (whitepaper :157) — never
SENTINEL kappa, never the SENTINEL theta (0.75) or the SENTINEL-
surface 0.85 values (contract §1, D-009-2).
"""

import enum
import math
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Optional

from miniHDC.engine import Hypervector

from . import kappa as kappa_mod
from .telemetry import UNITS_BASIS, TelemetryFrame

# ---------------------------------------------------------------------------
# The named constants (contract §1/§2, §4.5)
# ---------------------------------------------------------------------------

#: The conversational reflex threshold on EDFT kappa (whitepaper
#: :157). The default 0.56 was set by the 010 calibration measurement
#: and adopted at the 010 delivery acceptance (2026-12-09) — the
#: Option C ruling deferred the default to calibration, and
#: calibration set it; neither document literal (0.8, 0.95) is the
#: default. Defined exactly once, here in the reflex routing layer;
#: imported where needed, never redefined (T-C-1/T-C-2).
KAIROS_REFLEX_KAPPA_THRESHOLD = 0.56

#: Velocity leg: fractional velocity drop within one 20 ms tick that
#: satisfies the leg (011 proposal §5, adopting M4 exactly).
KAIROS_REFLEX_VELOCITY_DROP_FRACTION = 0.80

#: Velocity leg: absolute velocity floor in trace v_t units
#: (ungrounded, OF-010-1); v(t) <= floor satisfies the leg.
KAIROS_REFLEX_VELOCITY_FLOOR = 5.0

#: Stress leg: minimum stress (0.0-1.0 scale) satisfying the leg.
KAIROS_REFLEX_STRESS_MIN = 0.85

#: Source labels recorded with every effective value (contract §4.2).
SOURCE_ADOPTED_DEFAULT = "adopted default, 010 delivery acceptance"
SOURCE_PRODUCTION_SPEC = "production specification (011 proposal §5, M4 adopted)"
SOURCE_EXPLICIT = "explicit constructor value"


def _env_source(name: str) -> str:
    return f"env:{name}"


class ConfigError(ValueError):
    """Reflex configuration is invalid — raised loudly at construction."""


@dataclass(frozen=True)
class ResolvedParameter:
    """One effective configuration value with its source."""

    name: str
    value: float
    source: str


def _resolve_parameter(
    name: str,
    explicit: Optional[float],
    default: float,
    default_source: str,
    env: Mapping[str, str],
    validate: Callable[[float], None],
) -> ResolvedParameter:
    """Resolve one parameter: explicit > env > default.

    A conflict between an explicit value and the env surface fails
    loud (contract §4.1) rather than silently resolving. A present
    env value must parse as a finite float passing ``validate`` —
    anything else raises at construction (T-C-3): never silently
    0.8, 0.95, or a SENTINEL value.
    """
    raw_env = env.get(name)
    env_value: Optional[float] = None
    if raw_env is not None:
        try:
            env_value = float(raw_env)
        except (TypeError, ValueError):
            raise ConfigError(
                f"{name} env value is not a number: {raw_env!r} "
                "(fail loud; no silent default)"
            ) from None
        if not math.isfinite(env_value):
            raise ConfigError(
                f"{name} env value is not finite: {raw_env!r} "
                "(fail loud; no silent default)"
            )
        validate(env_value)
    if explicit is not None:
        explicit_value = float(explicit)
        if not math.isfinite(explicit_value):
            raise ConfigError(f"{name} explicit value is not finite: {explicit!r}")
        validate(explicit_value)
        if env_value is not None and env_value != explicit_value:
            raise ConfigError(
                f"{name} configured on two surfaces with conflicting "
                f"values (explicit {explicit_value!r} vs env "
                f"{env_value!r}); refusing to silently resolve "
                "(contract §4.1)"
            )
        return ResolvedParameter(name, explicit_value, SOURCE_EXPLICIT)
    if env_value is not None:
        return ResolvedParameter(name, env_value, _env_source(name))
    return ResolvedParameter(name, default, default_source)


class ReflexConfig:
    """The reflex path's configuration, resolved once at construction.

    The single configuration surface is the environment
    (``KAIROS_REFLEX_KAPPA_THRESHOLD``,
    ``KAIROS_REFLEX_VELOCITY_DROP_FRACTION``,
    ``KAIROS_REFLEX_VELOCITY_FLOOR``, ``KAIROS_REFLEX_STRESS_MIN``);
    explicit constructor values are the programmatic form of the same
    surface and conflict with a differing env value loudly. Absent
    every override, the threshold is the adopted default 0.56 and the
    velocity/stress parameters are the §5 production values. Every
    effective value carries its source (contract §4.2, T-C-7).
    """

    def __init__(
        self,
        kappa_threshold: Optional[float] = None,
        velocity_drop_fraction: Optional[float] = None,
        velocity_floor: Optional[float] = None,
        stress_min: Optional[float] = None,
        env: Optional[Mapping[str, str]] = None,
    ):
        environ = os.environ if env is None else env

        def _positive(value: float) -> None:
            if value <= 0:
                raise ConfigError(f"threshold must be > 0, got {value!r}")

        def _fraction(value: float) -> None:
            if not 0.0 < value <= 1.0:
                raise ConfigError(
                    f"velocity drop fraction must be in (0, 1], got {value!r}"
                )

        def _non_negative(value: float) -> None:
            if value < 0:
                raise ConfigError(f"velocity floor must be >= 0, got {value!r}")

        def _unit(value: float) -> None:
            if not 0.0 <= value <= 1.0:
                raise ConfigError(f"stress minimum must be in [0, 1], got {value!r}")

        self.kappa_threshold = _resolve_parameter(
            "KAIROS_REFLEX_KAPPA_THRESHOLD",
            kappa_threshold,
            KAIROS_REFLEX_KAPPA_THRESHOLD,
            SOURCE_ADOPTED_DEFAULT,
            environ,
            _positive,
        )
        self.velocity_drop_fraction = _resolve_parameter(
            "KAIROS_REFLEX_VELOCITY_DROP_FRACTION",
            velocity_drop_fraction,
            KAIROS_REFLEX_VELOCITY_DROP_FRACTION,
            SOURCE_PRODUCTION_SPEC,
            environ,
            _fraction,
        )
        self.velocity_floor = _resolve_parameter(
            "KAIROS_REFLEX_VELOCITY_FLOOR",
            velocity_floor,
            KAIROS_REFLEX_VELOCITY_FLOOR,
            SOURCE_PRODUCTION_SPEC,
            environ,
            _non_negative,
        )
        self.stress_min = _resolve_parameter(
            "KAIROS_REFLEX_STRESS_MIN",
            stress_min,
            KAIROS_REFLEX_STRESS_MIN,
            SOURCE_PRODUCTION_SPEC,
            environ,
            _unit,
        )

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "ReflexConfig":
        """Resolve configuration from the environment surface only."""
        return cls(env=env)

    def describe(self) -> str:
        """One-line description of every effective value + source."""
        parts = [
            f"{p.name}={p.value!r} ({p.source})"
            for p in (
                self.kappa_threshold,
                self.velocity_drop_fraction,
                self.velocity_floor,
                self.stress_min,
            )
        ]
        return "; ".join(parts)


# ---------------------------------------------------------------------------
# Outcomes and the production compound trigger (011 proposal §5)
# ---------------------------------------------------------------------------

class Outcome(enum.Enum):
    """The typed outcome of one reflex tick."""

    REFLEX = "REFLEX"
    SILENCE = "SILENCE"
    FALLBACK_SILENCE = "FALLBACK_SILENCE"
    FALLBACK_BACKCHANNEL = "FALLBACK_BACKCHANNEL"
    MACRO_HANDOFF = "MACRO_HANDOFF"
    INVALID_FRAME = "INVALID_FRAME"


@dataclass(frozen=True)
class Decision:
    """One tick's compound-trigger evaluation (before timing/invocation)."""

    kappa: float
    gate_ok: bool
    velocity_ok: bool
    stress_ok: bool
    fired: bool
    frame_vector: Hypervector


def kappa_gate(kappa_value: float, config: ReflexConfig) -> bool:
    """The kappa gate: kappa > threshold, STRICT ``>`` (contract §4).

    Kappa exactly equal to the threshold does NOT fire (T-C-4).
    """
    return kappa_value > config.kappa_threshold.value


def velocity_condition(
    v: float, v_prev: Optional[float], config: ReflexConfig
) -> bool:
    """Velocity leg (§5): drop >= drop_fraction in one tick OR v <= floor.

    Units: trace v_t units (ungrounded, OF-010-1). First frame (no
    v_prev): the leg is (v <= floor) only. A drop of exactly the
    fraction satisfies the leg; v exactly at the floor satisfies it.
    """
    if v <= config.velocity_floor.value:
        return True
    if v_prev is not None and v_prev > 0:
        return (v_prev - v) / v_prev >= config.velocity_drop_fraction.value
    return False


def stress_condition(stress: float, config: ReflexConfig) -> bool:
    """Stress leg (§5): stress >= stress_min (exactly the bound fires)."""
    return stress >= config.stress_min.value


def evaluate_decision(
    frame: TelemetryFrame,
    v_prev: Optional[float],
    topic_vector: Hypervector,
    config: ReflexConfig,
) -> Decision:
    """Evaluate the production compound trigger for one valid frame.

    REFLEX fires iff (kappa gate) AND (velocity) AND (stress) — the
    §5 decision table. ``v_prev`` is the resolved previous velocity
    (frame-provided or loop-tracked; None on the first frame). The
    frame must already be validated (see telemetry.validate_frame);
    kappa computation raises loudly on out-of-range inputs.
    """
    kappa_value, frame_vector = kappa_mod.kappa_for_frame(
        frame.activity, frame.v_t, frame.tokens, topic_vector
    )
    gate_ok = kappa_gate(kappa_value, config)
    velocity_ok = velocity_condition(frame.v_t, v_prev, config)
    stress_ok = stress_condition(frame.stress, config)
    return Decision(
        kappa=kappa_value,
        gate_ok=gate_ok,
        velocity_ok=velocity_ok,
        stress_ok=stress_ok,
        fired=gate_ok and velocity_ok and stress_ok,
        frame_vector=frame_vector,
    )


# ---------------------------------------------------------------------------
# The Reflex Prompt bundle (bundle pack K_B = (id, P_sys, S_HDC, M, Pi))
# ---------------------------------------------------------------------------

#: Bundle identifier (bundle pack, "The miniSLM Reflex Prompt").
REFLEX_BUNDLE_ID = "kairos.reflex.v1.0.0"

#: The bundle pack's system-prompt fragment, VERBATIM (re-derived
#: from history at 33c6130, KairosBus-KairosEngine-Prompt-Bundle-
#: Pack-v1.0.md, "System Prompt Fragment (P_sys)" under "The miniSLM
#: Reflex Prompt"; the trailing space after "loop." on the first
#: line is in the source and is preserved).
REFLEX_SYSTEM_PROMPT = (
    "You are the conversational reflex engine (miniSLM). You operate within a strict 20ms loop. \n"
    "Your goal is to dissipate conversational stress. You do NOT answer questions. You do NOT perform tasks.\n"
    "You must output exactly ONE integer token corresponding to the most appropriate conversational action.\n"
    "\n"
    "AVAILABLE ACTIONS:\n"
    "0: SILENCE (Yield the floor, do nothing)\n"
    "1: BACKCHANNEL_AGREE (\"Mm-hmm\", \"Right\", \"Okay\")\n"
    "2: BACKCHANNEL_EMPATHY (\"Oh wow\", \"I see\", \"That makes sense\")\n"
    "3: CLARIFY_NOUN (\"Wait, which one?\", \"Who?\")\n"
    "4: CLARIFY_VERB (\"Sorry, say that again?\", \"What did they do?\")\n"
    "5: MACRO_HANDOFF (User has issued a direct command requiring work. Handoff to Concierge.)\n"
    "\n"
    "DECISION RULES:\n"
    "- If User Velocity is HIGH and Stress is LOW: Output 0.\n"
    "- If User Velocity drops to ZERO and Stress is HIGH: Output 3 or 4.\n"
    "- If User gives a command (e.g., \"Write this down\"): Output 5."
)

#: Execution policy Pi (bundle pack: timeout 12ms, max_tokens 1,
#: temperature 0.1). The 12 ms policy timeout is the invoker's soft
#: budget inside the loop's hard T0 + 20 ms abort (011 proposal §5).
REFLEX_EXECUTION_POLICY = {
    "timeout_ms": 12,
    "max_tokens": 1,
    "temperature": 0.1,
}

#: Discourse-state values for the context fragment (D-011-6 minimal
#: mapping: paused-mid-thought when the velocity + stress legs hold,
#: speaking otherwise).
DISCOURSE_PAUSED_MID_THOUGHT = "USER_PAUSED_MID_THOUGHT"
DISCOURSE_SPEAKING = "USER_SPEAKING"


@dataclass(frozen=True)
class ReflexBundle:
    """The Reflex Prompt bundle K_B = (id, P_sys, S_HDC, M, Pi)."""

    id: str
    p_sys: str
    s_hdc: dict[str, Any]
    m: dict[str, Any]
    pi: dict[str, Any]

    def to_mapping(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "p_sys": self.p_sys,
            "s_hdc": self.s_hdc,
            "m": self.m,
            "pi": self.pi,
        }


def build_reflex_bundle(
    frame: TelemetryFrame,
    v_prev: Optional[float],
    decision: Decision,
    config: ReflexConfig,
    tick: int,
) -> ReflexBundle:
    """Construct the Reflex Prompt bundle for a fired tick.

    S_HDC carries the context fragment: telemetry {kappa, velocity
    (v_t in trace units — ``velocity_bits_per_tick`` is NOT
    fabricated, D-011-6), stress_tensor_norm (the frame stress
    field, per the carried assumption), current_discourse_state}
    and semantic_buffer_last_5_words (the frame's last 5 tokens).
    M carries kappa, the legs, the threshold in force, and the
    units basis.
    """
    discourse_state = (
        DISCOURSE_PAUSED_MID_THOUGHT
        if (decision.velocity_ok and decision.stress_ok)
        else DISCOURSE_SPEAKING
    )
    s_hdc = {
        "telemetry": {
            "kappa": decision.kappa,
            "velocity": frame.v_t,
            "stress_tensor_norm": frame.stress,
            "current_discourse_state": discourse_state,
        },
        "semantic_buffer_last_5_words": " ".join(frame.tokens[-5:]),
    }
    m = {
        "kappa": decision.kappa,
        "threshold": config.kappa_threshold.value,
        "threshold_source": config.kappa_threshold.source,
        "legs": {
            "kappa_gate": decision.gate_ok,
            "velocity": decision.velocity_ok,
            "stress": decision.stress_ok,
        },
        "v_t": frame.v_t,
        "v_prev": v_prev,
        "stress": frame.stress,
        "activity": frame.activity,
        "units_basis": UNITS_BASIS,
        "tick": tick,
    }
    return ReflexBundle(
        id=REFLEX_BUNDLE_ID,
        p_sys=REFLEX_SYSTEM_PROMPT,
        s_hdc=s_hdc,
        m=m,
        pi=dict(REFLEX_EXECUTION_POLICY),
    )
