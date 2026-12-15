"""
Pillar II: Epistemic and Causal Boundaries (miniConcierge Integration)

Features implemented:
7. Strict Epistemic/Causal Isolation (WebAllowed vs ToolsAllowed)
8. S0 Contract Enforcement
9. Portal Handle Actuation
10. Dynamic Governance Ceilings
11. Idempotency and Rollback Mandates
12. Dual-Control TRANSACT Gating
13. Hard Budget Exhaustion Halts
"""

import time
from enum import Enum
from typing import Any, Dict, List, Optional


class BoundaryType(str, Enum):
    WEB_ALLOWED = "WebAllowed"
    TOOLS_ALLOWED = "ToolsAllowed"
    READ_ONLY = "ReadOnly"
    NONE = "None"


class GovernanceCeiling(str, Enum):
    C0_PARSING = "C0"
    C1_SCHEMA = "C1"
    C2_SIMULATION = "C2"
    C3_EPISTEMIC = "C3"
    C4_SEALED = "C4"


# --- SGI-002: namespaced gate/ceiling labels (C3 has >=5 meanings estate-wide;
# bare "C3" must not appear in new contracts). Wire values are namespaced.
GATE_SENTINEL_C3_EPISTEMIC = "sentinel-gate/C3-epistemic"
GATE_SENTINEL_C3_CAUSAL = "sentinel-gate/C3-causal"
GATE_SENTINEL_C3_DUAL_CONTROL = "sentinel-gate/C3-dual-control"
GATE_SENTINEL_C1_INVARIANTS = "sentinel-gate/C1-invariants"
GATE_SENTINEL_SLM_VETO = "sentinel-gate/slm-veto"
GATE_SENTINEL_EFFECT_UNKNOWN = "sentinel-gate/effect-unknown"
GATE_SENTINEL_CEILING = "sentinel-gate/ceiling"
CEILING_NS = {
    GovernanceCeiling.C0_PARSING: "sentinel-ceiling/C0-parsing",
    GovernanceCeiling.C1_SCHEMA: "sentinel-ceiling/C1-schema",
    GovernanceCeiling.C2_SIMULATION: "sentinel-ceiling/C2-simulation",
    GovernanceCeiling.C3_EPISTEMIC: "sentinel-ceiling/C3-epistemic",
    GovernanceCeiling.C4_SEALED: "sentinel-ceiling/C4-sealed",
}

# --- SGI-002: closed effect vocabulary. Every gate keys on EffectKind via
# classify_effect(); unknown actions fail closed. TRANSACT_FUNDS maps into
# the TRANSACT kind (documented choice: mapping, not rejection, so legacy
# callers get dual-control + idempotency instead of silent bypass).
class EffectKind(str, Enum):
    READ = "READ"          # epistemic/read-only actions
    WRITE = "WRITE"
    MUTATE = "MUTATE"
    EXECUTE = "EXECUTE"
    SEND = "SEND"
    TRANSACT = "TRANSACT"


ACTION_TO_EFFECT = {
    # epistemic / read
    "FETCH_URL": EffectKind.READ,
    "EXTRACT_TABLE": EffectKind.READ,
    "SCRAPE_TEXT": EffectKind.READ,
    "SEARCH_WEB": EffectKind.READ,
    "PARSE_HTML": EffectKind.READ,
    "READ": EffectKind.READ,
    # causal
    "WRITE_FILE": EffectKind.WRITE,
    "WRITE": EffectKind.WRITE,
    "MUTATE_DB": EffectKind.MUTATE,
    "MUTATE": EffectKind.MUTATE,
    "EXEC_COMMAND": EffectKind.EXECUTE,
    "SEND_API": EffectKind.SEND,
    "TRANSACT": EffectKind.TRANSACT,
    "TRANSACT_FUNDS": EffectKind.TRANSACT,
}

CAUSAL_EFFECTS = frozenset({EffectKind.WRITE, EffectKind.MUTATE, EffectKind.EXECUTE, EffectKind.SEND, EffectKind.TRANSACT})
# SGI-002 hardening: every causal kind requires idempotency key or rollback plan
# (previously only WRITE/TRANSACT/MUTATE, which TRANSACT_FUNDS evaded).
IDEMPOTENCY_REQUIRED_EFFECTS = CAUSAL_EFFECTS
DUAL_CONTROL_EFFECTS = frozenset({EffectKind.TRANSACT})

# --- SGI-002 landing fix IV-SGI2-1: ceiling enforcement. GovernanceCeiling
# ordering is C0 < C1 < C2 < C3 < C4. Each EffectKind requires a minimum
# ceiling; the engine denies when the active ceiling ranks below it, so an
# internally inconsistent artifact (e.g. C0/C2 ceiling + ToolsAllowed) can
# no longer execute causal effects bindingly. READ is epistemic (floor C0);
# causal kinds require C3_EPISTEMIC; TRANSACT (the dual-control class)
# requires C4_SEALED.
CEILING_RANK = {
    GovernanceCeiling.C0_PARSING: 0,
    GovernanceCeiling.C1_SCHEMA: 1,
    GovernanceCeiling.C2_SIMULATION: 2,
    GovernanceCeiling.C3_EPISTEMIC: 3,
    GovernanceCeiling.C4_SEALED: 4,
}
EFFECT_MIN_CEILING = {
    EffectKind.READ: GovernanceCeiling.C0_PARSING,
    EffectKind.WRITE: GovernanceCeiling.C3_EPISTEMIC,
    EffectKind.MUTATE: GovernanceCeiling.C3_EPISTEMIC,
    EffectKind.EXECUTE: GovernanceCeiling.C3_EPISTEMIC,
    EffectKind.SEND: GovernanceCeiling.C3_EPISTEMIC,
    EffectKind.TRANSACT: GovernanceCeiling.C4_SEALED,
}


def ceiling_permits(ceiling: GovernanceCeiling, effect: EffectKind) -> bool:
    """True iff `ceiling` ranks at or above the minimum ceiling for `effect`."""
    return CEILING_RANK[ceiling] >= CEILING_RANK[EFFECT_MIN_CEILING[effect]]


def classify_effect(action_type: str):
    """Return the EffectKind for an action string, or None if unknown (fail closed)."""
    if not isinstance(action_type, str):
        return None
    return ACTION_TO_EFFECT.get(action_type)


class BoundaryIsolationEnforcer:
    """Enforces absolute architectural boundary between WebAllowed and ToolsAllowed."""

    @staticmethod
    def validate_action(action_type: str, boundary: BoundaryType) -> Dict[str, Any]:
        # SGI-002: closed effect vocabulary — unknown actions fail closed.
        effect = classify_effect(action_type)
        if effect is None:
            return {
                "allowed": False,
                "effect": None,
                "reason": f"Unknown effect '{action_type}': not in closed effect vocabulary; denied."
            }

        if boundary == BoundaryType.NONE:
            return {"allowed": False, "effect": effect.value,
                    "reason": f"Boundary 'None' permits no actions; '{action_type}' denied."}

        if boundary == BoundaryType.READ_ONLY and effect in CAUSAL_EFFECTS:
            return {"allowed": False, "effect": effect.value,
                    "reason": f"Violation: causal effect '{effect.value}' ('{action_type}') prohibited in ReadOnly boundary."}

        if boundary == BoundaryType.WEB_ALLOWED and effect in CAUSAL_EFFECTS:
            return {
                "allowed": False,
                "effect": effect.value,
                "reason": f"Violation: causal effect '{effect.value}' ('{action_type}') prohibited in WebAllowed epistemic boundary."
            }

        if boundary == BoundaryType.TOOLS_ALLOWED and effect == EffectKind.READ:
            # Epistemic actions allowed within tools, but flagged for provenance
            return {
                "allowed": True,
                "effect": effect.value,
                "reason": f"Epistemic action '{action_type}' within ToolsAllowed domain."
            }

        return {
            "allowed": True,
            "effect": effect.value,
            "reason": f"Action '{action_type}' (effect {effect.value}) complies with boundary '{boundary.value}'."
        }


class S0ContractEnforcer:
    """Blocks any execution violating explicitly declared S0 Execution Contract."""

    def __init__(self, s0_contract: Dict[str, Any]):
        self.s0_contract = s0_contract

    def validate_execution_request(self, request: Dict[str, Any]) -> Dict[str, Any]:
        required_keys = self.s0_contract.get("required_keys", [])
        forbidden_capabilities = set(self.s0_contract.get("forbidden_capabilities", []))

        # Check required contract keys
        for key in required_keys:
            if key not in request:
                return {
                    "valid": False,
                    "reason": f"S0 Contract Violation: missing required field '{key}'"
                }

        # Check requested capabilities against forbidden list
        requested_caps = set(request.get("capabilities", []))
        overlap = requested_caps.intersection(forbidden_capabilities)
        if overlap:
            return {
                "valid": False,
                "reason": f"S0 Contract Violation: forbidden capabilities requested: {list(overlap)}"
            }

        return {"valid": True, "reason": "S0 Contract satisfied."}


class PortalHandleActuator:
    """SGI-002: portal handles are intake labels, NOT authority.

    Previously this class derived governance ceilings (C4_SEALED /
    TOOLS_ALLOWED) from substrings of the handle string — an authority path
    from unauthenticated text. That path is removed. parse_handle now
    returns a simulation-labeled, non-binding configuration. Real
    ceilings/boundaries derive only from a verified authorization artifact
    supplied by the caller (see resolve_authority); this module verifies
    artifact shape only — issuance/verification of authorization artifacts
    is miniGovern's authority, never SENTINEL's.
    """

    ASSURANCE_LABEL = "SIMULATION"

    def parse_handle(self, handle_string: str) -> Dict[str, Any]:
        parts = handle_string.split(".") if isinstance(handle_string, str) else []
        domain = parts[0].upper() if parts else "default"
        mode = parts[1].upper() if len(parts) > 1 else "standard"
        return {
            "handle": handle_string,
            "domain": domain,
            "mode": mode,
            "max_ceiling": GovernanceCeiling.C2_SIMULATION,
            "boundary": BoundaryType.READ_ONLY,
            "assurance": self.ASSURANCE_LABEL,
            "binding": False,
            "authority_source": "none: handle strings carry no authority (SGI-002)",
        }

    @staticmethod
    def resolve_authority(authorization: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Validate the shape of a caller-supplied verified authorization artifact.

        Returns {"max_ceiling", "boundary",
        "assurance": "SHAPE-VALIDATED-ARTIFACT", "binding": True} or None.
        An artifact must carry a non-empty 'authorization_ref' (miniGovern
        issuance reference) plus explicit 'max_ceiling' and 'boundary'
        values from the closed enums. Anything else is not authority.
        Label honesty (SGI-002 landing fix): only artifact *shape* is
        validated here; issuance verification against miniGovern is
        SGI-004's to add, so the assurance label must not claim more.
        """
        if not isinstance(authorization, dict):
            return None
        ref = authorization.get("authorization_ref")
        if not isinstance(ref, str) or not ref.strip():
            return None
        try:
            ceiling = GovernanceCeiling(authorization.get("max_ceiling"))
            boundary = BoundaryType(authorization.get("boundary"))
        except Exception:
            return None
        return {
            "max_ceiling": ceiling,
            "boundary": boundary,
            "assurance": "SHAPE-VALIDATED-ARTIFACT",
            "binding": True,
            "authorization_ref": ref,
        }


class IdempotencyRollbackManager:
    """Requires declared idempotency keys or compensation plans for WRITE/TRANSACT effects."""

    def validate_effect(self, effect_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        # SGI-002: key on the closed EffectKind vocabulary. Unknown effects
        # fail closed here as well (defense in depth behind the boundary gate).
        effect = classify_effect(effect_type)
        if effect is None:
            return {"valid": False,
                    "reason": f"Unknown effect '{effect_type}': not in closed effect vocabulary; denied."}
        if effect in IDEMPOTENCY_REQUIRED_EFFECTS:
            idempotency_key = payload.get("idempotency_key")
            rollback_plan = payload.get("rollback_plan")

            if not idempotency_key and not rollback_plan:
                return {
                    "valid": False,
                    "reason": f"Idempotency Mandate Violation: effect '{effect_type}' must provide idempotency_key or rollback_plan."
                }

        return {"valid": True, "reason": "Idempotency requirements satisfied."}


class DualControlGate:
    """Halts execution for irreversible TRANSACT effects until explicit multi-party approval is recorded."""

    def __init__(self):
        self.approvals: Dict[str, List[str]] = {}

    def register_approval(self, transaction_id: str, approver_id: str):
        if transaction_id not in self.approvals:
            self.approvals[transaction_id] = []
        if approver_id not in self.approvals[transaction_id]:
            self.approvals[transaction_id].append(approver_id)

    def evaluate_gate(self, transaction_id: str, effect_type: str, required_approvers: int = 2) -> Dict[str, Any]:
        # SGI-002: key on EffectKind so TRANSACT_FUNDS (mapped to TRANSACT)
        # cannot evade dual control. Unknown effects fail closed.
        effect = classify_effect(effect_type)
        if effect is None:
            return {"passed": False, "reason": f"Unknown effect '{effect_type}': not in closed effect vocabulary; denied."}
        if effect not in DUAL_CONTROL_EFFECTS:
            return {"passed": True, "reason": f"Effect {effect.value} does not require dual control."}

        approver_list = self.approvals.get(transaction_id, [])
        if len(approver_list) >= required_approvers:
            return {
                "passed": True,
                "reason": f"Dual-control gate passed ({len(approver_list)}/{required_approvers} approvals).",
                "approvers": approver_list
            }

        return {
            "passed": False,
            "reason": f"HALTED: Dual-control required. {len(approver_list)}/{required_approvers} approvals recorded.",
            "approvers": approver_list
        }


class HardBudgetMonitor:
    """Immediately terminates execution and emits partial receipt when time, call, or size budgets are reached."""

    def __init__(self, max_calls: int = 100, max_bytes: int = 10485760, max_time_sec: float = 60.0):
        self.max_calls = max_calls
        self.max_bytes = max_bytes
        self.max_time_sec = max_time_sec

        self.calls_used = 0
        self.bytes_used = 0
        self.start_time = time.time()

    def record_usage(self, bytes_transferred: int = 0) -> Dict[str, Any]:
        self.calls_used += 1
        self.bytes_used += bytes_transferred
        elapsed = time.time() - self.start_time

        exceeded = []
        if self.calls_used > self.max_calls:
            exceeded.append(f"Calls limit exceeded ({self.calls_used}/{self.max_calls})")
        if self.bytes_used > self.max_bytes:
            exceeded.append(f"Bytes limit exceeded ({self.bytes_used}/{self.max_bytes})")
        if elapsed > self.max_time_sec:
            exceeded.append(f"Time budget exceeded ({round(elapsed, 2)}s/{self.max_time_sec}s)")

        if exceeded:
            return {
                "halted": True,
                "reasons": exceeded,
                "partial_receipt": {
                    "calls": self.calls_used,
                    "bytes": self.bytes_used,
                    "elapsed_sec": round(elapsed, 3),
                    "status": "BUDGET_EXHAUSTED_HALT"
                }
            }

        return {
            "halted": False,
            "calls_used": self.calls_used,
            "bytes_used": self.bytes_used,
            "elapsed_sec": round(elapsed, 3)
        }
