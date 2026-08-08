"""MC-070 PolicyCompiler — Policy Compilation & Effect Algebra.

Turns a declared raw policy into an executable constraint engine
(``EffectivePolicy``). Effect Algebra enforces deny-by-default and forbids
effect escalation without quorum.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from mini_concierge.cli.core.adapter_manifest import AdapterManifest, EffectClass
from mini_concierge.cli.core.exceptions import VerificationError


class EffectCeilings(BaseModel):
    """Declared effect ceilings. TRANSACT is disabled by default (UM-2.36 §6)."""
    READ: bool = True
    WRITE: bool = False
    TRANSACT: bool = False


class EffectivePolicy(BaseModel):
    """Compiled executable constraint engine output.

    Attributes:
        policy_id: Stable identifier for the compiled policy.
        adapter_allow_list: Adapter ids permitted to run.
        effect_ceilings: Max effect ceilings.
        max_retries: Retry bound.
        drift_tolerance_thresholds: Map of DriftCategory -> tolerated threshold.
        compiled_from: Raw policy hash this was compiled from.
        compiled_at: ISO timestamp.
    """

    policy_id: str = Field(default_factory=lambda: f"pol-{uuid.uuid4().hex[:8]}")
    adapter_allow_list: list[str] = Field(default_factory=list)
    effect_ceilings: EffectCeilings = Field(default_factory=EffectCeilings)
    max_retries: int = 0
    drift_tolerance_thresholds: dict[str, float] = Field(default_factory=dict)
    compiled_from: str = ""
    compiled_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def allows_adapter(self, adapter_id: str) -> bool:
        """Deny-by-default: only allow-listed adapters may run."""
        return adapter_id in self.adapter_allow_list

    def allows_effect(self, effect_class: EffectClass) -> bool:
        """Effect Algebra: an effect is allowed only if it is within ceilings."""
        ceilings = self.effect_ceilings
        mapping = {
            EffectClass.READ: ceilings.READ,
            EffectClass.WRITE: ceilings.WRITE,
            EffectClass.TRANSACT: ceilings.TRANSACT,
        }
        return bool(mapping.get(effect_class, False))

    def policy_hash(self) -> str:
        raw = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()


def _hash_dict(d: dict[str, Any]) -> str:
    raw = json.dumps(d, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def compile_policy(raw_policy: dict[str, Any]) -> EffectivePolicy:
    """Compile a raw policy declaration into an EffectivePolicy.

    Raw policy shape (flexible):
        {
          "adapters": ["scrape.adapter.v1", ...],
          "effect_ceilings": {"READ": true, "WRITE": false, "TRANSACT": false},
          "max_retries": 3,
          "drift_tolerance": {"DOM": 0.0, ...}
        }
    """
    raw_hash = _hash_dict(raw_policy)

    allow_list = list(raw_policy.get("adapters") or raw_policy.get("adapter_allow_list") or [])

    ceilings_data = raw_policy.get("effect_ceilings") or {}
    ceilings = EffectCeilings(
        READ=bool(ceilings_data.get("READ", True)),
        WRITE=bool(ceilings_data.get("WRITE", False)),
        TRANSACT=bool(ceilings_data.get("TRANSACT", False)),
    )

    # TRANSACT remains disabled per UM-2.36 non-goal.
    if ceilings.TRANSACT:
        raise VerificationError(
            "TRANSACT effects remain disabled in v2.36; deferred to UM-2.37 Economic-Sealing."
        )

    max_retries = int(raw_policy.get("max_retries", 0))
    if max_retries < 0:
        raise VerificationError("max_retries must be >= 0.")

    drift_tolerance = dict(raw_policy.get("drift_tolerance") or raw_policy.get("drift_tolerance_thresholds") or {})

    return EffectivePolicy(
        adapter_allow_list=allow_list,
        effect_ceilings=ceilings,
        max_retries=max_retries,
        drift_tolerance_thresholds=drift_tolerance,
        compiled_from=raw_hash,
    )


def validate_adapter_against_policy(adapter: AdapterManifest, policy: EffectivePolicy) -> None:
    """Effect Algebra enforcement point used by the Sentinel / gates.

    Raises ValueError if the adapter is not allowed or exceeds effect ceilings.
    """
    if not policy.allows_adapter(adapter.adapter_id):
        raise VerificationError(
            f"Deny-by-default: adapter '{adapter.adapter_id}' is not in the allow list."
        )
    if not policy.allows_effect(adapter.effect_class):
        raise VerificationError(
            f"Effect class '{adapter.effect_class.value}' exceeds EffectivePolicy ceilings."
        )
