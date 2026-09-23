"""Lazy-mode bridge: messy human intent -> governed miniConcierge execution.

Pipeline:
    Messy Human Intent -> Muse interpretation -> normalized operation ->
    scope -> deterministic request_id -> governance reference ->
    miniConcierge membrane -> execution -> receipt -> Muse response

Rules enforced here:
  - Muse may interpret intent, propose an operation, identify scope, and
    request clarification when determinism is insufficient.
  - Muse may NOT grant itself authorization and may NOT manufacture
    production GovernanceVerdicts.
  - A governance reference, when present, must be supplied from outside
    (human approval, or a future issuer) -- never synthesized by the bridge.
  - Ambiguous requests are never executed: the bridge returns a
    ClarificationRequest instead of a receipt.
  - miniConcierge remains the execution authority; V1-V7 and capability
    checks stay authoritative via muse_adapter.submit.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from .muse_adapter import (
    Checker,
    Executor,
    build_request,
    submit,
)


# --------------------------------------------------------------------------
# Interpretation
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Interpretation:
    """Muse's reading of a natural-language intent. Produced by an injected
    interpreter; the bridge never interprets intent itself."""
    operation: Optional[str]
    scope: Dict[str, Any] = field(default_factory=dict)
    parameters: Dict[str, Any] = field(default_factory=dict)
    deterministic: bool = False
    missing_information: List[str] = field(default_factory=list)
    reason: str = ""


@dataclass(frozen=True)
class ClarificationRequest:
    """Returned instead of a receipt when deterministic execution cannot be
    established. No execution, no governance consumption, no receipt."""
    interpreted_operation: Optional[str]
    inferred_scope: Dict[str, Any]
    missing_information: List[str]
    reason: str

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


Interpreter = Callable[[str], Interpretation]


# --------------------------------------------------------------------------
# Bridge
# --------------------------------------------------------------------------

def interpret_and_route(intent: str,
                        *,
                        interpreter: Interpreter,
                        verdict_dir: str,
                        manifest_rows: List[Dict[str, Any]],
                        executor: Optional[Executor] = None,
                        capability_checker: Optional[Checker] = None,
                        receipts_dir: Optional[str] = None,
                        governance_context: Optional[Dict[str, str]] = None,
                        request_id: Optional[str] = None,
                        authority_keyring: Optional[Dict[str, bytes]] = None,
                        now: Optional[datetime] = None) -> Dict[str, Any]:
    """Interpret a natural-language intent and route it.

    Returns {"type": "clarification", "clarification": {...}} when the
    interpretation is not deterministic -- nothing executes.
    Returns {"type": "receipt", "receipt": {...}} for deterministic requests,
    routed through muse_adapter.submit (the existing membrane).

    `governance_context`, when given, must come from outside the bridge
    (human approval / future issuer). The bridge never manufactures one.

    `authority_keyring` pins the governance authority keys the adapter
    verifies against (S2-03: NO VERIFIED GOVERNANCE -> NO EXECUTION). When
    omitted the adapter resolves the pinned set from the local keystore.
    """
    now = now or datetime.now(timezone.utc)
    interp = interpreter(intent)

    if not interp.deterministic or not interp.operation:
        clar = ClarificationRequest(
            interpreted_operation=interp.operation,
            inferred_scope=dict(interp.scope),
            missing_information=list(interp.missing_information),
            reason=interp.reason or "deterministic execution cannot be established",
        )
        return {"type": "clarification", "clarification": clar.as_dict()}

    raw: Dict[str, Any] = {
        "operation": interp.operation,
        "parameters": dict(interp.parameters),
        "scope": dict(interp.scope),
    }
    if request_id is not None:
        raw["request_id"] = request_id
    if governance_context is not None:
        raw["governance_context"] = dict(governance_context)

    request = build_request(raw)
    receipt = submit(request,
                     verdict_dir=verdict_dir,
                     manifest_rows=manifest_rows,
                     executor=executor,
                     capability_checker=capability_checker,
                     receipts_dir=receipts_dir,
                     authority_keyring=authority_keyring,
                     now=now)
    return {"type": "receipt", "receipt": receipt}
