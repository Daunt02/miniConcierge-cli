"""
tests/unit/test_civ_engine.py — Unit tests for cli.core.civ_engine

Covers: deontic_pre_flight, generate_compliance_receipt
"""
from __future__ import annotations

import json
import pytest
from pathlib import Path

from mini_concierge.cli.core.civ_engine import deontic_pre_flight, generate_compliance_receipt
from mini_concierge.cli.exceptions import VerificationError, LedgerError

def test_deontic_pre_flight_clean(tmp_path):
    """A clean script without forbidden patterns passes deontic check."""
    s = tmp_path / "clean.py"
    s.write_text("print('All invariants respected')\n", encoding="utf-8")
    assert deontic_pre_flight(str(s)) is True

def test_deontic_pre_flight_blocked_system(tmp_path):
    """Scripts attempting unsandboxed system commands raise VerificationError."""
    s = tmp_path / "malicious.py"
    s.write_text("import os\nos.system('rm -rf /')\n", encoding="utf-8")
    with pytest.raises(VerificationError, match="shell execution"):
        deontic_pre_flight(str(s))

def test_deontic_pre_flight_blocked_subprocess(tmp_path):
    """Scripts invoking subprocess raise VerificationError."""
    s = tmp_path / "sub.py"
    s.write_text("import subprocess\nsubprocess.run(['ls'])\n", encoding="utf-8")
    with pytest.raises(VerificationError, match="subprocess"):
        deontic_pre_flight(str(s))

def test_deontic_pre_flight_blocks_aliased_shell_execution(tmp_path):
    """Aliased os.system imports cannot bypass deontic preflight."""
    s = tmp_path / "alias_shell.py"
    s.write_text("from os import system as run_shell\nrun_shell('echo unsafe')\n", encoding="utf-8")
    with pytest.raises(VerificationError, match="shell execution"):
        deontic_pre_flight(str(s))

def test_deontic_pre_flight_blocks_aliased_subprocess_module(tmp_path):
    """Aliased subprocess modules cannot bypass deontic preflight."""
    s = tmp_path / "alias_subprocess.py"
    s.write_text("import subprocess as sp\nsp.run(['echo', 'unsafe'])\n", encoding="utf-8")
    with pytest.raises(VerificationError, match="subprocess"):
        deontic_pre_flight(str(s))

def test_deontic_pre_flight_allows_forbidden_words_in_comments(tmp_path):
    """Comment text alone should not trip Python call detection."""
    s = tmp_path / "comment.py"
    s.write_text("# subprocess.run(['not-executed'])\nprint('safe')\n", encoding="utf-8")
    assert deontic_pre_flight(str(s)) is True

def test_deontic_pre_flight_missing_file():
    """Validating a non-existent file raises VerificationError."""
    with pytest.raises(VerificationError):
        deontic_pre_flight("nonexistent.py")

def test_generate_compliance_receipt_success(populated_ledger, tmp_path, monkeypatch):
    """A successful run trace generates a signed compliance receipt."""
    # Monkeypatch to avoid writing receipts in active run directory
    monkeypatch.chdir(tmp_path)
    
    receipt = generate_compliance_receipt("run-aabbccdd")
    assert receipt["verified_run_id"] == "run-aabbccdd"
    assert receipt["deontic_compliance"] == "VERIFIED"
    assert "compliance_signature" in receipt
    
    export_file = tmp_path / "receipt_run-aabbccdd.json"
    assert export_file.exists()

def test_generate_compliance_receipt_reverted(populated_ledger, tmp_path, monkeypatch):
    """A reverted run trace is rejected for compliance receipt generation."""
    monkeypatch.chdir(tmp_path)
    
    from mini_concierge.cli.core.rewind_engine import execute_temporal_rewind
    execute_temporal_rewind("run-aabbccdd")
    
    with pytest.raises(VerificationError, match="reverted"):
        generate_compliance_receipt("run-aabbccdd")

def test_generate_compliance_receipt_missing(tmp_ledger_dir):
    """A missing run trace raises LedgerError."""
    with pytest.raises(LedgerError):
        generate_compliance_receipt("run-missing")
