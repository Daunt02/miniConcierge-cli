"""
Unit tests for the complete ALPOmega Lexer, Parser, AST Evaluator, Governance Gates, and DigestCapsule.
"""
from mini_concierge.cli.core.alpomega import (
    ALPOmegaInterpreter,
    ALPOmegaLexer,
    ALPOmegaParser,
    CheckpointGate,
    DigestCapsule,
    Hypervector,
    IntentParser,
    LexicalFamily,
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
    # MINIHDC-HARDEN-003 (D-003-1): the language's BUNDLE op is the spec ⊕
    # (majority vote), so it takes an ODD number of operands — the old
    # two-operand bundle is now a tie-BAN violation. Three operands here.
    code = """
    $vecA = bind("intent_1", "policy_1")
    $vecB = bundle([$vecA, "intent_2", "intent_3"])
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
    # BUNDLE is the spec ⊕: the result is a majority-vote (bipolar, one
    # magnitude) bundle of the three operand vectors.
    assert len({round(abs(x), 9) for x in res["env"]["vecB"].data}) == 1
    expected_b = Hypervector.bundle([
        res["env"]["vecA"],
        interpreter._to_hypervector("intent_2"),
        interpreter._to_hypervector("intent_3"),
    ])
    assert res["env"]["vecB"].data == expected_b.data


def test_checkpoint_gates_approval_and_rejection():
    # Approved nodes
    dag_nodes = [{"id": "node_1", "action": "pack_publish", "dependencies": [], "status": "PENDING"}]
    report = CheckpointGate.run_gates(dag_nodes)
    assert report["overall_status"] == "APPROVED"
    assert report["C0_Syntax"] is True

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

