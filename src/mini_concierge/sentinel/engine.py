"""
SentinelSuperstructureEngine: Unified SENTINEL Superstructure Pipeline Manager.

Combines:
- Micro-Temporal Governance (FLRT)
- Epistemic and Causal Boundaries (miniConcierge)
- Deterministic Validation and Intelligence (miniSLM)
- Cryptographic Replay and Auditability (Vault & Replay)
"""

import time
from typing import Any, Dict, List, Optional

from .micro_temporal import (
    DeterministicKairosTrigger,
    EDFTScorer,
    EmissionStateFreezer,
    HDCTrajectoryAuditor,
    MicroMacroSealer,
    TLCInvariantChecker,
)
from .epistemic_causal import (
    PortalHandleActuator,
    IdempotencyRollbackManager,
    DualControlGate,
    BoundaryIsolationEnforcer,
    BoundaryType,
    GovernanceCeiling,
    EffectKind,
    classify_effect,
    DUAL_CONTROL_EFFECTS,
    EFFECT_MIN_CEILING,
    ceiling_permits,
    GATE_SENTINEL_C3_EPISTEMIC,
    GATE_SENTINEL_C3_CAUSAL,
    GATE_SENTINEL_C3_DUAL_CONTROL,
    GATE_SENTINEL_C1_INVARIANTS,
    GATE_SENTINEL_SLM_VETO,
    GATE_SENTINEL_EFFECT_UNKNOWN,
    GATE_SENTINEL_CEILING,
    CEILING_NS,
)
from .validation import (
    ArtifactLineageGraph,
    MiniSLMVetoAuthority,
    SchemaBoundExtractor,
    SnapshotCitationAnchor,
)
from .vault_replay import (
    AppendOnlyVaultLedger,
    CannedReplayEngine,
    ReplayInvarianceProver,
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
        candidates: Optional[List[Dict[str, Any]]] = None,
        authorization: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        # 1. Authority resolution (SGI-002). Portal handles are labels, not
        # authority: ceilings/boundaries come only from a verified
        # authorization artifact (miniGovern-issued; shape-checked here).
        # Without one, the run is SIMULATION-labeled and non-binding:
        # ReadOnly boundary, C2 ceiling, causal effects denied.
        authority = PortalHandleActuator.resolve_authority(authorization)
        if authority is not None:
            active_boundary = authority["boundary"]
            active_ceiling = authority["max_ceiling"]
            assurance = authority["assurance"]
            binding = True
        else:
            handle_config = self.portal_actuator.parse_handle(portal_handle)
            active_boundary = handle_config["boundary"]
            active_ceiling = handle_config["max_ceiling"]
            assurance = handle_config["assurance"]
            binding = False

        effect = classify_effect(action_type)
        if effect is None:
            return {"success": False, "gate": GATE_SENTINEL_EFFECT_UNKNOWN,
                    "assurance": assurance, "binding": binding,
                    "reason": f"Unknown effect '{action_type}': not in closed effect vocabulary; denied."}

        # 2. Epistemic/Causal Isolation Check
        isolation_res = self.boundary_enforcer.validate_action(action_type, active_boundary)
        if not isolation_res["allowed"]:
            return {
                "success": False,
                "gate": GATE_SENTINEL_C3_EPISTEMIC,
                "assurance": assurance,
                "binding": binding,
                "effect": effect.value,
                "reason": isolation_res["reason"]
            }

        # 2b. Ceiling enforcement (SGI-002 landing fix IV-SGI2-1). The
        # ceiling is a binding cap, not a success label: deny when the
        # classified effect requires a higher ceiling than the active one
        # (e.g. C0/C2 ceiling + ToolsAllowed + TRANSACT_FUNDS). Runs after
        # the boundary check so simulation-path denials keep their labels.
        if not ceiling_permits(active_ceiling, effect):
            return {"success": False, "gate": GATE_SENTINEL_CEILING,
                    "assurance": assurance, "binding": binding,
                    "effect": effect.value,
                    "reason": (f"Ceiling {CEILING_NS[active_ceiling]} below minimum "
                               f"{CEILING_NS[EFFECT_MIN_CEILING[effect]]} required for "
                               f"effect {effect.value} ('{action_type}'); denied.")}

        # 3. Idempotency & Dual Control — keyed on EffectKind (SGI-002), so
        # TRANSACT_FUNDS cannot skip either safeguard. Applies to every
        # causal effect that passed the boundary, not only ToolsAllowed.
        idem_res = self.idempotency_mgr.validate_effect(action_type, payload)
        if not idem_res["valid"]:
            return {"success": False, "gate": GATE_SENTINEL_C3_CAUSAL,
                    "assurance": assurance, "binding": binding,
                    "effect": effect.value, "reason": idem_res["reason"]}

        if effect in DUAL_CONTROL_EFFECTS:
            tx_id = payload.get("transaction_id", "default_tx")
            gate_res = self.dual_control_gate.evaluate_gate(tx_id, action_type)
            if not gate_res["passed"]:
                return {"success": False, "gate": GATE_SENTINEL_C3_DUAL_CONTROL,
                        "assurance": assurance, "binding": binding,
                        "effect": effect.value, "reason": gate_res["reason"]}

        # 4. HDC Drift & Kairos Evaluation
        hdc_res = None
        if hdc_vector:
            hdc_res = self.hdc_auditor.audit_frame(hdc_vector)

        kairos_res = self.kairos_trigger.evaluate_kairos(
            delta_t_ms=payload.get("delta_t_ms", 40.0),
            state_delta_magnitude=payload.get("state_delta_magnitude", 0.8)
        )

        # 5. miniSLM candidate veto/ranking if candidates provided.
        # SGI-002: the veto BINDS. Previously slm_res was computed and
        # returned as inert data while gating ignored it. Now: if the
        # attempted action_type is among the vetoed actions, the run is
        # denied at the veto gate. Assurance: EXPERIMENTAL (deterministic
        # rule filter, not a model judgment) — see validation.py label.
        slm_res = None
        if candidates:
            slm_res = self.slm_veto.evaluate_candidates(candidates, context=payload)
            vetoed_names = {v.get("action") for v in slm_res.get("vetoed_actions", [])}
            # SGI-002 landing fix IV-SGI2-2: the veto keys on EffectKind
            # like every other gate. Vetoed candidate names are classified
            # (case-normalized fallback) so alias/case variants of a vetoed
            # kind cannot evade (TRANSACT vetoed => TRANSACT_FUNDS denied).
            # Exact-name matching is retained as a subset.
            vetoed_kinds = set()
            for _name in vetoed_names:
                _kind = classify_effect(_name)
                if _kind is None and isinstance(_name, str):
                    _kind = classify_effect(_name.strip().upper())
                if _kind is not None:
                    vetoed_kinds.add(_kind)
            if action_type in vetoed_names or effect in vetoed_kinds:
                return {"success": False, "gate": GATE_SENTINEL_SLM_VETO,
                        "assurance": assurance, "binding": binding,
                        "effect": effect.value,
                        "reason": f"Action '{action_type}' vetoed by SLM veto authority (EXPERIMENTAL deterministic filter).",
                        "slm_veto": slm_res}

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
                "gate": GATE_SENTINEL_C1_INVARIANTS,
                "assurance": assurance,
                "binding": binding,
                "effect": effect.value,
                "reason": f"TLC Invariant Failure: {inv_res['violations']}"
            }

        # 8. Cryptographic Micro-to-Macro Sealing
        payload_bytes = str(payload).encode('utf-8')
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
            "gate": CEILING_NS[active_ceiling],
            "assurance": assurance,
            "binding": binding,
            "effect": effect.value,
            # SGI-002 digest honesty: unkeyed SHA-256 seal digest, not a signature.
            "seal_digest": seal_res["seal_digest"],
            "vault_record_hash": vault_entry["record_hash"],
            "emission_state": emission_state.to_dict(),
            "kairos": kairos_res,
            "hdc": hdc_res,
            "slm_veto": slm_res
        }
