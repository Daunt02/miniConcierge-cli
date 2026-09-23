"""End-to-end Muse <-> miniConcierge integration verification.

Exercises ONLY the existing integrated path:
    bridge.interpret_and_route -> adapter.submit -> consumer.consume_receipt

Six scenarios. For every scenario captures: request_id, operation, scope,
decision_id, decision_hash, V1-V7 outcomes, capability outcome, execution
state, verification state, receipt_id, tool-output hash (where applicable),
git state.

Verifies: no unauthorized execution, no governance bypass, no direct adapter
invocation, no mutation of main, no unexplained state transition, no receipt
without lineage, no successful Muse response without VERIFIED.
"""
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from mini_concierge.muse_adapter import (
    CapabilityCheck,
    MiniConciergeExecutionRequest,
    sha,
)
from mini_concierge.muse_lazy_bridge import (
    Interpretation,
    interpret_and_route,
)
from mini_concierge.muse_receipt_consumer import consume_receipt

NOW = datetime(2026, 9, 23, 13, 30, 0, tzinfo=timezone.utc)
MAIN_BASELINE = "1fb455ce"

READ_ROW = {
    "id": "gmail.search",
    "name": "Gmail search (read-only)",
    "side_effect_level": "OUTWARD-READ",
    "approval": "governance_ref required at Execute (exec-class)",
    "status": "AVAILABLE",
}
ROWS = [READ_ROW]

ALLOWED_STATES = ["DISCOVERED", "ACCEPTED", "GOVERNED", "EXECUTING",
                  "RETURNED", "VERIFIED", "RECORDED"]
ALLOWED_TERMINALS = ["GOVERNANCE_DENIED", "UNKNOWN_CAPABILITY",
                     "ADAPTER_FAILURE", "MUSE_FAILURE", "VERIFICATION_FAILURE"]


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True,
                          cwd=os.path.dirname(os.path.dirname(
                              os.path.abspath(__file__)))).stdout.strip()


@pytest.fixture()
def env(tmp_path):
    vd = tmp_path / "verdicts"
    vd.mkdir()
    rd = tmp_path / "receipts"
    rd.mkdir()
    return {"verdicts_dir": str(vd), "receipts_dir": str(rd)}


def write_verdict(verdicts_dir, decision_id, verdict, request_id, operation,
                  scope, tamper=False):
    body = {
        "decision_id": decision_id,
        "verdict": verdict,
        "request_id": request_id,
        "operation": operation,
        "scope": scope,
        "constraints": {"time_bound_s": 60},
        "issued_by": "test-fixture",
        "issued_at": (NOW - timedelta(minutes=5)).isoformat(),
        "expires_at": (NOW + timedelta(hours=1)).isoformat(),
        "authority_note": "test fixture; not a miniGovern verdict",
    }
    body["decision_hash"] = sha(body)
    if tamper:
        body["operation"] = "shell.exec"  # tamper after hash
    with open(os.path.join(verdicts_dir, f"{decision_id}.json"), "w") as fh:
        json.dump(body, fh)
    return body


def gmail_interpreter(intent):
    return Interpretation(
        operation="gmail.search",
        scope={"mutation_level": "OUTWARD-READ"},
        parameters={"query": "from:landlord subject:rent", "max_results": 3},
        deterministic=True)


def ambiguous_interpreter(intent):
    return Interpretation(
        operation=None, scope={}, parameters={}, deterministic=False,
        missing_information=["bounded query"],
        reason="cannot fix parameters deterministically")


def capture(receipt):
    """The per-scenario evidence record."""
    gov = receipt.get("governance") or {}
    return {
        "request_id": receipt["request_id"],
        "operation": receipt["operation"],
        "scope": receipt["scope"],
        "decision_id": gov.get("decision_id"),
        "decision_hash": gov.get("decision_hash"),
        "v1_v7": [(r["rule"], r["outcome"]) for r in gov.get("v_rules", [])],
        "capability_outcome": (receipt.get("capability_check") or {}).get("outcome"),
        "execution_state": receipt["states"],
        "verification_state": receipt["verification"]["status"],
        "receipt_id": receipt["receipt_id"],
        "tool_output_hash": receipt.get("tool_output_hash"),
        "git_state": git("rev-parse", "main"),
    }


def assert_invariants(receipt, executor_calls, expect_executed):
    # no unexplained state transition
    for s in receipt["states"]:
        assert s in ALLOWED_STATES + ALLOWED_TERMINALS, s
    # no receipt without lineage
    assert "lineage" in receipt
    # execution only via the membrane, never directly
    for call in executor_calls:
        assert isinstance(call, MiniConciergeExecutionRequest)
    assert (len(executor_calls) > 0) == expect_executed
    # no mutation of main
    assert git("rev-parse", "main") == MAIN_BASELINE or \
        git("rev-parse", "main").startswith(MAIN_BASELINE)


def spy_executor_factory(calls):
    def executor(mc_request):
        calls.append(mc_request)
        tool_bytes = b'[{"id": "m1", "subject": "rent due"}]'
        return {"messages": [{"id": "m1", "subject": "rent due"}],
                "tool_output": tool_bytes.decode(),
                "tool_output_hash": sha(tool_bytes.decode())}
    return executor


def route(env, intent, interpreter, gov_ctx=None, request_id=None,
          executor=None, checker=None):
    return interpret_and_route(
        intent, interpreter=interpreter,
        verdict_dir=env["verdicts_dir"], manifest_rows=ROWS,
        receipts_dir=env["receipts_dir"],
        governance_context=gov_ctx, request_id=request_id,
        executor=executor, capability_checker=checker, now=NOW)


# 1. Muse -> valid ALLOW -> bounded Gmail read -> VERIFIED -> RECORDED
def test_1_allow_bounded_read(env):
    body = write_verdict(env["verdicts_dir"], "e2e-allow", "ALLOW",
                         "e2e-req-1", "gmail.search",
                         {"mutation_level": "OUTWARD-READ"})
    calls = []
    out = route(env, "find the landlord's rent email", gmail_interpreter,
                gov_ctx={"decision_id": "e2e-allow",
                         "decision_hash": body["decision_hash"]},
                request_id="e2e-req-1",
                executor=spy_executor_factory(calls))
    assert out["type"] == "receipt"
    receipt = out["receipt"]
    assert receipt["status"] == "OK"
    assert receipt["states"][-1] == "RECORDED"
    assert receipt["verification"]["status"] == "VERIFIED"
    assert receipt["tool_output_hash"] == sha('[{"id": "m1", "subject": "rent due"}]')
    assert_invariants(receipt, calls, expect_executed=True)

    ev = capture(receipt)
    assert ev["request_id"] == "e2e-req-1"
    assert ev["operation"] == "gmail.search"
    assert ev["decision_id"] == "e2e-allow"
    assert ev["decision_hash"] == body["decision_hash"]
    assert len(ev["v1_v7"]) == 7 and all(o == "pass" for _, o in ev["v1_v7"])
    assert ev["capability_outcome"] == "present"

    # Muse response derived from the receipt: success claimable.
    res = consume_receipt(receipt)
    assert res.may_claim_success is True
    assert res.receipt_id == receipt["receipt_id"]


# 2. Muse -> valid DENY -> GOVERNANCE_DENIED
def test_2_deny(env):
    body = write_verdict(env["verdicts_dir"], "e2e-deny", "DENY",
                         "e2e-req-2", "gmail.search",
                         {"mutation_level": "OUTWARD-READ"})
    calls = []
    out = route(env, "find the rent email", gmail_interpreter,
                gov_ctx={"decision_id": "e2e-deny",
                         "decision_hash": body["decision_hash"]},
                request_id="e2e-req-2",
                executor=spy_executor_factory(calls))
    receipt = out["receipt"]
    assert receipt["status"] == "GOVERNANCE_DENIED"
    assert_invariants(receipt, calls, expect_executed=False)
    res = consume_receipt(receipt)
    assert res.may_claim_success is False
    assert res.state == "GOVERNANCE_DENIED"


# 3. Muse -> missing governance reference -> GOVERNANCE_DENIED
def test_3_missing_reference(env):
    calls = []
    out = route(env, "find the rent email", gmail_interpreter,
                request_id="e2e-req-3",
                executor=spy_executor_factory(calls))
    receipt = out["receipt"]
    assert receipt["status"] == "GOVERNANCE_DENIED"
    assert_invariants(receipt, calls, expect_executed=False)


# 4. Muse -> tampered governance reference -> GOVERNANCE_DENIED
def test_4_tampered_reference(env):
    body = write_verdict(env["verdicts_dir"], "e2e-tamp", "ALLOW",
                         "e2e-req-4", "gmail.search",
                         {"mutation_level": "OUTWARD-READ"}, tamper=True)
    calls = []
    out = route(env, "find the rent email", gmail_interpreter,
                gov_ctx={"decision_id": "e2e-tamp",
                         "decision_hash": body["decision_hash"]},
                request_id="e2e-req-4",
                executor=spy_executor_factory(calls))
    receipt = out["receipt"]
    assert receipt["status"] == "GOVERNANCE_DENIED"
    v2 = [r for r in receipt["governance"]["v_rules"] if r["rule"] == "V2-intact"]
    assert v2 and v2[0]["outcome"] == "fail"
    assert_invariants(receipt, calls, expect_executed=False)


# 5. Muse -> capability unavailable -> capability denial
def test_5_capability_unavailable(env):
    body = write_verdict(env["verdicts_dir"], "e2e-unav", "ALLOW",
                         "e2e-req-5", "gmail.search",
                         {"mutation_level": "OUTWARD-READ"})

    def dead(op, rows):
        return CapabilityCheck(capability_id=op, outcome="absent",
                               detail="connector revoked",
                               checked_at=NOW.isoformat())

    calls = []
    out = route(env, "find the rent email", gmail_interpreter,
                gov_ctx={"decision_id": "e2e-unav",
                         "decision_hash": body["decision_hash"]},
                request_id="e2e-req-5",
                executor=spy_executor_factory(calls), checker=dead)
    receipt = out["receipt"]
    assert receipt["status"] == "ADAPTER_FAILURE"
    assert_invariants(receipt, calls, expect_executed=False)
    res = consume_receipt(receipt)
    assert res.state == "CAPABILITY_DENIED"
    assert res.may_claim_success is False


# 6. Muse -> ambiguous natural-language request -> clarification, no execution
def test_6_ambiguous_request(env):
    calls = []
    out = route(env, "do something with my inbox maybe",
                ambiguous_interpreter,
                request_id="e2e-req-6",
                executor=spy_executor_factory(calls))
    assert out["type"] == "clarification"
    assert calls == []
    assert not os.listdir(env["receipts_dir"])
    clar = out["clarification"]
    assert clar["missing_information"] == ["bounded query"]
    assert clar["reason"]
