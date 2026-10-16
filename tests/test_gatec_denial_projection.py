"""GATE C -- inner-DENY -> outer-result projection correction.

Proves the projection contract: an inner S1 governance DENY must never be
represented as an outer success.  The sanctioned executor projects the
inner lifecycle outcome onto the outer result vocabulary:

    inner "denied"  -> InnerGovernanceDenied  -> GOVERNANCE_DENIED
    inner "failed"  -> InnerLifecycleFailed   -> ADAPTER_FAILURE
    inner "success" -> returned unchanged     -> existing path

Covers the eight GATE C acceptance tests:
  1. inner DENY: outer result != SUCCESS
  2. explicit governance-denial representation
  3. no causal execution after DENY
  4. truthful denied receipt
  5. historically distinguishable denial
  6. replay preserves the denial
  7. existing success path regression
  8. DENY distinct from runtime execution failure

All verdict fixtures are generated in tmp_path (the adapter never authors
verdicts; the tests only author fixtures for the harness to consume).
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytest

from cryptography.hazmat.primitives import serialization

from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.cli.core.execution_surfaces import (
    InnerGovernanceDenied,
    InnerLifecycleFailed,
    _project_inner_outcome,
    make_governed_muse_executor,
)
from mini_concierge.cli.core.governance_verify import (
    canonical_decision_bytes,
    fingerprint_of_pem,
)
from mini_concierge.cli.core.orchestrator import ExecutorAgent
from mini_concierge.muse_adapter import (
    AdapterInvocationError,
    CapabilityExecutionError,
    build_request,
    sha,
    submit,
)

# ---------------------------------------------------------------------------
# Test authority (mirrors test_s2_05_execution_surfaces.py): one hermetic
# Ed25519 keypair pinned for every membrane test via the autouse fixture.
# ---------------------------------------------------------------------------
_TEST_PRIV_PEM, _TEST_PUB_PEM = generate_keypair()
_TEST_PRIV = serialization.load_pem_private_key(_TEST_PRIV_PEM, password=None)
TEST_FP = fingerprint_of_pem(_TEST_PUB_PEM)
TEST_KEYRING = {TEST_FP: _TEST_PUB_PEM}
TEST_AUTHORITY = "miniconcierge.governor"


@pytest.fixture(autouse=True)
def _pin_test_authority(monkeypatch):
    import mini_concierge.muse_adapter as ma
    monkeypatch.setattr(ma, "resolve_governance_keyring",
                        lambda key_id="governance": dict(TEST_KEYRING))


NOW = datetime(2026, 9, 23, 14, 0, 0, tzinfo=timezone.utc)

REPO = Path(__file__).resolve().parents[1]
POLICY = str(REPO / "policy.toml")

KERNEL_ROW = {
    "id": "kernel.dagrun",
    "name": "Kernel DAG run (test)",
    "side_effect_level": "LOCAL-WRITE",
    "approval": "governance_ref required at Execute (exec-class)",
    "status": "AVAILABLE",
    "scope": "own VM",
    "execution_plane": "kernel",
}
ADAPTER_ROW = {
    "id": "test.read",
    "name": "Test read (capability-adapter plane)",
    "side_effect_level": "OUTWARD-READ",
    "approval": "governance_ref required at Execute (exec-class)",
    "status": "AVAILABLE",
    "scope": "test",
}
ROWS = [KERNEL_ROW, ADAPTER_ROW]


def _signed_decision(decision_id, verdict):
    record = {
        "run_id": decision_id,
        "decision": verdict,
        "requested_effect_ceiling": "READ",
        "granted_effect_ceiling": "READ",
        "policy_id": "pol-test-gatec",
        "gates": [{"gate": "test-harness", "result": "pass",
                   "detail": "signed fixture for the GATE C harness"}],
        "civ_preflight_ref": None,
        "decided_at": NOW.isoformat(),
        "decider": TEST_AUTHORITY,
    }
    payload = canonical_decision_bytes(record)
    record["signature"] = _TEST_PRIV.sign(payload).hex()
    return record


def write_verdict(verdicts_dir, decision_id, verdict, request_id, operation,
                  scope):
    body = {
        "decision_id": decision_id,
        "verdict": verdict,
        "request_id": request_id,
        "operation": operation,
        "scope": scope,
        "constraints": {"time_bound_s": 60},
        "issued_by": TEST_AUTHORITY,
        "issued_at": NOW.isoformat(),
        "authority_id": TEST_AUTHORITY,
        "key_fingerprint": TEST_FP,
        "decision": _signed_decision(decision_id, verdict),
    }
    body["decision_hash"] = sha(
        {k: v for k, v in body.items() if k != "decision_hash"})
    with open(os.path.join(verdicts_dir, f"{decision_id}.json"), "w") as fh:
        json.dump(body, fh)
    return body


def make_request(request_id, operation, scope=None, decision_id=None,
                 decision_hash=None, parameters=None, verdict_body=None):
    raw = {
        "request_id": request_id,
        "operation": operation,
        "parameters": parameters or {},
        "scope": scope or {},
    }
    if decision_id is not None:
        gov = {"decision_id": decision_id, "decision_hash": decision_hash}
        if verdict_body is not None:
            gov["authority_id"] = verdict_body["authority_id"]
            gov["key_fingerprint"] = verdict_body["key_fingerprint"]
            gov["signature"] = verdict_body["decision"]["signature"]
        raw["governance_context"] = gov
    return build_request(raw)


def make_allow_request(verdicts_dir, request_id, operation, scope=None):
    body = write_verdict(verdicts_dir, request_id, "ALLOW", request_id,
                         operation, scope or {"mutation_level": "LOCAL-WRITE"})
    req = make_request(request_id, operation, scope=scope,
                       decision_id=request_id,
                       decision_hash=body["decision_hash"],
                       verdict_body=body)
    return req, body


def make_broken_dag_compiler():
    """Compile a structurally invalid DAG: the inner structural gate
    denies, so the inner S1 lifecycle returns outcome "denied" without
    ever entering the executor."""
    from mini_concierge.cli.core.dag_ir import (
        DagEdge,
        DagNode,
        ExecutionDag,
    )

    def compile_broken(_request):
        return ExecutionDag(
            dagId="BROKEN",
            nodes=[DagNode(nodeId="n1", type="SystemAction",
                           action="muse:broken", inputs={})],
            edges=[DagEdge(sourceNodeId="n1", targetNodeId="ghost")],
        )

    return compile_broken


@pytest.fixture()
def verdicts_dir(tmp_path):
    d = tmp_path / "verdicts"
    d.mkdir()
    return str(d)


@pytest.fixture()
def receipts_dir(tmp_path):
    d = tmp_path / "receipts"
    d.mkdir()
    return str(d)


@pytest.fixture()
def hermetic_s1(tmp_path, monkeypatch):
    """Isolate CWD and install a fresh Ed25519 keypair for the S1 run."""
    monkeypatch.chdir(tmp_path)
    priv, pub = generate_keypair()
    (tmp_path / "s1_priv.pem").write_bytes(priv)
    (tmp_path / "s1_pub.pem").write_bytes(pub)
    monkeypatch.setenv("MINICONCIERGE_PRIVATE_KEY_PEM",
                       str(tmp_path / "s1_priv.pem"))
    monkeypatch.setenv("MINICONCIERGE_PUBLIC_KEY_PEM",
                       str(tmp_path / "s1_pub.pem"))
    return tmp_path


def _deny_receipt(verdicts_dir, receipts_dir, hermetic_s1, request_id):
    """Submit a membrane-ALLOW request whose inner S1 lifecycle denies."""
    req, _ = make_allow_request(verdicts_dir, request_id, "kernel.dagrun")
    store = str(hermetic_s1 / "store")
    executor = make_governed_muse_executor(
        store_dir=store, policy_path=POLICY,
        compile_dag=make_broken_dag_compiler())
    return submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                  executor=executor, receipts_dir=receipts_dir, now=NOW), store


# ---------------------------------------------------------------------------
# 1. Inner DENY: outer result != SUCCESS
# ---------------------------------------------------------------------------

def test_1_inner_deny_is_not_outer_success(
        verdicts_dir, receipts_dir, hermetic_s1):
    receipt, _ = _deny_receipt(verdicts_dir, receipts_dir, hermetic_s1,
                              "gatec-1")
    assert receipt["status"] != "OK"
    assert receipt["status"] != "SUCCESS"
    assert receipt["status"] == "GOVERNANCE_DENIED"


# ---------------------------------------------------------------------------
# 2. Explicit governance-denial representation
# ---------------------------------------------------------------------------

def test_2_inner_deny_has_explicit_denial_representation(
        verdicts_dir, receipts_dir, hermetic_s1):
    receipt, _ = _deny_receipt(verdicts_dir, receipts_dir, hermetic_s1,
                              "gatec-2")
    assert receipt["status"] == "GOVERNANCE_DENIED"
    assert receipt["errors"][0]["code"] == "GOVERNANCE_DENIED"
    assert "GOVERNANCE_DENIED" in receipt["states"]
    # The denial is recorded as a governance outcome, not as a result.
    assert receipt["result"] is None


# ---------------------------------------------------------------------------
# 3. No causal execution after DENY
# ---------------------------------------------------------------------------

def test_3_no_causal_execution_after_inner_deny(
        verdicts_dir, receipts_dir, hermetic_s1, monkeypatch):
    calls = []
    orig = ExecutorAgent.execute_dag

    def spy(self, dag, guard):
        calls.append(dag)
        return orig(self, dag, guard)

    monkeypatch.setattr(ExecutorAgent, "execute_dag", spy)
    receipt, store = _deny_receipt(verdicts_dir, receipts_dir, hermetic_s1,
                                  "gatec-3")
    # The kernel executor was never entered.
    assert calls == []
    # Nothing was sealed for the denied run: no ledger, no .tubz, no
    # tombstone -- the denial produced no execution evidence because no
    # execution happened.
    run_id = receipt["inner_governance"]["run_id"]
    assert not any(run_id in p.name for p in Path(store).rglob("*"))


# ---------------------------------------------------------------------------
# 4. Truthful denied receipt
# ---------------------------------------------------------------------------

def test_4_denied_receipt_is_truthful(
        verdicts_dir, receipts_dir, hermetic_s1):
    receipt, _ = _deny_receipt(verdicts_dir, receipts_dir, hermetic_s1,
                              "gatec-4")
    # No result, no output hash: a denial produces no output.
    assert receipt["result"] is None
    assert receipt["output_hash"] is None
    # The denial handling itself was verified (same pattern as the
    # membrane's own DENY path).
    assert receipt["verification"]["status"] == "VERIFIED"
    outcomes = {c["check"]: c["outcome"]
                for c in receipt["verification"]["checks"]}
    assert outcomes["inner governance decision recorded"] == "pass"
    assert outcomes["no causal execution on inner DENY"] == "pass"
    # Why it was denied (gates) and which run it belongs to.
    inner = receipt["inner_governance"]
    assert inner["decision"] == "DENY"
    assert inner["governance"]["decision"] == "DENY"
    assert any(g["result"] == "fail"
               for g in inner["governance"]["gates"])
    # The receipt was sealed write-once to history.
    sealed = Path(receipts_dir) / f"{receipt['receipt_id']}.json"
    assert sealed.exists()
    on_disk = json.loads(sealed.read_text())
    assert on_disk["status"] == "GOVERNANCE_DENIED"


# ---------------------------------------------------------------------------
# 5. Historically distinguishable denial
# ---------------------------------------------------------------------------

def test_5_denial_is_historically_distinguishable(
        verdicts_dir, receipts_dir, hermetic_s1):
    denied, _ = _deny_receipt(verdicts_dir, receipts_dir, hermetic_s1,
                             "gatec-5a")
    # A successful run through the same membrane for contrast.
    req, _ = make_allow_request(verdicts_dir, "gatec-5b", "kernel.dagrun")
    store = str(hermetic_s1 / "store")
    ok_executor = make_governed_muse_executor(
        store_dir=store, policy_path=POLICY)
    ok_receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                        executor=ok_executor, receipts_dir=receipts_dir,
                        now=NOW)
    assert ok_receipt["status"] == "OK"
    # The two histories are distinguishable by status alone, and the
    # denial carries the inner governance record the success lacks.
    assert denied["status"] != ok_receipt["status"]
    assert denied["inner_governance"] is not None
    assert ok_receipt["inner_governance"] is None
    assert "GOVERNANCE_DENIED" in denied["states"]
    assert "GOVERNANCE_DENIED" not in ok_receipt["states"]
    # Both receipts are on disk: the denial is part of history, not an
    # absence of history.
    assert (Path(receipts_dir) / f"{denied['receipt_id']}.json").exists()
    assert (Path(receipts_dir) / f"{ok_receipt['receipt_id']}.json").exists()


# ---------------------------------------------------------------------------
# 6. Replay preserves the denial
# ---------------------------------------------------------------------------

def test_6_replay_preserves_denial(
        verdicts_dir, receipts_dir, hermetic_s1):
    first, _ = _deny_receipt(verdicts_dir, receipts_dir, hermetic_s1,
                            "gatec-6")
    second, _ = _deny_receipt(verdicts_dir, receipts_dir, hermetic_s1,
                             "gatec-6")
    # Resubmission deterministically denies again: decide() gates are
    # deterministic, and the projection is total over inner outcomes.
    assert first["status"] == "GOVERNANCE_DENIED"
    assert second["status"] == "GOVERNANCE_DENIED"
    assert first["inner_governance"]["decision"] == "DENY"
    assert second["inner_governance"]["decision"] == "DENY"


# ---------------------------------------------------------------------------
# 7. Existing success path regression (projection passes success through)
# ---------------------------------------------------------------------------

def test_7_success_still_follows_existing_path(
        verdicts_dir, receipts_dir, hermetic_s1):
    req, _ = make_allow_request(verdicts_dir, "gatec-7", "kernel.dagrun")
    store = str(hermetic_s1 / "store")
    executor = make_governed_muse_executor(
        store_dir=store, policy_path=POLICY)
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=executor, receipts_dir=receipts_dir, now=NOW)
    assert receipt["status"] == "OK"
    result = receipt["result"]
    assert result["outcome"] == "success"
    assert result["executed"] is True
    assert result["governance"]["decision"] == "ALLOW"


def test_7_projection_passes_success_through_unchanged():
    inner = {"outcome": "success", "run_id": "INTAKE-X", "executed": True}
    assert _project_inner_outcome(inner, object()) is inner


def test_7_projection_denied_raises():
    inner = {"outcome": "denied", "run_id": "INTAKE-Y",
             "governance": {"decision": "DENY"}, "executed": False}
    with pytest.raises(InnerGovernanceDenied) as excinfo:
        _project_inner_outcome(inner, object())
    assert excinfo.value.run_id == "INTAKE-Y"
    assert excinfo.value.governance["decision"] == "DENY"


def test_7_projection_failed_and_unknown_fail_closed():
    with pytest.raises(InnerLifecycleFailed):
        _project_inner_outcome({"outcome": "failed", "run_id": "INTAKE-Z"},
                               object())
    with pytest.raises(InnerLifecycleFailed):
        _project_inner_outcome({"outcome": "weird", "run_id": "INTAKE-Z"},
                               object())


# ---------------------------------------------------------------------------
# 8. DENY distinct from runtime execution failure
# ---------------------------------------------------------------------------

def test_8_deny_distinct_from_runtime_execution_failure(
        verdicts_dir, receipts_dir, hermetic_s1):
    # (a) membrane-level verdict DENY -> GOVERNANCE_DENIED, no inner layer.
    body = write_verdict(verdicts_dir, "gatec-8a", "DENY", "gatec-8a",
                         "test.read", {"mutation_level": "LOCAL-WRITE"})
    req_deny = make_request("gatec-8a", "test.read",
                            decision_id="gatec-8a",
                            decision_hash=body["decision_hash"],
                            verdict_body=body)
    r_membrane_deny = submit(
        req_deny, verdict_dir=verdicts_dir, manifest_rows=ROWS,
        executor=lambda r: {"ok": True},
        receipts_dir=receipts_dir, now=NOW)
    assert r_membrane_deny["status"] == "GOVERNANCE_DENIED"
    assert r_membrane_deny["inner_governance"] is None

    # (b) inner S1 DENY -> GOVERNANCE_DENIED with the inner record.
    r_inner_deny, _ = _deny_receipt(verdicts_dir, receipts_dir, hermetic_s1,
                                   "gatec-8b")
    assert r_inner_deny["status"] == "GOVERNANCE_DENIED"
    assert r_inner_deny["inner_governance"]["decision"] == "DENY"

    # (c) runtime capability failure -> MUSE_FAILURE, not DENY.
    req_c, _ = make_allow_request(verdicts_dir, "gatec-8c", "test.read")

    def boom(_r):
        raise CapabilityExecutionError("tool exploded")

    r_muse_fail = submit(req_c, verdict_dir=verdicts_dir,
                         manifest_rows=ROWS, executor=boom,
                         receipts_dir=receipts_dir, now=NOW)
    assert r_muse_fail["status"] == "MUSE_FAILURE"

    # (d) runtime adapter failure -> ADAPTER_FAILURE, not DENY.
    req_d, _ = make_allow_request(verdicts_dir, "gatec-8d", "test.read")

    def bang(_r):
        raise AdapterInvocationError("our side broke")

    r_adapter_fail = submit(req_d, verdict_dir=verdicts_dir,
                            manifest_rows=ROWS, executor=bang,
                            receipts_dir=receipts_dir, now=NOW)
    assert r_adapter_fail["status"] == "ADAPTER_FAILURE"

    # All four are pairwise distinguishable by status.
    statuses = {r_membrane_deny["status"], r_inner_deny["status"],
                r_muse_fail["status"], r_adapter_fail["status"]}
    assert statuses == {"GOVERNANCE_DENIED", "MUSE_FAILURE",
                        "ADAPTER_FAILURE"}
    # ... and the two denials are distinguishable by provenance.
    assert (r_membrane_deny["inner_governance"] is None) != \
           (r_inner_deny["inner_governance"] is None)
