"""Mission 02 UI/CLI slice tests: operator path through the §6 reference mission.

POSITIVE: an authorized operator drives the full path via CLI
(create → plan → grant → admit → execute → verify → review → close),
plus the one-shot `mvp run`.

NEGATIVE (fail closed): grant issue without a key; expired grant denied at
admission; revoked grant denied at admission AND at execute (zero adapter
executions); close before VERIFIED refused; unknown mission refused.
"""

import json
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from mini_concierge.cli.commands.mvp import app
from mini_concierge.mvp.mission import MissionStore

runner = CliRunner()


def _make_key(tmp_path: Path) -> str:
    priv = ed25519.Ed25519PrivateKey.generate()
    pem = priv.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    p = tmp_path / "op.pem"
    p.write_bytes(pem)
    return str(p)


def _clean_env(monkeypatch):
    for k in ("MINICONCIERGE_PRIVATE_KEY_PEM", "MINICONCIERGE_PUBLIC_KEY_PEM",
              "MINICONCIERGE_KEY_PASSPHRASE"):
        monkeypatch.delenv(k, raising=False)


def _mission_state(wd: str, mid: str) -> str:
    return MissionStore(Path(wd) / "missions.jsonl").get(mid).state.value


def _op_ids(wd: str) -> dict:
    return json.loads((Path(wd) / "operator.json").read_text(encoding="utf-8"))


def _full_path(wd: str, key: str, runner: CliRunner = runner):
    """Drive create → plan → issue → admit → execute; return ids."""
    r = runner.invoke(app, ["mission", "create", "--title", "t", "--scope", "s",
                            "--operator", "op1", "--workdir", wd])
    assert r.exit_code == 0, r.output
    mid = _op_ids(wd)["mission_id"]
    r = runner.invoke(app, ["mission", "plan", "--description", "d", "--workdir", wd])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["grant", "issue", "--principal", "runner1",
                            "--capability", "test.noop", "--scope", f"{mid}:operator-slice",
                            "--issuer", "op1", "--key-file", key, "--workdir", wd])
    assert r.exit_code == 0, r.output
    gid = _op_ids(wd)["grant_id"]
    r = runner.invoke(app, ["admit", "--key-file", key, "--workdir", wd])
    assert r.exit_code == 0, r.output
    assert "ALLOW" in r.output
    r = runner.invoke(app, ["execute", "--key-file", key, "--workdir", wd])
    assert r.exit_code == 0, r.output
    return mid, gid


# ---------------------------------------------------------------------------
# Positive
# ---------------------------------------------------------------------------

def test_full_operator_path_positive(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    wd = str(tmp_path / "wd")
    key = _make_key(tmp_path)
    mid, _ = _full_path(wd, key)

    r = runner.invoke(app, ["verify", "--key-file", key, "--workdir", wd])
    assert r.exit_code == 0, r.output
    assert "PASS" in r.output
    assert _mission_state(wd, mid) == "VERIFIED"

    r = runner.invoke(app, ["review", "--workdir", wd])
    assert r.exit_code == 0, r.output
    assert "Receipt" in r.output  # receipt table rendered (the operator UI)
    assert "VERIFIED" in r.output

    r = runner.invoke(app, ["close", "--operator", "op1", "--key-file", key,
                            "--workdir", wd])
    assert r.exit_code == 0, r.output
    assert _mission_state(wd, mid) == "CLOSED"


def test_run_one_shot_positive(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    wd = str(tmp_path / "wd")
    key = _make_key(tmp_path)
    r = runner.invoke(app, ["run", "--operator", "op1", "--key-file", key,
                            "--workdir", wd])
    assert r.exit_code == 0, r.output
    assert "CLOSED" in r.output
    # one-shot artifacts are reviewable through the same operator surface
    r = runner.invoke(app, ["review", "--workdir", wd])
    assert r.exit_code == 0, r.output


# ---------------------------------------------------------------------------
# Negative — fail closed
# ---------------------------------------------------------------------------

def test_grant_issue_without_key_fails_closed(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    wd = str(tmp_path / "wd")
    r = runner.invoke(app, ["mission", "create", "--title", "t", "--scope", "s",
                            "--operator", "op1", "--workdir", wd])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["mission", "plan", "--description", "d", "--workdir", wd])
    assert r.exit_code == 0, r.output
    mid = _op_ids(wd)["mission_id"]
    r = runner.invoke(app, ["grant", "issue", "--principal", "runner1",
                            "--capability", "test.noop", "--scope", f"{mid}:operator-slice",
                            "--issuer", "op1", "--workdir", wd])
    assert r.exit_code == 1
    assert "signing key required" in r.output
    assert _mission_state(wd, mid) == "PLANNED"  # no authorization happened


def test_expired_grant_denied_at_admission(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    wd = str(tmp_path / "wd")
    key = _make_key(tmp_path)
    r = runner.invoke(app, ["mission", "create", "--title", "t", "--scope", "s",
                            "--operator", "op1", "--workdir", wd])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["mission", "plan", "--description", "d", "--workdir", wd])
    assert r.exit_code == 0, r.output
    mid = _op_ids(wd)["mission_id"]
    r = runner.invoke(app, ["grant", "issue", "--principal", "runner1",
                            "--capability", "test.noop", "--scope", f"{mid}:operator-slice",
                            "--issuer", "op1", "--ttl-hours", "0",
                            "--key-file", key, "--workdir", wd])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["admit", "--key-file", key, "--workdir", wd])
    assert r.exit_code == 3  # DENY is a valid check outcome, script-detectable
    assert "DENY" in r.output


def test_revoked_grant_denied_at_admit_and_execute(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    wd = str(tmp_path / "wd")
    key = _make_key(tmp_path)
    r = runner.invoke(app, ["mission", "create", "--title", "t", "--scope", "s",
                            "--operator", "op1", "--workdir", wd])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["mission", "plan", "--description", "d", "--workdir", wd])
    assert r.exit_code == 0, r.output
    mid = _op_ids(wd)["mission_id"]
    r = runner.invoke(app, ["grant", "issue", "--principal", "runner1",
                            "--capability", "test.noop", "--scope", f"{mid}:operator-slice",
                            "--issuer", "op1", "--key-file", key, "--workdir", wd])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["grant", "revoke", "--reason", "test revocation",
                            "--issuer", "op1", "--key-file", key, "--workdir", wd])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["admit", "--key-file", key, "--workdir", wd])
    assert r.exit_code == 3
    assert "DENY" in r.output
    # execute must fail closed: no adapter invocation, mission stays AUTHORIZED
    r = runner.invoke(app, ["execute", "--key-file", key, "--workdir", wd])
    assert r.exit_code == 1
    assert "denied" in r.output.lower()
    assert _mission_state(wd, mid) == "AUTHORIZED"
    assert not (Path(wd) / "runs").exists() or not list((Path(wd) / "runs").glob("*.json"))


def test_close_before_verified_refused(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    wd = str(tmp_path / "wd")
    key = _make_key(tmp_path)
    r = runner.invoke(app, ["mission", "create", "--title", "t", "--scope", "s",
                            "--operator", "op1", "--workdir", wd])
    assert r.exit_code == 0, r.output
    mid = _op_ids(wd)["mission_id"]
    r = runner.invoke(app, ["close", "--operator", "op1", "--key-file", key,
                            "--workdir", wd])
    assert r.exit_code == 1
    assert "VERIFIED" in r.output
    assert _mission_state(wd, mid) == "CREATED"


def test_unknown_mission_refused(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    wd = str(tmp_path / "wd")
    r = runner.invoke(app, ["mission", "show", "--mission-id", "MC-M02-nope",
                            "--workdir", wd])
    assert r.exit_code == 1
    assert "unknown mission" in r.output
