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

from enum import Enum
from typing import Dict, Any, List, Optional
import time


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


class BoundaryIsolationEnforcer:
    """Enforces absolute architectural boundary between WebAllowed and ToolsAllowed."""

    @staticmethod
    def validate_action(action_type: str, boundary: BoundaryType) -> Dict[str, Any]:
        web_epistemic_actions = {"FETCH_URL", "EXTRACT_TABLE", "SCRAPE_TEXT", "SEARCH_WEB", "PARSE_HTML"}
        tools_causal_actions = {"WRITE_FILE", "EXEC_COMMAND", "MUTATE_DB", "TRANSACT_FUNDS", "SEND_API"}
        known_actions = web_epistemic_actions | tools_causal_actions

        # Deny-by-default: unknown action types are never allowed.
        if action_type not in known_actions:
            return {
                "allowed": False,
                "reason": f"Denied: unknown action type '{action_type}' (deny-by-default)."
            }

        if boundary == BoundaryType.WEB_ALLOWED and action_type in tools_causal_actions:
            return {
                "allowed": False,
                "reason": f"Violation: Causal action '{action_type}' prohibited in WebAllowed epistemic boundary."
            }

        if boundary == BoundaryType.WEB_ALLOWED and action_type in web_epistemic_actions:
            return {
                "allowed": True,
                "reason": f"Epistemic action '{action_type}' within WebAllowed boundary."
            }

        if boundary == BoundaryType.TOOLS_ALLOWED and action_type in web_epistemic_actions:
            # Epistemic actions allowed within tools, but flagged for provenance
            return {
                "allowed": True,
                "reason": f"Epistemic action '{action_type}' within ToolsAllowed domain."
            }

        if boundary == BoundaryType.TOOLS_ALLOWED and action_type in tools_causal_actions:
            return {
                "allowed": True,
                "reason": f"Causal action '{action_type}' within ToolsAllowed domain."
            }

        if boundary == BoundaryType.READ_ONLY:
            # Read-only boundary: epistemic reads allowed, all causal denied.
            if action_type in tools_causal_actions:
                return {
                    "allowed": False,
                    "reason": f"Violation: Causal action '{action_type}' prohibited in ReadOnly boundary."
                }
            return {
                "allowed": True,
                "reason": f"Epistemic action '{action_type}' within ReadOnly boundary."
            }

        # BoundaryType.NONE and anything else: deny everything. A boundary of
        # NONE grants no authority; fail closed.
        return {
            "allowed": False,
            "reason": f"Denied: action '{action_type}' not permitted under boundary '{boundary.value}'."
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
    """Parses intake handle strings like FLRT.Kairos.SalesAssist... into structural
    metadata. Parsed ceilings/boundaries from an UNAUTHENTICATED string are capped
    at C2_SIMULATION / READ_ONLY and labeled simulation-only: a caller-supplied
    string can never self-grant real authority. Higher ceilings require an explicit
    authenticated authority attestation (authority=...).
    """

    # Ceilings this actuator may grant without authenticated attestation.
    _UNAUTHENTICATED_MAX_CEILING = GovernanceCeiling.C2_SIMULATION
    _UNAUTHENTICATED_BOUNDARY = BoundaryType.READ_ONLY

    def parse_handle(
        self,
        handle_string: str,
        authority: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        parts = handle_string.split(".")
        domain = parts[0].upper() if parts else "DEFAULT"
        mode = parts[1].upper() if len(parts) >= 2 else "STANDARD"

        if authority is not None:
            ceiling = self._coerce_ceiling(authority.get("ceiling"))
            boundary = self._coerce_boundary(authority.get("boundary"))
            attested_by = authority.get("attested_by", "unknown")
            return {
                "handle": handle_string,
                "domain": domain,
                "mode": mode,
                "max_ceiling": ceiling,
                "boundary": boundary,
                "authority": f"authenticated:{attested_by}",
                "simulation_only": False,
            }

        # Unauthenticated: structural parse only, capped, labeled simulation-only.
        return {
            "handle": handle_string,
            "domain": domain,
            "mode": mode,
            "max_ceiling": self._UNAUTHENTICATED_MAX_CEILING,
            "boundary": self._UNAUTHENTICATED_BOUNDARY,
            "authority": "unauthenticated",
            "simulation_only": True,
        }

    @staticmethod
    def _coerce_ceiling(value: Any) -> GovernanceCeiling:
        if isinstance(value, GovernanceCeiling):
            return value
        try:
            return GovernanceCeiling(str(value))
        except ValueError:
            return GovernanceCeiling.C2_SIMULATION

    @staticmethod
    def _coerce_boundary(value: Any) -> BoundaryType:
        if isinstance(value, BoundaryType):
            return value
        try:
            return BoundaryType(str(value))
        except ValueError:
            return BoundaryType.READ_ONLY


class IdempotencyRollbackManager:
    """Requires declared idempotency keys or compensation plans for WRITE/TRANSACT effects."""

    def validate_effect(self, effect_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if effect_type in {"WRITE", "TRANSACT", "MUTATE"}:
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
        if effect_type != "TRANSACT":
            return {"passed": True, "reason": "Non-TRANSACT action bypasses dual-control gate."}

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
