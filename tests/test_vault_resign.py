import json
from pathlib import Path
from typer.testing import CliRunner

from cli.core.dag_compiler import compile_intent
from cli.core.dag_sealer import seal_dag_to_capsule
from cli.commands.keygen import app as keygen_app
from cli.commands.vault import app as vault_app


def test_vault_resign_flow(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # Create initial capsule
    intent = "Store reminder"
    dag = compile_intent(intent)
    capsule = seal_dag_to_capsule(dag, key_path=None, signer_id="original")

    capsule_path = tmp_path / "SealedCapsule.json"
    capsule_path.write_text(json.dumps(capsule), encoding='utf-8')

    runner = CliRunner()

    # Rotate key via keygen.rotate
    res = runner.invoke(keygen_app, ["rotate", "--key-id", "rot1", "--set-current"])
    assert res.exit_code == 0

    # Re-sign capsule using vault.sign-capsule (will use current keystore key)
    res2 = runner.invoke(vault_app, ["sign-capsule", str(capsule_path)])
    assert res2.exit_code == 0

    updated = json.loads(capsule_path.read_text(encoding='utf-8'))
    assert 'signature' in updated
    assert 'signature_history' in updated
    assert len(updated['signature_history']) >= 1

    # Verify history via CLI
    res = runner.invoke(__import__('cli.commands.vault', fromlist=['app']).app, ['verify-history', str(capsule_path)])
    assert res.exit_code == 0
    assert 'Signature History' in res.output
