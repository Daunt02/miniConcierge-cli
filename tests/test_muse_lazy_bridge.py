"""Focused tests for the lazy-mode bridge.

A. deterministic read request
B. ambiguous request -> clarification, no execution
C. explicitly denied request
D. missing governance reference
E. tampered governance reference
F. successful bounded read
G. capability unavailable
"""
import json
import os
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

NOW = datetime(2026, 9, 23, 13, 30, 0, tzinfo=timezone.utc)

READ_ROW = {
    "id": "gmail.search",
    "name": "Gmail search (read-only)",
    "side_effect_level": "OUTWARD-READ",
    "approval": "governance_ref required at Execute (exec-class)",
    "status": "AVAILABLE",
}
EXEC_ROW = {
    "id": "shell.exec",
    "name": "Shell exec scoped to own VM",
    "side_effect_level": "LOCAL-WRITE",
    "approval": "governance_ref required at Execute (exec-class)",
    "status": "AVAILABLE",
}
ROWS = [READ_ROW, EXEC_ROW]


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


def deterministic_read_interpreter(intent):
    return Interpretation(
        operation="gmail.search",
        scope={"mutation_level": "OUTWARD-READ"},
        parameters={"query": "from:landlord subject:rent", "max_results": 3},
        deterministic=True,
    )


def deterministic_exec_interpreter(intent):
    return Interpretation(
        operation="shell.exec",
        scope={"mutation_level": "LOCAL-WRITE"},
        parameters={"command": "echo hi"},
        deterministic=True,
    )


def ambiguous_interpreter(intent):
    return Interpretation(
        operation="gmail.search",
        scope={},
        parameters={},
        deterministic=False,
        missing_information=["which mailbox query", "how many results"],
        reason="intent has no bounded query; parameters cannot be fixed",
    )


def bounded_read_executor(mc_request):
    assert isinstance(mc_request, MiniConciergeExecutionRequest)
    tool_bytes = b'[{"id": "m1"}]'
    return {"messages": [{"id": "m1"}],
            "tool_output": tool_bytes.decode(),
            "tool_output_hash": sha(tool_bytes.decode())}


def base_kwargs(verdicts_dir, receipts_dir):
    return dict(verdict_dir=verdicts_dir, manifest_rows=ROWS,
                receipts_dir=receipts_dir, now=NOW)


# A. deterministic read request (with externally supplied ALLOW reference)
def test_a_deterministic_read_request(verdicts_dir, receipts_dir):
    body = write_verdict(verdicts_dir, "v-a", "ALLOW", "req-a",
                         "gmail.search", {"mutation_level": "OUTWARD-READ"})
    out = interpret_and_route(
        "check my gmail for the landlord's rent email",
        interpreter=deterministic_read_interpreter,
        governance_context={"decision_id": "v-a",
                            "decision_hash": body["decision_hash"]},
        request_id="req-a",
        executor=bounded_read_executor,
        **base_kwargs(verdicts_dir, receipts_dir))
    assert out["type"] == "receipt"
    assert out["receipt"]["status"] == "OK"
    assert out["receipt"]["trace_id"] == "req-a"


# B. ambiguous request -> clarification, no execution, no receipt
def test_b_ambiguous_request(verdicts_dir, receipts_dir):
    calls = []
    out = interpret_and_route(
        "look at my emails or something",
        interpreter=ambiguous_interpreter,
        executor=lambda r: calls.append(r) or {},
        **base_kwargs(verdicts_dir, receipts_dir))
    assert out["type"] == "clarification"
    clar = out["clarification"]
    assert clar["interpreted_operation"] == "gmail.search"
    assert clar["inferred_scope"] == {}
    assert clar["missing_information"] == ["which mailbox query", "how many results"]
    assert "bounded query" in clar["reason"]
    assert calls == []
    assert not os.listdir(receipts_dir)  # no receipt sealed


# C. explicitly denied request
def test_c_explicitly_denied_request(verdicts_dir, receipts_dir):
    body = write_verdict(verdicts_dir, "v-c", "DENY", "req-c",
                         "shell.exec", {"mutation_level": "LOCAL-WRITE"})
    calls = []
    out = interpret_and_route(
        "commit everything to main",
        interpreter=deterministic_exec_interpreter,
        governance_context={"decision_id": "v-c",
                            "decision_hash": body["decision_hash"]},
        request_id="req-c",
        executor=lambda r: calls.append(r) or {},
        **base_kwargs(verdicts_dir, receipts_dir))
    assert out["type"] == "receipt"
    assert out["receipt"]["status"] == "GOVERNANCE_DENIED"
    assert calls == []


# D. missing governance reference on exec-class op
def test_d_missing_governance_reference(verdicts_dir, receipts_dir):
    out = interpret_and_route(
        "run echo hi",
        interpreter=deterministic_exec_interpreter,
        request_id="req-d",
        executor=lambda r: {},
        **base_kwargs(verdicts_dir, receipts_dir))
    assert out["type"] == "receipt"
    assert out["receipt"]["status"] == "GOVERNANCE_DENIED"
    assert "MEMBRANE-GOVERN-03-3" in out["receipt"]["errors"][0]["detail"]


# E. tampered governance reference
def test_e_tampered_governance_reference(verdicts_dir, receipts_dir):
    body = write_verdict(verdicts_dir, "v-e", "DENY", "req-e",
                         "shell.exec", {"mutation_level": "LOCAL-WRITE"},
                         tamper=True)
    out = interpret_and_route(
        "run echo hi",
        interpreter=deterministic_exec_interpreter,
        governance_context={"decision_id": "v-e",
                            "decision_hash": body["decision_hash"]},
        request_id="req-e",
        executor=lambda r: {},
        **base_kwargs(verdicts_dir, receipts_dir))
    assert out["type"] == "receipt"
    assert out["receipt"]["status"] == "GOVERNANCE_DENIED"


# F. successful bounded read
def test_f_successful_bounded_read(verdicts_dir, receipts_dir):
    body = write_verdict(verdicts_dir, "v-f", "ALLOW", "req-f",
                         "gmail.search", {"mutation_level": "OUTWARD-READ"})
    out = interpret_and_route(
        "find the rent email, max 3 results",
        interpreter=deterministic_read_interpreter,
        governance_context={"decision_id": "v-f",
                            "decision_hash": body["decision_hash"]},
        request_id="req-f",
        executor=bounded_read_executor,
        **base_kwargs(verdicts_dir, receipts_dir))
    receipt = out["receipt"]
    assert receipt["status"] == "OK"
    assert receipt["tool_output_hash"] == sha('[{"id": "m1"}]')
    assert receipt["verification"]["status"] == "VERIFIED"
    assert receipt["states"][-1] == "RECORDED"


# G. capability unavailable
def test_g_capability_unavailable(verdicts_dir, receipts_dir):
    body = write_verdict(verdicts_dir, "v-g", "ALLOW", "req-g",
                         "gmail.search", {"mutation_level": "OUTWARD-READ"})

    def dead_checker(op, rows):
        return CapabilityCheck(capability_id=op, outcome="absent",
                               detail="connector revoked",
                               checked_at=NOW.isoformat())

    out = interpret_and_route(
        "check my gmail",
        interpreter=deterministic_read_interpreter,
        governance_context={"decision_id": "v-g",
                            "decision_hash": body["decision_hash"]},
        request_id="req-g",
        executor=lambda r: {},
        capability_checker=dead_checker,
        **base_kwargs(verdicts_dir, receipts_dir))
    assert out["type"] == "receipt"
    assert out["receipt"]["status"] == "ADAPTER_FAILURE"
    assert out["receipt"]["capability_check"]["outcome"] == "absent"


# The bridge never manufactures verdicts: no context + exec-class = denial,
# and the bridge exposes no verdict-authoring surface.
def test_bridge_cannot_self_authorize(verdicts_dir, receipts_dir):
    out = interpret_and_route(
        "commit everything",
        interpreter=deterministic_exec_interpreter,
        request_id="req-self",
        executor=lambda r: {"ran": True},
        **base_kwargs(verdicts_dir, receipts_dir))
    assert out["receipt"]["status"] == "GOVERNANCE_DENIED"
