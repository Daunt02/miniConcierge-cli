"""
conftest.py — Shared pytest fixtures for the miniConcierge CLI test suite (Wave 3 / Phase 7).

All tests operate in isolated tmp_path environments so they never touch
production ledger data or the real miniconcierge.toml.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import typer.testing



# ---------------------------------------------------------------------------
# Core fixtures
# ---------------------------------------------------------------------------



@pytest.fixture
def tmp_ledger_dir(tmp_path, monkeypatch):
    """
    Creates .system_generated/ledgers/ under tmp_path, then monkeypatches
    the LEDGER_DIR module-level variable in every engine that references it.
    Returns the ledger Path object.
    """
    ledger = tmp_path / ".system_generated" / "ledgers"
    ledger.mkdir(parents=True)

    # Patch all engine modules that own a LEDGER_DIR variable
    import mini_concierge.cli.core.hvm_engine as hvm_mod
    import mini_concierge.cli.core.rewind_engine as rewind_mod
    import mini_concierge.cli.core.matrix_engine as matrix_mod
    import mini_concierge.cli.core.worker_engine as worker_mod
    import mini_concierge.cli.core.civ_engine as civ_mod

    monkeypatch.setattr(hvm_mod, "LEDGER_DIR", ledger)
    monkeypatch.setattr(rewind_mod, "LEDGER_DIR", ledger)
    monkeypatch.setattr(matrix_mod, "LEDGER_DIR", ledger)
    monkeypatch.setattr(worker_mod, "LEDGER_DIR", ledger)
    monkeypatch.setattr(civ_mod, "LEDGER_DIR", ledger)

    try:
        import mini_concierge.cli.core.hvm_engine as mc_hvm_mod
        import mini_concierge.cli.core.rewind_engine as mc_rewind_mod
        import mini_concierge.cli.core.matrix_engine as mc_matrix_mod
        import mini_concierge.cli.core.worker_engine as mc_worker_mod
        import mini_concierge.cli.core.civ_engine as mc_civ_mod

        monkeypatch.setattr(mc_hvm_mod, "LEDGER_DIR", ledger)
        monkeypatch.setattr(mc_rewind_mod, "LEDGER_DIR", ledger)
        monkeypatch.setattr(mc_matrix_mod, "LEDGER_DIR", ledger)
        monkeypatch.setattr(mc_worker_mod, "LEDGER_DIR", ledger)
        monkeypatch.setattr(mc_civ_mod, "LEDGER_DIR", ledger)
    except ImportError:
        pass

    return ledger


@pytest.fixture
def dummy_toml(tmp_path, monkeypatch):
    """
    Writes a minimal miniconcierge.toml into tmp_path, then monkeypatches
    CONFIG_PATH in worker_engine and matrix_engine.
    Returns the Path to the written TOML file.
    """
    toml_file = tmp_path / "miniconcierge.toml"
    toml_file.write_text("[worker_pool]\nmax_workers = 4\n", encoding="utf-8")

    import mini_concierge.cli.core.worker_engine as worker_mod
    import mini_concierge.cli.core.matrix_engine as matrix_mod

    monkeypatch.setattr(worker_mod, "CONFIG_PATH", toml_file)
    monkeypatch.setattr(matrix_mod, "CONFIG_PATH", toml_file)

    try:
        import mini_concierge.cli.core.worker_engine as mc_worker_mod
        import mini_concierge.cli.core.matrix_engine as mc_matrix_mod

        monkeypatch.setattr(mc_worker_mod, "CONFIG_PATH", toml_file)
        monkeypatch.setattr(mc_matrix_mod, "CONFIG_PATH", toml_file)
    except ImportError:
        pass

    return toml_file


@pytest.fixture
def dummy_script(tmp_path):
    """
    Writes a simple hello.py script (print("hello")) into tmp_path.
    Returns the Path to the script.
    """
    script = tmp_path / "hello.py"
    script.write_text('print("hello")\n', encoding="utf-8")
    return script


@pytest.fixture
def cli_runner():
    """Returns a fresh typer.testing.CliRunner instance."""
    return typer.testing.CliRunner()


@pytest.fixture
def populated_ledger(tmp_ledger_dir, tmp_path):
    """
    Creates two fake ledger files:
      - run-aabbccdd.json  (status COMPLETED)
      - run-11223344.json  (status FAILED)
    Returns the ledger directory Path.
    """
    completed = {
        "run_id": "run-aabbccdd",
        "target": "hello.py",
        "timestamp": "2026-06-01T12:00:00+00:00",
        "status": "COMPLETED",
        "exit_code": 0,
        "duration_sec": 0.42,
        "sandbox_env": {},
        "stdout": "hello\n",
        "stderr": "",
    }
    failed = {
        "run_id": "run-11223344",
        "target": "broken.py",
        "timestamp": "2026-06-02T08:00:00+00:00",
        "status": "FAILED",
        "exit_code": 1,
        "duration_sec": 0.1,
        "sandbox_env": {},
        "stdout": "",
        "stderr": "Traceback ...",
    }
    (tmp_ledger_dir / "run-aabbccdd.json").write_text(
        json.dumps(completed), encoding="utf-8"
    )
    (tmp_ledger_dir / "run-11223344.json").write_text(
        json.dumps(failed), encoding="utf-8"
    )
    return tmp_ledger_dir


@pytest.fixture(autouse=True)
def setup_keystore(tmp_path, monkeypatch):
    """
    Ensure each test runs with a temporary keystore, registered key,
    and a clean process environment, to avoid modifying developer files or environment leakage.
    """
    import os
    for k in list(os.environ.keys()):
        if k.startswith("MINICONCIERGE_") or k.startswith("MINICONCIERE_"):
            monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("MINICONCIERGE_TEST_MODE", "1")

    keystore_dir = tmp_path / ".miniconcierge" / "keys"
    keystore_file = tmp_path / ".miniconcierge" / "keys.json"
    keystore_dir.mkdir(parents=True, exist_ok=True)
    
    # Patch crypto module
    import mini_concierge.cli.core.crypto as crypto_mod
    monkeypatch.setattr(crypto_mod, "KEYSTORE_DIR", keystore_dir)
    monkeypatch.setattr(crypto_mod, "KEYSTORE_FILE", keystore_file)

    try:
        import mini_concierge.cli.core.crypto as mc_crypto_mod
        monkeypatch.setattr(mc_crypto_mod, "KEYSTORE_DIR", keystore_dir)
        monkeypatch.setattr(mc_crypto_mod, "KEYSTORE_FILE", keystore_file)
    except ImportError:
        pass
    
    # Patch key_lifecycle module (new versioned key API)
    import mini_concierge.cli.core.key_lifecycle as kl_mod
    monkeypatch.setattr(kl_mod, "KEYSTORE_DIR", keystore_dir)
    monkeypatch.setattr(kl_mod, "KEYSTORE_REGISTRY_FILE", keystore_file)

    try:
        import mini_concierge.cli.core.key_lifecycle as mc_kl_mod
        monkeypatch.setattr(mc_kl_mod, "KEYSTORE_DIR", keystore_dir)
        monkeypatch.setattr(mc_kl_mod, "KEYSTORE_REGISTRY_FILE", keystore_file)
    except ImportError:
        pass
    
    # Use new versioned key API
    from mini_concierge.cli.core.crypto import generate_keypair
    from mini_concierge.cli.core.key_lifecycle import (
        register_versioned_keypair,
        set_active_key_version,
    )
    priv, pub = generate_keypair()
    key_id = "default_test_key"
    version_id = "default_test_key-v1"
    register_versioned_keypair(key_id, version_id, priv, pub, rotation_reason=None)
    set_active_key_version(version_id)

