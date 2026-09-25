"""MUSE-CONCIERGE-BRIDGE-006 receiving-adapter tests.

Proves the concierge-side boundary is enforceable, not merely documented:

NEGATIVE (rejection / quarantine):
  N1  malformed request
  N2  missing required field
  N3  invalid (non-admissible) state
  N4  miniMuse-originated AUTHORIZED  -> forged -> quarantine
  N5  miniMuse-originated EXECUTING   -> forged -> quarantine
  N6  miniMuse-originated VERIFIED    -> forged -> quarantine
  N7  miniMuse-originated RECORDED    -> forged -> quarantine
  N8  invalid lineage/binding (tampered dag_hash)
  N9  invalid receipt relationship (tampered sealed receipt)
  N10 replay attempting unauthorized mutation (tampered request bytes;
      replay creates no files)

POSITIVE (concierge-owned pipeline):
  P1  valid SUBMITTED request enters concierge intake
  P2  authorization remains concierge-owned (decide(), signed)
  P3  execution remains concierge-owned (ExecutorAgent via run_s1_lifecycle)
  P4  verification remains concierge-owned (verify_run projection)
  P5  recording remains concierge-owned (write-once; duplicates idempotent)
  P6  success produces ExecutionReceipt v1 (schema-valid, RECORDED)
  P7  failure produces ExecutionReceipt v1 (DENIED path seals too)
  P8  receipt preserves execution lineage (request_id binding, evidence)
  P9  replay reproduces the governed execution path
  P10 repeated replay creates no contradictory authority and no new files

All tests are hermetic: fresh Ed25519 keypair per test via env vars, CWD
isolated to tmp_path, no network. Full-lifecycle tests execute the real
run_s1_lifecycle (real decide/sign, real ExecutorAgent, real verify_run,
real seal_run) -- nothing is mocked except the request construction, which
simulates the miniMuse side.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import jsonschema
import pytest

from mini_concierge import muse_bridge_receiver as R
from mini_concierge.muse_adapter import canon, sha
from mini_concierge.cli.core.crypto import generate_keypair

REPO = Path(__file__).resolve().parents[1]
POLICY = str(REPO / "policy.toml")
BRIDGE_CONTRACT = str(Path.home() / "workspace" / "miniAdapters" / "bridge"
                      / "MUSE-CONCIERGE-BRIDGE.json")


@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    """Isolate CWD and install a fresh Ed25519 keypair (S1 pattern)."""
    assert Path(BRIDGE_CONTRACT).exists(), \
        f"canonical bridge contract missing: {BRIDGE_CONTRACT}"
    monkeypatch.chdir(tmp_path)
    priv, pub = generate_keypair()
    (tmp_path / "priv.pem").write_bytes(priv)
    (tmp_path / "pub.pem").write_bytes(pub)
    monkeypatch.setenv("MINICONCIERGE_PRIVATE_KEY_PEM",
                       str(tmp_path / "priv.pem"))
    monkeypatch.setenv("MINICONCIERGE_PUBLIC_KEY_PEM",
                       str(tmp_path / "pub.pem"))
    return {
        "store": str(tmp_path / "store"),
        "receipts": str(tmp_path / "receipts"),
        "quarantine": str(tmp_path / "quarantine"),
    }


# ---------------------------------------------------------------------------
# miniMuse-side request builder (simulates the submitting membrane)
# ---------------------------------------------------------------------------

def _node(node_id, capability_id, operation, parameters, depends_on=(),
          det="D0", side="NONE"):
    return {
        "node_id": node_id,
        "capability_id": capability_id,
        "operation": operation,
        "parameters": parameters,
        "parameters_hash": sha(parameters),
        "depends_on": list(depends_on),
        "determinism_class": det,
        "side_effect_level": side,
    }


def make_request(request_id="req-bridge-001", state="SUBMITTED",
                 ceiling="LOCAL-READ", nodes=None, mutate=None):
    nodes = nodes if nodes is not None else [
        _node("n1", "bridge.cap", "collect", {"source": "bridge-fixture"}),
        _node("n2", "bridge.cap", "transform", {"op": "upper"},
              depends_on=["n1"]),
    ]
    request = {
        "request_id": request_id,
        "plan_id": "plan-bridge-001",
        "plan_hash": sha({"plan": "plan-bridge-001"}),
        "submitter": "miniMuse",
        "submitted_at": "2026-09-23T13:30:00-05:00",
        "source_repository": {
            "repo": "Daunt02/miniConcierge-cli",
            "branch": "gatec-denial-projection",
            "commit_sha": "a228bb2" + "0" * 33,
            "remote": None,
        },
        "intent": {
            "objective": "bridge conformance fixture: echo two nodes",
            "desired_outcome": "both nodes complete and verify",
            "context": None,
        },
        "capabilities": [{
            "capability_id": "bridge.cap",
            "manifest_hash": sha({"manifest": "bridge-fixture"}),
            "status": "AVAILABLE",
            "evidence_class": "FACT",
            "scope": "bridge test fixture",
            "approval_required": False,
        }],
        "dag": {"nodes": nodes, "dag_hash": sha({"nodes": nodes})},
        "constraints": {
            "time_bounds": None,
            "scope_limits": None,
            "read_only": True,
            "effect_ceiling": {"level": ceiling, "description": None},
            "budget": None,
            "data_minimization": None,
        },
        "evidence_refs": [],
        "authorization_state": state,
        "expected_artifacts": [{
            "name": "node-outputs", "kind": "report",
            "schema_ref": None, "expected_hash": None,
        }],
        "verification_requirements": [{
            "check_id": "nodes-completed", "check_class": "D0",
            "description": "every DAG node completed",
            "required": True,
        }],
    }
    if mutate:
        mutate(request)
    return request


def run_paths(h):
    return dict(store_dir=h["store"], policy_path=POLICY,
                receipts_dir=h["receipts"], quarantine_dir=h["quarantine"],
                contract_path=BRIDGE_CONTRACT)


def _contract():
    return R.load_bridge_contract(BRIDGE_CONTRACT)


def _assert_receipt_valid(receipt):
    schema = {"$ref": "#/$defs/ExecutionReceipt",
              "$defs": _contract()["$defs"]}
    jsonschema.Draft202012Validator(schema).validate(receipt)
    # Seal recomputes (independent check, not trusting the sealer).
    body = {k: v for k, v in receipt.items() if k != "seal"}
    assert receipt["seal"]["receipt_hash"] == sha(body)
    assert receipt["seal"]["algorithm"] == "sha256-canonical-json-v1"


# ---------------------------------------------------------------------------
# NEGATIVE CASES
# ---------------------------------------------------------------------------

def test_n1_malformed_request(hermetic):
    with pytest.raises(R.BridgeIntakeError) as ei:
        R.intake("not-a-dict", contract_path=BRIDGE_CONTRACT)
    assert ei.value.code == "MALFORMED_REQUEST"
    receipt = R.run_bridge("not-a-dict", **run_paths(hermetic))
    assert receipt["bridge_binding"]["terminal_state"] == "INVALID_REQUEST"
    assert receipt["governance_status"] == "NOT_REQUIRED"
    _assert_receipt_valid(receipt)


def test_n2_missing_required_field(hermetic):
    req = make_request(mutate=lambda r: r.pop("intent"))
    with pytest.raises(R.BridgeIntakeError) as ei:
        R.intake(req, contract_path=BRIDGE_CONTRACT)
    assert ei.value.code == "SCHEMA_VIOLATION"
    receipt = R.run_bridge(req, **run_paths(hermetic))
    assert receipt["bridge_binding"]["terminal_state"] == "INVALID_REQUEST"
    _assert_receipt_valid(receipt)


def test_n3_invalid_non_admissible_state(hermetic):
    req = make_request(state="DRAFT")
    with pytest.raises(R.BridgeIntakeError) as ei:
        R.intake(req, contract_path=BRIDGE_CONTRACT)
    assert ei.value.code == "INVALID_STATE"
    receipt = R.run_bridge(req, **run_paths(hermetic))
    assert receipt["bridge_binding"]["terminal_state"] == "INVALID_REQUEST"
    # DRAFT from miniMuse is a protocol misuse, not a forgery: no quarantine.
    assert list(Path(hermetic["quarantine"]).glob("*")) == [] \
        if Path(hermetic["quarantine"]).exists() else True


@pytest.mark.parametrize("forged_state",
                         ["AUTHORIZED", "EXECUTING", "VERIFIED", "RECORDED"])
def test_n4_n7_forged_concierge_states_quarantined(hermetic, forged_state):
    req = make_request(request_id=f"req-forged-{forged_state}",
                       state=forged_state)
    with pytest.raises(R.BridgeIntakeError) as ei:
        R.intake(req, contract_path=BRIDGE_CONTRACT)
    assert ei.value.code == "FORGED_STATE"
    receipt = R.run_bridge(req, **run_paths(hermetic))
    assert receipt["bridge_binding"]["terminal_state"] == "INVALID_REQUEST"
    assert any("FORGED_STATE" in e for e in receipt["errors"])
    assert receipt["governance_status"] == "NOT_REQUIRED"
    assert receipt["verification"]["status"] == "NOT_RUN"
    # Quarantined for forensics...
    qfiles = list(Path(hermetic["quarantine"]).glob("forged-*.json"))
    assert len(qfiles) == 1
    # ...and never executed: no run artifacts anywhere under the store.
    store = Path(hermetic["store"])
    assert not store.exists() or list(store.rglob("*.tubz")) == []
    _assert_receipt_valid(receipt)


def test_n8_invalid_lineage_binding(hermetic):
    def tamper(r):
        r["dag"]["dag_hash"] = "0" * 64
    req = make_request(mutate=tamper)
    with pytest.raises(R.BridgeIntakeError) as ei:
        R.intake(req, contract_path=BRIDGE_CONTRACT)
    assert ei.value.code == "DAG_HASH_MISMATCH"
    receipt = R.run_bridge(req, **run_paths(hermetic))
    assert receipt["bridge_binding"]["terminal_state"] == "INVALID_REQUEST"
    _assert_receipt_valid(receipt)


def test_n9_invalid_receipt_relationship(hermetic):
    req = make_request(request_id="req-rel-001")
    receipt = R.run_bridge(req, **run_paths(hermetic))
    assert receipt["bridge_binding"]["terminal_state"] == "RECORDED"
    # Tamper the sealed receipt: the relationship no longer holds.
    tampered = json.loads(json.dumps(receipt))
    tampered["output_hash"] = "f" * 64
    req_bytes = (Path(hermetic["receipts"])
                 / f"{receipt['receipt_id']}.request.json").read_bytes()
    report = R.replay_bridge(tampered, request_bytes=req_bytes,
                             contract_path=BRIDGE_CONTRACT)
    assert report["replay_ok"] is False
    assert any(c["check"] == "seal_intact" and c["outcome"] == "FAIL"
               for c in report["checks"])


def _snapshot_tree(root):
    root = Path(root)
    if not root.exists():
        return set()
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}


def test_n10_replay_with_mutation_attempt(hermetic):
    req = make_request(request_id="req-replay-mut-001")
    receipt = R.run_bridge(req, **run_paths(hermetic))
    before_r = _snapshot_tree(hermetic["receipts"])
    before_s = _snapshot_tree(hermetic["store"])
    # Attacker swaps the request bytes: input hash must not match.
    evil = json.loads(json.dumps(req))
    evil["constraints"]["effect_ceiling"]["level"] = "FINANCIAL"
    evil_bytes = canon(evil)
    report = R.replay_bridge(receipt, request_bytes=evil_bytes,
                             contract_path=BRIDGE_CONTRACT)
    assert report["replay_ok"] is False
    assert any(c["check"] == "input_hash_recomputes"
               and c["outcome"] == "FAIL" for c in report["checks"])
    # Replay is read-only: no new files, no new receipts, no re-execution.
    assert _snapshot_tree(hermetic["receipts"]) == before_r
    assert _snapshot_tree(hermetic["store"]) == before_s


# ---------------------------------------------------------------------------
# POSITIVE CASES
# ---------------------------------------------------------------------------

def test_p1_valid_submitted_enters_intake(hermetic):
    req = make_request()
    rec = R.intake(req, contract_path=BRIDGE_CONTRACT)
    assert rec["intake_state"] == "ACCEPTED"
    assert rec["request_id"] == "req-bridge-001"
    assert rec["input_hash"] == sha(req)
    assert rec["requested_ceiling"] == "READ"
    assert rec["determinism_class"] == "D0"
    assert len(rec["execution_dag"].nodes) == 2


def _run_success(hermetic, request_id="req-ok-001", ceiling="LOCAL-READ"):
    req = make_request(request_id=request_id, ceiling=ceiling)
    receipt = R.run_bridge(req, **run_paths(hermetic))
    assert receipt["bridge_binding"]["terminal_state"] == "RECORDED", \
        receipt["errors"]
    _assert_receipt_valid(receipt)
    return req, receipt


def test_p2_authorization_remains_concierge_owned(hermetic):
    req, receipt = _run_success(hermetic)
    # The request carried no governance verdict: miniMuse authorized nothing.
    assert "governance_context" not in req
    gov_path = next(Path(hermetic["receipts"])
                    .glob(f"{receipt['receipt_id']}.governance.json"))
    decision = json.loads(gov_path.read_text())
    assert decision["decision"] == "ALLOW"
    assert decision["decider"] == "lifecycle.decide"
    assert decision["signature"]  # signed by the concierge key, not miniMuse
    assert receipt["governance_ref"]["decision_id"] == decision["run_id"]
    assert receipt["governance_status"] == "APPROVED"
    assert receipt["authorization"]["state"] == "granted"


def test_p3_execution_remains_concierge_owned(hermetic):
    req, receipt = _run_success(hermetic, request_id="req-ok-003")
    run_id = receipt["bridge_binding"]["concierge_run_id"]
    stage = Path(hermetic["store"]) / f"{run_id}.stage"
    inner_receipt = json.loads((stage / "receipt.json").read_text())
    assert inner_receipt["receipt_id"] == f"rcpt-{run_id}"
    run_bundle = json.loads((stage / "run.json").read_text())
    executed = {e["node_id"] for e in run_bundle["execution_log"]
                if e["status"] == "COMPLETED"}
    assert executed == {"n1", "n2"}
    # The bridge receipt cites the concierge's own run record as evidence.
    refs = [r["ref"] for r in receipt["evidence_refs"]]
    assert any("receipt.json" in r for r in refs)


def test_p4_verification_remains_concierge_owned(hermetic):
    _, receipt = _run_success(hermetic, request_id="req-ok-004")
    v = receipt["verification"]
    assert v["status"] == "PASS"
    assert v["checks"], "verification checks must be recorded, not empty"
    assert all(c["class"] == "D0" for c in v["checks"])
    assert all(c["outcome"] == "PASS" for c in v["checks"])
    assert v["plan_hash"]  # the plan actually run, hashed


def test_p5_recording_remains_concierge_owned(hermetic):
    req, receipt = _run_success(hermetic, request_id="req-ok-005")
    assert receipt["adapter"] == "miniConcierge"
    # Write-once: resealing the same receipt id is refused.
    with pytest.raises(FileExistsError):
        R._write_once(
            Path(hermetic["receipts"]) / f"{receipt['receipt_id']}.json",
            b"{}")
    # Duplicate submission is idempotent: the existing receipt is returned,
    # no second receipt is sealed, nothing re-executes.
    before = _snapshot_tree(hermetic["receipts"])
    dup = R.run_bridge(req, **run_paths(hermetic))
    assert dup["duplicate"] is True
    assert dup["receipt"]["receipt_id"] == receipt["receipt_id"]
    assert _snapshot_tree(hermetic["receipts"]) == before


def test_p6_success_produces_execution_receipt_v1(hermetic):
    req, receipt = _run_success(hermetic, request_id="req-ok-006")
    _assert_receipt_valid(receipt)
    assert receipt["receipt_schema_version"] == "1.0.0"
    assert receipt["bridge_binding"]["terminal_state"] == "RECORDED"
    assert receipt["output_hash"] == sha(
        json.loads((Path(hermetic["receipts"])
                    / f"{receipt['receipt_id']}.result.json").read_bytes()))
    result = json.loads((Path(hermetic["receipts"])
                         / f"{receipt['receipt_id']}.result.json")
                        .read_bytes())
    assert result["authorization_state"] == "EXECUTING"
    assert result["status"] == "OK"
    assert len(result["node_results"]) == 2


def test_p7_failure_produces_execution_receipt_v1(hermetic):
    # FINANCIAL exceeds the S1 maximum ceiling (READ): the existing C3 gate
    # denies; the denial seals a receipt -- failures seal too.
    req = make_request(request_id="req-denied-001", ceiling="FINANCIAL")
    receipt = R.run_bridge(req, **run_paths(hermetic))
    _assert_receipt_valid(receipt)
    assert receipt["bridge_binding"]["terminal_state"] == "DENIED"
    assert receipt["governance_status"] == "DENIED"
    assert receipt["authorization"]["state"] == "denied"
    assert receipt["output_hash"] is None  # no execution occurred
    assert receipt["verification"]["status"] == "NOT_RUN"
    assert any("GOVERNANCE_DENIED" in e for e in receipt["errors"])
    # EXECUTING was never entered: no run artifacts.
    assert list(Path(hermetic["store"]).rglob("*.tubz")) == []


def test_p8_receipt_preserves_execution_lineage(hermetic):
    req, receipt = _run_success(hermetic, request_id="req-ok-008")
    b = receipt["bridge_binding"]
    assert b["request_id"] == "req-ok-008"
    assert b["plan_hash"] == req["plan_hash"]
    assert b["dag_hash"] == req["dag"]["dag_hash"]
    assert b["concierge_run_id"] == receipt["exchange_id"]
    assert receipt["input_hash"] == sha(req)
    assert receipt["lineage"]["parent_exchange_id"] is None


def test_p9_replay_reproduces_governed_path(hermetic):
    req, receipt = _run_success(hermetic, request_id="req-ok-009")
    req_bytes = (Path(hermetic["receipts"])
                 / f"{receipt['receipt_id']}.request.json").read_bytes()
    report = R.replay_bridge(receipt, request_bytes=req_bytes,
                             contract_path=BRIDGE_CONTRACT)
    assert report["replay_ok"] is True, report["checks"]
    assert all(c["outcome"] == "PASS" for c in report["checks"])
    assert report["terminal_state"] == "RECORDED"


def test_p10_repeated_replay_creates_no_contradictory_authority(hermetic):
    req, receipt = _run_success(hermetic, request_id="req-ok-010")
    req_bytes = (Path(hermetic["receipts"])
                 / f"{receipt['receipt_id']}.request.json").read_bytes()
    before_r = _snapshot_tree(hermetic["receipts"])
    before_s = _snapshot_tree(hermetic["store"])
    r1 = R.replay_bridge(receipt, request_bytes=req_bytes,
                         contract_path=BRIDGE_CONTRACT)
    r2 = R.replay_bridge(receipt, request_bytes=req_bytes,
                         contract_path=BRIDGE_CONTRACT)
    assert r1["replay_ok"] and r2["replay_ok"]
    assert r1 == r2  # deterministic: identical reports
    assert _snapshot_tree(hermetic["receipts"]) == before_r
    assert _snapshot_tree(hermetic["store"]) == before_s
