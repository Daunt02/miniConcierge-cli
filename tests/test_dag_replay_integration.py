import json
import os
from pathlib import Path
from typer.testing import CliRunner

from mini_concierge.cli.core.dag_compiler import compile_intent
from mini_concierge.cli.core.dag_sealer import seal_dag_to_capsule
from mini_concierge.cli.commands.dag import app as dag_app


def test_dag_replay_executes_and_writes_ledger(tmp_ledger_dir, tmp_path: Path, monkeypatch):
    # Force Python HVM execution by mocking out node detection
    monkeypatch.setattr("shutil.which", lambda name: None)

    # Build and seal a simple plan
    intent = "Remember store this"
    dag = compile_intent(intent)
    capsule = seal_dag_to_capsule(dag, key_path=None, signer_id="integration_test")

    capsule_path = tmp_path / "SealedCapsule.json"
    capsule_path.write_text(json.dumps(capsule), encoding="utf-8")

    runner = CliRunner()
    # Typer/CliRunner runs in a temp cwd; run the CLI in our tmp_path so
    # relative paths such as `.system_generated/ledgers` resolve predictably.
    old_cwd = Path.cwd()
    os.chdir(tmp_path)
    try:
        res = runner.invoke(dag_app, ["replay", str(capsule_path)])
    finally:
        os.chdir(old_cwd)
    assert res.exit_code == 0
    # Ensure at least one forensic ledger run file was created
    files = list(tmp_ledger_dir.glob("run-*.json"))
    assert len(files) >= 1
