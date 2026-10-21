"""Second-scan stub completions: vault sync/query, docs schedule/convert,
system build-pipeline, and the minibuild daemon.

These pin the corrections found by the second semantic scan:
- ``vault sync`` performs a real hash-verified copy (was: false [OK]).
- ``vault query`` searches a real HdcVectorStore index (was: hardcoded fake result).
- ``docs schedule`` reports UNAVAILABLE (was: fabricated "Scheduled" [OK]).
- ``docs convert`` converts real DOCX via python-docx or reports
  DEPENDENCY_UNAVAILABLE (was: no-op mock printing "[OK] 0 files converted").
- ``system build-pipeline`` runs real backend/minibuild checks and reports
  honest per-step outcomes (was: unconditional SUCCESS prints).
- The minibuild daemon spawns a real monitor process; status verifies PID
  liveness (was: CLI's own PID recorded as RUNNING with no process).
"""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mini_concierge.cli.commands.vault import app as vault_app
from mini_concierge.cli.commands.docs_cmd import app as docs_app
from mini_concierge.cli.commands.system_cmd import app as system_app
from mini_concierge.cli.core import build_engine
from mini_concierge.cli.core.vector_store import HdcVectorStore

runner = CliRunner()


# ---------------------------------------------------------------------------
# vault sync
# ---------------------------------------------------------------------------

def test_vault_sync_copies_and_verifies(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = tmp_path / "srcidx"
    (src / "sub").mkdir(parents=True)
    (src / "a.bin").write_bytes(b"\x00\x01\x02" * 100)
    (src / "sub" / "b.txt").write_text("hello", encoding="utf-8")
    dst = tmp_path / "dstidx"

    result = runner.invoke(vault_app, ["sync", str(src), str(dst)])
    assert result.exit_code == 0, result.output
    assert "2 file(s)" in result.output
    assert "SHA-256 verified" in result.output
    # Real copies with identical content.
    assert (dst / "a.bin").read_bytes() == (src / "a.bin").read_bytes()
    assert (dst / "sub" / "b.txt").read_text() == "hello"


def test_vault_sync_missing_source_fails(tmp_path):
    result = runner.invoke(vault_app, ["sync", str(tmp_path / "ghost"), str(tmp_path / "dst")])
    assert result.exit_code == 1
    # Console wraps long lines; normalize whitespace before matching.
    flat = " ".join(result.output.split())
    assert "not found" in flat
    assert "Nothing synced" in flat


# ---------------------------------------------------------------------------
# vault query
# ---------------------------------------------------------------------------

def _seed_index(db_path: Path) -> None:
    block = {
        "block_index": 1,
        "block_hash": "ab12cd34" * 8,
        "timestamp": "2026-09-23T00:00:00Z",
        "event_type": "HVM_EXECUTION",
        "metadata": {"tubz_source": "pack_v1.0.0.tubz", "drifts": {}},
    }
    with HdcVectorStore(db_path=str(db_path)) as store:
        store.upsert_block(block)


def test_vault_query_returns_real_results(tmp_path):
    db = tmp_path / "catalog.db"
    _seed_index(db)
    result = runner.invoke(vault_app, ["query", str(db), "pack_v1.0.0.tubz"])
    assert result.exit_code == 0, result.output
    # Real search evidence: the sqlite LIKE-fallback score for the match,
    # the engine label, and a table row (rich truncates wide cells at 80
    # cols, so assert on values that survive truncation).
    assert "0.5000" in result.output
    assert "sqlite_loc" in result.output
    assert "No matching records" not in result.output
    # The old hardcoded fabrication must be gone.
    assert "System Invariants Check" not in result.output


def test_vault_query_no_matches_is_honest(tmp_path):
    db = tmp_path / "catalog.db"
    _seed_index(db)
    result = runner.invoke(vault_app, ["query", str(db), "zzz_no_such_term_xyz"])
    assert result.exit_code == 0, result.output
    assert "No matching records" in result.output


def test_vault_query_missing_index_fails(tmp_path):
    result = runner.invoke(vault_app, ["query", str(tmp_path / "ghost.db"), "anything"])
    assert result.exit_code == 1
    assert "Vault index" in result.output
    assert "Build one with" in result.output


# ---------------------------------------------------------------------------
# docs schedule / convert
# ---------------------------------------------------------------------------

def test_docs_schedule_reports_unavailable():
    result = runner.invoke(docs_app, ["schedule"])
    assert result.exit_code == 2
    assert "UNAVAILABLE" in result.output
    assert "Nothing was scheduled" in result.output
    assert "Scheduled doc processor task" not in result.output


def test_docs_convert_without_docx_library():
    import sys
    assert "docx" not in sys.modules or True
    # Force the ImportError path regardless of environment.
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "docx":
            raise ImportError("forced absent for test")
        return real_import(name, *args, **kwargs)

    import unittest.mock as mock
    with mock.patch.object(builtins, "__import__", fake_import):
        result = runner.invoke(docs_app, ["convert"])
    assert result.exit_code == 2
    assert "DEPENDENCY_UNAVAILABLE" in result.output
    assert "No files were converted" in result.output


# ---------------------------------------------------------------------------
# system build-pipeline
# ---------------------------------------------------------------------------

def test_system_build_pipeline_runs_real_checks(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # system_app exposes a single command, so it is invoked without the name.
    result = runner.invoke(system_app, ["--no-frontend"])
    assert result.exit_code == 0, result.output
    assert "backend compile: SUCCESS" in result.output
    assert "miniBuild compile check: SUCCESS" in result.output
    # No fabricated unconditional SUCCESS lines.
    assert "Building frontend static assets: SUCCESS" not in result.output


def test_system_build_pipeline_all_skipped_still_ok(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(
        system_app,
        ["--no-backend", "--no-frontend", "--no-minibuild"],
    )
    assert result.exit_code == 0, result.output
    assert "finished successfully" in result.output


# ---------------------------------------------------------------------------
# minibuild daemon: real process + liveness-verified status
# ---------------------------------------------------------------------------

def test_daemon_lifecycle_real_process(tmp_path, monkeypatch):
    monkeypatch.setattr(build_engine, "DAEMON_PID_FILE", str(tmp_path / "d.pid"))
    monkeypatch.setattr(build_engine, "DAEMON_STATE_FILE", str(tmp_path / "d.json"))
    src = tmp_path / "watch"
    src.mkdir()
    (src / "a.py").write_text("x = 1\n", encoding="utf-8")

    state = build_engine.start_daemon(str(src), interval_sec=1)
    pid = int(state["pid"])
    try:
        assert pid != os.getpid(), "daemon PID must not be the invoking process"
        assert build_engine._pid_alive(pid)
        status = build_engine.get_daemon_status()
        assert status["status"] == "RUNNING"
        assert int(status["pid"]) == pid
        # Let the monitor heartbeat at least once.
        deadline = time.time() + 10
        while time.time() < deadline:
            s = build_engine.get_daemon_status()
            if s.get("last_heartbeat"):
                break
            time.sleep(0.5)
        assert build_engine.get_daemon_status().get("last_heartbeat")
    finally:
        stopped = build_engine.stop_daemon()
    assert stopped["status"] == "STOPPED"
    # Give SIGTERM a moment to land.
    deadline = time.time() + 10
    while time.time() < deadline and build_engine._pid_alive(pid):
        time.sleep(0.2)
    assert not build_engine._pid_alive(pid)
    assert build_engine.get_daemon_status()["status"] in ("STOPPED", "INACTIVE", "STALE")


def test_daemon_status_reports_stale_for_dead_pid(tmp_path, monkeypatch):
    import json as _json

    monkeypatch.setattr(build_engine, "DAEMON_PID_FILE", str(tmp_path / "d.pid"))
    monkeypatch.setattr(build_engine, "DAEMON_STATE_FILE", str(tmp_path / "d.json"))
    # Pick a PID that is certainly not alive.
    dead_pid = 2**22
    assert not build_engine._pid_alive(dead_pid)
    Path(tmp_path / "d.pid").write_text(str(dead_pid), encoding="utf-8")
    Path(tmp_path / "d.json").write_text(
        _json.dumps({"pid": dead_pid, "status": "RUNNING"}), encoding="utf-8"
    )
    status = build_engine.get_daemon_status()
    assert status["status"] == "STALE"
    assert "not alive" in status["detail"]


def test_docs_process_missing_source_fails_before_creating_dest(tmp_path):
    dest = tmp_path / "out"
    result = runner.invoke(docs_app, ["process",
                                      str(tmp_path / "no-such-src"),
                                      str(dest)])
    assert result.exit_code == 1
    assert not dest.exists()  # destination must not be created first


def test_docs_process_copies_real_markdown_and_counts(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.md").write_text("# A\n", encoding="utf-8")
    (src / "b.md").write_text("# B\n", encoding="utf-8")
    (src / "skip.txt").write_text("not markdown\n", encoding="utf-8")
    dest = tmp_path / "out"
    result = runner.invoke(docs_app, ["process", str(src), str(dest)])
    assert result.exit_code == 0
    assert (dest / "a.md").exists() and (dest / "b.md").exists()
    assert not (dest / "skip.txt").exists()
    assert "2" in result.output  # actual copied count reported


def test_docs_convert_missing_source_dir_fails(tmp_path):
    # python-docx is absent in this env, so the dependency gate (exit 2)
    # fires before source validation. Provide the dependency interface to
    # reach the real missing-source path (exit 1).
    import sys
    import types
    fake_docx = types.ModuleType("docx")
    sys.modules["docx"] = fake_docx
    try:
        result = runner.invoke(docs_app, ["convert", "--src",
                                          str(tmp_path / "no-such-src"),
                                          "--dst", str(tmp_path / "out")])
    finally:
        del sys.modules["docx"]
    assert result.exit_code == 1
    assert "does not exist" in result.output
