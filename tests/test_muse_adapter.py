"""Focused tests for the Muse -> miniConcierge integration adapter.

Covers the T14 contract: valid ALLOW, valid DENY, missing governance
reference, invalid governance reference, tampered governance reference,
capability unavailable, and a successful safe read execution.

All verdict fixtures are generated in tmp_path (the adapter never authors
verdicts; the tests only author fixtures for the harness to consume).
"""
import json
import os
from datetime import datetime, timezone

import pytest

from cryptography.hazmat.primitives import serialization

from mini_concierge.cli.core.governance_verify import (
    canonical_decision_bytes,
    fingerprint_of_pem,
)
from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.muse_adapter import (
    AdapterInvocationError,
    CapabilityCheck,
    CapabilityExecutionError,
    ExecutionStatus,
    MiniConciergeExecutionRequest,
    build_request,
    consume_verdict,
    is_exec_class,
    seal_receipt,
    sha,
    submit,
)

# ---------------------------------------------------------------------------
# S2-03 test authority: a single hermetic Ed25519 keypair stands in for the
# governance authority.  It is PINNED for every test below via the autouse
# fixture (the adapter's default keystore resolution is replaced), so the
# V8 trust-boundary check runs against exactly this key.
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

NOW = datetime(2026, 9, 23, 13, 30, 0, tzinfo=timezone.utc)

READ_ROW = {
    "id": "gmail.search",
    "name": "Gmail search (read-only)",
    "side_effect_level": "OUTWARD-READ",
    "approval": "governance_ref required at Execute (exec-class)",
    "status": "AVAILABLE",
    "scope": "mailbox",
}
EXEC_ROW = {
    "id": "shell.exec",
    "name": "Shell exec scoped to own VM",
    "side_effect_level": "LOCAL-WRITE",
    "approval": "governance_ref required at Execute (exec-class)",
    "status": "AVAILABLE",
    "scope": "own VM",
}
ROWS = [READ_ROW, EXEC_ROW]


def _signed_decision(decision_id, verdict):
    """S1-shaped GovernanceDecision signed by the test authority.

    Per S2-01 the decision is per-run: decision_id IS the run_id.
    """
    record = {
        "run_id": decision_id,
        "decision": verdict,
        "requested_effect_ceiling": "READ",
        "granted_effect_ceiling": "READ",
        "policy_id": "pol-test-adapter",
        "gates": [{"gate": "test-harness", "result": "pass",
                   "detail": "signed fixture for the adapter harness"}],
        "civ_preflight_ref": None,
        "decided_at": NOW.isoformat(),
        "decider": TEST_AUTHORITY,
    }
    payload = canonical_decision_bytes(record)  # the exact bytes S1 signs
    record["signature"] = _TEST_PRIV.sign(payload).hex()
    return record


def write_verdict(verdicts_dir, decision_id, verdict, request_id, operation,
                  scope, mutate=None):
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
    if mutate and mutate != "tamper-after-hash":
        body.update(mutate)
    body["decision_hash"] = sha(
        {k: v for k, v in body.items() if k != "decision_hash"})
    if mutate == "tamper-after-hash":
        body["verdict"] = "ALLOW" if verdict == "DENY" else "DENY"
    with open(os.path.join(verdicts_dir, f"{decision_id}.json"), "w") as fh:
        json.dump(body, fh)
    return body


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


def make_request(request_id, operation, scope=None, decision_id=None,
                 decision_hash=None, parameters=None, verdict_body=None):
    raw = {
        "request_id": request_id,
        "operation": operation,
        "parameters": parameters or {"query": "from:landlord"},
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


def safe_executor(mc_request):
    assert isinstance(mc_request, MiniConciergeExecutionRequest)
    assert mc_request.trace_id == "req-allow-1"
    return {"messages": [{"id": "m1", "subject": "rent"}]}


# ---------------------------------------------------------------- valid ALLOW
def test_valid_allow(verdicts_dir, receipts_dir):
    body = write_verdict(verdicts_dir, "req-allow-1", "ALLOW", "req-allow-1",
                         "gmail.search", {"mutation_level": "OUTWARD-READ"})
    req = make_request("req-allow-1", "gmail.search", decision_id="req-allow-1",
                       decision_hash=body["decision_hash"], verdict_body=body)
    calls = []
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=lambda r: calls.append(r) or safe_executor(r),
                     receipts_dir=receipts_dir, now=NOW)

    assert receipt["status"] == "OK"
    assert receipt["trace_id"] == "req-allow-1"
    assert receipt["operation"] == "gmail.search"
    assert receipt["governance"]["verdict"] == "ALLOW"
    assert receipt["governance"]["decision_id"] == "req-allow-1"
    assert receipt["governance"]["decision_hash"] == body["decision_hash"]
    assert all(r["outcome"] == "pass" for r in receipt["governance"]["v_rules"])
    # 7 legacy V-rules + 10 V8-authoritative sub-checks (S2-03)
    assert len(receipt["governance"]["v_rules"]) == 17
    assert any(r["rule"].startswith("V8-")
               for r in receipt["governance"]["v_rules"])
    assert receipt["capability_check"]["outcome"] == "present"
    assert receipt["output_hash"] == sha({"messages": [{"id": "m1", "subject": "rent"}]})
    assert receipt["verification"]["status"] == "VERIFIED"
    assert receipt["states"] == ["DISCOVERED", "ACCEPTED", "GOVERNED",
                                 "EXECUTING", "RETURNED", "VERIFIED", "RECORDED"]
    assert len(calls) == 1
    # sealed write-once
    path = os.path.join(receipts_dir, receipt["receipt_id"] + ".json")
    assert os.path.exists(path)
    with pytest.raises(FileExistsError):
        seal_receipt(receipt, receipts_dir)


# ------------------------------------------------------------------ valid DENY
def test_valid_deny(verdicts_dir, receipts_dir):
    # Signed DENY whose scope cannot form a verifiable READ expectation:
    # the boundary fails closed at V8, before any DENY/ALLOW branch.
    body = write_verdict(verdicts_dir, "req-deny-1", "DENY", "req-deny-1",
                         "shell.exec",
                         {"mutation_level": "LOCAL-WRITE", "target_branch": "main"})
    req = make_request("req-deny-1", "shell.exec",
                       scope={"mutation_level": "LOCAL-WRITE", "target_branch": "main"},
                       decision_id="req-deny-1", decision_hash=body["decision_hash"],
                       verdict_body=body,
                       parameters={"command": "git commit -m x"})
    calls = []
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=lambda r: calls.append(r) or {},
                     receipts_dir=receipts_dir, now=NOW)

    assert receipt["status"] == "GOVERNANCE_DENIED"
    assert calls == []  # EXECUTING never entered
    assert receipt["output_hash"] is None
    assert receipt["states"] == ["DISCOVERED", "ACCEPTED", "GOVERNED", "GOVERNANCE_DENIED"]
    assert receipt["errors"][0]["code"] == "GOVERNANCE_DENIED"
    assert receipt["capability_check"] is None  # no re-check needed on DENY


# ------------------------------------------------- missing governance ref
def test_missing_governance_reference(verdicts_dir, receipts_dir):
    req = make_request("req-nogov-1", "shell.exec",
                       parameters={"command": "echo hi"})
    calls = []
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=lambda r: calls.append(r) or {},
                     receipts_dir=receipts_dir, now=NOW)

    assert receipt["status"] == "GOVERNANCE_DENIED"
    assert calls == []
    assert "MEMBRANE-GOVERN-03-3" in receipt["errors"][0]["detail"]
    assert receipt["states"] == ["DISCOVERED", "ACCEPTED", "GOVERNED", "GOVERNANCE_DENIED"]


# ------------------------------------------------- invalid governance ref
def test_invalid_governance_reference(verdicts_dir, receipts_dir):
    req = make_request("req-badref-1", "shell.exec", decision_id="v-missing",
                       decision_hash="0" * 64, parameters={"command": "echo hi"})
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=lambda r: {}, receipts_dir=receipts_dir, now=NOW)

    assert receipt["status"] == "GOVERNANCE_DENIED"
    assert receipt["governance"]["v_rules"][0]["rule"] == "V1-resolvable"
    assert receipt["governance"]["v_rules"][0]["outcome"] == "fail"


# ------------------------------------------------ tampered governance ref
def test_tampered_governance_reference(verdicts_dir, receipts_dir):
    body = write_verdict(verdicts_dir, "req-tamp-1", "DENY", "req-tamp-1",
                         "shell.exec", {"mutation_level": "LOCAL-WRITE"},
                         mutate="tamper-after-hash")
    req = make_request("req-tamp-1", "shell.exec", decision_id="req-tamp-1",
                       decision_hash=body["decision_hash"], verdict_body=body,
                       parameters={"command": "echo hi"})
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=lambda r: {}, receipts_dir=receipts_dir, now=NOW)

    assert receipt["status"] == "GOVERNANCE_DENIED"
    v2 = [r for r in receipt["governance"]["v_rules"] if r["rule"] == "V2-intact"][0]
    assert v2["outcome"] == "fail"


# ------------------------------------------------------ capability unavailable
def test_capability_unavailable_unknown(verdicts_dir, receipts_dir):
    req = make_request("req-unk-1", "nope.missing", decision_id="v-x",
                       decision_hash="0" * 64)
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=lambda r: {}, receipts_dir=receipts_dir, now=NOW)

    assert receipt["status"] == "UNKNOWN_CAPABILITY"
    assert receipt["states"] == ["DISCOVERED", "ACCEPTED"]
    # verdict never consumed for unknown capability
    assert receipt["governance"] is None


def test_capability_unavailable_recheck(verdicts_dir, receipts_dir):
    body = write_verdict(verdicts_dir, "req-allow-2", "ALLOW", "req-allow-2",
                         "gmail.search", {"mutation_level": "OUTWARD-READ"})
    req = make_request("req-allow-2", "gmail.search", decision_id="req-allow-2",
                       decision_hash=body["decision_hash"], verdict_body=body)
    calls = []

    def dead_checker(op, rows):
        return CapabilityCheck(capability_id=op, outcome="absent",
                               detail="connector revoked",
                               checked_at=NOW.isoformat())

    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=lambda r: calls.append(r) or {},
                     capability_checker=dead_checker,
                     receipts_dir=receipts_dir, now=NOW)

    assert receipt["status"] == "ADAPTER_FAILURE"
    assert calls == []  # authorized, but the world failed -> no execution
    assert receipt["capability_check"]["outcome"] == "absent"
    assert receipt["governance"]["verdict"] == "ALLOW"  # not a governance failure


# ------------------------------------------- successful safe read execution
def test_successful_safe_read_execution(verdicts_dir, receipts_dir):
    body = write_verdict(verdicts_dir, "req-read-1", "ALLOW", "req-read-1",
                         "gmail.search", {"mutation_level": "OUTWARD-READ"})
    req = make_request("req-read-1", "gmail.search", decision_id="req-read-1",
                       decision_hash=body["decision_hash"], verdict_body=body,
                       parameters={"query": "from:landlord subject:rent",
                                   "max_results": 3})
    tool_bytes = b'[{"id": "m1", "subject": "rent due"}]'

    def read_executor(mc_request):
        return {"messages": [{"id": "m1", "subject": "rent due"}],
                "tool_output": tool_bytes.decode("utf-8"),
                "tool_output_hash": sha(tool_bytes.decode("utf-8"))}

    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=read_executor, receipts_dir=receipts_dir, now=NOW)

    assert receipt["status"] == "OK"
    assert receipt["tool_output_hash"] == sha(tool_bytes.decode("utf-8"))
    kinds = [e["kind"] for e in receipt["evidence_refs"]]
    assert "tool_output" in kinds
    assert "verdict" in kinds
    # request_id preserved end to end
    assert receipt["trace_id"] == "req-read-1" == req.request_id
    # input hash is deterministic
    assert receipt["input_hash"] == sha(req.parameters)


# ------------------------------------------------------------- misc invariants
def test_unclassified_executor_error_still_seals_receipt(verdicts_dir, receipts_dir):
    body = write_verdict(verdicts_dir, "req-unc-1", "ALLOW", "req-unc-1",
                         "gmail.search", {"mutation_level": "OUTWARD-READ"})
    req = make_request("req-unc-1", "gmail.search", decision_id="req-unc-1",
                       decision_hash=body["decision_hash"], verdict_body=body)

    def buggy_executor(r):
        raise ValueError("unexpected bug in adapter")

    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=buggy_executor, receipts_dir=receipts_dir, now=NOW)
    assert receipt["status"] == "ADAPTER_FAILURE"
    assert "unclassified executor error" in receipt["errors"][0]["detail"]
    assert receipt["states"][-1] == "ADAPTER_FAILURE"
    path = os.path.join(receipts_dir, receipt["receipt_id"] + ".json")
    assert os.path.exists(path)


def test_request_id_generated_when_absent(verdicts_dir):
    req = build_request({"operation": "gmail.search", "parameters": {}})
    assert req.request_id and len(req.request_id) == 36
    req2 = build_request({"request_id": "fixed", "operation": "gmail.search",
                          "parameters": {}})
    assert req2.request_id == "fixed"


def test_executor_errors_classified(verdicts_dir, receipts_dir):
    body = write_verdict(verdicts_dir, "req-err-1", "ALLOW", "req-err-1",
                         "gmail.search", {"mutation_level": "OUTWARD-READ"})
    req = make_request("req-err-1", "gmail.search", decision_id="req-err-1",
                       decision_hash=body["decision_hash"], verdict_body=body)

    def boom_adapter(r):
        raise AdapterInvocationError("timeout")

    def boom_capability(r):
        raise CapabilityExecutionError("tool error")

    r1 = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                executor=boom_adapter, receipts_dir=receipts_dir, now=NOW)
    assert r1["status"] == "ADAPTER_FAILURE"

    r2 = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                executor=boom_capability, receipts_dir=receipts_dir, now=NOW)
    assert r2["status"] == "MUSE_FAILURE"


def test_consume_verdict_binding_rejections(verdicts_dir):
    body = write_verdict(verdicts_dir, "v-bind-1", "ALLOW", "other-request",
                         "gmail.search", {"mutation_level": "OUTWARD-READ"})
    req = make_request("req-bind-1", "gmail.search", decision_id="v-bind-1",
                       decision_hash=body["decision_hash"])
    verdict, outcomes, failure = consume_verdict(req, verdicts_dir, now=NOW)
    assert failure is not None and "V3" in failure
    assert verdict is None


def test_is_exec_class():
    assert is_exec_class(EXEC_ROW) is True
    assert is_exec_class(READ_ROW) is True  # approval requires governance_ref
    assert is_exec_class({"approval": "none"}) is False
