"""
Comprehensive test suite for SENTINEL Governance & Verification Superstructure.
Tests all 20 novel features across Pillars I - IV.
"""

import os
import tempfile

from src.mini_concierge.sentinel import (
    AppendOnlyVaultLedger,
    ArtifactLineageGraph,
    BoundaryIsolationEnforcer,
    BoundaryType,
    CannedReplayEngine,
    DeterministicKairosTrigger,
    DualControlGate,
    EDFTScorer,
    EmissionStateFreezer,
    GovernanceCeiling,
    HardBudgetMonitor,
    HDCTrajectoryAuditor,
    IdempotencyRollbackManager,
    MicroMacroSealer,
    MiniSLMVetoAuthority,
    PortalHandleActuator,
    ReplayInvarianceProver,
    S0ContractEnforcer,
    SchemaBoundExtractor,
    SentinelSuperstructureEngine,
    SnapshotCitationAnchor,
    TLCInvariantChecker,
)

# --- Pillar I Tests ---

def test_micro_macro_sealer():
    sealer = MicroMacroSealer()
    frames = ["frame_hash_1", "frame_hash_2", "frame_hash_3"]
    artifact = b"Macro Artifact Payload Content"
    res = sealer.seal_micro_to_macro(frames, artifact)

    assert "micro_merkle_root" in res
    assert "macro_artifact_hash" in res
    assert "seal_digest" in res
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
    # SGI-002: portal handles are intake labels, NOT authority. No handle
    # string — including ones carrying authority-shaped substrings — may
    # derive a ceiling or boundary. parse_handle returns a
    # simulation-labeled, non-binding configuration for every handle.
    actuator = PortalHandleActuator()
    for handle in (
        "FLRT.Kairos.SalesAssist@1.0",
        "FLRT.Admin.TRANSACT@1.0",
        "FLRT.EXEC.TRANSACT_FUNDS@9.9",
        "ADMIN.TOOLS_ALLOWED.C4_SEALED@1.0",
    ):
        res = actuator.parse_handle(handle)
        assert res["boundary"] == BoundaryType.READ_ONLY
        assert res["max_ceiling"] == GovernanceCeiling.C2_SIMULATION
        assert res["binding"] is False
        assert res["assurance"] == "SIMULATION"

    # Authority derives only from a shape-validated authorization artifact.
    auth = PortalHandleActuator.resolve_authority({
        "authorization_ref": "miniGovern-issuance-001",
        "max_ceiling": "C3",
        "boundary": "WebAllowed",
    })
    assert auth is not None
    assert auth["max_ceiling"] == GovernanceCeiling.C3_EPISTEMIC
    assert auth["boundary"] == BoundaryType.WEB_ALLOWED
    assert auth["binding"] is True
    assert auth["assurance"] == "SHAPE-VALIDATED-ARTIFACT"

    # Missing issuance reference or out-of-enum values are not authority.
    assert PortalHandleActuator.resolve_authority({
        "max_ceiling": "C3", "boundary": "WebAllowed",
    }) is None
    assert PortalHandleActuator.resolve_authority({
        "authorization_ref": "miniGovern-issuance-001",
        "max_ceiling": "C9", "boundary": "WebAllowed",
    }) is None
    assert PortalHandleActuator.resolve_authority(None) is None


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
    res = SnapshotCitationAnchor.bind_claim(claim, snapshot, "snap_q3_001")

    assert res["digest_bound"]
    assert "citation_digest" in res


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

        # 1. Simulation leg (SGI-002): no authorization artifact, so the
        # run is SIMULATION-labeled and non-binding. A READ effect still
        # succeeds, gated at the C2 simulation ceiling.
        res1 = engine.process_governed_action(
            portal_handle="FLRT.Kairos.SalesAssist@1.0",
            action_type="SEARCH_WEB",
            payload={"delta_t_ms": 40.0, "state_delta_magnitude": 0.8},
            frame_hashes=["f1", "f2"]
        )
        assert res1["success"]
        assert res1["gate"] == "sentinel-ceiling/C2-simulation"
        assert res1["binding"] is False
        assert res1["assurance"] == "SIMULATION"
        assert "seal_digest" in res1

        # 2. Blocked Action Test: WRITE is a causal effect, denied in the
        # ReadOnly simulation boundary.
        res2 = engine.process_governed_action(
            portal_handle="FLRT.Kairos.SalesAssist@1.0",
            action_type="WRITE_FILE",
            payload={"delta_t_ms": 40.0, "state_delta_magnitude": 0.8}
        )
        assert not res2["success"]
        assert "Violation" in res2["reason"]
        assert res2["gate"] == "sentinel-gate/C3-epistemic"

        # 3. Authorized leg: a shape-validated authorization artifact
        # (C3 / WebAllowed) makes the READ binding at the C3 epistemic
        # ceiling; WRITE remains denied in the WebAllowed boundary.
        authorization = {
            "authorization_ref": "miniGovern-issuance-001",
            "max_ceiling": "C3",
            "boundary": "WebAllowed",
        }
        res3 = engine.process_governed_action(
            portal_handle="FLRT.Kairos.SalesAssist@1.0",
            action_type="SEARCH_WEB",
            payload={"delta_t_ms": 40.0, "state_delta_magnitude": 0.8},
            frame_hashes=["f1", "f2"],
            authorization=authorization,
        )
        assert res3["success"]
        assert res3["gate"] == "sentinel-ceiling/C3-epistemic"
        assert res3["binding"] is True
        assert res3["assurance"] == "SHAPE-VALIDATED-ARTIFACT"

        res4 = engine.process_governed_action(
            portal_handle="FLRT.Kairos.SalesAssist@1.0",
            action_type="WRITE_FILE",
            payload={"delta_t_ms": 40.0, "state_delta_magnitude": 0.8},
            authorization=authorization,
        )
        assert not res4["success"]
        assert "Violation" in res4["reason"]
        assert res4["gate"] == "sentinel-gate/C3-epistemic"
    finally:
        if os.path.exists(vault_path):
            os.remove(vault_path)
