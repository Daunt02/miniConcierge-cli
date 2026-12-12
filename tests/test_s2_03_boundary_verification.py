"""S2-03 — governance verification at the Muse <-> miniConcierge boundary.

Proves the invariant: NO VERIFIED GOVERNANCE -> NO EXECUTION.

The tests use the REAL frozen S1 ``decide()`` to produce signed
GovernanceDecisions, then exercise the V8-authoritative check in the
adapter's ``consume_verdict()`` and the full ``submit()`` pipeline:

- valid signed ALLOW -> accepted
- altered payload -> rejected
- altered signature -> rejected
- wrong key / unknown key -> rejected
- wrong run_id -> rejected
- wrong requested ceiling -> rejected (WRITE is never enabled)
- DENY -> never executes
- missing verification material -> fail closed
- presence of signature/reference/hash is never treated as verification
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

import pytest

from mini_concierge.cli.core import lifecycle as L
from mini_concierge.cli.core.crypto import generate_keypair, sign_payload
from mini_concierge.cli.core.dag_ir import DagNode, ExecutionDag
from mini_concierge.cli.core.governance_verify import (
    canonical_decision_bytes,
    fingerprint_of_pem,
    verify_decision,
)
from mini_concierge.muse_adapter import (
    build_request,
    consume_verdict,
    sha,
    submit,
)

REPO = Path(__file__).resolve().parents[1]
POLICY = str(REPO / "policy.toml")

ROWS = [{
    "id": "gmail.search",
    "name": "Gmail search (read-only)",
    "side_effect_level": "OUTWARD-READ",
    "approval": "governance_ref required at Execute (exec-class)",
    "status": "AVAILABLE",
    "scope": "mailbox",
}]

AUTHORITY = "miniconcierge.governor"


# --------------------------------------------------------------------------
# Fixtures & helpers
# --------------------------------------------------------------------------

@pytest.fixture()
def keys(tmp_path, monkeypatch):
    """Hermetic Ed25519 keypair; ambient key env vars removed."""
    monkeypatch.delenv("MINICONCIERGE_PRIVATE_KEY_PEM", raising=False)
    monkeypatch.delenv("MINICONCIERGE_PUBLIC_KEY_PEM", raising=False)
    monkeypatch.delenv("MINICONCIERGE_PRIVATE_KEY", raising=False)
    monkeypatch.delenv("MINICONCIERGE_PUBLIC_KEY", raising=False)
    priv_pem, pub_pem = generate_keypair()
    privp = tmp_path / "gov_priv.pem"
    pubp = tmp_path / "gov_pub.pem"
    privp.write_bytes(priv_pem)
    pubp.write_bytes(pub_pem)
    fp = fingerprint_of_pem(pub_pem)
    return {"priv_path": str(privp), "pub_pem": pub_pem, "fp": fp,
            "keyring": {fp: pub_pem}}


@pytest.fixture()
def other_keys(tmp_path):
    """A second, unpinned keypair (wrong-key / unknown-key cases)."""
    priv_pem, pub_pem = generate_keypair()
    privp = tmp_path / "other_priv.pem"
    privp.write_bytes(priv_pem)
    return {"priv_path": str(privp), "pub_pem": pub_pem,
            "fp": fingerprint_of_pem(pub_pem)}


@pytest.fixture()
def verdicts_dir(tmp_path):
    d = tmp_path / "verdicts"
    d.mkdir()
    return str(d)


def s1_decision(keys, run_id, requested_ceiling="READ"):
    """Produce a signed GovernanceDecision with the REAL frozen S1 decide()."""
    dag = ExecutionDag(
        dagId=run_id,
        nodes=[DagNode(nodeId="n1", type="SystemAction",
                       action="s1:probe", inputs={"probe": "s2-03"})],
        edges=[],
    )
    return L.decide(
        run_id=run_id,
        intent="S2-03 boundary verification probe.",
        dag=dag,
        requested_ceiling=requested_ceiling,
        policy_path=POLICY,
        key_path=keys["priv_path"],
        decider=AUTHORITY,
    )


def hand_signed_decision(keys, run_id, requested_ceiling):
    """Hand-built S1-shaped decision (for ceilings decide() would never sign)."""
    record = {
        "run_id": run_id,
        "decision": "ALLOW",
        "requested_effect_ceiling": requested_ceiling,
        "granted_effect_ceiling": requested_ceiling,
        "policy_id": "pol-test",
        "gates": [],
        "civ_preflight_ref": None,
        "decided_at": "2026-09-23T14:00:00+00:00",
        "decider": AUTHORITY,
    }
    payload = canonical_decision_bytes(record)  # same bytes S1 signs
    record["signature"] = sign_payload(payload, key_path=keys["priv_path"])
    return record


def write_projection(verdicts_dir, decision, request_id, fingerprint,
                     scope=None, mutate=None):
    """Write the adapter-facing projection embedding the signed decision."""
    body = {
        "decision_id": decision["run_id"],
        "verdict": decision["decision"],
        "request_id": request_id,
        "operation": "gmail.search",
        "scope": scope or {"mutation_level": "OUTWARD-READ"},
        "issued_by": decision["decider"],
        "issued_at": decision["decided_at"],
        "authority_id": AUTHORITY,
        "key_fingerprint": fingerprint,
        "decision": decision,
    }
    if mutate:
        mutate(body)
    body["decision_hash"] = sha(
        {k: v for k, v in body.items() if k != "decision_hash"})
    path = os.path.join(verdicts_dir, f"{body['decision_id']}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(body, fh)
    return body


def request_with_ref(request_id, body, scope=None):
    return build_request({
        "request_id": request_id,
        "operation": "gmail.search",
        "parameters": {"query": "from:alice"},
        "scope": scope if scope is not None else body["scope"],
        "governance_context": {
            "decision_id": body["decision_id"],
            "decision_hash": body["decision_hash"],
            "authority_id": body["authority_id"],
            "key_fingerprint": body["key_fingerprint"],
            "signature": body["decision"].get("signature", ""),
        },
    })


def v8_outcomes(outcomes):
    return [o for o in outcomes if o.rule.startswith("V8")]


# --------------------------------------------------------------------------
# Required cases
# --------------------------------------------------------------------------

def test_valid_signed_allow_accepted(keys, verdicts_dir):
    decision = s1_decision(keys, "run-s2-03-allow")
    assert decision["decision"] == "ALLOW" and decision["signature"]

    # Direct verifier: real S1-signed material verifies.
    result = verify_decision(
        decision, expected_run_id="run-s2-03-allow",
        expected_requested_ceiling="READ",
        expected_policy_id=decision["policy_id"],
        pinned_keys=keys["keyring"])
    assert result.ok, result.failure_code
    assert result.verified_fingerprint == keys["fp"]

    # Adapter boundary: V1-V8 all pass.
    body = write_projection(verdicts_dir, decision, "run-s2-03-allow", keys["fp"])
    req = request_with_ref("run-s2-03-allow", body)
    verdict, outcomes, failure = consume_verdict(
        req, verdicts_dir, authority_keyring=keys["keyring"],
        expected_policy_id=decision["policy_id"])
    assert failure is None, failure
    assert verdict["verdict"] == "ALLOW"
    eights = v8_outcomes(outcomes)
    assert eights and all(o.outcome == "pass" for o in eights)


def test_altered_payload_rejected(keys, verdicts_dir):
    decision = s1_decision(keys, "run-s2-03-tamper")
    tampered = copy.deepcopy(decision)
    tampered["gates"][0]["detail"] += " [forged]"
    body = write_projection(verdicts_dir, tampered, "run-s2-03-tamper", keys["fp"])
    req = request_with_ref("run-s2-03-tamper", body)
    _v, outcomes, failure = consume_verdict(
        req, verdicts_dir, authority_keyring=keys["keyring"])
    assert failure is not None and failure.startswith("V8:")
    assert any(o.rule == "V8-signature-valid" and o.outcome == "fail"
               for o in outcomes)


def test_altered_signature_rejected(keys, verdicts_dir):
    decision = s1_decision(keys, "run-s2-03-sig")
    tampered = copy.deepcopy(decision)
    sig = tampered["signature"]
    tampered["signature"] = sig[:-1] + ("0" if sig[-1] != "0" else "1")
    body = write_projection(verdicts_dir, tampered, "run-s2-03-sig", keys["fp"])
    req = request_with_ref("run-s2-03-sig", body)
    _v, _o, failure = consume_verdict(
        req, verdicts_dir, authority_keyring=keys["keyring"])
    assert failure is not None and "BAD_SIGNATURE" in failure


def test_wrong_key_rejected(keys, other_keys, verdicts_dir):
    # Signed by an unpinned key: cryptographically valid, authority unknown.
    decision = s1_decision(other_keys, "run-s2-03-wrongkey")
    body = write_projection(verdicts_dir, decision, "run-s2-03-wrongkey",
                            keys["fp"])
    req = request_with_ref("run-s2-03-wrongkey", body)
    _v, _o, failure = consume_verdict(
        req, verdicts_dir, authority_keyring=keys["keyring"])
    assert failure is not None and "BAD_SIGNATURE" in failure


def test_fingerprint_mismatch_rejected(keys, other_keys, verdicts_dir):
    # Signature verifies under pinned key B, but the claimed fingerprint
    # names key A: the hint cannot smuggle key selection.
    decision = s1_decision(other_keys, "run-s2-03-fp")
    keyring = {keys["fp"]: keys["pub_pem"],
               other_keys["fp"]: other_keys["pub_pem"]}
    body = write_projection(verdicts_dir, decision, "run-s2-03-fp", keys["fp"])
    req = request_with_ref("run-s2-03-fp", body)
    _v, _o, failure = consume_verdict(
        req, verdicts_dir, authority_keyring=keyring)
    assert failure is not None and "KEY_FINGERPRINT_MISMATCH" in failure


def test_wrong_run_id_rejected(keys, verdicts_dir):
    # Projection binds request run-B; the signed decision governs run-A.
    decision = s1_decision(keys, "run-A")
    body = write_projection(verdicts_dir, decision, "run-B", keys["fp"])
    req = request_with_ref("run-B", body)
    _v, _o, failure = consume_verdict(
        req, verdicts_dir, authority_keyring=keys["keyring"])
    assert failure is not None and "RUN_ID_MISMATCH" in failure


def test_authority_mismatch_rejected(keys, verdicts_dir):
    # Valid signature from a pinned key, but the signed decider names a
    # different authority: a pinned key signing as someone else is a
    # mismatch, not a delegation.
    decision = s1_decision(keys, "run-s2-03-auth")
    forged = copy.deepcopy(decision)
    forged["decider"] = "someone.else"
    forged["signature"] = sign_payload(
        canonical_decision_bytes(
            {k: v for k, v in forged.items() if k != "signature"}),
        key_path=keys["priv_path"])
    result = verify_decision(
        forged, expected_run_id="run-s2-03-auth",
        expected_requested_ceiling="READ",
        pinned_keys=keys["keyring"])
    assert not result.ok and result.failure_code == "AUTHORITY_MISMATCH"


def test_wrong_requested_ceiling_rejected(keys, verdicts_dir):
    # A signed decision requesting WRITE must never verify: S2-03 enables
    # no WRITE/TRANSACT, even with a valid signature from a pinned key.
    decision = hand_signed_decision(keys, "run-s2-03-write", "WRITE")
    body = write_projection(verdicts_dir, decision, "run-s2-03-write", keys["fp"])
    req = request_with_ref("run-s2-03-write", body)
    _v, _o, failure = consume_verdict(
        req, verdicts_dir, authority_keyring=keys["keyring"])
    assert failure is not None and "CEILING_MISMATCH" in failure


def test_deny_never_executes(keys, verdicts_dir, tmp_path):
    # Real S1 decide() forced to DENY (ceiling above the S1 maximum).
    decision = s1_decision(keys, "run-s2-03-deny", requested_ceiling="WRITE")
    assert decision["decision"] == "DENY" and decision["signature"]
    body = write_projection(verdicts_dir, decision, "run-s2-03-deny", keys["fp"])
    req = request_with_ref("run-s2-03-deny", body)

    def bomb(_request):
        raise AssertionError("executor entered on DENY")

    receipts = str(tmp_path / "receipts")
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=bomb, receipts_dir=receipts,
                     authority_keyring=keys["keyring"])
    assert receipt["status"] == "GOVERNANCE_DENIED"
    assert "EXECUTING" not in receipt["states"]
    assert receipt["states"][-1] == "GOVERNANCE_DENIED"


def test_missing_verification_material_fail_closed(keys, verdicts_dir):
    decision = s1_decision(keys, "run-s2-03-mat")

    # (a) verdict file carries no embedded signed decision (legacy shape).
    legacy = {
        "decision_id": "run-s2-03-mat", "verdict": "ALLOW",
        "request_id": "run-s2-03-mat", "operation": "gmail.search",
        "scope": {"mutation_level": "OUTWARD-READ"},
        "issued_by": "operator-fixture", "issued_at": decision["decided_at"],
    }
    legacy["decision_hash"] = sha(
        {k: v for k, v in legacy.items() if k != "decision_hash"})
    with open(os.path.join(verdicts_dir, "run-s2-03-mat.json"), "w") as fh:
        json.dump(legacy, fh)
    req = request_with_ref("run-s2-03-mat", {
        "decision_id": "run-s2-03-mat", "decision_hash": legacy["decision_hash"],
        "authority_id": AUTHORITY, "key_fingerprint": keys["fp"],
        "scope": legacy["scope"], "decision": {}})
    _v, _o, failure = consume_verdict(
        req, verdicts_dir, authority_keyring=keys["keyring"])
    assert failure is not None and failure.startswith("V8:")

    # (b) decision present but signature stripped.
    nosig = copy.deepcopy(decision)
    del nosig["signature"]
    body = write_projection(verdicts_dir, nosig, "run-s2-03-mat", keys["fp"])
    req = request_with_ref("run-s2-03-mat", body)
    _v, _o, failure = consume_verdict(
        req, verdicts_dir, authority_keyring=keys["keyring"])
    assert failure is not None and "MISSING_SIGNATURE" in failure

    # (c) empty keyring: nothing to verify against -> fail closed.
    body = write_projection(verdicts_dir, decision, "run-s2-03-mat", keys["fp"])
    req = request_with_ref("run-s2-03-mat", body)
    _v, _o, failure = consume_verdict(
        req, verdicts_dir, authority_keyring={})
    assert failure is not None and "NO_PINNED_KEYS" in failure


def test_policy_binding(keys, verdicts_dir):
    decision = s1_decision(keys, "run-s2-03-pol")
    body = write_projection(verdicts_dir, decision, "run-s2-03-pol", keys["fp"])
    req = request_with_ref("run-s2-03-pol", body)

    _v, _o, ok_failure = consume_verdict(
        req, verdicts_dir, authority_keyring=keys["keyring"],
        expected_policy_id=decision["policy_id"])
    assert ok_failure is None, ok_failure

    _v, _o, bad_failure = consume_verdict(
        req, verdicts_dir, authority_keyring=keys["keyring"],
        expected_policy_id="pol-someone-else")
    assert bad_failure is not None and "POLICY_MISMATCH" in bad_failure


def test_presence_is_not_verification(keys, verdicts_dir):
    # Every presence signal is set -- reference, hash, signature field --
    # but the signature is garbage.  Must still be GOVERNANCE_DENIED via V8.
    decision = s1_decision(keys, "run-s2-03-pres")
    forged = copy.deepcopy(decision)
    forged["signature"] = "ab" * 64
    body = write_projection(verdicts_dir, forged, "run-s2-03-pres", keys["fp"])
    req = request_with_ref("run-s2-03-pres", body)
    assert req.governance_context is not None
    assert req.governance_context.signature  # present...
    _v, _o, failure = consume_verdict(
        req, verdicts_dir, authority_keyring=keys["keyring"])
    assert failure is not None and failure.startswith("V8:")  # ...not verified
