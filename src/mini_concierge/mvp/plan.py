"""Plan artifact — spec + proposed slices with explicit non-authorized status (C2).

Additive MVP slice. The plan is a governed artifact bound to a mission_id;
planning never authorizes execution. Works without miniMuse (optional per the
accepted program): the planner path wraps the existing PlannerAgent without
modifying it.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class ProposedSlice(BaseModel):
    """One proposed work slice inside a plan."""

    slice_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    scope: str = Field(..., min_length=1, description="Bounded scope of this slice")
    verification_named: str = Field(..., min_length=1, description="Named verification check")


class PlanSpec(BaseModel):
    """A plan: specification + proposed slices, explicitly NOT authorized."""

    plan_id: str = Field(..., min_length=1)
    mission_id: str = Field(..., min_length=1)
    spec_text: str = Field(..., min_length=1)
    proposed_slices: list[ProposedSlice] = Field(..., min_length=1)
    status: Literal["PROPOSED"] = "PROPOSED"
    plan_hash: str = Field(..., min_length=1, description="SHA-256 over canonical plan content")
    created_at: str = Field(default_factory=_utcnow)
    planner: str = Field(default="planner-path", description="Which planner produced this")


def canonical_plan_bytes(mission_id: str, spec_text: str, slices: list[dict[str, Any]]) -> bytes:
    """Deterministic canonical encoding for hashing."""
    payload = {
        "mission_id": mission_id,
        "spec_text": spec_text,
        "slices": slices,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def emit_plan(
    mission_id: str,
    spec_text: str,
    slices: list[dict[str, Any]],
    *,
    plan_id: Optional[str] = None,
    planner: str = "planner-path",
) -> PlanSpec:
    """Emit a PROPOSED plan artifact bound to a mission. Never authorizes."""
    proposed = [ProposedSlice.model_validate(s) for s in slices]
    plan_hash = hashlib.sha256(
        canonical_plan_bytes(
            mission_id, spec_text, [s.model_dump() for s in proposed]
        )
    ).hexdigest()
    return PlanSpec(
        plan_id=plan_id or f"PLAN-{mission_id}",
        mission_id=mission_id,
        spec_text=spec_text,
        proposed_slices=proposed,
        status="PROPOSED",
        plan_hash=plan_hash,
        planner=planner,
    )


def plan_from_intent(mission_id: str, spec_text: str, intent: str) -> PlanSpec:
    """Plan via the existing PlannerAgent (wrapped, not modified), then emit
    the governed plan artifact. miniMuse is not required."""
    from mini_concierge.cli.core.orchestrator import PlannerAgent
    from mini_concierge.cli.core.dag_ir import DagValidator

    dag = PlannerAgent().plan(intent)
    DagValidator.validate_dag(dag)
    slices = [
        {
            "slice_id": n.nodeId,
            "title": n.action,
            "scope": f"dag node {n.nodeId}: {n.action}",
            "verification_named": "dag-node-completion",
        }
        for n in dag.nodes
    ]
    return emit_plan(mission_id, spec_text, slices, planner="PlannerAgent")
