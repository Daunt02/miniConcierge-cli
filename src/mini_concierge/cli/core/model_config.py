"""MC-042 Deterministic Model Pin — ModelConfig.

Pins model selection and inference hyper-parameters for deterministic LLM
output. Required for all LLM nodes. Enforces ``temperature == 0`` and
``top_p == 1`` for determinism.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel, Field, model_validator

from mini_concierge.cli.core.exceptions import VerificationError


class ModelConfig(BaseModel):
    """Deterministic configuration for a model-backed node.

    Attributes:
        model: Model identifier with version, e.g. ``gpt-4.1-2026-01``.
        temperature: Sampling temperature; must be 0 for determinism.
        top_p: Nucleus sampling mass; must be 1 for determinism.
        structured_mode: Whether structured decoding is enabled.
        provider_snapshot_hash: SHA-256 snapshot of the provider configuration.
    """

    model: str = Field(..., min_length=1)
    temperature: float = 0
    top_p: float = 1
    structured_mode: bool = True
    provider_snapshot_hash: str = ""

    @model_validator(mode="after")
    def _validate_determinism(self) -> "ModelConfig":
        if abs(self.temperature - 0) > 1e-9:
            raise VerificationError(
                f"ModelConfig.temperature must be 0 for determinism, got {self.temperature}."
            )
        if abs(self.top_p - 1) > 1e-9:
            raise VerificationError(
                f"ModelConfig.top_p must be 1 for determinism, got {self.top_p}."
            )
        if not self.provider_snapshot_hash:
            raise VerificationError(
                "ModelConfig.provider_snapshot_hash is required for deterministic pinning."
            )
        return self

    def config_hash(self) -> str:
        """Canonical SHA-256 of the model configuration."""
        raw = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

