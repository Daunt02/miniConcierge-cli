import json
import os
from pathlib import Path
from typer.testing import CliRunner

from mini_concierge.cli.core.dag_compiler import compile_intent
from mini_concierge.cli.core.dag_sealer import seal_dag_to_capsule
from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.cli.core.key_lifecycle import (
    register_versioned_keypair,
    set_active_key_version,
    KEYSTORE_REGISTRY_FILE,
)
from mini_concierge.cli.commands.dag import app as dag_app
import mini_concierge.cli.core.key_lifecycle as key_lifecycle_module


def test_dag_replay_executes_and_writes_ledger(tmp_ledger_dir, tmp_path: Path, monkeypatch):
    # Force Python HVM execution by mocking out node detection
    monkeypatch.setattr("shutil.which", lambda name: None)

    # Use isolated keystore - patch the module attribute directly
    keystore = tmp_path / "keystore_test.json"
    monkeypatch.setattr(key_lifecycle_module, "KEYSTORE_REGISTRY_FILE", keystore)

    # Generate and register a key for signing (using new versioned API)
    priv, pub = generate_keypair()
    key_id = "integration_test"
    version_id = "integration_test-v1"
    register_versioned_keypair(key_id, version_id, priv, pub, rotation_reason=None)
    set_active_key_version(version_id)

    # Build and seal a simple plan
    intent = "Remember store this"
    dag = compile_intent(intent)
    capsule = seal_dag_to_capsule(dag, key_path=None, signer_id=key_id)

    capsule_path = tmp_path / "SealedCapsule.json"
    capsule_path.write_text(json.dumps(capsule), encoding="utf-8")

    runner = CliRunner()
    # Use absolute path for the capsule file since CliRunner may not use the same CWD
    capsule_abs = capsule_path.resolve()
    res = runner.invoke(dag_app, ["replay", str(capsule_abs)])
    print("EXIT CODE:", res.exit_code)
    print("OUTPUT:", res.output)
    if res.exception:
        import traceback
        traceback.print_exception(type(res.exception), res.exception, res.exception.__traceback__)
    assert res.exit_code == 0
    # Ensure at least one forensic ledger run file was created
    files = list(tmp_ledger_dir.glob("run-*.json"))
    assert len(files) >= 1
