"""
tests/unit/test_rewind_engine.py — Unit tests for cli.core.rewind_engine

Covers: execute_temporal_rewind, get_ledger_status
"""
from __future__ import annotations

import json
import pytest
from pathlib import Path

from mini_concierge.cli.core.rewind_engine import execute_temporal_rewind, get_ledger_status
from mini_concierge.cli.exceptions import LedgerError

def test_execute_temporal_rewind_success(populated_ledger):
    """Rewinding an active run creates a tombstone file and marks status as REVERTED."""
    result = execute_temporal_rewind("run-aabbccdd")
    assert result["status"] == "REVERTED"
    assert result["target_run_id"] == "run-aabbccdd"
    assert "original_hash" in result
    
    # Confirm tombstone file is present
    revert_file = populated_ledger / "run-aabbccdd_REVERT.json"
    assert revert_file.exists()

def test_execute_temporal_rewind_missing(tmp_ledger_dir):
    """Attempting to rewind a non-existent run raises LedgerError."""
    with pytest.raises(LedgerError):
        execute_temporal_rewind("run-ghost")

def test_execute_temporal_rewind_already_reverted(populated_ledger):
    """Attempting to rewind an already reverted run raises LedgerError (Temporal Paradox)."""
    execute_temporal_rewind("run-aabbccdd")
    with pytest.raises(LedgerError):
        execute_temporal_rewind("run-aabbccdd")

def test_get_ledger_status_empty(tmp_ledger_dir):
    """If no traces exist, get_ledger_status returns an empty list."""
    assert get_ledger_status() == []

def test_get_ledger_status_populated(populated_ledger):
    """get_ledger_status summarizes and sorts active and reverted runs chronologically."""
    runs = get_ledger_status()
    assert len(runs) == 2
    
    # Verify first entry
    assert runs[0]["run_id"] == "run-aabbccdd"
    assert runs[0]["temporal_state"] == "ACTIVE"
    
    # Rewind first entry and check status again
    execute_temporal_rewind("run-aabbccdd")
    runs_after = get_ledger_status()
    assert runs_after[0]["temporal_state"] == "REVERTED"
