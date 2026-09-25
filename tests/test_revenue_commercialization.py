"""Revenue commercialization tests — link gap, commercial boundary, ledger, metrics.

MUSE-MC-REVENUE-002. All tests hermetic: fresh Ed25519 keypair per test via
env vars, CWD isolated to tmp_path, no network, no real buyer contact, no
money movement. Every payment assertion is about REFUSAL: the system must
never claim revenue it cannot evidence.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from mini_concierge.cli.core import mission as M
from mini_concierge.cli.core import revenue as R
from mini_concierge.cli.core.crypto import generate_keypair, sign_payload
from mini_concierge.cli.core.mission_store import MissionStore

REPO = Path(__file__).resolve().parents[1]
POLICY = str(REPO / "policy.toml")


@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    """Isolate CWD (keystore/registry) and install a fresh Ed25519 keypair."""
    monkeypatch.chdir(tmp_path)
    priv, pub = generate_keypair()
    privp = tmp_path / "rev2_priv.pem"
    pubp = tmp_path / "rev2_pub.pem"
    privp.write_bytes(priv)
    pubp.write_bytes(pub)
    monkeypatch.setenv("MINICONCIERGE_PRIVATE_KEY_PEM", str(privp))
    monkeypatch.setenv("MINICONCIERGE_PUBLIC_KEY_PEM", str(pubp))
    return {"store": str(tmp_path / "store")}


def _descriptor(**kw):
    d = {
        "source": "synthetic",
        "buyer": "Synthetic Buyer",
        "problem": "Business needs automated lead qualification and CRM sync.",
        "requested_capability": "n8n/Make lead pipeline",
        "requested_stack": "n8n",
        "budget": {"amount": 1500, "currency": "USD", "type": "fixed"},
        "urgency": "normal",
        "recurring_potential": False,
        "determinism": "MIXED",
        "evidence": ["synthetic commercialization fixture"],
    }
    d.update(kw)
    return d


def _full_flow_to_run(store):
    """scan -> qualify -> propose -> authorize -> dry-run mission."""
    opp = R.scan_opportunities([_descriptor()], store)[0]
    R.qualify_opportunity(opp["id"], store)
    R.propose_opportunity(opp["id"], store)
    auth = R.authorize_opportunity(opp["id"], by="operator", store_dir=store)
    opp = auth["opportunity"]
    dag = R.compile_revenue_dag(opp)
    result = M.run_mission(
        mission_id=opp["mission_id"],
        authorization_reference=opp["authorization_reference"],
        dag=dag,
        store_dir=store,
        policy_path=POLICY,
        executor_fn=R.dry_run_executor,
    )
    assert result["outcome"] == "success"
    return opp["id"], result["run_id"]


def _registry_events(store, event):
    return [e for e in MissionStore(store).read_registry()
            if e.get("event") == event]


# ---------------------------------------------------------------------------
# Link: happy path + idempotency
# ---------------------------------------------------------------------------


def test_link_valid(hermetic):
    store = hermetic["store"]
    opp_id, run_id = _full_flow_to_run(store)
    result = R.verify_and_link_run(opp_id, run_id, store)
    assert result == {"linked": True, "idempotent": False,
                      "opportunity_id": opp_id, "run_id": run_id,
                      "status": "EXECUTED"}
    opp = MissionStore(store).get_opportunity(opp_id)
    assert opp["status"] == "EXECUTED"
    assert opp["run_id"] == run_id
    assert len(_registry_events(store, "opportunity.executed")) == 1


def test_link_idempotent_same_pair(hermetic):
    store = hermetic["store"]
    opp_id, run_id = _full_flow_to_run(store)
    first = R.verify_and_link_run(opp_id, run_id, store)
    assert first["idempotent"] is False
    second = R.verify_and_link_run(opp_id, run_id, store)
    assert second["linked"] is True
    assert second["idempotent"] is True
    assert second["status"] == "EXECUTED"
    # No duplicate registry event, no contradictory record.
    assert len(_registry_events(store, "opportunity.executed")) == 1
    opp = MissionStore(store).get_opportunity(opp_id)
    assert opp["run_id"] == run_id


def test_link_conflicting_run_refused(hermetic):
    store = hermetic["store"]
    opp_id, run_id = _full_flow_to_run(store)
    R.verify_and_link_run(opp_id, run_id, store)
    # A second, different run against the same mission must be refused.
    opp = MissionStore(store).get_opportunity(opp_id)
    dag = R.compile_revenue_dag(opp)
    again = M.run_mission(
        mission_id=opp["mission_id"],
        authorization_reference=opp["authorization_reference"],
        dag=dag,
        store_dir=store,
        policy_path=POLICY,
        executor_fn=R.dry_run_executor,
    )
    other_run = again["run_id"]
    assert other_run != run_id
    with pytest.raises(ValueError, match="conflicting run"):
        R.verify_and_link_run(opp_id, other_run, store)
    assert MissionStore(store).get_opportunity(opp_id)["run_id"] == run_id


# ---------------------------------------------------------------------------
# Link: fail-closed negatives (no state change on any failure)
# ---------------------------------------------------------------------------


def _assert_no_link(store, opp_id):
    opp = MissionStore(store).get_opportunity(opp_id)
    assert opp["run_id"] is None
    assert opp["status"] == "AUTHORIZED"
    assert _registry_events(store, "opportunity.executed") == []


def test_link_unknown_opportunity(hermetic):
    store = hermetic["store"]
    opp_id, run_id = _full_flow_to_run(store)
    with pytest.raises(ValueError, match="unknown opportunity"):
        R.verify_and_link_run("OPP-DOESNOTEXIST", run_id, store)
    _assert_no_link(store, opp_id)


def test_link_unknown_run(hermetic):
    store = hermetic["store"]
    opp_id, _ = _full_flow_to_run(store)
    with pytest.raises(ValueError, match="unknown run"):
        R.verify_and_link_run(opp_id, "INTAKE-FORGEDRUNID", store)
    _assert_no_link(store, opp_id)


def test_link_wrong_mission(hermetic):
    store = hermetic["store"]
    opp_id, _ = _full_flow_to_run(store)
    other_opp_id, other_run_id = _full_flow_to_run(store)
    with pytest.raises(ValueError, match="unrelated mission"):
        R.verify_and_link_run(opp_id, other_run_id, store)
    _assert_no_link(store, opp_id)
    _assert_no_link(store, other_opp_id)


def test_link_invalid_authorization(hermetic):
    store = hermetic["store"]
    opp_id, run_id = _full_flow_to_run(store)
    ms = MissionStore(store)
    run = ms.get_run(run_id)
    run["authorization_reference"] = "AUTH-FORGED-0000"
    ms.save_run(run)
    with pytest.raises(ValueError, match="invalid authorization"):
        R.verify_and_link_run(opp_id, run_id, store)
    _assert_no_link(store, opp_id)


def test_link_failed_run(hermetic):
    store = hermetic["store"]
    opp_id, run_id = _full_flow_to_run(store)
    ms = MissionStore(store)
    run = ms.get_run(run_id)
    run["verification_status"] = "failed"
    ms.save_run(run)
    with pytest.raises(ValueError, match="failed verification"):
        R.verify_and_link_run(opp_id, run_id, store)
    _assert_no_link(store, opp_id)


def test_link_invalid_receipt_tubz(hermetic):
    store = hermetic["store"]
    opp_id, run_id = _full_flow_to_run(store)
    ms = MissionStore(store)
    run = ms.get_run(run_id)
    tubz_path = Path(run["tubz_ref"])
    data = bytearray(tubz_path.read_bytes())
    data[len(data) // 2] ^= 0xFF  # corrupt the sealed capsule
    tubz_path.write_bytes(bytes(data))
    assert M.verify_run_integrity(store_dir=store, run_id=run_id)["ok"] is False
    with pytest.raises(ValueError, match="receipt/tubz invalid"):
        R.verify_and_link_run(opp_id, run_id, store)
    _assert_no_link(store, opp_id)


def test_link_wrong_state_refused(hermetic):
    store = hermetic["store"]
    opp_id, run_id = _full_flow_to_run(store)
    ms = MissionStore(store)
    opp = ms.get_opportunity(opp_id)
    opp["status"] = "PROPOSED"  # tamper: never authorized
    ms.save_opportunity(opp)
    with pytest.raises(ValueError, match="does not permit linkage"):
        R.verify_and_link_run(opp_id, run_id, store)
    assert ms.get_opportunity(opp_id)["run_id"] is None


# ---------------------------------------------------------------------------
# Commercial state boundary: proposal/execution/invoice are never revenue
# ---------------------------------------------------------------------------


def test_proposal_is_not_revenue(hermetic):
    store = hermetic["store"]
    opp = R.scan_opportunities([_descriptor()], store)[0]
    R.qualify_opportunity(opp["id"], store)
    R.propose_opportunity(opp["id"], store)
    ledger = R.compute_ledger(store)
    assert ledger["gross_proposed"] == 1500
    assert ledger["received_revenue"] == 0
    assert ledger["gross_received"] == 0


def test_execution_is_not_revenue(hermetic):
    store = hermetic["store"]
    opp_id, run_id = _full_flow_to_run(store)
    R.verify_and_link_run(opp_id, run_id, store)
    ledger = R.compute_ledger(store)
    assert ledger["pipeline_value"] == 1500
    assert ledger["received_revenue"] == 0


def test_advance_paid_without_evidence_refused(hermetic):
    store = hermetic["store"]
    opp = R.scan_opportunities([_descriptor()], store)[0]
    for stage in ("PROPOSED", "ACCEPTED", "DELIVERED", "INVOICED"):
        opp = R.advance_commercial_stage(opp["id"], stage, store, evidence="e")
    with pytest.raises(ValueError, match="PAID requires"):
        R.advance_commercial_stage(opp["id"], "PAID", store,
                                   evidence="handwave")


def test_advance_forward_only(hermetic):
    store = hermetic["store"]
    opp = R.scan_opportunities([_descriptor()], store)[0]
    opp = R.advance_commercial_stage(opp["id"], "PROPOSED", store,
                                     evidence="proposal signed")
    assert opp["commercial"]["stage"] == "PROPOSED"
    opp = R.advance_commercial_stage(opp["id"], "ACCEPTED", store,
                                     evidence="buyer accepted")
    assert opp["commercial"]["stage"] == "ACCEPTED"
    # Skip refused.
    with pytest.raises(ValueError, match="one step forward"):
        R.advance_commercial_stage(opp["id"], "INVOICED", store)
    # Backward refused.
    with pytest.raises(ValueError, match="one step forward"):
        R.advance_commercial_stage(opp["id"], "PROPOSED", store)
    # Unknown stage refused.
    with pytest.raises(ValueError, match="unknown commercial stage"):
        R.advance_commercial_stage(opp["id"], "SHIPPED", store)


def test_validate_revenue_receipt_rejects_incomplete():
    ok, errors = R.validate_revenue_receipt({"receipt_id": "r1"})
    assert ok is False
    assert any("missing required field" in e for e in errors)
    ok, _ = R.validate_revenue_receipt("not-a-record")
    assert ok is False


def _signed_receipt(store, **overrides):
    """Build a structurally complete, correctly signed receipt record."""
    record = {
        "receipt_id": "rcpt-test-001",
        "stage": "PAID",
        "opportunity_id": "OPP-X",
        "mission_id": "MISSION-X",
        "run_id": "INTAKE-X",
        "buyer_reference": "buyer-1",
        "proposal_artifact": "PROP-X",
        "agreed_amount": 1500,
        "currency": "USD",
        "payment_reference": "pay-1",
        "payment_amount": 1500,
        "payment_timestamp": "2026-09-25T12:00:00+00:00",
        "verification_method": "manual-bank-statement-review",
    }
    record.update(overrides)
    canonical = R.canonical_revenue_receipt_bytes(record)
    record["integrity_hash"] = hashlib.sha256(canonical).hexdigest()
    record["signature"] = sign_payload(canonical)
    return record


def test_validate_revenue_receipt_accepts_valid(hermetic):
    record = _signed_receipt(hermetic["store"])
    ok, errors = R.validate_revenue_receipt(record)
    assert ok is True, errors


def test_validate_revenue_receipt_rejects_tampered(hermetic):
    record = _signed_receipt(hermetic["store"])
    record["payment_amount"] = 99999  # tamper after signing
    ok, errors = R.validate_revenue_receipt(record)
    assert ok is False
    assert any("integrity_hash" in e or "signature" in e for e in errors)


def test_ledger_counts_validated_paid_only(hermetic):
    store = hermetic["store"]
    opp = R.scan_opportunities([_descriptor()], store)[0]
    for stage, ev in (("PROPOSED", "p"), ("ACCEPTED", "a"),
                      ("DELIVERED", "d"), ("INVOICED", "i")):
        opp = R.advance_commercial_stage(opp["id"], stage, store, evidence=ev)
    ledger = R.compute_ledger(store)
    assert ledger["gross_accepted"] == 1500
    assert ledger["gross_delivered"] == 1500
    assert ledger["gross_invoiced"] == 1500
    assert ledger["received_revenue"] == 0  # invoice is not received
    receipt = _signed_receipt(store, opportunity_id=opp["id"])
    opp = R.advance_commercial_stage(opp["id"], "PAID", store,
                                     evidence="bank statement",
                                     revenue_receipt=receipt)
    ledger = R.compute_ledger(store)
    assert ledger["received_revenue"] == 1500
    assert ledger["pipeline_value"] == 0  # received value is never pipeline


# ---------------------------------------------------------------------------
# Metrics: UNAVAILABLE, never fabricated 0%
# ---------------------------------------------------------------------------


def test_metrics_empty_store_unavailable(hermetic):
    m = R.compute_metrics(hermetic["store"])
    assert m["opportunities_scanned"] == 0
    for rate in ("qualification_rate", "proposal_rate", "execution_rate",
                 "delivery_rate", "payment_rate"):
        assert m[rate] == "UNAVAILABLE"


def test_metrics_rates_from_real_reads(hermetic):
    store = hermetic["store"]
    opp_id, run_id = _full_flow_to_run(store)
    R.verify_and_link_run(opp_id, run_id, store)
    m = R.compute_metrics(store)
    assert m["opportunities_scanned"] == 1
    assert m["opportunities_qualified"] == 1
    assert m["proposals_created"] == 1
    assert m["missions_executed"] == 1
    assert m["payments_verified"] == 0
    assert m["qualification_rate"] == 1.0
    assert m["execution_rate"] == 1.0
    assert m["payment_rate"] == 0.0  # defined denominator, genuine zero
    assert m["delivery_rate"] == 0.0


# ---------------------------------------------------------------------------
# Readiness
# ---------------------------------------------------------------------------


def test_readiness_ready_with_external_boundaries(hermetic):
    r = R.compute_readiness(hermetic["store"])
    assert r["status"] == "READY_WITH_EXTERNAL_BOUNDARIES"
    by_name = {c["name"]: c for c in r["checks"]}
    assert by_name["payment_receipt_capability"]["status"] == "unavailable"
    assert by_name["proposal_signing"]["status"] == "ok"
    assert "NO_PAYMENT_PROCESSING" in r["external_boundaries"]


def test_readiness_missing_signing_key_blocked(hermetic, monkeypatch):
    monkeypatch.delenv("MINICONCIERGE_PRIVATE_KEY_PEM", raising=False)
    monkeypatch.delenv("MINICONCIERGE_PRIVATE_KEY", raising=False)
    r = R.compute_readiness(hermetic["store"])
    assert r["status"] == "BLOCKED"
    by_name = {c["name"]: c for c in r["checks"]}
    assert by_name["proposal_signing"]["status"] == "blocked"


def test_token_revenue_schema_undefined():
    schema = R.TOKEN_REVENUE_SCHEMA
    for field in ("tokens_consumed", "elapsed_seconds", "human_interventions",
                  "proposal_value", "received_revenue"):
        assert field in schema
    # No derived metric can be computed: nothing invents token or revenue data.
    assert "revenue_per_million_tokens" not in schema
