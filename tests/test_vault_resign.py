import json
from pathlib import Path
from typer.testing import CliRunner

from mini_concierge.cli.core.dag_compiler import compile_intent
from mini_concierge.cli.core.dag_sealer import seal_dag_to_capsule
from mini_concierge.cli.commands.keygen import app as keygen_app
from mini_concierge.cli.commands.vault import app as vault_app
from mini_concierge.cli.core.crypto import get_key_paths


def test_vault_resign_flow(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    
    # Generate key first
    runner = CliRunner()
    res = runner.invoke(keygen_app, ["generate", "--key-id", "rot1"])
    assert res.exit_code == 0
    
    # Get the private key path
    priv_path, _ = get_key_paths("rot1")
    assert priv_path is not None
    
    # Create initial capsule with the generated key
    intent = "Store reminder"
    dag = compile_intent(intent)
    capsule = seal_dag_to_capsule(dag, key_path=str(priv_path), signer_id="original")

    capsule_path = tmp_path / "SealedCapsule.json"
    capsule_path.write_text(json.dumps(capsule), encoding='utf-8')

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
    res = runner.invoke(vault_app, ['verify-history', str(capsule_path)])
    assert res.exit_code == 0
    assert 'Signature History' in res.output
