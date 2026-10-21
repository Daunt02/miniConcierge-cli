"""
SentinelSuperstructureEngine: Unified SENTINEL Superstructure Pipeline Manager.

Combines:
- Micro-Temporal Governance (FLRT)
- Epistemic and Causal Boundaries (miniConcierge)
- Deterministic Validation and Intelligence (miniSLM)
- Cryptographic Replay and Auditability (Vault & Replay)
"""

from typing import Dict, Any, List, Optional
import json
import time

from .micro_temporal import (
    MicroMacroSealer,
    HDCTrajectoryAuditor,
    DeterministicKairosTrigger,
    EmissionStateFreezer,
    EDFTScorer,
    TLCInvariantChecker,
)
from .epistemic_causal import (
    BoundaryIsolationEnforcer,
    S0ContractEnforcer,
    PortalHandleActuator,
    IdempotencyRollbackManager,
    DualControlGate,
    HardBudgetMonitor,
    BoundaryType,
    GovernanceCeiling,
)
from .validation import (
    MiniSLMVetoAuthority,
    SchemaBoundExtractor,
    SnapshotCitationAnchor,
    ArtifactLineageGraph,
)
from .vault_replay import (
    AppendOnlyVaultLedger,
    ReplayInvarianceProver,
    CannedReplayEngine,
)


class SentinelSuperstructureEngine:
    def __init__(self, vault_path: str = "sentinel_vault_ledger.jsonl"):
        # Pillar I
        self.sealer = MicroMacroSealer()
        self.hdc_auditor = HDCTrajectoryAuditor()
        self.kairos_trigger = DeterministicKairosTrigger()
        self.edft_scorer = EDFTScorer()
        self.tlc_checker = TLCInvariantChecker()

        # Pillar II
        self.portal_actuator = PortalHandleActuator()
        self.boundary_enforcer = BoundaryIsolationEnforcer()
        self.idempotency_mgr = IdempotencyRollbackManager()
        self.dual_control_gate = DualControlGate()

        # Pillar III
        self.slm_veto = MiniSLMVetoAuthority()
        self.schema_extractor = SchemaBoundExtractor()
        self.citation_anchor = SnapshotCitationAnchor()
        self.lineage_graph = ArtifactLineageGraph()

        # Pillar IV
        self.vault_ledger = AppendOnlyVaultLedger(ledger_file_path=vault_path)
        self.replay_prover = ReplayInvarianceProver()
        self.canned_replay = CannedReplayEngine()

    def process_governed_action(
        self,
        portal_handle: str,
        action_type: str,
        payload: Dict[str, Any],
        frame_hashes: Optional[List[str]] = None,
        hdc_vector: Optional[List[float]] = None,
        candidates: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        # 1. Portal Handle Actuation
        handle_config = self.portal_actuator.parse_handle(portal_handle)
        active_boundary = handle_config["boundary"]
        active_ceiling = handle_config["max_ceiling"]

        # 2. Epistemic/Causal Isolation Check
        isolation_res = self.boundary_enforcer.validate_action(action_type, active_boundary)
        if not isolation_res["allowed"]:
            return {
                "success": False,
                "gate": "C3_EPISTEMIC",
                "reason": isolation_res["reason"]
            }

        # 3. Idempotency & Dual Control (if applicable)
        if active_boundary == BoundaryType.TOOLS_ALLOWED:
            idem_res = self.idempotency_mgr.validate_effect(action_type, payload)
            if not idem_res["valid"]:
                return {"success": False, "gate": "C3_CAUSAL", "reason": idem_res["reason"]}

            if action_type == "TRANSACT":
                tx_id = payload.get("transaction_id", "default_tx")
                gate_res = self.dual_control_gate.evaluate_gate(tx_id, action_type)
                if not gate_res["passed"]:
                    return {"success": False, "gate": "C3_DUAL_CONTROL", "reason": gate_res["reason"]}

        # 4. HDC Drift & Kairos Evaluation
        hdc_res = None
        if hdc_vector:
            hdc_res = self.hdc_auditor.audit_frame(hdc_vector)

        kairos_res = self.kairos_trigger.evaluate_kairos(
            delta_t_ms=payload.get("delta_t_ms", 40.0),
            state_delta_magnitude=payload.get("state_delta_magnitude", 0.8)
        )

        # 5. miniSLM candidate veto/ranking if candidates provided
        slm_res = None
        if candidates:
            slm_res = self.slm_veto.evaluate_candidates(candidates, context=payload)

        # 6. Freeze Emission State
        emission_state = EmissionStateFreezer.freeze(
            event_ts=time.time(),
            kairos_score=kairos_res["kairos_score"],
            vector_snapshot_id=payload.get("snapshot_id", "snap_001"),
            frame_hash=frame_hashes[-1] if frame_hashes else "frame_001"
        )

        # 7. Check Invariants
        receipt = {
            "portal_handle": portal_handle,
            "action_type": action_type,
            "kairos_score": kairos_res["kairos_score"],
            "delta_t_ms": payload.get("delta_t_ms", 40.0),
            "is_emitted": True,
            "vector_snapshot_id": emission_state.vector_snapshot_id
        }
        inv_res = self.tlc_checker.validate_invariants(receipt)
        if not inv_res["is_valid"]:
            return {
                "success": False,
                "gate": "C1_INVARIANTS",
                "reason": f"TLC Invariant Failure: {inv_res['violations']}"
            }

        # 8. Cryptographic Micro-to-Macro Sealing
        # Canonical JSON (sorted keys, compact separators) so the sealed_hash
        # is reproducible across processes and verifiable by third parties.
        payload_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode('utf-8')
        seal_res = self.sealer.seal_micro_to_macro(frame_hashes or ["f0"], payload_bytes)

        # 9. Vault Record Append
        vault_entry = self.vault_ledger.append_receipt({
            "portal": portal_handle,
            "action": action_type,
            "seal": seal_res,
            "emission": emission_state.to_dict(),
            "invariants": inv_res
        })

        return {
            "success": True,
            "gate": active_ceiling.value,
            "sealed_hash": seal_res["sealed_hash"],
            "vault_record_hash": vault_entry["record_hash"],
            "emission_state": emission_state.to_dict(),
            "kairos": kairos_res,
            "hdc": hdc_res,
            "slm_veto": slm_res
        }
