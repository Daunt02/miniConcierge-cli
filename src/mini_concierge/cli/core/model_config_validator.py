"""MC-D6 ModelConfigValidator — Runtime Determinism Enforcement.

Rejects any attempt to set a non-deterministic model configuration
(``temperature != 0`` or ``top_p != 1``) at runtime. Wraps the existing
:class:`ModelConfig` determinism validation and adds a middleware-style guard
usable across the SLM/HDC/LLM path.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional

from mini_concierge.cli.core.model_config import ModelConfig
from mini_concierge.cli.core.tub_config import TubConfig

TEMPERATURE_TOLERANCE = 1e-9
TOP_P_TOLERANCE = 1e-9


@dataclass(frozen=True)
class DeterminismViolation(Exception):
    """Raised when a non-deterministic model configuration is attempted."""

    message: str
    reason: str = "DETERMINISM_VIOLATION"

    def __str__(self) -> str:
        return f"{self.reason}: {self.message}"


def validate_model_config(
    model: str,
    temperature: float = 0.0,
    top_p: float = 1.0,
    provider_snapshot_hash: str = "deterministic-pin",
    structured_mode: bool = True,
) -> ModelConfig:
    """Build and validate a :class:`ModelConfig`, raising on violations.

    Raises:
        DeterminismViolation: If temperature != 0 or top_p != 1.
    """
    if abs(temperature - 0.0) > TEMPERATURE_TOLERANCE:
        raise DeterminismViolation(
            f"temperature must be 0 for determinism, got {temperature}"
        )
    if abs(top_p - 1.0) > TOP_P_TOLERANCE:
        raise DeterminismViolation(
            f"top_p must be 1 for determinism, got {top_p}"
        )
    try:
        return ModelConfig(
            model=model,
            temperature=temperature,
            top_p=top_p,
            structured_mode=structured_mode,
            provider_snapshot_hash=provider_snapshot_hash,
        )
    except Exception as exc:  # pydantic VerificationError etc.
        raise DeterminismViolation(str(exc)) from exc


def validate_tub_config(config: TubConfig) -> TubConfig:
    """Validate a :class:`TubConfig` for determinism (temp=0, top_p=1)."""
    if abs(config.temperature - 0.0) > TEMPERATURE_TOLERANCE:
        raise DeterminismViolation(
            f"TubConfig.temperature must be 0 for determinism, got {config.temperature}"
        )
    if abs(config.top_p - 1.0) > TOP_P_TOLERANCE:
        raise DeterminismViolation(
            f"TubConfig.top_p must be 1 for determinism, got {config.top_p}"
        )
    if len(config.vocabulary_hash) != 64:
        raise DeterminismViolation(
            "TubConfig.vocabulary_hash must be a 64-char SHA-256 for determinism"
        )
    return config


def is_deterministic(temperature: float, top_p: float) -> bool:
    """Return True if the (temperature, top_p) pair preserves determinism."""
    return (
        abs(temperature - 0.0) <= TEMPERATURE_TOLERANCE
        and abs(top_p - 1.0) <= TOP_P_TOLERANCE
    )
