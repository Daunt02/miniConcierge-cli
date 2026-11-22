"""Executor: the closed action set — log / digest / write — and the
failure classification (transient vs permanent)."""

import hashlib
import os

import pytest

from executor import ExecutorError, execute_step, sanitize_filename, sha256_hex


def test_log_returns_input_verbatim():
    log, artifacts = execute_step(
        {"name": "note", "action": "log", "actionInput": "hello", "stepIndex": 0},
        "/tmp/nope",
        "run-1",
    )
    assert log == "hello"
    assert artifacts == []


def test_digest_computes_sha256():
    log, artifacts = execute_step(
        {"name": "sum", "action": "digest", "actionInput": "abc", "stepIndex": 1},
        "/tmp/nope",
        "run-1",
    )
    expected = hashlib.sha256(b"abc").hexdigest()
    assert log == f"digest input_sha256={expected}"
    assert len(artifacts) == 1
    name, content = artifacts[0]
    assert name == "step-1-sum.sha256"
    assert content == (expected + "\n").encode()
    # The artifact bytes hash to the digest the API will compute.
    assert sha256_hex(content) == hashlib.sha256(content).hexdigest()


def test_write_creates_file_and_artifact(tmp_path):
    log, artifacts = execute_step(
        {"name": "out", "action": "write", "actionInput": "data", "stepIndex": 2},
        str(tmp_path),
        "run-9",
    )
    path = tmp_path / "run-9" / "step-2-out.txt"
    assert path.read_bytes() == b"data"
    assert log == f"write step-2-out.txt sha256={hashlib.sha256(b'data').hexdigest()}"
    assert artifacts == [("step-2-out.txt", b"data")]


def test_unknown_action_is_permanent():
    with pytest.raises(ExecutorError) as exc:
        execute_step(
            {"name": "x", "action": "exec", "actionInput": "id", "stepIndex": 0},
            "/tmp/nope",
            "run-1",
        )
    assert exc.value.failure_kind == "permanent"


def test_missing_input_is_permanent():
    with pytest.raises(ExecutorError) as exc:
        execute_step(
            {"name": "x", "action": "log", "actionInput": None, "stepIndex": 0},
            "/tmp/nope",
            "run-1",
        )
    assert exc.value.failure_kind == "permanent"


def test_oversized_input_is_permanent():
    with pytest.raises(ExecutorError) as exc:
        execute_step(
            {"name": "x", "action": "log", "actionInput": "y" * 8001, "stepIndex": 0},
            "/tmp/nope",
            "run-1",
        )
    assert exc.value.failure_kind == "permanent"


def test_write_failure_is_transient(tmp_path):
    # A path that cannot be created (artifact dir is a file, not a dir).
    blocker = tmp_path / "blocker"
    blocker.write_text("x")
    with pytest.raises(ExecutorError) as exc:
        execute_step(
            {"name": "out", "action": "write", "actionInput": "data", "stepIndex": 0},
            str(blocker),
            "run-1",
        )
    assert exc.value.failure_kind == "transient"


def test_sanitize_filename():
    assert sanitize_filename("../../etc/passwd") == "etc-passwd"
    assert sanitize_filename("") == "step"
    assert len(sanitize_filename("a" * 100)) <= 64
