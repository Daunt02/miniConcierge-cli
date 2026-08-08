"""
tests/unit/test_worker_engine.py — Unit tests for cli.core.worker_engine

Covers: adjust_worker_pool (up/down/floor/errors) and execute_spectral_introspection
"""
from __future__ import annotations

import json

import pytest

import mini_concierge.cli.core.worker_engine as worker_mod
from mini_concierge.cli.core.ledger_integrity import seal_ledger_record
from mini_concierge.cli.core.worker_engine import adjust_worker_pool, execute_spectral_introspection


# ---------------------------------------------------------------------------
# adjust_worker_pool
# ---------------------------------------------------------------------------


def test_adjust_worker_pool_up(dummy_toml):
    """Scaling up by 3 returns a value greater than the original."""
    # dummy_toml sets max_workers = 4
    original = 4
    result = adjust_worker_pool("up", 3)
    assert result > original
    assert result == 7


def test_adjust_worker_pool_down(dummy_toml):
    """Scaling down by 2 returns a value less than the original (still >= 1)."""
    # dummy_toml sets max_workers = 4; re-read after previous test might vary.
    # We rely on the toml being reset per tmp_path per test.
    result = adjust_worker_pool("down", 2)
    assert result < 4
    assert result == 2


def test_adjust_worker_pool_floor_at_one(dummy_toml):
    """Scaling down by 1000 from any positive value floors at 1."""
    result = adjust_worker_pool("down", 1000)
    assert result >= 1
    assert result == 1


def test_adjust_worker_pool_rejects_zero(dummy_toml):
    """count=0 raises ValueError (or ConfigError)."""
    with pytest.raises((ValueError, Exception)):
        adjust_worker_pool("up", 0)


def test_adjust_worker_pool_invalid_direction(dummy_toml):
    """An invalid direction like 'sideways' raises ValueError (or ConfigError)."""
    with pytest.raises((ValueError, Exception)):
        adjust_worker_pool("sideways", 3)


# ---------------------------------------------------------------------------
# execute_spectral_introspection
# ---------------------------------------------------------------------------


def test_spectral_introspection_empty(tmp_ledger_dir):
    """An empty ledger directory returns an empty list (no gaps)."""
    result = execute_spectral_introspection()
    assert result == []


def test_spectral_introspection_no_gaps(populated_ledger):
    """A populated ledger with only COMPLETED/FAILED statuses has no spectral gaps."""
    result = execute_spectral_introspection()
    # COMPLETED and FAILED are both valid terminal states — no gaps expected
    assert result == []


def test_spectral_introspection_detects_gap(tmp_ledger_dir):
    """A run with status 'RUNNING' (non-terminal) is detected as a spectral gap."""
    bad_run = {
        "run_id": "run-cafebabe",
        "target": "limbo.py",
        "timestamp": "2026-06-01T09:00:00+00:00",
        "status": "RUNNING",
        "exit_code": -1,
        "duration_sec": 0.0,
        "sandbox_env": {},
        "stdout": "",
        "stderr": "",
    }
    (tmp_ledger_dir / "run-cafebabe.json").write_text(
        json.dumps(bad_run), encoding="utf-8"
    )

    gaps = execute_spectral_introspection()
    assert len(gaps) == 1
    assert gaps[0]["run_id"] == "run-cafebabe"
    assert "RUNNING" in gaps[0]["issue"]


def test_spectral_introspection_detects_tampered_sealed_trace(tmp_ledger_dir):
    """A sealed trace with edited content is reported as an integrity gap."""
    sealed_run = seal_ledger_record({
        "run_id": "run-deadbeef",
        "target": "sealed.py",
        "timestamp": "2026-06-01T09:00:00+00:00",
        "status": "COMPLETED",
        "exit_code": 0,
        "duration_sec": 0.0,
        "sandbox_env": {},
        "stdout": "",
        "stderr": "",
    })
    sealed_run["status"] = "FAILED"
    (tmp_ledger_dir / "run-deadbeef.json").write_text(
        json.dumps(sealed_run), encoding="utf-8"
    )

    gaps = execute_spectral_introspection()

    assert len(gaps) == 1
    assert gaps[0]["run_id"] == "run-deadbeef"
    assert "integrity verification" in gaps[0]["issue"]
