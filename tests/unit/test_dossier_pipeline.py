import pytest
from mini_concierge.cli.core.slm_adapter import generate_core, generate_dossier
from mini_concierge.cli.core.alpomega import IntentParser, CheckpointGate, DigestCapsule
from mini_concierge.cli.core.dag_compiler import compile_intent
from mini_concierge.cli.core.dag_sealer import seal_dag_to_capsule
from mini_concierge.cli.core.dag_replay import execute_dag_replay

def test_slm_pass_a_core_generation():
    core = generate_core(prompt="Canonical Architecture Sync")
    assert "bluf" in core
    assert "bullets" in core
    assert "impact" in core
    assert len(core["bullets"]) >= 3
    assert "Canonical Architecture Sync" in core["bluf"]

def test_slm_pass_b_dossier_generation():
    dossier = generate_dossier(prompt="Canonical Architecture Deep Synthesis")
    assert "summary" in dossier
    assert "deep_dive" in dossier
    assert "evidence" in dossier
    assert "forecasts" in dossier
    assert len(dossier["evidence"]) >= 1
    assert len(dossier["forecasts"]) >= 1

def test_dossier_dag_intent_compilation_and_sealing():
    intent = "Compile Dossier & DigestCapsule pipeline for miniConcierge v1.0-0"
    parser = IntentParser()
    dag_nodes = parser.parse_intent(intent)
    assert len(dag_nodes) > 0

    report = CheckpointGate.run_gates(dag_nodes)
    # Legacy path cannot approve: C2-C4 unevaluated -> fail-closed.
    assert report["overall_status"] == "GATES_INCOMPLETE"

    capsule_short = DigestCapsule.create_short(intent, dag_nodes)
    assert "capsule_id" in capsule_short
    assert "capsule_hash" in capsule_short

    capsule_long = DigestCapsule.create_long(intent, dag_nodes, report)
    assert capsule_long["capsule_name"] == "DossierCapsule"
    assert capsule_long["governance"]["overall_status"] == "GATES_INCOMPLETE"
    assert "extended_metadata" in capsule_long

def test_dossier_dag_replay():
    intent = "Replay Dossier generation DAG"
    dag = compile_intent(intent)
    capsule = seal_dag_to_capsule(dag, key_path=None, signer_id="test_signer")
    results = execute_dag_replay(capsule)
    assert isinstance(results, list)
    assert len(results) > 0
