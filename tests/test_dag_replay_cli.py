from pathlib import Path
import json

from typer.testing import CliRunner

from cli.core.dag_compiler import compile_intent
from cli.core.dag_sealer import seal_dag_to_capsule
from cli.commands.dag import app as dag_app


def test_dag_replay_cli_success(tmp_path: Path):
    intent = "Store a note for later"
    dag = compile_intent(intent)

    capsule = seal_dag_to_capsule(dag, key_path=None, signer_id="cli_test")
    capsule_path = tmp_path / "SealedCapsule.json"
    with open(capsule_path, "w", encoding="utf-8") as f:
        json.dump(capsule, f)

    runner = CliRunner()
    res = runner.invoke(dag_app, ["replay", str(capsule_path)])
    assert res.exit_code == 0
    assert "Signature is VALID" in res.output


def test_dag_replay_cli_tampered_fails(tmp_path: Path):
    intent = "Store a note for later"
    dag = compile_intent(intent)

    capsule = seal_dag_to_capsule(dag, key_path=None, signer_id="cli_test")
    # Tamper with the capsule
    capsule["nodes"][0]["action"] = "tampered:action"

    capsule_path = tmp_path / "SealedCapsule.json"
    with open(capsule_path, "w", encoding="utf-8") as f:
        json.dump(capsule, f)

    runner = CliRunner()
    res = runner.invoke(dag_app, ["replay", str(capsule_path)])
    assert res.exit_code != 0
    assert "INTEGRITY DRIFT" in res.output or "signature verification failed" in res.output.lower()
