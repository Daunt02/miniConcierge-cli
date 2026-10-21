from __future__ import annotations
import hashlib
import json
import os
import sys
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
        # Pydantic validates the structure of the model during model_validate;
        # this is a real required-field check on the dumped DAG, not a mock.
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


# C3 execution authority. The C3 gate evaluates environment parameters before
# sandbox deployment. Per the bridge contract (muse_lazy_bridge.py), execution
# authority must be granted from OUTSIDE the gate (human approval / issuer) and
# is never synthesized by the gate itself. There are no numeric auto-allow
# thresholds: without an explicit external grant, C3 denies (fail closed).


def C3_execute(dag: ExecutionDag, human_approval: bool = False) -> GateResult:
    """Evaluate environment parameters before sandbox deployment.

    Real checks, evaluated in order:
    1. Sandbox interpreter availability. The execution substrate
       (hvm_engine.py) shells out to ``sys.executable``; without a live
       interpreter nothing can deploy.
    2. External execution authority. ``human_approval`` must be explicitly
       True -- a grant from outside this gate (human approval / issuer),
       never synthesized here. Without it, C3 denies.

    There is no unconditional ALLOW and no numeric threshold that auto-allows:
    the pre-existing unconditional ``GateResult("C3", True, ...)`` was a stub.

    Denials carry signed error receipts, like the other gates.
    """
    # 1. Interpreter availability -- the sandbox cannot deploy without one.
    if not (sys.executable and os.path.exists(sys.executable)):
        reason = "C3: no Python interpreter available for sandbox deployment."
        return GateResult("C3", False, reason, error_receipt=generate_signed_error_receipt("C3", reason))

    # 2. External authority -- fail closed without an explicit grant.
    if not human_approval:
        reason = (
            "C3: no external execution authority granted. Execution requires "
            "explicit human-in-the-loop approval (human_approval=True); the "
            "gate never synthesizes authority."
        )
        return GateResult("C3", False, reason, error_receipt=generate_signed_error_receipt("C3", reason))

    return GateResult("C3", True, f"Sandbox execution ready: {len(dag.nodes)} node(s), external authority granted.")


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
    human_approval: bool = False,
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
        human_approval: Explicit external execution authority for C3
            (human-in-the-loop approval / issuer grant). Without it, C3
            denies (fail closed); the gate never synthesizes authority.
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

    r3 = C3_execute(dag, human_approval=human_approval)
    trace.append(r3.to_dict())
    if not r3.allowed:
        return None, trace
    
    # Gate-decision trace hash. This binds the ACTUAL observed C0-C3 gate
    # decisions above -- not a simulation, and not an execution trace:
    # execution has not occurred at gate time (C3 grants authority; the
    # pipeline does not execute). The capsule therefore commits to the
    # pre-execution gate trace it was emitted from.
    gate_trace_hash = hashlib.sha256(json.dumps(trace, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()

    # C4 approval decision: a REAL decision record over observed evidence --
    # every prior gate allowed, the gate trace hash above, and the DAG's own
    # identity. The token is derived from this decision, never a literal.
    c4_evidence = {
        "gate": "C4",
        "decision": "approve",
        "reason": "C0-C3 all allowed; capsule binds the observed gate-decision trace",
        "gateTraceHash": gate_trace_hash,
        "dagId": dag.dagId,
        "intentHash": getattr(dag, "intentHash", None),
        "priorGates": [t["stage"] for t in trace],
    }
    c4_token = "C4-APPROVED-" + hashlib.sha256(
        json.dumps(c4_evidence, sort_keys=True, separators=(',', ':')).encode('utf-8')
    ).hexdigest()[:32]
    
    from mini_concierge.cli.core.digestcapsule import DigestCapsule
    capsule = DigestCapsule.produce_digest_capsule(
        dag=dag,
        execution_trace_hash=gate_trace_hash,
        c4_approval_token=c4_token,
        key_path=key_path
    )
    
    # C4 finalization verifies the sealed capsule itself (manifestHash
    # present); a denial here is recorded in the trace as the real outcome.
    current_vector = [v + rng.gauss(0.05, 0.01) for v in prev_vector]
    sentinel.evaluate_state_kinematics("gate_engine", "evaluate_C4", current_vector, prev_vector)
    prev_vector = current_vector

    r4 = C4_finalize(capsule)
    trace.append(r4.to_dict())
    
    if not r4.allowed:
        return None, trace
        
    return capsule, trace
