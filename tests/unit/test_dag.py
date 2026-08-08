"""
tests/unit/test_dag.py — Unit tests for DAG compiler, IR validation, sealing, and digest capsules.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from mini_concierge.cli.core.dag_ir import DagNode, DagEdge, ExecutionDag, DagValidator, topological_sort
from mini_concierge.cli.core.dag_compiler import compile_intent
from mini_concierge.cli.core.dag_sealer import seal_dag_to_capsule, verify_capsule_signature
from mini_concierge.cli.core.digestcapsule import DigestCapsule, ShortDigestCapsule, DossierCapsule
from mini_concierge.cli.core.crypto import generate_keypair


def test_dag_node_pydantic_validation():
    """Verify that Pydantic enforces node type constraints."""
    # Valid types: ToolExecution, MemoryWrite, SystemAction
    node = DagNode(nodeId="n1", type="ToolExecution", action="scrape:fetch")
    assert node.type == "ToolExecution"

    with pytest.raises(ValidationError):
        DagNode(nodeId="n2", type="InvalidType", action="action")


def test_dag_validator_limits():
    """Verify node count, depth, cycle, and fanout checks in DagValidator."""
    # 1. Too many nodes (>25)
    large_nodes = [
        DagNode(nodeId=f"n{i}", type="ToolExecution", action="act")
        for i in range(26)
    ]
    large_dag = ExecutionDag(dagId="large", nodes=large_nodes, edges=[])
    with pytest.raises(ValueError, match="exceeds maximum limit of 25 nodes"):
        DagValidator.validate_dag(large_dag)

    # 2. Reference to non-existent node in edges
    invalid_edge_dag = ExecutionDag(
        dagId="invalid_edge",
        nodes=[DagNode(nodeId="n1", type="ToolExecution", action="act")],
        edges=[DagEdge(sourceNodeId="n1", targetNodeId="n2")]
    )
    with pytest.raises(ValueError, match="refers to non-existent node"):
        DagValidator.validate_dag(invalid_edge_dag)

    # 3. Max fanout exceeded (>3)
    fanout_nodes = [
        DagNode(nodeId="root", type="ToolExecution", action="act"),
        DagNode(nodeId="c1", type="ToolExecution", action="act"),
        DagNode(nodeId="c2", type="ToolExecution", action="act"),
        DagNode(nodeId="c3", type="ToolExecution", action="act"),
        DagNode(nodeId="c4", type="ToolExecution", action="act"),
    ]
    fanout_edges = [
        DagEdge(sourceNodeId="root", targetNodeId="c1"),
        DagEdge(sourceNodeId="root", targetNodeId="c2"),
        DagEdge(sourceNodeId="root", targetNodeId="c3"),
        DagEdge(sourceNodeId="root", targetNodeId="c4"),
    ]
    fanout_dag = ExecutionDag(dagId="fanout", nodes=fanout_nodes, edges=fanout_edges)
    with pytest.raises(ValueError, match="exceeds max fanout of 3"):
        DagValidator.validate_dag(fanout_dag)

    # 4. Cycle detection
    cyclic_nodes = [
        DagNode(nodeId="n1", type="ToolExecution", action="act"),
        DagNode(nodeId="n2", type="ToolExecution", action="act"),
    ]
    cyclic_edges = [
        DagEdge(sourceNodeId="n1", targetNodeId="n2"),
        DagEdge(sourceNodeId="n2", targetNodeId="n1"),
    ]
    cyclic_dag = ExecutionDag(dagId="cycle", nodes=cyclic_nodes, edges=cyclic_edges)
    with pytest.raises(ValueError, match="contains cycles or disconnected elements"):
        DagValidator.validate_dag(cyclic_dag)

    # 5. Depth exceeded (>3)
    deep_nodes = [
        DagNode(nodeId="n1", type="ToolExecution", action="act"),
        DagNode(nodeId="n2", type="ToolExecution", action="act"),
        DagNode(nodeId="n3", type="ToolExecution", action="act"),
        DagNode(nodeId="n4", type="ToolExecution", action="act"),
    ]
    deep_edges = [
        DagEdge(sourceNodeId="n1", targetNodeId="n2"),
        DagEdge(sourceNodeId="n2", targetNodeId="n3"),
        DagEdge(sourceNodeId="n3", targetNodeId="n4"),
    ]
    deep_dag = ExecutionDag(dagId="deep", nodes=deep_nodes, edges=deep_edges)
    with pytest.raises(ValueError, match="depth exceeds maximum depth of 3"):
        DagValidator.validate_dag(deep_dag)


def test_topological_sort():
    """Verify correct grouping of layers in topological_sort."""
    nodes = [
        DagNode(nodeId="n1", type="ToolExecution", action="act1"),
        DagNode(nodeId="n2", type="ToolExecution", action="act2"),
        DagNode(nodeId="n3", type="SystemAction", action="act3"),
    ]
    edges = [
        DagEdge(sourceNodeId="n1", targetNodeId="n2"),
        DagEdge(sourceNodeId="n1", targetNodeId="n3"),
    ]
    dag = ExecutionDag(dagId="sort", nodes=nodes, edges=edges)

    layers = topological_sort(dag)
    assert len(layers) == 2
    assert layers[0] == [nodes[0]]  # Layer 0: n1
    assert set(n.nodeId for n in layers[1]) == {"n2", "n3"}  # Layer 1: n2, n3


def test_compile_intent():
    """Verify compile_intent outputs proper nodes/edges based on text verbs."""
    # 1. Scrape verb
    scrape_dag = compile_intent("Scrape this site")
    assert len(scrape_dag.nodes) == 3
    assert any(n.action == "scrape:fetch" for n in scrape_dag.nodes)
    assert len(scrape_dag.edges) == 2

    # 2. Remember verb
    store_dag = compile_intent("Please store my settings")
    assert len(store_dag.nodes) == 1
    assert store_dag.nodes[0].type == "MemoryWrite"

    # 3. Fallback
    fallback_dag = compile_intent("Run an unknown action")
    assert len(fallback_dag.nodes) == 1
    assert fallback_dag.nodes[0].action == "generic:run"


def test_seal_and_verify_capsule(tmp_path):
    """Verify DAG sealing, signing, and verification with Ed25519 keys."""
    dag = compile_intent("Fetch updates")
    priv_pem, pub_pem = generate_keypair()

    priv_path = tmp_path / "private.pem"
    pub_path = tmp_path / "public.pem"

    priv_path.write_bytes(priv_pem)
    pub_path.write_bytes(pub_pem)

    # Seal with key
    capsule = seal_dag_to_capsule(dag, key_path=str(priv_path))
    assert capsule["signed"] == "true"
    assert "signature" in capsule
    assert "manifestHash" in capsule

    # Verify signature
    is_valid = verify_capsule_signature(capsule, public_key_path=str(pub_path))
    assert is_valid is True

    # Mutate capsule to break verification
    capsule["intentHash"] = "broken_hash"
    assert verify_capsule_signature(capsule, public_key_path=str(pub_path)) is False


def test_digest_capsule(tmp_path):
    """Verify DigestCapsule produces valid immutable execution envelopes."""
    dag = compile_intent("Store token")
    priv_pem, pub_pem = generate_keypair()

    priv_path = tmp_path / "private.pem"
    pub_path = tmp_path / "public.pem"

    priv_path.write_bytes(priv_pem)
    pub_path.write_bytes(pub_pem)

    capsule = DigestCapsule.produce_digest_capsule(
        dag=dag,
        execution_trace_hash="fake_trace_hash",
        c4_approval_token="fake_c4_token",
        key_path=str(priv_path)
    )

    assert capsule["executionTraceHash"] == "fake_trace_hash"
    assert capsule["c4ApprovalToken"] == "fake_c4_token"
    assert capsule["wormSealed"] is True

    # Verification checks
    assert DigestCapsule.verify_digest_capsule(capsule, public_key_path=str(pub_path)) is True

    # Break signature
    capsule["c4ApprovalToken"] = "tampered_token"
    assert DigestCapsule.verify_digest_capsule(capsule, public_key_path=str(pub_path)) is False

    # Test ShortDigestCapsule
    short_cap = ShortDigestCapsule.produce(
        dag_id=dag.dagId,
        intent_hash=dag.intentHash,
        execution_trace_hash="fake_trace_hash",
        c4_approval_token="fake_c4_token",
        signature="fake_signature"
    )
    assert short_cap["dagId"] == dag.dagId
    assert short_cap["intentHash"] == dag.intentHash
    assert short_cap["signature"] == "fake_signature"
    assert short_cap["capsule_id"].startswith("CAP-SHORT-")

    # Test DossierCapsule
    long_cap = DossierCapsule.produce(
        dag=dag,
        execution_trace_hash="fake_trace_hash",
        c4_approval_token="fake_c4_token",
        key_path=str(priv_path),
        governance_report={"overall_status": "APPROVED"}
    )
    assert long_cap["executionTraceHash"] == "fake_trace_hash"
    assert long_cap["extended_provenance"]["I_Intent"] == getattr(dag, "intent", "")
    assert long_cap["governance_report"]["overall_status"] == "APPROVED"
    assert DossierCapsule.verify(long_cap, public_key_path=str(pub_path)) is True

    # Break signature of DossierCapsule
    long_cap["executionTraceHash"] = "tampered_hash"
    assert DossierCapsule.verify(long_cap, public_key_path=str(pub_path)) is False

