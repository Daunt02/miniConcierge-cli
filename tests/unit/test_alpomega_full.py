"""
Unit tests for the complete ALPOmega Lexer, Parser, AST Evaluator, Governance Gates, and DigestCapsule.
"""
import pytest
from mini_concierge.cli.core.alpomega import (
    ALPOmegaLexer,
    ALPOmegaParser,
    ALPOmegaInterpreter,
    CheckpointGate,
    DigestCapsule,
    IntentParser,
    LexicalFamily,
    Hypervector
)

def test_lexer_all_8_families():
    code = """
    # Policy block
    policy_stack {
        ALLOW ⊙ pack_publish
        DENY ⊙ slash
    }
    
    # Resource & Metric
    BIDPOOL pool1 { rate = 100 }
    ∇ stability < 0.05
    
    # HDC operations & Flow
    $v1 = ⟨"doc1"⟩ ⊙ ⟨"doc2"⟩
    $v2 = ⊕ [ $v1, ⟨"doc3"⟩ ]
    nodeA -> nodeB
    """
    lexer = ALPOmegaLexer(code)
    tokens = lexer.tokenize()

    families = {tok.family for tok in tokens}
    # Verify presence of multiple lexical families
    assert LexicalFamily.S_SYMBOL in families
    assert LexicalFamily.P_POLICY in families
    assert LexicalFamily.R_RESOURCE in families
    assert LexicalFamily.M_METRIC in families
    assert LexicalFamily.F_FLOW in families
    assert LexicalFamily.LITERAL in families


def test_parser_and_ast_building():
    code = """
    policy_stack {
        ALLOW pack_publish
    }
    ⊙ pack_publish(timeout=10)
    ∇ drift < 0.2
    """
    lexer = ALPOmegaLexer(code)
    tokens = lexer.tokenize()
    parser = ALPOmegaParser(tokens)
    program = parser.parse()

    assert len(program.statements) >= 3


def test_interpreter_evaluation_and_hdc_math():
    code = """
    $vecA = bind("intent_1", "policy_1")
    $vecB = bundle([$vecA, "intent_2"])
    ⊙ hvm_execute
    ∇ coherence >= 0.9
    """
    interpreter = ALPOmegaInterpreter()
    res = interpreter.evaluate(code)

    assert "env" in res
    assert "vecA" in res["env"]
    assert isinstance(res["env"]["vecA"], Hypervector)
    assert "vecB" in res["env"]
    assert isinstance(res["env"]["vecB"], Hypervector)
    assert len(res["nodes"]) >= 1
    assert res["nodes"][0]["action"] == "hvm_execute"


def test_checkpoint_gates_approval_and_rejection():
    # C0/C1 pass, but C2-C4 have no evaluation contract on this legacy path:
    # the gate must NOT report APPROVED (fail-closed).
    dag_nodes = [{"id": "node_1", "action": "pack_publish", "dependencies": [], "status": "PENDING"}]
    report = CheckpointGate.run_gates(dag_nodes)
    assert report["overall_status"] == "GATES_INCOMPLETE"
    assert report["C0_Syntax"] is True
    assert report["C1_Permissions"] is True
    assert report["C2_StateSafety"] == "NOT_EVALUATED"
    assert report["C3_LedgerReady"] == "NOT_EVALUATED"
    assert report["C4_SealApproval"] == "NOT_EVALUATED"
    # The deterministic heuristic is retained but drives no verdict.
    assert isinstance(report["intent_coherence_heuristic"], float)
    assert report["telemetry"] == []

    # Empty DAG is a genuine C0 rejection.
    report_empty = CheckpointGate.run_gates([])
    assert report_empty["overall_status"] == "REJECTED_EMPTY_DAG"
    assert report_empty["C0_Syntax"] is False

    # Policy Denied nodes
    policies = [{"action": "DENY", "target": "slash"}]
    denied_nodes = [{"id": "node_1", "action": "slash", "dependencies": [], "status": "PENDING"}]
    report_denied = CheckpointGate.run_gates(denied_nodes, policies=policies)
    assert report_denied["overall_status"] == "REJECTED_POLICY_DENIED_slash"
    assert report_denied["C1_Permissions"] is False


def test_digestcapsule_creation():
    intent = "⊙ pack_publish ⊙ ledger_verify"
    dag_nodes = IntentParser().parse_intent(intent)
    report = CheckpointGate.run_gates(dag_nodes)
    
    # Test original create method
    capsule = DigestCapsule.create(intent, dag_nodes, report)
    assert "capsule_id" in capsule
    assert "capsule_hash" in capsule
    assert capsule["provenance"]["I_Intent"] == intent
    assert len(capsule["capsule_hash"]) == 64

    # Test short version
    capsule_short = DigestCapsule.create_short(intent, dag_nodes)
    assert "capsule_id" in capsule_short
    assert "intent_hash" in capsule_short
    assert capsule_short["node_count"] == len(dag_nodes)
    assert len(capsule_short["capsule_hash"]) == 64

    # Test long version (DossierCapsule)
    capsule_long = DigestCapsule.create_long(intent, dag_nodes, report)
    assert capsule_long["capsule_name"] == "DossierCapsule"
    assert "capsule_id" in capsule_long
    assert capsule_long["provenance"]["I_Intent"] == intent
    assert capsule_long["extended_metadata"]["integrity_level"] == "C4_SEALED"
    assert len(capsule_long["capsule_hash"]) == 64

