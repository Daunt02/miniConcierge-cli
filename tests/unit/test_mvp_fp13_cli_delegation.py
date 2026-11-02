"""FP13 CLI delegation probes (new tests, MINISUITE-MVP-FP13-CLI-001).

FP12 composed MVP execution onto the canonical governed lifecycle
(`cli/core/lifecycle.run_s1_lifecycle`) — the ONE enforceable execution
boundary. FP13 ports the operator CLI onto that composed backend. These
probes assert, through the *registered top-level CLI surface*
(`mini_concierge.cli.main` app, `mvp` group), that:

  C1  a governed one-shot `mvp run` leaves the FP12 delegation trace in
      its canonical sealed history: the lifecycle is the executing
      boundary (governance_recorded first, signed ALLOW, the MVP node
      completing under it, verified sealed receipt).
  C2  a stepwise `mvp execute` produces the same trace — the CLI does
      not reach the adapter except through `invoke_admitted` →
      canonical lifecycle — and records exactly one run.
  C3  a DENY path fails closed: `mvp admit` on a revoked grant exits 3
      (DENY), `mvp execute` refuses, and ZERO executions occur (no run
      record, the canonical lifecycle is never entered — no sealed
      capsule is produced).
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from typer.testing import CliRunner

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from mini_concierge.cli.main import app
from mini_concierge.mvp import lifecycle_delegation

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


def _op_ids(wd: str) -> dict:
    return json.loads((Path(wd) / "operator.json").read_text(encoding="utf-8"))


def _assert_delegation_trace(store_dir: Path) -> None:
    """The canonical sealed history shows the lifecycle as the boundary."""
    tubz_files = sorted(store_dir.rglob("*.tubz"))
    assert len(tubz_files) == 1, f"expected one sealed capsule, got {tubz_files}"
    with zipfile.ZipFile(tubz_files[0]) as tubz:
        events = json.loads(tubz.read("payload/events.json"))
        gov = json.loads(tubz.read("payload/governance.json"))
        receipt = json.loads(tubz.read("payload/receipt.json"))
    # Governance is recorded first, by the lifecycle itself (seq 1).
    assert events[0]["event_type"] == "governance_recorded"
    assert events[0]["node_id"] == "governance" and events[0]["seq"] == 1
    # The MVP node executed UNDER that decision, in canonical order.
    node_events = [e for e in events if e.get("node_id") == "mvp-node-1"]
    assert [e["event_type"] for e in node_events] == [
        "node_completed", "artifact_emitted",
    ]
    assert events[-1]["event_type"] == "verification_recorded"
    # The decision was a signed ALLOW and the run sealed verified.
    assert gov["decision"] == "ALLOW" and gov["signature"]
    assert receipt["verification_status"] == "passed" and receipt["signature"]


def _drive_to_grant(wd: str, key: str) -> tuple[str, str]:
    r = runner.invoke(app, ["mvp", "mission", "create", "--title", "t",
                            "--scope", "s", "--operator", "op1",
                            "--workdir", wd])
    assert r.exit_code == 0, r.output
    mid = _op_ids(wd)["mission_id"]
    r = runner.invoke(app, ["mvp", "mission", "plan", "--description", "d",
                            "--workdir", wd])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["mvp", "grant", "issue", "--principal", "runner1",
                            "--capability", "test.noop",
                            "--scope", f"{mid}:operator-slice",
                            "--issuer", "op1", "--key-file", key,
                            "--workdir", wd])
    assert r.exit_code == 0, r.output
    return mid, _op_ids(wd)["grant_id"]


# ---------------------------------------------------------------------------
# C1 — one-shot `mvp run` leaves the delegation trace in the workdir store
# ---------------------------------------------------------------------------

def test_c1_cli_run_delegation_trace(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    wd = str(tmp_path / "wd")
    key = _make_key(tmp_path)
    r = runner.invoke(app, ["mvp", "run", "--operator", "op1",
                            "--key-file", key, "--workdir", wd])
    assert r.exit_code == 0, r.output
    assert "CLOSED" in r.output
    # run_reference_mission configures <workdir>/lifecycle as the
    # canonical store (FP12) — the sealed history lands there.
    _assert_delegation_trace(Path(wd) / "lifecycle")


# ---------------------------------------------------------------------------
# C2 — stepwise `mvp execute` delegates identically; exactly one run
# ---------------------------------------------------------------------------

def test_c2_cli_execute_delegation_trace(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    wd = str(tmp_path / "wd")
    key = _make_key(tmp_path)
    # The CLI does not pass a lifecycle store to invoke_admitted, so the
    # delegation seam configures an ephemeral one by construction (FP12
    # P5). Redirect only its location so the trace can be asserted.
    store = tmp_path / "cli-lifecycle"
    monkeypatch.setattr(
        lifecycle_delegation, "default_store_dir", lambda: store
    )
    _drive_to_grant(wd, key)
    r = runner.invoke(app, ["mvp", "admit", "--key-file", key,
                            "--workdir", wd])
    assert r.exit_code == 0, r.output
    assert "ALLOW" in r.output
    r = runner.invoke(app, ["mvp", "execute", "--key-file", key,
                            "--workdir", wd])
    assert r.exit_code == 0, r.output
    _assert_delegation_trace(store)
    runs = list((Path(wd) / "runs").glob("*.json"))
    assert len(runs) == 1  # exactly one governed execution was recorded


# ---------------------------------------------------------------------------
# C3 — DENY exits 3 and nothing executes
# ---------------------------------------------------------------------------

def test_c3_cli_deny_exits_3_zero_executions(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    wd = str(tmp_path / "wd")
    key = _make_key(tmp_path)
    store = tmp_path / "cli-lifecycle"
    monkeypatch.setattr(
        lifecycle_delegation, "default_store_dir", lambda: store
    )
    _drive_to_grant(wd, key)
    r = runner.invoke(app, ["mvp", "grant", "revoke", "--reason", "probe",
                            "--issuer", "op1", "--key-file", key,
                            "--workdir", wd])
    assert r.exit_code == 0, r.output
    # Admission check on the revoked grant: DENY, exit 3.
    r = runner.invoke(app, ["mvp", "admit", "--key-file", key,
                            "--workdir", wd])
    assert r.exit_code == 3, r.output
    assert "DENY" in r.output
    # Execute refuses at its fresh admission, before any invocation.
    r = runner.invoke(app, ["mvp", "execute", "--key-file", key,
                            "--workdir", wd])
    assert r.exit_code == 1, r.output
    # Zero executions: no run record, and the canonical lifecycle was
    # never entered (no sealed capsule, no tombstone).
    runs_dir = Path(wd) / "runs"
    assert not runs_dir.exists() or not list(runs_dir.glob("*.json"))
    assert not store.exists() or not list(store.rglob("*.tubz"))
    assert not store.exists() or not list(store.rglob("*_REVERT.json"))
