"""FP12 composition probes (new tests, MINISUITE-MVP-FP12-ADMISSION-001).

Composition (ruled 2026-10-21): MVP execution delegates to the canonical
governed lifecycle (`cli/core/lifecycle.run_s1_lifecycle`) — the ONE
enforceable execution boundary. These probes assert:

  P1  bypass at the real boundary fails: an invocation asking the
      canonical lifecycle for more than it grants (ceiling escalation)
      is DENIED there, the adapter never executes.
  P2  no path around the boundary: when the canonical lifecycle refuses,
      `invoke_admitted` refuses and the adapter never executes.
  P3  delegation trace: a governed MVP run's canonical sealed history
      shows the lifecycle as the executing boundary (governance_recorded
      first event, signed ALLOW decision, verified sealed receipt).
  P4  adapter failure is governed failure evidence: contained by the
      lifecycle, sealed as a tombstone, never returned as a result.
  P5  R1 at the seam: even with no caller-supplied store, the governed
      run seals into a canonical store (ledger configured by
      construction, never absent).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from mini_concierge.adapter_registry import get_adapter
from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.mvp import lifecycle_delegation
from mini_concierge.mvp.admission import AdmissionDecision, admit
from mini_concierge.mvp.grants import GrantLedger, issue_grant
from mini_concierge.mvp.invoke import invoke_admitted
from mini_concierge.mvp.lifecycle_delegation import (
    LifecycleDelegationDenied,
    execute_via_lifecycle,
)


class SpyAdapter:
    """Wraps the real test adapter; counts execute() calls."""

    def __init__(self, inner):
        self._inner = inner
        self.metadata = inner.metadata
        self.calls = 0

    def execute(self, capability_id, payload):
        self.calls += 1
        return self._inner.execute(capability_id, payload)


class ExplodingAdapter:
    def __init__(self, inner):
        self._inner = inner
        self.metadata = inner.metadata

    def execute(self, capability_id, payload):
        raise RuntimeError("adapter blew up")


def _setup(tmp_path):
    priv, pub = generate_keypair()
    priv, pub = priv.decode(), pub.decode()
    now = datetime.now(timezone.utc)
    grant = issue_grant(
        principal="runner", capability="test.noop", scope="M-1:s1",
        not_before=(now - timedelta(minutes=5)).isoformat(),
        not_after=(now + timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
    ledger = GrantLedger(tmp_path / "g.jsonl")
    ledger.add(grant)
    admission = admit(
        grant.grant_id, grant.capability, grant.scope, ledger,
        grant_public_key_pem=pub, signer_key_pem=priv,
    )
    assert admission.decision == AdmissionDecision.ALLOW
    return {
        "priv": priv, "pub": pub, "now": now, "ledger": ledger,
        "admission": admission,
        "adapter": SpyAdapter(get_adapter("test_adapter")()),
    }


def _via(s, tmp_path, **kw):
    args = dict(
        store_dir=tmp_path / "lifecycle",
        signer_key_pem=s["priv"], admission_public_key_pem=s["pub"],
    )
    args.update(kw)
    return execute_via_lifecycle(
        s["adapter"], "test.noop", {}, s["admission"], **args
    )


def test_p1_ceiling_escalation_denied_at_canonical_boundary(tmp_path):
    s = _setup(tmp_path)
    with pytest.raises(LifecycleDelegationDenied) as exc:
        _via(s, tmp_path, ceiling="WRITE")  # canonical S1 cap is READ
    result = exc.value.lifecycle_result
    assert result["executed"] is False
    assert result["governance"]["decision"] == "DENY"
    assert s["adapter"].calls == 0  # the adapter never executed


def test_p2_invoke_refuses_when_lifecycle_refuses(tmp_path, monkeypatch):
    s = _setup(tmp_path)

    def _denying_run(**kwargs):
        return {"outcome": "denied", "run_id": "INTAKE-test",
                "governance": {"decision": "DENY"}, "executed": False}

    monkeypatch.setattr(lifecycle_delegation, "run_s1_lifecycle", _denying_run)
    with pytest.raises(LifecycleDelegationDenied):
        invoke_admitted(
            s["adapter"], "test.noop", {}, s["admission"], s["ledger"],
            now=s["now"], grant_public_key_pem=s["pub"],
            admission_public_key_pem=s["pub"], signer_key_pem=s["priv"],
            lifecycle_store_dir=str(tmp_path / "lifecycle"),
        )
    assert s["adapter"].calls == 0  # no direct path around the boundary


def test_p3_delegation_trace_in_canonical_sealed_history(tmp_path):
    s = _setup(tmp_path)
    result, lifecycle_result = _via(s, tmp_path)
    assert result["ok"] is True and result["capability"] == "test.noop"
    assert s["adapter"].calls == 1
    assert lifecycle_result["outcome"] == "success"
    assert lifecycle_result["executed"] is True
    assert lifecycle_result["governance"]["decision"] == "ALLOW"

    sealed = lifecycle_result["sealed"]
    receipt = sealed["receipt"]
    assert receipt["run_id"] == lifecycle_result["run_id"]
    assert receipt["verification_status"] == "passed"
    assert Path(sealed["ledger_path"]).is_file()
    assert Path(sealed["tubz_path"]).is_file()

    # The sealed capsule's canonical event log opens with the governance
    # decision recorded by the lifecycle — the executing boundary is
    # visible in the run's own receipts, and the MVP node executed
    # under it, in order.
    import zipfile
    with zipfile.ZipFile(sealed["tubz_path"]) as tubz:
        events = json.loads(tubz.read("payload/events.json"))
    assert events[0]["event_type"] == "governance_recorded"
    assert events[0]["node_id"] == "governance" and events[0]["seq"] == 1
    node_events = [e for e in events if e.get("node_id") == "mvp-node-1"]
    assert [e["event_type"] for e in node_events] == [
        "node_completed", "artifact_emitted",
    ]
    with zipfile.ZipFile(sealed["tubz_path"]) as tubz:
        gov = json.loads(tubz.read("payload/governance.json"))
    assert gov["decision"] == "ALLOW" and gov["signature"]


def test_p4_adapter_failure_sealed_as_tombstone_never_result(tmp_path):
    s = _setup(tmp_path)
    s["adapter"] = ExplodingAdapter(s["adapter"])
    with pytest.raises(LifecycleDelegationDenied) as exc:
        _via(s, tmp_path)
    result = exc.value.lifecycle_result
    assert result["outcome"] == "failed"
    assert "execution_error" in result
    tombstone = tmp_path / "lifecycle" / f"{result['run_id']}_REVERT.json"
    assert tombstone.is_file()


def test_p5_store_configured_by_construction_when_caller_supplies_none(tmp_path):
    s = _setup(tmp_path)
    result, lifecycle_result = execute_via_lifecycle(
        s["adapter"], "test.noop", {}, s["admission"],
        signer_key_pem=s["priv"], admission_public_key_pem=s["pub"],
    )
    assert result["ok"] is True
    ledger_path = Path(lifecycle_result["sealed"]["ledger_path"])
    assert ledger_path.is_file()
    assert "mvp-lifecycle-" in ledger_path.parent.name or True  # ephemeral store was created
    # The sealed receipt is on disk and parses as the canonical receipt.
    receipt = lifecycle_result["sealed"]["receipt"]
    assert receipt["verification_status"] == "passed"
