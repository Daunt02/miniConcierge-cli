import json
from pathlib import Path

from mini_concierge.cli.core.dag_compiler import compile_intent
from mini_concierge.cli.core.dag_sealer import seal_dag_to_capsule, verify_capsule_signature


def test_seal_and_verify_roundtrip(tmp_path: Path):
    intent = "Remember and store a short note"
    dag = compile_intent(intent)

    capsule = seal_dag_to_capsule(dag, key_path=None, signer_id="test_signer")

    # Write capsule to disk
    out = tmp_path / "SealedCapsule.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(capsule, f)

    # Verify using the public/local pathless HMAC fallback
    with open(out, "r", encoding="utf-8") as f:
        loaded = json.load(f)

    assert verify_capsule_signature(loaded) is True
