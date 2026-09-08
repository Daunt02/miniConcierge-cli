"""
tests/unit/test_hvm_engine.py — Unit tests for cli.core.hvm_engine

Covers: execute_sandboxed (ledger entry creation, run_id format, status, errors, timeout)
        get_forensic_trace (retrieval and missing key error)
"""
from __future__ import annotations

import json

import pytest

import mini_concierge.cli.core.hvm_engine as hvm_mod
from mini_concierge.cli.core.hvm_engine import execute_sandboxed, get_forensic_trace
from mini_concierge.cli.exceptions import SandboxError, VerificationError


# ---------------------------------------------------------------------------
# execute_sandboxed
# ---------------------------------------------------------------------------


def test_execute_sandboxed_creates_ledger_entry(tmp_ledger_dir, dummy_script):
    """Running a script creates a JSON ledger file in LEDGER_DIR."""
    run_id = execute_sandboxed(str(dummy_script))

    ledger_files = list(tmp_ledger_dir.glob("run-*.json"))
    assert len(ledger_files) == 1
    assert (tmp_ledger_dir / f"{run_id}.json").exists()


def test_execute_sandboxed_returns_run_id(tmp_ledger_dir, dummy_script):
    """The returned string follows the 'run-<hex>' pattern."""
    run_id = execute_sandboxed(str(dummy_script))

    assert isinstance(run_id, str)
    assert run_id.startswith("run-")
    # hex suffix should be 8 chars
    assert len(run_id) == len("run-") + 8


def test_execute_sandboxed_completed_status(tmp_ledger_dir, dummy_script):
    """A successful script produces a ledger entry with status COMPLETED."""
    run_id = execute_sandboxed(str(dummy_script))

    trace_path = tmp_ledger_dir / f"{run_id}.json"
    trace = json.loads(trace_path.read_text(encoding="utf-8"))

    assert trace["status"] == "COMPLETED"
    assert trace["exit_code"] == 0
    assert trace["integrity_algorithm"] == "sha256+ed25519-v1"
    assert "trace_hash" in trace
    assert "trace_signature" in trace


def test_execute_sandboxed_file_not_found(tmp_ledger_dir):
    """A nonexistent script path raises FileNotFoundError (or SandboxError)."""
    with pytest.raises(SandboxError):
        execute_sandboxed("/nonexistent/path/ghost_script.py")


def test_execute_sandboxed_rejects_non_python_target(tmp_ledger_dir, tmp_path):
    """HVM only executes explicit Python script files."""
    target = tmp_path / "payload.txt"
    target.write_text("print('not python by extension')\n", encoding="utf-8")

    with pytest.raises(SandboxError, match="Python .py"):
        execute_sandboxed(str(target))

    assert list(tmp_ledger_dir.glob("run-*.json")) == []


def test_execute_sandboxed_rejects_deontic_violation_before_ledger(tmp_ledger_dir, tmp_path):
    """Forbidden script patterns fail preflight before any forensic trace is persisted."""
    malicious = tmp_path / "malicious.py"
    malicious.write_text("import os\nos.system('echo unsafe')\n", encoding="utf-8")

    with pytest.raises(VerificationError, match="shell execution"):
        execute_sandboxed(str(malicious))

    assert list(tmp_ledger_dir.glob("run-*.json")) == []


def test_execute_sandboxed_timeout(tmp_ledger_dir, tmp_path):
    """An infinite-loop script with timeout=1 produces ledger status TIMEOUT."""
    loop_script = tmp_path / "infinite_loop.py"
    loop_script.write_text("while True: pass\n", encoding="utf-8")

    run_id = execute_sandboxed(str(loop_script), timeout=1)

    trace_path = tmp_ledger_dir / f"{run_id}.json"
    trace = json.loads(trace_path.read_text(encoding="utf-8"))

    assert trace["status"] == "TIMEOUT"


def test_execute_sandboxed_sanitizes_persisted_output(tmp_ledger_dir, tmp_path):
    """Captured stdout/stderr are sanitized before forensic ledger persistence."""
    noisy_script = tmp_path / "noisy.py"
    noisy_script.write_text(
        "import sys\n"
        "print('\\x1b[31mred\\x1b[0m TOKEN=secret-value')\n"
        "print('\\x1b]0;spoofed\\x07sk-abcdefghijklmnopqrstuvwxyz', file=sys.stderr)\n",
        encoding="utf-8",
    )

    run_id = execute_sandboxed(str(noisy_script))

    trace_path = tmp_ledger_dir / f"{run_id}.json"
    trace = json.loads(trace_path.read_text(encoding="utf-8"))

    assert trace["stdout"] == "red TOKEN=***\n"
    assert trace["stderr"] == "sk-***\n"


# ---------------------------------------------------------------------------
# get_forensic_trace
# ---------------------------------------------------------------------------


def test_get_forensic_trace_exists(tmp_ledger_dir, dummy_script):
    """After executing a script, get_forensic_trace returns a dict with run_id."""
    run_id = execute_sandboxed(str(dummy_script))
    trace = get_forensic_trace(run_id)

    assert isinstance(trace, dict)
    assert trace["run_id"] == run_id


def test_get_forensic_trace_missing(tmp_ledger_dir):
    """Requesting a trace for a nonexistent run_id raises FileNotFoundError (or LedgerError)."""
    with pytest.raises((FileNotFoundError, Exception)):
        get_forensic_trace("run-00000000")


def test_get_forensic_trace_rejects_tampered_trace(tmp_ledger_dir, dummy_script):
    """Editing a sealed forensic trace causes integrity verification failure."""
    run_id = execute_sandboxed(str(dummy_script))
    trace_path = tmp_ledger_dir / f"{run_id}.json"
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    trace["status"] = "FAILED"
    trace_path.write_text(json.dumps(trace), encoding="utf-8")

    with pytest.raises(Exception, match="integrity verification"):
        get_forensic_trace(run_id)
