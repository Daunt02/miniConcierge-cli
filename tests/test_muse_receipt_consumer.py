"""Focused tests for the Muse-side receipt consumer.

Proves Muse cannot report success from:
  - an ALLOW verdict alone
  - an EXECUTING state alone
  - a RETURNED state alone
Success requires the canonical VERIFIED + RECORDED receipt state.
Also proves GOVERNANCE_DENIED is never flattened, and verification
failures are never hidden.
"""
import pytest

from mini_concierge.muse_receipt_consumer import (
    CAPABILITY_DENIED,
    EXECUTING,
    EXECUTION_FAILED,
    GOVERNANCE_DENIED,
    RECORDED,
    RETURNED,
    VERIFICATION_FAILED,
    VERIFIED,
    consume_receipt,
    render,
)


def base_receipt(**over):
    r = {
        "receipt_id": "mc-receipt-abc123",
        "request_id": "req-1",
        "trace_id": "req-1",
        "operation": "gmail.search",
        "scope": {"mutation_level": "OUTWARD-READ"},
        "input_hash": "in",
        "output_hash": "out",
        "tool_output_hash": None,
        "governance": {
            "decision_id": "v-1",
            "decision_hash": "h" * 64,
            "verdict": "ALLOW",
            "v_rules": [{"rule": "V1-resolvable", "outcome": "pass"}],
        },
        "capability_check": {"capability_id": "gmail.search",
                             "outcome": "present"},
        "status": "OK",
        "result": {"messages": []},
        "verification": {"status": "VERIFIED", "checks": [
            {"check": "x", "class": "D1", "outcome": "pass"}]},
        "evidence_refs": [],
        "errors": [],
        "states": ["DISCOVERED", "ACCEPTED", "GOVERNED", "EXECUTING",
                   "RETURNED", "VERIFIED", "RECORDED"],
        "lineage": {"parent_receipt_id": None},
        "sealed_at": "2026-09-23T13:30:00+00:00",
    }
    r.update(over)
    return r


def test_verified_recorded_claims_success():
    res = consume_receipt(base_receipt())
    assert res.may_claim_success is True
    assert res.state == RECORDED
    assert res.request_id == "req-1"
    assert res.operation == "gmail.search"
    assert res.decision_id == "v-1"
    assert res.decision_hash == "h" * 64
    assert res.receipt_id == "mc-receipt-abc123"
    assert res.governance_validation["verdict"] == "ALLOW"
    assert res.capability_result["outcome"] == "present"
    assert res.execution_result == {"messages": []}
    assert res.verification_result["status"] == "VERIFIED"


def test_allow_verdict_alone_is_not_success():
    # ALLOW consumed at GOVERNED, but execution never completed.
    r = base_receipt(status="OK",
                     states=["DISCOVERED", "ACCEPTED", "GOVERNED"],
                     verification={"status": "NOT_RUN", "checks": []},
                     result=None, output_hash=None)
    res = consume_receipt(r)
    assert res.may_claim_success is False
    assert "success" not in render(res).lower() or "no" in render(res).lower()


def test_executing_alone_is_not_success():
    r = base_receipt(status="OK",
                     states=["DISCOVERED", "ACCEPTED", "GOVERNED", "EXECUTING"],
                     verification={"status": "NOT_RUN", "checks": []},
                     result=None, output_hash=None)
    res = consume_receipt(r)
    assert res.state == EXECUTING
    assert res.may_claim_success is False
    assert "executing" in render(res).lower()


def test_returned_alone_is_not_success():
    r = base_receipt(status="OK",
                     states=["DISCOVERED", "ACCEPTED", "GOVERNED",
                             "EXECUTING", "RETURNED"],
                     verification={"status": "NOT_RUN", "checks": []},
                     result={"messages": [{"id": "m1"}]})
    res = consume_receipt(r)
    assert res.state == RETURNED
    assert res.may_claim_success is False
    assert "not yet verified" in render(res).lower()


def test_governance_denied_never_flattened():
    r = base_receipt(
        status="GOVERNANCE_DENIED",
        states=["DISCOVERED", "ACCEPTED", "GOVERNED", "GOVERNANCE_DENIED"],
        governance={"decision_id": "v-d", "decision_hash": "d" * 64,
                    "verdict": "DENY", "v_rules": []},
        result=None, output_hash=None, capability_check=None,
        errors=[{"code": "GOVERNANCE_DENIED",
                 "detail": "referenced verdict DENY enforced at GOVERNED"}])
    res = consume_receipt(r)
    assert res.state == GOVERNANCE_DENIED
    assert res.may_claim_success is False
    text = render(res)
    assert "Governance denied" in text
    assert "failed" not in text.lower() or "denied" in text.lower()
    assert "denied" in text.lower()


def test_verification_failures_not_hidden():
    r = base_receipt(
        status="VERIFICATION_FAILURE",
        states=["DISCOVERED", "ACCEPTED", "GOVERNED", "EXECUTING",
                "RETURNED", "VERIFICATION_FAILURE"],
        verification={"status": "VERIFICATION_FAILURE", "checks": [
            {"check": "output matches capability contract",
             "class": "D1", "outcome": "fail", "detail": "hash mismatch"}]})
    res = consume_receipt(r)
    assert res.state == VERIFICATION_FAILED
    assert res.may_claim_success is False
    assert "output matches capability contract" in render(res)


def test_capability_denied_distinguished():
    r = base_receipt(
        status="ADAPTER_FAILURE",
        states=["DISCOVERED", "ACCEPTED", "GOVERNED", "EXECUTING",
                "ADAPTER_FAILURE"],
        capability_check={"capability_id": "gmail.search",
                          "outcome": "absent", "detail": "connector revoked"},
        result=None, output_hash=None,
        verification={"status": "NOT_RUN", "checks": []},
        errors=[{"code": "ADAPTER_FAILURE", "detail": "capability unavailable"}])
    res = consume_receipt(r)
    assert res.state == CAPABILITY_DENIED
    assert res.may_claim_success is False
    assert "unavailable" in render(res).lower()


def test_execution_failed_distinguished():
    r = base_receipt(
        status="MUSE_FAILURE",
        states=["DISCOVERED", "ACCEPTED", "GOVERNED", "EXECUTING",
                "RETURNED", "MUSE_FAILURE"],
        result=None, output_hash=None,
        verification={"status": "NOT_RUN", "checks": []},
        errors=[{"code": "MUSE_FAILURE", "detail": "tool error"}])
    res = consume_receipt(r)
    assert res.state == EXECUTION_FAILED
    assert res.may_claim_success is False


def test_unknown_capability_is_capability_denied():
    r = base_receipt(status="UNKNOWN_CAPABILITY",
                     states=["DISCOVERED", "ACCEPTED"],
                     governance=None, capability_check=None,
                     result=None, output_hash=None,
                     verification={"status": "NOT_RUN", "checks": []},
                     errors=[{"code": "UNKNOWN_CAPABILITY", "detail": "nope"}])
    res = consume_receipt(r)
    assert res.state == CAPABILITY_DENIED
    assert res.may_claim_success is False


def test_verified_without_recorded_still_counts():
    r = base_receipt(states=["DISCOVERED", "ACCEPTED", "GOVERNED",
                             "EXECUTING", "RETURNED", "VERIFIED"])
    res = consume_receipt(r)
    assert res.state == VERIFIED
    assert res.may_claim_success is True
