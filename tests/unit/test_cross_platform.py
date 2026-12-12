"""
tests/unit/test_cross_platform.py — Cross-platform compatibility test suite.

Validates that capsules sealed in Python can be replayed and verified by Node.js,
and capsules compiled/sealed in Node.js can be replayed and verified by Python.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.cli.core.dag_compiler import compile_intent
from mini_concierge.cli.core.dag_sealer import seal_dag_to_capsule, verify_capsule_signature

NODE_CLI = Path("node_implementation/dist/cli.js")
NODE_AVAILABLE = shutil.which("node") is not None
SKIP_REASON = "Node.js CLI not built" if not NODE_CLI.exists() else "Node.js not available"


@pytest.mark.skipif(not NODE_CLI.exists() or not NODE_AVAILABLE, reason=SKIP_REASON)
def test_python_sealed_capsule_replays_in_node(tmp_path):
    """
    Python seals a DAG with an Ed25519 key, and Node.js CLI
    replays and verifies it cleanly.
    """
    # 1. Compile and seal in Python
    dag = compile_intent("scrape website data")
    priv_pem, pub_pem = generate_keypair()

    priv_path = tmp_path / "private.pem"
    pub_path = tmp_path / "public.pem"
    priv_path.write_bytes(priv_pem)
    pub_path.write_bytes(pub_pem)

    capsule = seal_dag_to_capsule(dag, key_path=str(priv_path))

    capsule_path = tmp_path / "py_capsule.json"
    capsule_path.write_text(json.dumps(capsule, indent=2), encoding="utf-8")

    # 2. Invoke Node.js replay command
    cmd = [
        "node",
        str(NODE_CLI),
        "replay",
        "--capsule",
        str(capsule_path),
        "--key",
        str(pub_path)
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)

    assert res.returncode == 0
    assert "[OK] Signature is VALID" in res.stdout


@pytest.mark.skipif(not NODE_CLI.exists() or not NODE_AVAILABLE, reason=SKIP_REASON)
def test_node_sealed_capsule_verifies_in_python(tmp_path):
    """
    Node.js compiles and seals a DAG with an Ed25519 key, and Python
    verifies it cleanly.
    """
    # 1. Generate keys
    priv_pem, pub_pem = generate_keypair()

    priv_path = tmp_path / "private.pem"
    pub_path = tmp_path / "public.pem"
    priv_path.write_bytes(priv_pem)
    pub_path.write_bytes(pub_pem)

    # 2. Compile intent in Node.js
    plan_path = tmp_path / "node_plan.json"
    cmd_compile = [
        "node",
        str(NODE_CLI),
        "compile",
        "--intent",
        "fetch details and remember",
        "--out",
        str(plan_path)
    ]
    res_compile = subprocess.run(cmd_compile, capture_output=True, text=True)
    assert res_compile.returncode == 0

    # 3. Seal plan in Node.js
    capsule_path = tmp_path / "node_capsule.json"
    cmd_seal = [
        "node",
        str(NODE_CLI),
        "seal",
        "--plan",
        str(plan_path),
        "--key",
        str(priv_path),
        "--out",
        str(capsule_path)
    ]
    res_seal = subprocess.run(cmd_seal, capture_output=True, text=True)
    assert res_seal.returncode == 0

    # 4. Verify capsule in Python
    capsule = json.loads(capsule_path.read_text(encoding="utf-8"))
    verified = verify_capsule_signature(capsule, public_key_path=str(pub_path))

    assert verified is True
