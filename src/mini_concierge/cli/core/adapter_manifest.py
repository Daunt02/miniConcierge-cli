"""MC-040 Deterministic Adapter Pin — AdapterManifest.

Pins an adapter to a concrete version + schema hash, eliminating hidden
nondeterminism from adapter rater drift. Required for ScrapeAllowed and
ToolsAllowed realms.
"""
from __future__ import annotations

import hashlib
import json
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class EffectClass(str, Enum):
    """Effect class declared by an adapter (Effect Algebra)."""
    READ = "READ"
    WRITE = "WRITE"
    TRANSACT = "TRANSACT"


class DataSensitivityClass(str, Enum):
    """Sensitivity classification of the data an adapter touches."""
    PUBLIC = "PUBLIC"
    INTERNAL = "INTERNAL"
    PRIVATE = "PRIVATE"


class SideEffectPotential(str, Enum):
    """Declared side-effect potential for effect algebra evaluation."""
    NONE = "NONE"
    LOW = "LOW"
    HIGH = "HIGH"


class AdapterManifest(BaseModel):
    """Deterministic pinning manifest for an adapter.

    Attributes:
        adapter_id: Stable adapter identifier, e.g. ``scrape.adapter.v1``.
        adapter_version: Concrete version, e.g. ``1.3.2``.
        schema_hash: SHA-256 of the adapter's I/O schema.
        effect_class: Declared effect class (READ | WRITE | TRANSACT).
        idempotent: Whether re-invoking the adapter is side-effect free.
        retry_policy_hash: SHA-256 of the retry policy the adapter declares.
        data_sensitivity_class: Data sensitivity classification.
        side_effect_potential: Declared side-effect potential.
    """

    adapter_id: str = Field(..., min_length=1)
    adapter_version: str = Field(..., min_length=1)
    schema_hash: str = Field(..., min_length=64, max_length=64)
    effect_class: EffectClass = EffectClass.READ
    idempotent: bool = True
    retry_policy_hash: str = Field("", min_length=0, max_length=64)
    data_sensitivity_class: DataSensitivityClass = DataSensitivityClass.PUBLIC
    side_effect_potential: SideEffectPotential = SideEffectPotential.NONE

    @classmethod
    def seal(cls, adapter_id: str, adapter_version: str, **kwargs: Any) -> "AdapterManifest":
        """Build a manifest, computing the schema hash deterministically from the base payload.

        The schema hash is computed over the adapter's declared *schema* fields, which are
        passed as the ``schema`` keyword argument (a dict). If ``schema`` is omitted, the
        schema hash is computed over the static identity fields to keep the manifest self-sealing.
        """
        schema = kwargs.pop("schema", None)
        data = {
            "adapter_id": adapter_id,
            "adapter_version": adapter_version,
            "effect_class": kwargs.get("effect_class", EffectClass.READ).value if isinstance(kwargs.get("effect_class"), EffectClass) else kwargs.get("effect_class", "READ"),
            "idempotent": kwargs.get("idempotent", True),
            "retry_policy": kwargs.get("retry_policy", {}),
        }
        if schema is not None:
            data["schema"] = schema
        schema_hash = hashlib.sha256(
            json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return cls(
            adapter_id=adapter_id,
            adapter_version=adapter_version,
            schema_hash=schema_hash,
            **{k: v for k, v in kwargs.items() if k not in ("schema", "retry_policy")},
        )

    def manifest_hash(self) -> str:
        """Deterministic representation hash of this manifest (crypto pin)."""
        raw = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def allows_effect(self, effect_class: EffectClass) -> bool:
        """Effect Algebra: an adapter only allows effects at or below its declared class.

        READ < WRITE < TRANSACT. No silent escalation.
        """
        order = {EffectClass.READ: 0, EffectClass.WRITE: 1, EffectClass.TRANSACT: 2}
        return order[effect_class] <= order[self.effect_class]

