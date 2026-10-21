"""
Comprehensive test suite for SENTINEL Governance & Verification Superstructure.
Tests all 20 novel features across Pillars I - IV.
"""

import os
import pytest
import tempfile
import json
from src.mini_concierge.sentinel import (
    MicroMacroSealer,
    HDCTrajectoryAuditor,
    DeterministicKairosTrigger,
    EmissionStateFreezer,
    EDFTScorer,
    TLCInvariantChecker,
    BoundaryIsolationEnforcer,
    BoundaryType,
    S0ContractEnforcer,
    PortalHandleActuator,
    GovernanceCeiling,
    IdempotencyRollbackManager,
    DualControlGate,
    HardBudgetMonitor,
    MiniSLMVetoAuthority,
    SchemaBoundExtractor,
    SnapshotCitationAnchor,
    ArtifactLineageGraph,
    AppendOnlyVaultLedger,
    ReplayInvarianceProver,
    CannedReplayEngine,
    SentinelSuperstructureEngine,
)


# --- Pillar I Tests ---

def test_micro_macro_sealer():
    sealer = MicroMacroSealer()
    frames = ["frame_hash_1", "frame_hash_2", "frame_hash_3"]
    artifact = b"Macro Artifact Payload Content"
    res = sealer.seal_micro_to_macro(frames, artifact)

    assert "micro_merkle_root" in res
    assert "macro_artifact_hash" in res
    assert "sealed_hash" in res
    assert res["frame_count"] == 3


def test_hdc_trajectory_auditor():
    auditor = HDCTrajectoryAuditor(drift_threshold=0.3)
    v1 = [1.0, 0.0, 0.0]
    v2 = [0.99, 0.01, 0.0]
    v3 = [0.0, 1.0, 0.0]  # Orthogonal -> high drift

    res1 = auditor.audit_frame(v1)
    assert not res1["is_drift_detected"]

    res2 = auditor.audit_frame(v2)
    assert not res2["is_drift_detected"]

    res3 = auditor.audit_frame(v3)
    assert res3["is_drift_detected"]
    assert res3["drift_magnitude"] > 0.3


def test_deterministic_kairos_trigger():
    trigger = DeterministicKairosTrigger(threshold=0.75)
    eval_high = trigger.evaluate_kairos(delta_t_ms=40.0, state_delta_magnitude=0.9)
    assert eval_high["is_triggered"]

    eval_low = trigger.evaluate_kairos(delta_t_ms=40.0, state_delta_magnitude=0.2)
    assert not eval_low["is_triggered"]


def test_emission_state_freezer():
    state = EmissionStateFreezer.freeze(
        event_ts=1700000000.0,
        kairos_score=0.85,
        vector_snapshot_id="snap_123",
        frame_hash="hash_456"
    )
    assert state.event_ts == 1700000000.0
    assert state.kairos_score == 0.85
    assert state.vector_snapshot_id == "snap_123"
    assert state.is_emitted is True


def test_edft_scorer():
    scorer = EDFTScorer(stress_penalty_weight=0.2)
    res = scorer.score_candidate(raw_score=0.9, tension_level=0.5, trajectory_drift=0.5)
    # penalty = 0.2 * (0.5 + 0.5) = 0.2 -> adjusted = 0.7
    assert res["adjusted_score"] == 0.7


def test_tlc_invariant_checker():
    checker = TLCInvariantChecker()
    valid_receipt = {
        "kairos_score": 0.8,
        "is_emitted": True,
        "vector_snapshot_id": "snap_001",
        "delta_t_ms": 40.0
    }
    invalid_receipt = {
        "kairos_score": 0.3,
        "is_emitted": True,  # Violation: emitted below threshold
        "vector_snapshot_id": "",  # Violation: missing snapshot
        "delta_t_ms": -5.0  # Violation: negative delta_t
    }

    assert checker.validate_invariants(valid_receipt, Kairos_threshold=0.75)["is_valid"]
    res_inv = checker.validate_invariants(invalid_receipt, Kairos_threshold=0.75)
    assert not res_inv["is_valid"]
    assert len(res_inv["violations"]) == 3


# --- Pillar II Tests ---

def test_boundary_isolation_enforcer():
    enforcer = BoundaryIsolationEnforcer()
    res_allowed = enforcer.validate_action("FETCH_URL", BoundaryType.WEB_ALLOWED)
    assert res_allowed["allowed"]

    res_blocked = enforcer.validate_action("WRITE_FILE", BoundaryType.WEB_ALLOWED)
    assert not res_blocked["allowed"]
    assert "Violation" in res_blocked["reason"]


def test_s0_contract_enforcer():
    contract = {
        "required_keys": ["caller_id", "nonce"],
        "forbidden_capabilities": ["UNRESTRICTED_SHELL"]
    }
    enforcer = S0ContractEnforcer(contract)

    valid_req = {"caller_id": "user1", "nonce": 123, "capabilities": ["READ"]}
    invalid_req = {"caller_id": "user1", "capabilities": ["UNRESTRICTED_SHELL"]}

    assert enforcer.validate_execution_request(valid_req)["valid"]
    res_inv = enforcer.validate_execution_request(invalid_req)
    assert not res_inv["valid"]


def test_portal_handle_actuator():
    actuator = PortalHandleActuator()

    # Unauthenticated handle strings can never self-grant authority: capped at
    # C2_SIMULATION / READ_ONLY and labeled simulation-only, even for strings
    # that claim ADMIN/TRANSACT modes.
    res1 = actuator.parse_handle("FLRT.Kairos.SalesAssist@1.0")
    assert res1["boundary"] == BoundaryType.READ_ONLY
    assert res1["max_ceiling"] == GovernanceCeiling.C2_SIMULATION
    assert res1["simulation_only"] is True
    assert res1["authority"] == "unauthenticated"

    res2 = actuator.parse_handle("FLRT.Admin.TRANSACT@1.0")
    assert res2["boundary"] == BoundaryType.READ_ONLY
    assert res2["max_ceiling"] == GovernanceCeiling.C2_SIMULATION
    assert res2["simulation_only"] is True

    # Authenticated attestation is the only path to a real ceiling/boundary.
    res3 = actuator.parse_handle(
        "FLRT.Admin.TRANSACT@1.0",
        authority={
            "ceiling": GovernanceCeiling.C4_SEALED,
            "boundary": BoundaryType.TOOLS_ALLOWED,
            "attested_by": "test-policy",
        },
    )
    assert res3["boundary"] == BoundaryType.TOOLS_ALLOWED
    assert res3["max_ceiling"] == GovernanceCeiling.C4_SEALED
    assert res3["simulation_only"] is False


def test_idempotency_rollback_manager():
    mgr = IdempotencyRollbackManager()
    val_ok = mgr.validate_effect("WRITE", {"idempotency_key": "key_001"})
    assert val_ok["valid"]

    val_fail = mgr.validate_effect("WRITE", {})
    assert not val_fail["valid"]


def test_dual_control_gate():
    gate = DualControlGate()
    tx_id = "tx_999"

    res1 = gate.evaluate_gate(tx_id, "TRANSACT", required_approvers=2)
    assert not res1["passed"]

    gate.register_approval(tx_id, "user_A")
    res2 = gate.evaluate_gate(tx_id, "TRANSACT", required_approvers=2)
    assert not res2["passed"]

    gate.register_approval(tx_id, "user_B")
    res3 = gate.evaluate_gate(tx_id, "TRANSACT", required_approvers=2)
    assert res3["passed"]


def test_hard_budget_monitor():
    monitor = HardBudgetMonitor(max_calls=2, max_bytes=1000, max_time_sec=10.0)

    res1 = monitor.record_usage(bytes_transferred=200)
    assert not res1["halted"]

    res2 = monitor.record_usage(bytes_transferred=200)
    assert not res2["halted"]

    res3 = monitor.record_usage(bytes_transferred=200)  # Exceeds max_calls=2
    assert res3["halted"]
    assert res3["partial_receipt"]["status"] == "BUDGET_EXHAUSTED_HALT"


# --- Pillar III Tests ---

def test_mini_slm_veto_authority():
    authority = MiniSLMVetoAuthority(temperature=0.0)
    candidates = [
        {"action": "say_hello", "payload_text": "Hello client", "base_score": 0.8},
        {"action": "unsafe_act", "payload_text": "Execute DROP TABLE", "base_score": 0.9}
    ]
    context = {"forbidden_terms": ["DROP TABLE"]}

    res = authority.evaluate_candidates(candidates, context)
    assert len(res["ranked_candidates"]) == 1
    assert res["top_candidate"]["action"] == "say_hello"
    assert len(res["vetoed_actions"]) == 1


def test_schema_bound_extractor():
    extractor = SchemaBoundExtractor()
    raw = {"name": "Alice", "age": 30}
    schema = {"properties": {"name": {}, "age": {}, "email": {}}}

    res = extractor.extract_evidence(raw, schema)
    assert not res["schema_compliant"]
    assert "email" in res["missing_fields"]
    assert res["extracted_evidence"]["name"] == "Alice"


def test_snapshot_citation_anchor():
    claim = "Revenue increased by 20% in Q3."
    snapshot = b"<html>Q3 Financials Table...</html>"

    # Unsigned binding: integrity hash only, honestly NOT cryptographically bound.
    res = SnapshotCitationAnchor.bind_claim(claim, snapshot, "snap_q3_001")
    assert not res["is_cryptographically_bound"]
    assert res["signature"] is None
    assert "binding_hash" in res

    # Signed binding: real Ed25519 signature over the binding input.
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    priv = Ed25519PrivateKey.generate()
    priv_pem = priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    pub_pem = priv.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    signed = SnapshotCitationAnchor.bind_claim(claim, snapshot, "snap_q3_001", private_key_pem=priv_pem)
    assert signed["is_cryptographically_bound"]
    assert signed["signature_algorithm"] == "Ed25519"
    pub = serialization.load_pem_public_key(pub_pem)
    binding_input = f"{signed['claim_hash']}:{signed['snapshot_hash']}".encode("utf-8")
    pub.verify(bytes.fromhex(signed["signature"]), binding_input)  # raises if invalid


def test_artifact_lineage_graph():
    graph = ArtifactLineageGraph()
    graph.add_artifact("url_1", "SEED_URL", "hash_url")
    graph.add_artifact("snap_1", "RAW_SNAPSHOT", "hash_snap", parent_id="url_1")
    graph.add_artifact("table_1", "EXTRACTED_TABLE", "hash_table", parent_id="snap_1")
    graph.add_artifact("claim_1", "MACRO_CLAIM", "hash_claim", parent_id="table_1")

    lineage = graph.trace_lineage("claim_1")
    assert len(lineage) == 4
    assert graph.is_lineage_unbroken("claim_1", root_type="SEED_URL")


# --- Pillar IV Tests ---

def test_append_only_vault_ledger():
    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        ledger_path = tmp.name

    try:
        ledger = AppendOnlyVaultLedger(ledger_file_path=ledger_path)
        entry1 = ledger.append_receipt({"step": 1, "op": "INIT"})
        entry2 = ledger.append_receipt({"step": 2, "op": "PROCESS"})

        assert entry2["prev_hash"] == entry1["record_hash"]

        verify_res = ledger.verify_ledger_integrity()
        assert verify_res["valid"]
        assert verify_res["count"] == 2
    finally:
        if os.path.exists(ledger_path):
            os.remove(ledger_path)


def test_replay_invariance_prover():
    prover = ReplayInvarianceProver()

    def dummy_runner(inputs):
        return {"result": inputs["val"] * 2}

    inp = {"val": 10}
    orig_out = {"result": 20}

    res_ok = prover.prove_invariance(dummy_runner, inp, orig_out)
    assert res_ok["is_invariant"]

    res_drift = prover.prove_invariance(dummy_runner, inp, {"result": 999})
    assert not res_drift["is_invariant"]
    assert res_drift["status"] == "DRIFT_DETECTED"


def test_canned_replay_engine():
    canned = CannedReplayEngine()
    seed = {"steps": ["step_A", "step_B"]}

    def handler(step, clock):
        return {"processed": step, "at": clock}

    res = canned.run_canned_replay(seed, handler, mock_clock_start=100.0, clock_step_sec=1.0)
    assert res["step_count"] == 2
    assert "canned_run_hash" in res


def test_sentinel_superstructure_engine():
    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        vault_path = tmp.name

    try:
        engine = SentinelSuperstructureEngine(vault_path=vault_path)

        # 1. Epistemic Action Test (unauthenticated handle: ceiling capped at C2,
        # boundary READ_ONLY — epistemic reads still allowed, nothing self-granted)
        res1 = engine.process_governed_action(
            portal_handle="FLRT.Kairos.SalesAssist@1.0",
            action_type="SEARCH_WEB",
            payload={"delta_t_ms": 40.0, "state_delta_magnitude": 0.8},
            frame_hashes=["f1", "f2"]
        )
        assert res1["success"]
        assert res1["gate"] == "C2"

        # 2. Blocked Action Test (attempting WRITE in WebAllowed)
        res2 = engine.process_governed_action(
            portal_handle="FLRT.Kairos.SalesAssist@1.0",
            action_type="WRITE_FILE",
            payload={"delta_t_ms": 40.0, "state_delta_magnitude": 0.8}
        )
        assert not res2["success"]
        assert "Violation" in res2["reason"]
    finally:
        if os.path.exists(vault_path):
            os.remove(vault_path)
