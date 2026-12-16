"""
tests/unit/test_gate_engine.py — Unit tests for the deontic gate compliance engine (C0-C4).
"""
from __future__ import annotations

from mini_concierge.cli.core.dag_ir import DagEdge, DagNode, ExecutionDag
from mini_concierge.cli.core.gate_engine import (
    C0_intake,
    C1_integrity,
    C2_budget,
    C3_execute,
    C4_finalize,
    _c4_approval_token,
    run_gate_sequence,
)


def test_c0_intake_forbidden_verbs():
    """C0_intake rejects actions with DROP or remove."""
    # 1. Clean dag
    clean_nodes = [DagNode(nodeId="n1", type="ToolExecution", action="scrape:fetch")]
    clean_dag = ExecutionDag(dagId="d1", nodes=clean_nodes, edges=[])
    r_clean = C0_intake(clean_dag)
    assert r_clean.allowed is True

    # 2. Forbidden action: DROP
    drop_nodes = [DagNode(nodeId="n1", type="SystemAction", action="database:DROP")]
    drop_dag = ExecutionDag(dagId="d2", nodes=drop_nodes, edges=[])
    r_drop = C0_intake(drop_dag)
    assert r_drop.allowed is False
    assert "Deontic policy violation" in r_drop.reason

    # 3. Forbidden action: remove
    remove_nodes = [DagNode(nodeId="n1", type="SystemAction", action="file:remove_item")]
    remove_dag = ExecutionDag(dagId="d3", nodes=remove_nodes, edges=[])
    r_remove = C0_intake(remove_dag)
    assert r_remove.allowed is False
    assert "Deontic policy violation" in r_remove.reason


def test_c1_integrity():
    """C1_integrity delegates to DagValidator and catches exceptions."""
    # 1. Clean dag
    clean_nodes = [DagNode(nodeId="n1", type="ToolExecution", action="scrape:fetch")]
    clean_dag = ExecutionDag(dagId="d1", nodes=clean_nodes, edges=[])
    r_clean = C1_integrity(clean_dag)
    assert r_clean.allowed is True

    # 2. Cyclic/invalid dag (refers to invalid edge)
    invalid_edge_dag = ExecutionDag(
        dagId="invalid_edge",
        nodes=[DagNode(nodeId="n1", type="ToolExecution", action="act")],
        edges=[DagEdge(sourceNodeId="n1", targetNodeId="n2")]
    )
    r_invalid = C1_integrity(invalid_edge_dag)
    assert r_invalid.allowed is False
    assert "Structural validation failed" in r_invalid.reason


def test_c2_budget():
    """C2_budget enforces maximum plan size thresholds."""
    # 1. Under limit (<=10)
    small_nodes = [
        DagNode(nodeId=f"n{i}", type="ToolExecution", action="act")
        for i in range(10)
    ]
    small_dag = ExecutionDag(dagId="d1", nodes=small_nodes, edges=[])
    assert C2_budget(small_dag).allowed is True

    # 2. Over limit (>10)
    large_nodes = [
        DagNode(nodeId=f"n{i}", type="ToolExecution", action="act")
        for i in range(11)
    ]
    large_dag = ExecutionDag(dagId="d2", nodes=large_nodes, edges=[])
    r_large = C2_budget(large_dag)
    assert r_large.allowed is False
    assert "Plan size exceeds" in r_large.reason


def test_c3_execute():
    """C3_execute approves dispatch."""
    nodes = [DagNode(nodeId="n1", type="ToolExecution", action="act")]
    dag = ExecutionDag(dagId="d1", nodes=nodes, edges=[])
    assert C3_execute(dag).allowed is True


def test_c4_finalize():
    """C4_finalize requires manifestHash and a verifiable C4 token (SGI-002).

    The approval token is an Ed25519 signature over the capsule's
    executionTraceHash; the legacy unkeyed 'C4-APPROVED-' format is
    rejected outright.
    """
    trace_hash = "trace-hash-001"
    token = _c4_approval_token(trace_hash, None)
    capsule = {
        "manifestHash": "hash",
        "executionTraceHash": trace_hash,
        "c4ApprovalToken": token,
    }
    assert C4_finalize(capsule).allowed is True

    # Legacy unkeyed token format is rejected.
    legacy = dict(capsule, c4ApprovalToken="C4-APPROVED-deadbeef")
    assert C4_finalize(legacy).allowed is False

    # Missing token is rejected.
    assert C4_finalize({"manifestHash": "hash"}).allowed is False

    # A token signed over a different trace hash does not verify.
    wrong_trace = dict(capsule, executionTraceHash="trace-hash-002")
    assert C4_finalize(wrong_trace).allowed is False

    # Missing manifestHash is rejected even with a valid token.
    no_manifest = {"executionTraceHash": trace_hash, "c4ApprovalToken": token}
    assert C4_finalize(no_manifest).allowed is False
    assert C4_finalize({}).allowed is False


def test_run_gate_sequence_success():
    """run_gate_sequence completes fully on clean input."""
    nodes = [
        DagNode(nodeId="n1", type="ToolExecution", action="act1"),
        DagNode(nodeId="n2", type="ToolExecution", action="act2"),
    ]
    edges = [DagEdge(sourceNodeId="n1", targetNodeId="n2")]
    dag = ExecutionDag(dagId="d1", nodes=nodes, edges=edges)

    capsule, trace = run_gate_sequence(dag)
    assert capsule is not None
    # SGI-002: the C4 approval token is a verifiable Ed25519 signature
    # over the execution trace hash, not the legacy unkeyed prefix.
    assert capsule["c4ApprovalToken"].startswith("C4-ED25519-")
    assert C4_finalize(capsule).allowed is True
    assert len(trace) == 5  # C0, C1, C2, C3, C4
    assert all(t["allowed"] for t in trace)


def test_run_gate_sequence_failure():
    """run_gate_sequence halts early if a gate fails."""
    # Fails C0 (forbidden action)
    nodes = [DagNode(nodeId="n1", type="SystemAction", action="database:DROP")]
    dag = ExecutionDag(dagId="d1", nodes=nodes, edges=[])

    capsule, trace = run_gate_sequence(dag)
    assert capsule is None
    assert len(trace) == 1
    assert trace[0]["stage"] == "C0"
    assert trace[0]["allowed"] is False
    assert "error_receipt" in trace[0]
    assert trace[0]["error_receipt"]["stage"] == "C0"


def test_c1_depth_violation():
    # Chain of length 4 (exceeds max depth of 3)
    nodes = [
        DagNode(nodeId="n1", type="ToolExecution", action="act"),
        DagNode(nodeId="n2", type="ToolExecution", action="act"),
        DagNode(nodeId="n3", type="ToolExecution", action="act"),
        DagNode(nodeId="n4", type="ToolExecution", action="act"),
    ]
    edges = [
        DagEdge(sourceNodeId="n1", targetNodeId="n2"),
        DagEdge(sourceNodeId="n2", targetNodeId="n3"),
        DagEdge(sourceNodeId="n3", targetNodeId="n4"),
    ]
    dag = ExecutionDag(dagId="d_depth", nodes=nodes, edges=edges)
    res = C1_integrity(dag)
    assert res.allowed is False
    assert "depth" in res.reason


def test_c1_fanout_violation():
    # 4 outgoing edges from n1 (exceeds max fan-out of 3)
    nodes = [
        DagNode(nodeId="n1", type="ToolExecution", action="act"),
        DagNode(nodeId="n2", type="ToolExecution", action="act"),
        DagNode(nodeId="n3", type="ToolExecution", action="act"),
        DagNode(nodeId="n4", type="ToolExecution", action="act"),
        DagNode(nodeId="n5", type="ToolExecution", action="act"),
    ]
    edges = [
        DagEdge(sourceNodeId="n1", targetNodeId="n2"),
        DagEdge(sourceNodeId="n1", targetNodeId="n3"),
        DagEdge(sourceNodeId="n1", targetNodeId="n4"),
        DagEdge(sourceNodeId="n1", targetNodeId="n5"),
    ]
    dag = ExecutionDag(dagId="d_fanout", nodes=nodes, edges=edges)
    res = C1_integrity(dag)
    assert res.allowed is False
    assert "fanout" in res.reason
