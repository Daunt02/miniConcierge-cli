"""FP16 / Q2 RENAME probes (FP12 STOP-2, ruled RENAME 2026-10-22).

The review surface's unbound ref bundle is named "refs", not "provenance":
get_review() returns the same five ref values under the honest key, and the
CLI review rendering consumes the renamed key without error.
"""

import json
from pathlib import Path

from typer.testing import CliRunner

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from mini_concierge.cli.commands.mvp import app
from mini_concierge.mvp.mission import MissionState, MissionStore, create_mission
from mini_concierge.mvp.review import get_review

runner = CliRunner()

_FIVE_REFS = {
    "plan_ref": "PLAN-1",
    "grant_refs": ["GRANT-1"],
    "admission_refs": ["ADM-1"],
    "receipt_refs": ["RCPT-1"],
    "verification_ref": "VER-1",
}


def test_get_review_renamed_key_same_values(tmp_path):
    store = MissionStore(tmp_path / "m.jsonl")
    rec = create_mission(store, title="t", scope="s",
                         success_criteria=["c"], operator="op")
    for state in (MissionState.PLANNED, MissionState.AUTHORIZED,
                  MissionState.EXECUTING, MissionState.VERIFIED):
        rec = store.transition(rec.mission_id, state, "op", reason="x")
    for k, v in _FIVE_REFS.items():
        rec.refs[k] = v
    store.put(rec)

    review = get_review(rec.mission_id, store)
    assert "provenance" not in review
    assert review["refs"] == _FIVE_REFS


def _make_key(tmp_path: Path) -> str:
    priv = ed25519.Ed25519PrivateKey.generate()
    pem = priv.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    p = tmp_path / "op.pem"
    p.write_bytes(pem)
    return str(p)


def test_cli_review_renders_renamed_key(tmp_path, monkeypatch):
    for k in ("MINICONCIERGE_PRIVATE_KEY_PEM", "MINICONCIERGE_PUBLIC_KEY_PEM",
              "MINICONCIERGE_KEY_PASSPHRASE"):
        monkeypatch.delenv(k, raising=False)
    wd = str(tmp_path / "wd")
    key = _make_key(tmp_path)

    r = runner.invoke(app, ["mission", "create", "--title", "t", "--scope", "s",
                            "--operator", "op1", "--workdir", wd])
    assert r.exit_code == 0, r.output
    mid = json.loads((Path(wd) / "operator.json").read_text(encoding="utf-8"))["mission_id"]
    r = runner.invoke(app, ["mission", "plan", "--description", "d", "--workdir", wd])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["grant", "issue", "--principal", "runner1",
                            "--capability", "test.noop", "--scope", f"{mid}:operator-slice",
                            "--issuer", "op1", "--key-file", key, "--workdir", wd])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["admit", "--key-file", key, "--workdir", wd])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["execute", "--key-file", key, "--workdir", wd])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["verify", "--key-file", key, "--workdir", wd])
    assert r.exit_code == 0, r.output

    r = runner.invoke(app, ["review", "--workdir", wd])
    assert r.exit_code == 0, r.output  # no KeyError on the renamed key
    assert "Refs" in r.output
    assert "Provenance" not in r.output
