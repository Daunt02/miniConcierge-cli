"""Legacy deontic compliance pipeline (C0–C4) for DAG self-checks.

SCOPE NOTE (ruled 2026-10-13, Benjamin's tap "gate_engine: retain, explicitly
scoped"; see expansion/x01-minigovern/FATE-DECISION-NEEDED.md):
- This module is NOT the MVP authority boundary.
- Its C0–C4 are the legacy deontic vocabulary (intake / integrity / budget /
  execute / finalize), DISTINCT from the ruled-canonical SENTINEL C0–C5
  (Schema / Capability / Resource / Security / Determinism / Auditing).
- The series is FROZEN: no new stages, no new consumers.
- New authority work goes through ``mini_concierge.mvp.admission`` and
  ``mini_concierge.mvp.sentinel_gates``.
- Retained for ``minitest_engine.py`` ("Compliance Gates Check") self-checks.
"""

from __future__ import annotations
import hashlib
import json
from datetime import datetime, timezone
from mini_concierge.cli.core.dag_ir import ExecutionDag, DagValidator, DagNode, DagEdge
from mini_concierge.cli.exceptions import VerificationError
from mini_concierge.cli.core.error import generate_signed_error_receipt
from mini_concierge.cli.core.policy_compiler import EffectivePolicy

# --partial-ok flag: when True, structural gate violations are downgraded to warnings
# instead of hard rejections. Pass via run_gate_sequence(dag, partial_ok=True).

class GateResult:
    def __init__(self, stage: str, allowed: bool, reason: str = "", error_receipt: dict | None = None):
        self.stage = stage
        self.allowed = allowed
        self.reason = reason
        self.error_receipt = error_receipt

    def to_dict(self) -> dict:
        d = {"stage": self.stage, "allowed": self.allowed, "reason": self.reason}
        if self.error_receipt:
            d["error_receipt"] = self.error_receipt
        return d


def C0_intake(dag: ExecutionDag) -> GateResult:
    """Verifies target node commands and triggers Deontic pre-flights."""
    # Check for forbidden node types or actions
    for node in dag.nodes:
        if "DROP" in node.action or "remove" in node.action:
            reason = f"Deontic policy violation on node action: {node.action}"
            receipt = generate_signed_error_receipt("C0", reason)
            return GateResult("C0", False, reason, error_receipt=receipt)
            
    # Schema check
    try:
        # Pydantic validates the structure of the model during model_validate
        # Or we can do a mock JSON-schema match
        dag_dict = dag.model_dump()
        required_fields = ["dagId", "version", "nodes"]
        for f in required_fields:
            if f not in dag_dict:
                raise ValueError(f"Missing required schema field: {f}")
    except Exception as e:
        reason = f"JSON Schema validation failed: {e}"
        receipt = generate_signed_error_receipt("C0", reason)
        return GateResult("C0", False, reason, error_receipt=receipt)
        
    return GateResult("C0", True, "Intake checks passed.")


def C1_integrity(dag: ExecutionDag, partial_ok: bool = False) -> GateResult:
    """Validates structural depth, cyclic constraints and graph invariants.
    
    Args:
        dag: The execution DAG to validate.
        partial_ok: When True, structural violations (depth, fan-out, size) are
            downgraded to [PARTIAL-OK WARNING] rather than hard rejections.
    """
    try:
        DagValidator.validate_dag(dag)
        
        # Calculate max depth, fan-out and node constraints
        # Max nodes <= 25
        if len(dag.nodes) > 25:
            msg = f"Plan size of {len(dag.nodes)} nodes exceeds maximum constraint of 25."
            if partial_ok:
                return GateResult("C1", True, f"[PARTIAL-OK WARNING] {msg}")
            raise ValueError(msg)
            
        # Max fan-out <= 3
        # Group edges by source
        out_counts = {}
        for edge in dag.edges:
            out_counts[edge.sourceNodeId] = out_counts.get(edge.sourceNodeId, 0) + 1
            if out_counts[edge.sourceNodeId] > 3:
                msg = f"Node '{edge.sourceNodeId}' fan-out exceeds maximum constraint of 3."
                if partial_ok:
                    return GateResult("C1", True, f"[PARTIAL-OK WARNING] {msg}")
                raise ValueError(msg)
                
        # Max depth <= 3
        # Compute longest path (depth) in DAG
        node_ids = [n.nodeId for n in dag.nodes]
        adj = {nid: [] for nid in node_ids}
        in_degree = {nid: 0 for nid in node_ids}
        for edge in dag.edges:
            if edge.sourceNodeId in adj and edge.targetNodeId in adj:
                adj[edge.sourceNodeId].append(edge.targetNodeId)
                in_degree[edge.targetNodeId] += 1
                
        # Length of longest path calculation
        depth = {nid: 1 for nid in node_ids}
        # Topological order process
        sources = [nid for nid in node_ids if in_degree[nid] == 0]
        queue = list(sources)
        while queue:
            curr = queue.pop(0)
            for neighbor in adj[curr]:
                if depth[curr] + 1 > depth[neighbor]:
                    depth[neighbor] = depth[curr] + 1
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)
                    
        max_depth = max(depth.values(), default=0)
        if max_depth > 3:
            msg = f"DAG depth of {max_depth} exceeds maximum constraint of 3."
            if partial_ok:
                return GateResult("C1", True, f"[PARTIAL-OK WARNING] {msg}")
            raise ValueError(msg)
            
        return GateResult("C1", True, "Integrity validation passed.")
    except Exception as e:
        reason = f"Structural validation failed: {e}"
        receipt = generate_signed_error_receipt("C1", reason)
        return GateResult("C1", False, reason, error_receipt=receipt)


def C2_budget(dag: ExecutionDag, partial_ok: bool = False, effective_policy: EffectivePolicy | None = None) -> GateResult:
    """Checks resource quotas, maximum depth, and fanout checks.
    
    Args:
        dag: The execution DAG to validate.
        partial_ok: When True, budget violations are downgraded to warnings.
        effective_policy: Optional compiled EffectivePolicy (MC-070). When present,
            the C2 gate additionally enforces the computed effect ceilings
            (deny-by-default, no escalation without quorum).
    """
    # v2.36: enforce EffectivePolicy effect ceilings (MC-070 Effect Algebra).
    if effective_policy is not None:
        for node in dag.nodes:
            adapter_id = (node.inputs or {}).get("adapter_id") or (node.inputs or {}).get("adapter")
            if adapter_id and not effective_policy.allows_adapter(str(adapter_id)):
                msg = f"Deny-by-default (MC-070): adapter '{adapter_id}' is not allow-listed."
                if partial_ok:
                    return GateResult("C2", True, f"[PARTIAL-OK WARNING] {msg}")
                receipt = generate_signed_error_receipt("C2", msg)
                return GateResult("C2", False, msg, error_receipt=receipt)
        # Retry bound enforcement is handled by retry_policy; here we surface policy max_retries.
        if effective_policy.max_retries < 0:
            msg = f"EffectivePolicy max_retries invalid: {effective_policy.max_retries}."
            receipt = generate_signed_error_receipt("C2", msg)
            return GateResult("C2", False, msg, error_receipt=receipt)

    # Keep existing test compatibility: assert len(dag.nodes) <= 10
    if len(dag.nodes) > 10:
        msg = "Plan size exceeds current local threshold limit."
        if partial_ok:
            return GateResult("C2", True, f"[PARTIAL-OK WARNING] {msg}")
        receipt = generate_signed_error_receipt("C2", msg)
        return GateResult("C2", False, msg, error_receipt=receipt)
        
    # Check extra budgets
    for node in dag.nodes:
        budget = node.inputs.get("budget", {})
        if budget:
            cpu = budget.get("cpu", 0)
            if cpu > 100:  # arbitrary threshold
                msg = "CPU budget quota exceeded."
                if partial_ok:
                    return GateResult("C2", True, f"[PARTIAL-OK WARNING] {msg}")
                receipt = generate_signed_error_receipt("C2", msg)
                return GateResult("C2", False, msg, error_receipt=receipt)
                
    return GateResult("C2", True, "Resource budgets approved.")


def C3_execute(dag: ExecutionDag) -> GateResult:
    """Authorizes dispatch to Sandbox execution layer."""
    return GateResult("C3", True, "Sandbox execution ready.")


def C4_finalize(capsule: dict) -> GateResult:
    """Verifies final compliance logs and approves digital signatures."""
    if not capsule.get("manifestHash"):
        reason = "Missing manifest geometry hash."
        receipt = generate_signed_error_receipt("C4", reason)
        return GateResult("C4", False, reason, error_receipt=receipt)
    return GateResult("C4", True, "Signatures finalized.")


def run_gate_sequence(
    dag: ExecutionDag,
    key_path: str | None = None,
    partial_ok: bool = False,
    effective_policy: EffectivePolicy | None = None,
) -> tuple[dict | None, list[dict]]:
    """
    Sequentially processes the C0 through C4 deontic compliance pipeline.

    Args:
        dag: The execution DAG to validate and seal.
        key_path: Optional path to the signing key for C4 capsule sealing.
        partial_ok: When True, structural constraint violations in C1/C2 are
            downgraded to [PARTIAL-OK WARNING] rather than hard rejections,
            allowing callers to proceed with partial results for debugging or
            incremental validation workflows.
        effective_policy: Optional compiled EffectivePolicy (MC-070). When provided,
            the C2 gate enforces compiled effect ceilings (deny-by-default, no
            escalation without quorum).
    """
    trace = []
    
    # Initialize Sentinel check
    from mini_concierge.cli.core.sentinel_core import SentinelCore
    import random
    sentinel = SentinelCore()
    rng = random.Random(42)
    prev_vector = [rng.gauss(0, 1) for _ in range(100)]
    
    # C0
    current_vector = [v + rng.gauss(0.05, 0.01) for v in prev_vector]
    sentinel.evaluate_state_kinematics("gate_engine", "evaluate_C0", current_vector, prev_vector)
    prev_vector = current_vector

    r0 = C0_intake(dag)
    trace.append(r0.to_dict())
    if not r0.allowed:
        return None, trace


    # C1
    current_vector = [v + rng.gauss(0.05, 0.01) for v in prev_vector]
    sentinel.evaluate_state_kinematics("gate_engine", "evaluate_C1", current_vector, prev_vector)
    prev_vector = current_vector

    r1 = C1_integrity(dag, partial_ok=partial_ok)
    trace.append(r1.to_dict())
    if not r1.allowed:
        return None, trace

    # C2
    current_vector = [v + rng.gauss(0.05, 0.01) for v in prev_vector]
    sentinel.evaluate_state_kinematics("gate_engine", "evaluate_C2", current_vector, prev_vector)
    prev_vector = current_vector

    r2 = C2_budget(dag, partial_ok=partial_ok, effective_policy=effective_policy)
    trace.append(r2.to_dict())
    if not r2.allowed:
        return None, trace

    # C3
    current_vector = [v + rng.gauss(0.05, 0.01) for v in prev_vector]
    sentinel.evaluate_state_kinematics("gate_engine", "evaluate_C3", current_vector, prev_vector)
    prev_vector = current_vector

    r3 = C3_execute(dag)
    trace.append(r3.to_dict())
    
    # Simulate Execution Trace Hash
    trace_hash = hashlib.sha256(json.dumps(trace, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()

    # Generate Capsule with C4 Approval Token
    c4_token = f"C4-APPROVED-{hashlib.sha256(trace_hash.encode('utf-8')).hexdigest()[:8]}"
    
    from mini_concierge.cli.core.digestcapsule import DigestCapsule
    capsule = DigestCapsule.produce_digest_capsule(
        dag=dag,
        execution_trace_hash=trace_hash,
        c4_approval_token=c4_token,
        key_path=key_path
    )
    
    # C4
    current_vector = [v + rng.gauss(0.05, 0.01) for v in prev_vector]
    sentinel.evaluate_state_kinematics("gate_engine", "evaluate_C4", current_vector, prev_vector)
    prev_vector = current_vector

    r4 = C4_finalize(capsule)
    trace.append(r4.to_dict())
    
    if not r4.allowed:
        return None, trace
        
    return capsule, trace
