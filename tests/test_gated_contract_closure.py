"""GATE D -- contract closure before miniMuse expansion.

Closes the three contract gaps carried out of verified Gate C:

  GAP 1 -- MuseResult.status vocabulary: 04_DATA_SCHEMA's MuseResult.status
           enum omits GOVERNANCE_DENIED even though 03 (Execute failure
           modes), 06, and 07 already use it.  Fixed by doc alignment; the
           compatibility table is asserted here at the implementation level
           (ExecutionStatus <-> receipt.status are the same symbol; the
           membrane receipt is the implemented result vocabulary).
  GAP 2 -- T13 fixture-verdict vs S1 signed-decision trust models:
           reconciled as ONE decision shape (the 9-field GovernanceDecision
           record).  The fixture is a projection of that shape into the
           membrane's consumption test harness -- test scaffolding for the
           V1-V8 interface, explicitly not authority.  Authority is whoever
           holds the pinned key the membrane verifies against.
  GAP 3 -- inner signature verification: run_s1_lifecycle and seal_run
           previously trusted the governance decision's *content*
           (decision == "ALLOW") and its call path.  They now verify the
           Ed25519 signature decide() produced before trusting it.
           unsigned/unverified decision != trusted governance decision.

Also asserts the section-8 authority invariants from repository evidence:
  Muse-generated intent        != governance authority
  adapter result               != governance authority
  fixture verdict              != governance authority
  capability registration      != execution authorization
(provider availability has no implementation signal yet; it is documented
as deferred in the Gate D report rather than tested.)

Gate C guarantees are preserved: the full Gate C suite runs unchanged in
the regression battery.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytest

from mini_concierge.cli.core import lifecycle as L
from mini_concierge.cli.core.crypto import (
    generate_keypair,
    verify_payload,
)
from mini_concierge.cli.core.dag_ir import DagEdge, DagNode, ExecutionDag
from mini_concierge.cli.core.execution_surfaces import (
    make_governed_muse_executor,
)
from mini_concierge.cli.core.governance_verify import (
    DECISION_FIELD_ORDER,
    canonical_decision_bytes,
    fingerprint_of_pem,
)
from mini_concierge.cli.core.orchestrator import ExecutorAgent
from mini_concierge.muse_adapter import (
    CapabilityCheck,
    build_request,
    submit,
)

REPO = Path(__file__).resolve().parents[1]
POLICY = str(REPO / "policy.toml")
NOW = datetime(2026, 9, 23, 15, 30, 0, tzinfo=timezone.utc)

# ---------------------------------------------------------------------------
# Hermetic S1 keys (mirrors test_s1_governed_run.py): fresh Ed25519 pair per
# test via env vars, CWD isolated to tmp_path.
# ---------------------------------------------------------------------------

@pytest.fixture()
def hermetic(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    priv, pub = generate_keypair()
    privp = tmp_path / "gated_priv.pem"
    pubp = tmp_path / "gated_pub.pem"
    privp.write_bytes(priv)
    pubp.write_bytes(pub)
    monkeypatch.setenv("MINICONCIERGE_PRIVATE_KEY_PEM", str(privp))
    monkeypatch.setenv("MINICONCIERGE_PUBLIC_KEY_PEM", str(pubp))
    return {"store": str(tmp_path / "store"), "tmp": tmp_path}


# ---------------------------------------------------------------------------
# Membrane test authority (mirrors test_gatec_denial_projection.py): one
# pinned keypair for the V8 trust-boundary tests.
# ---------------------------------------------------------------------------

from cryptography.hazmat.primitives import serialization  # noqa: E402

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


def make_dag() -> ExecutionDag:
    return ExecutionDag(
        dagId="DAG-GATED-001",
        nodes=[
            DagNode(nodeId="n1", type="SystemAction", action="s1:collect",
                    inputs={"source": "gated-fixture"}),
            DagNode(nodeId="n2", type="SystemAction", action="s1:transform",
                    inputs={"op": "upper"}),
            DagNode(nodeId="n3", type="SystemAction", action="s1:emit",
                    inputs={"dest": "gated-fixture"}),
        ],
        edges=[
            DagEdge(sourceNodeId="n1", targetNodeId="n2"),
            DagEdge(sourceNodeId="n2", targetNodeId="n3"),
        ],
    )


INTENT = "Gate D contract-closure probe"


# ---------------------------------------------------------------------------
# GAP 3 -- verify_governance_decision
# ---------------------------------------------------------------------------

def test_g3_verify_accepts_real_decide_output(hermetic):
    gov = L.decide(run_id=L.mint_run_id(), intent=INTENT, dag=make_dag(),
                   requested_ceiling="READ", policy_path=POLICY)
    assert gov["decision"] == "ALLOW"
    assert L.verify_governance_decision(gov) is True


def test_g3_verify_rejects_unsigned(hermetic):
    unsigned = {
        "run_id": "RUN-UNSIGNED", "decision": "ALLOW",
        "requested_effect_ceiling": "READ", "granted_effect_ceiling": "READ",
        "policy_id": "pol-test", "gates": [], "civ_preflight_ref": None,
        "decided_at": NOW.isoformat(), "decider": "forged",
    }
    assert L.verify_governance_decision(unsigned) is False


def test_g3_verify_rejects_tampered_field(hermetic):
    gov = L.decide(run_id=L.mint_run_id(), intent=INTENT, dag=make_dag(),
                   requested_ceiling="READ", policy_path=POLICY)
    gov["granted_effect_ceiling"] = "WRITE"  # mutate after signing
    assert L.verify_governance_decision(gov) is False


def test_g3_verify_rejects_corrupt_signature(hermetic):
    gov = L.decide(run_id=L.mint_run_id(), intent=INTENT, dag=make_dag(),
                   requested_ceiling="READ", policy_path=POLICY)
    gov["signature"] = "00" * 64
    assert L.verify_governance_decision(gov) is False


def test_g3_verify_rejects_unknown_fields(hermetic):
    gov = L.decide(run_id=L.mint_run_id(), intent=INTENT, dag=make_dag(),
                   requested_ceiling="READ", policy_path=POLICY)
    gov["extra_claim"] = "not a decide() record"
    assert L.verify_governance_decision(gov) is False


def test_g3_verify_rejects_non_dict(hermetic):
    assert L.verify_governance_decision(None) is False
    assert L.verify_governance_decision("ALLOW") is False
    assert L.verify_governance_decision({}) is False


def test_g3_lifecycle_fails_closed_on_unverifiable_decision(hermetic, monkeypatch):
    """An unsigned ALLOW must never execute: fail closed as denied."""
    unsigned_allow = {
        "run_id": "RUN-FORGED", "decision": "ALLOW",
        "requested_effect_ceiling": "READ", "granted_effect_ceiling": "READ",
        "policy_id": "pol-test", "gates": [{"gate": "x", "result": "pass"}],
        "civ_preflight_ref": None, "decided_at": NOW.isoformat(),
        "decider": "forged",
    }
    monkeypatch.setattr(L, "decide", lambda **kw: dict(unsigned_allow))
    entered = []
    result = L.run_s1_lifecycle(
        intent=INTENT, dag=make_dag(), requested_ceiling="READ",
        store_dir=hermetic["store"], policy_path=POLICY,
        executor_fn=lambda dag, guard: entered.append(True) or [],
    )
    assert result["outcome"] == "denied"
    assert result["executed"] is False
    assert result["trust_failure"] == "governance_signature_unverified"
    assert entered == []


def test_g3_lifecycle_still_denies_on_real_deny(hermetic):
    """The new check must not disturb the real DENY path."""
    bad_dag = ExecutionDag(
        dagId="DAG-GATED-BAD",
        nodes=[DagNode(nodeId="n1", type="SystemAction",
                       action="s1:collect", inputs={})],
        edges=[DagEdge(sourceNodeId="n1", targetNodeId="n1")],  # cycle -> structural fail
    )
    result = L.run_s1_lifecycle(
        intent=INTENT, dag=bad_dag, requested_ceiling="READ",
        store_dir=hermetic["store"], policy_path=POLICY,
    )
    assert result["outcome"] == "denied"
    assert result["executed"] is False
    assert "trust_failure" not in result  # a real signed DENY, not a trust failure


def test_g3_seal_run_refuses_unsigned_allow(hermetic):
    unsigned_allow = {
        "run_id": "RUN-SEAL-FORGED", "decision": "ALLOW",
        "requested_effect_ceiling": "READ", "granted_effect_ceiling": "READ",
        "policy_id": "pol-test", "gates": [], "civ_preflight_ref": None,
        "decided_at": NOW.isoformat(), "decider": "forged",
    }
    verification = {"status": "passed", "checks": [], "trace_hash": "x" * 64}
    result = L.seal_run(
        run_id="RUN-SEAL-FORGED", intent=INTENT, dag=make_dag(),
        events=[], payloads={}, artifacts=[], execution_log=[],
        verification=verification, governance=unsigned_allow,
        store_dir=hermetic["store"],
    )
    assert result["outcome"] == "failed"
    assert result["reason"] == "governance_untrusted"
    tombstone = json.loads(Path(result["tombstone"]).read_text())
    assert tombstone["reason"] == "governance_untrusted"
    # No capsule may exist for a forged ALLOW.
    store = Path(hermetic["store"])
    assert not list(store.glob("*_RECEIPT.json"))
    assert not list(store.glob("*.tubz"))


def test_g3_seal_run_still_seals_signed_allow(hermetic):
    """Positive control: a real signed ALLOW still seals."""
    run_id = L.mint_run_id()
    gov = L.decide(run_id=run_id, intent=INTENT, dag=make_dag(),
                   requested_ceiling="READ", policy_path=POLICY)
    assert gov["decision"] == "ALLOW"
    verification = {"status": "passed", "checks": [],
                    "trace_hash": "ab" * 32}
    result = L.seal_run(
        run_id=run_id, intent=INTENT, dag=make_dag(),
        events=[], payloads={}, artifacts=[], execution_log=[],
        verification=verification, governance=gov,
        store_dir=hermetic["store"],
    )
    assert result["outcome"] == "success"


# ---------------------------------------------------------------------------
# GAP 2 -- one decision shape: S1 decide() and the membrane's V8 verifier
# ---------------------------------------------------------------------------

def test_g2_decision_field_order_matches_membrane():
    """lifecycle and governance_verify canonicalize the same 9 fields."""
    assert tuple(L._GOVERNANCE_DECISION_FIELDS) == tuple(DECISION_FIELD_ORDER)


def test_g2_decide_bytes_match_membrane_canonicalization(hermetic):
    """The membrane's canonical_decision_bytes reconstructs exactly what
    S1's decide() signed: one decision shape, not two authorities."""
    gov = L.decide(run_id=L.mint_run_id(), intent=INTENT, dag=make_dag(),
                   requested_ceiling="READ", policy_path=POLICY)
    sig = gov.pop("signature")
    rebuilt = canonical_decision_bytes(gov)
    assert verify_payload(rebuilt, sig) is True


def _signed_fixture_decision(request_id, verdict):
    record = {
        "run_id": request_id,
        "decision": verdict,
        "requested_effect_ceiling": "READ",
        "granted_effect_ceiling": "READ",
        "policy_id": "pol-test-gated",
        "gates": [{"gate": "test-harness", "result": "pass",
                   "detail": "signed fixture for the Gate D harness"}],
        "civ_preflight_ref": None,
        "decided_at": NOW.isoformat(),
        "decider": TEST_AUTHORITY,
    }
    payload = canonical_decision_bytes(record)
    record["signature"] = _TEST_PRIV.sign(payload).hex()
    return record


def _write_verdict(verdicts_dir, request_id, verdict, operation):
    """Write one verdict fixture.  decision_id == request_id == the embedded
    decision's run_id, exactly the binding V8 requires."""
    from mini_concierge.muse_adapter import sha
    decision_id = request_id
    body = {
        "decision_id": decision_id,
        "verdict": verdict,
        "request_id": request_id,
        "operation": operation,
        "scope": {"mutation_level": "OUTWARD-READ"},
        "issued_by": "operator-fixture",
        "issued_at": NOW.isoformat(),
        "authority_note": ("Gate D fixture: operator-authored test scaffolding, "
                           "not miniGovern output; authority comes only from "
                           "the pinned keyring, never from this file."),
        "authority_id": TEST_AUTHORITY,
        "key_fingerprint": TEST_FP,
        "decision": _signed_fixture_decision(request_id, verdict),
    }
    body["decision_hash"] = sha(
        {k: v for k, v in body.items() if k != "decision_hash"})
    (verdicts_dir / f"{decision_id}.json").write_text(json.dumps(body))
    return body


ROWS = [
    {"id": "test.read", "name": "Test read", "side_effect_level": "OUTWARD-READ",
     "approval": "governance_ref required at Execute (exec-class)",
     "status": "AVAILABLE", "scope": "test"},
]


def _make_request(request_id, operation, body):
    raw = {
        "request_id": request_id,
        "operation": operation,
        "parameters": {"q": "x"},
        "scope": {"mutation_level": "OUTWARD-READ"},
        "constraints": {},
        "governance_context": {
            "decision_id": body["decision_id"],
            "decision_hash": body["decision_hash"],
            "authority_id": body["authority_id"],
            "key_fingerprint": body["key_fingerprint"],
            "signature": body["decision"]["signature"],
        },
    }
    return build_request(raw)


def test_g2_fixture_is_not_authority(tmp_path, monkeypatch):
    """The same fixture file verifies under the pinned test key but fails
    closed under a keyring that does not contain the signing key: the
    fixture's claims grant nothing; the pin is the authority."""
    verdicts = tmp_path / "verdicts"
    verdicts.mkdir()
    body = _write_verdict(verdicts, "req-gated-fixture", "ALLOW", "test.read")
    req = _make_request("req-gated-fixture", "test.read", body)

    ok = submit(req, verdict_dir=str(verdicts), manifest_rows=ROWS,
                executor=lambda r: {"ok": True}, now=NOW)
    assert ok["status"] == "OK"  # pinned test key verifies the fixture

    # Same file, different pin: V8 must fail closed.
    other_priv, other_pub = generate_keypair()
    other_fp = fingerprint_of_pem(other_pub)
    import mini_concierge.muse_adapter as ma
    monkeypatch.setattr(ma, "resolve_governance_keyring",
                        lambda key_id="governance": {other_fp: other_pub})
    denied = submit(req, verdict_dir=str(verdicts), manifest_rows=ROWS,
                    executor=lambda r: {"ok": True}, now=NOW)
    assert denied["status"] == "GOVERNANCE_DENIED"
    assert any("V8" in c["check"] and c["outcome"] == "fail"
               for c in denied["verification"]["checks"])


# ---------------------------------------------------------------------------
# Section 8 -- authority invariants (repository evidence)
# ---------------------------------------------------------------------------

def test_inv_intent_is_not_authority(tmp_path):
    """A well-formed intent with no governance reference cannot execute an
    exec-class op: intent never becomes authority (T12 structural denial)."""
    req = build_request({
        "request_id": "req-gated-intent", "operation": "test.read",
        "parameters": {}, "scope": {"mutation_level": "OUTWARD-READ"},
        "constraints": {},
    })
    receipt = submit(req, verdict_dir=str(tmp_path), manifest_rows=ROWS,
                     executor=lambda r: {"ok": True}, now=NOW)
    assert receipt["status"] == "GOVERNANCE_DENIED"
    assert receipt["states"][-1] == "GOVERNANCE_DENIED"


def test_inv_adapter_result_is_not_authority(tmp_path):
    """A verdict DENY wins over an adapter that would succeed: the adapter's
    result never becomes authority, and EXECUTING is never entered."""
    verdicts = tmp_path / "verdicts"
    verdicts.mkdir()
    body = _write_verdict(verdicts, "req-gated-aresult", "DENY", "test.read")
    req = _make_request("req-gated-aresult", "test.read", body)
    called = []
    receipt = submit(req, verdict_dir=str(verdicts), manifest_rows=ROWS,
                     executor=lambda r: called.append(True) or {"ok": True},
                     now=NOW)
    assert receipt["status"] == "GOVERNANCE_DENIED"
    assert called == []
    assert "EXECUTING" not in receipt["states"]


def test_inv_capability_registration_is_not_authorization(tmp_path):
    """A manifest row that is registered but not AVAILABLE, with a valid
    ALLOW verdict, still cannot execute: registration != authorization."""
    verdicts = tmp_path / "verdicts"
    verdicts.mkdir()
    body = _write_verdict(verdicts, "req-gated-capreg", "ALLOW", "test.read")
    req = _make_request("req-gated-capreg", "test.read", body)
    suspended_rows = [dict(ROWS[0], status="SUSPENDED")]
    receipt = submit(req, verdict_dir=str(verdicts), manifest_rows=suspended_rows,
                     executor=lambda r: {"ok": True}, now=NOW)
    assert receipt["status"] == "ADAPTER_FAILURE"
    assert "capability unavailable at Execute" in receipt["errors"][0]["detail"]


def test_inv_capability_absent_checker_is_not_authorization(tmp_path):
    """Even with a valid ALLOW verdict, a live re-check reporting the
    capability absent fails closed as ADAPTER_FAILURE, never success."""
    verdicts = tmp_path / "verdicts"
    verdicts.mkdir()
    body = _write_verdict(verdicts, "req-gated-capabs", "ALLOW", "test.read")
    req = _make_request("req-gated-capabs", "test.read", body)

    def absent_checker(operation, rows):
        return CapabilityCheck(capability_id=operation, outcome="absent",
                               detail="provider revoked at Execute",
                               checked_at=NOW.isoformat())

    receipt = submit(req, verdict_dir=str(verdicts), manifest_rows=ROWS,
                     executor=lambda r: {"ok": True},
                     capability_checker=absent_checker, now=NOW)
    assert receipt["status"] == "ADAPTER_FAILURE"


# ---------------------------------------------------------------------------
# GAP 1 -- vocabulary compatibility at the implementation level
# ---------------------------------------------------------------------------

def test_g1_denial_vocabulary_is_coherent(tmp_path):
    """ExecutionStatus.GOVERNANCE_DENIED and the sealed receipt's status are
    the same symbol: the membrane receipt is the implemented result
    vocabulary, and it already carries GOVERNANCE_DENIED (04_DATA_SCHEMA
    alignment is the doc half of this gap)."""
    from mini_concierge.muse_adapter import ExecutionStatus
    assert ExecutionStatus.GOVERNANCE_DENIED.value == "GOVERNANCE_DENIED"
    req = build_request({
        "request_id": "req-gated-vocab", "operation": "test.read",
        "parameters": {}, "scope": {"mutation_level": "OUTWARD-READ"},
        "constraints": {},
    })
    receipt = submit(req, verdict_dir=str(tmp_path), manifest_rows=ROWS,
                     executor=lambda r: {"ok": True}, now=NOW)
    assert receipt["status"] == ExecutionStatus.GOVERNANCE_DENIED.value
    assert receipt["errors"][0]["code"] == "GOVERNANCE_DENIED"
