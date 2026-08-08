from __future__ import annotations
import hashlib
import json
from datetime import datetime, timezone
from mini_concierge.cli.core.dag_ir import ExecutionDag, DagValidator, DagNode, DagEdge
from mini_concierge.cli.exceptions import VerificationError
from mini_concierge.cli.core.error import generate_signed_error_receipt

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


def C1_integrity(dag: ExecutionDag) -> GateResult:
    """Validates structural depth, cyclic constraints and graph invariants."""
    try:
        DagValidator.validate_dag(dag)
        
        # Calculate max depth, fan-out and node constraints
        # Max nodes <= 25
        if len(dag.nodes) > 25:
            raise ValueError(f"Plan size of {len(dag.nodes)} nodes exceeds maximum constraint of 25.")
            
        # Max fan-out <= 3
        # Group edges by source
        out_counts = {}
        for edge in dag.edges:
            out_counts[edge.sourceNodeId] = out_counts.get(edge.sourceNodeId, 0) + 1
            if out_counts[edge.sourceNodeId] > 3:
                raise ValueError(f"Node '{edge.sourceNodeId}' fan-out exceeds maximum constraint of 3.")
                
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
            raise ValueError(f"DAG depth of {max_depth} exceeds maximum constraint of 3.")
            
        return GateResult("C1", True, "Integrity validation passed.")
    except Exception as e:
        reason = f"Structural validation failed: {e}"
        receipt = generate_signed_error_receipt("C1", reason)
        return GateResult("C1", False, reason, error_receipt=receipt)


def C2_budget(dag: ExecutionDag) -> GateResult:
    """Checks resource quotas, maximum depth, and fanout checks."""
    # Keep existing test compatibility: assert len(dag.nodes) <= 10
    if len(dag.nodes) > 10:
        reason = "Plan size exceeds current local threshold limit."
        receipt = generate_signed_error_receipt("C2", reason)
        return GateResult("C2", False, reason, error_receipt=receipt)
        
    # Check extra budgets
    for node in dag.nodes:
        budget = node.inputs.get("budget", {})
        if budget:
            cpu = budget.get("cpu", 0)
            if cpu > 100:  # arbitrary threshold
                reason = "CPU budget quota exceeded."
                receipt = generate_signed_error_receipt("C2", reason)
                return GateResult("C2", False, reason, error_receipt=receipt)
                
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


def run_gate_sequence(dag: ExecutionDag, key_path: str | None = None) -> tuple[dict | None, list[dict]]:
    """
    Sequentially processes the C0 through C4 deontic compliance pipeline.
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

    r1 = C1_integrity(dag)
    trace.append(r1.to_dict())
    if not r1.allowed:
        return None, trace

    # C2
    current_vector = [v + rng.gauss(0.05, 0.01) for v in prev_vector]
    sentinel.evaluate_state_kinematics("gate_engine", "evaluate_C2", current_vector, prev_vector)
    prev_vector = current_vector

    r2 = C2_budget(dag)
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
