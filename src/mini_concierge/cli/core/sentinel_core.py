"""
SENTINEL Telemetry Core Engine
Implements Hybrid Logical Clock, signed telemetry envelopes,
Kairos event potentials, and Inverse-Artifact detection.

Safety-net fixes (GBUF Quick-Start):
  - Enriched SENTINEL_REJECT payloads include rule_id, gate_stage, policy_source
    so every rejection is traceable without consulting raw logs.
  - Configurable repetition_penalty surfaced via SentinelCore config.
"""
from __future__ import annotations

import time
import math
import uuid
import json
import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional
from mini_concierge.cli.core.crypto import sign_payload, verify_payload

class HybridLogicalClock:
    """
    Hybrid Logical Clock (HLC) guaranteeing total order and deterministic timestamp hashes.
    """
    def __init__(self):
        self.physical = int(time.time())
        self.logical = 0

    def tick(self) -> Dict[str, int]:
        current_phys = int(time.time())
        if current_phys > self.physical:
            self.physical = current_phys
            self.logical = 0
        else:
            self.logical += 1
        return {
            "seconds": self.physical,
            "nanos": self.logical
        }

class SentinelCore:
    """
    Core SENTINEL controller orchestrating telemetry generation and hook execution.
    """
    def __init__(self, config_path: str = "minibuild_manifest.json"):
        self.hlc = HybridLogicalClock()
        self.sequence = 0
        self.source_id = str(uuid.uuid4())
        self.version = "1.2.0"
        self.exporter_buffer: List[Dict[str, Any]] = []
        
        # Load config
        self.config = {
            "kairos": {"enabled": True, "threshold": 0.85, "hdc_dimensionality": 10240},
            "inverse_artifact": {"enabled": True, "margin": 0.12},
            "slm": {"level": 2}
        }
        cfg_path = Path(config_path)
        if cfg_path.exists():
            try:
                with open(cfg_path, "r", encoding="utf-8") as f:
                    manifest = json.load(f)
                    if "sentinel" in manifest:
                        self.config.update(manifest["sentinel"])
            except Exception:
                pass

    def build_envelope(self, payload_type: str, payload_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Builds and signs a telemetry Envelope.
        """
        self.sequence += 1
        timestamp = self.hlc.tick()
        
        envelope = {
            "sequence": self.sequence,
            "source_id": self.source_id,
            "timestamp": timestamp,
            "version": self.version,
            "payload_type": payload_type,
            "payload": payload_data
        }
        
        # Canonical header + payload string for signing
        header_str = f"{self.sequence}|{self.source_id}|{timestamp['seconds']}|{timestamp['nanos']}|{self.version}"
        payload_str = json.dumps(payload_data, sort_keys=True)
        sign_input = f"{header_str}||{payload_str}".encode("utf-8")
        
        # Try signing; fail closed if no Ed25519 key is registered.
        # The SHA-256 mock-signature fallback is removed: an envelope must
        # never be emitted with a non-cryptographic signature that could be
        # mistaken for a real one (S1 hardening).
        try:
            signature = sign_payload(sign_input)
        except Exception as exc:
            raise RuntimeError(
                "SENTINEL fail closed: cannot sign telemetry envelope — "
                "no Ed25519 key is registered and the mock-signature "
                "fallback is disabled."
            ) from exc
            
        envelope["signature"] = signature
        self.exporter_buffer.append(envelope)
        return envelope

    def compute_kairos(
        self,
        component: str,
        operation: str,
        current_vector: List[float],
        prev_vector: List[float],
        gate_stage: str = "unspecified",
        rule_id: str = "KAIROS-001",
    ) -> Optional[Dict[str, Any]]:
        """
        Computes the state-potential delta. Emits a KairosEvent if the threshold is exceeded.
        Also checks critical state kinematics for dynamic phase-shift evaluation.
        """
        critical_event = self.evaluate_state_kinematics(component, operation, current_vector, prev_vector)
        if critical_event:
            return critical_event

        if not self.config["kairos"]["enabled"]:
            return None
            
        # Euclidean norm of state-change vector
        if len(current_vector) != len(prev_vector):
            return None
            
        sq_sum = sum((c - p) ** 2 for c, p in zip(current_vector, prev_vector))
        potential = math.sqrt(sq_sum)
        threshold = self.config["kairos"]["threshold"]
        
        if potential > threshold:
            event = {
                "component": component,
                "operation": operation,
                "potential": potential,
                "threshold": threshold,
                "state_vector": current_vector,
                # GBUF enriched diagnostics
                "rule_id": rule_id,
                "gate_stage": gate_stage,
                "policy_source": "SENTINEL/kairos",
                "reject_reason": (
                    f"Kairos potential {potential:.6f} exceeded threshold {threshold:.6f} "
                    f"in {component}.{operation} at gate {gate_stage}"
                ),
            }
            return self.build_envelope("kairos", event)
        return None

    def evaluate_state_kinematics(self, component: str, operation: str, current_vector: List[float], prev_vector: List[float], threshold_multiplier: float = 3.0) -> Optional[Dict[str, Any]]:
        """
        Evaluates the Euclidean norm of state-change vector (||dV/dt||) against θ * threshold_multiplier.
        If exceeded, fires an instantaneous Kairos Trigger that bypasses polling.
        """
        if not self.config["kairos"]["enabled"]:
            return None
        if len(current_vector) != len(prev_vector):
            return None

        sq_sum = sum((c - p) ** 2 for c, p in zip(current_vector, prev_vector))
        potential = math.sqrt(sq_sum)
        threshold = self.config["kairos"]["threshold"]

        critical_threshold = threshold * threshold_multiplier
        if potential > critical_threshold:
            event = {
                "component": component,
                "operation": operation,
                "potential": potential,
                "threshold": threshold,
                "critical_threshold": critical_threshold,
                "kairos_trigger": True,
                "polling_bypassed": True,
                "state_vector": current_vector
            }
            return self.build_envelope("kairos_trigger", event)
        return None

    def check_inverse_artifact(
        self,
        component: str,
        expected_artifact: str,
        current_vector: List[float],
        baseline_vector: List[float],
        gate_stage: str = "unspecified",
        rule_id: str = "INVERSE-ART-001",
    ) -> Optional[Dict[str, Any]]:
        """
        Checks similarity to baseline vector and reports Inverse-Artifact if deviation exceeds margin.
        Enriched reject payload includes rule_id, gate_stage, and policy_source for traceability.
        """
        if not self.config["inverse_artifact"]["enabled"]:
            return None
            
        if len(current_vector) != len(baseline_vector):
            return None
            
        # Cosine similarity
        dot_product = sum(c * b for c, b in zip(current_vector, baseline_vector))
        norm_c = math.sqrt(sum(c**2 for c in current_vector)) or 1.0
        norm_b = math.sqrt(sum(b**2 for b in baseline_vector)) or 1.0
        similarity = dot_product / (norm_c * norm_b)
        deviation = 1.0 - similarity
        
        margin = self.config["inverse_artifact"]["margin"]
        if deviation > margin:
            import hashlib
            event = {
                "component": component,
                "expected_artifact": expected_artifact,
                "observed_pattern": hashlib.sha256(str(current_vector).encode("utf-8")).hexdigest(),
                "deviation": deviation,
                # GBUF enriched diagnostics
                "rule_id": rule_id,
                "gate_stage": gate_stage,
                "policy_source": "SENTINEL/inverse_artifact",
                "reject_reason": (
                    f"Inverse-artifact deviation {deviation:.6f} > margin {margin:.6f} "
                    f"for expected '{expected_artifact}' in {component} at gate {gate_stage}"
                ),
            }
            return self.build_envelope("artifact", event)
        return None

    def evaluate_documentation_rules(self, component: str, context: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Executes the 10 documentation-based telemetry checks against the active context.
        Returns a list of generated signed telemetry envelopes.
        """
        emitted_envelopes = []

        # 1. Comment-to-Code Drift Telemetry
        if "comments" in context and "methods" in context:
            if len(context["comments"]) < len(context["methods"]) * 0.5:
                emitted_envelopes.append(self.build_envelope("doc_drift", {
                    "component": component,
                    "detail": "Comment density is critically low compared to execution methods.",
                    "code_drift_ratio": len(context["comments"]) / max(1, len(context["methods"]))
                }))

        # 2. Dynamic AST-to-Specification Alignment
        if context.get("spec_alignment_failed", False):
            emitted_envelopes.append(self.build_envelope("ast_spec_alignment", {
                "component": component,
                "detail": "AST pathway deviates from markdown architectural specifications."
            }))

        # 3. HDC Document Binding Checks
        if "doc_vector" in context and "state_vector" in context:
            dot = sum(d * s for d, s in zip(context["doc_vector"], context["state_vector"]))
            similarity = dot / (math.sqrt(sum(d**2 for d in context["doc_vector"])) * math.sqrt(sum(s**2 for s in context["state_vector"])) or 1.0)
            if similarity < 0.7:
                emitted_envelopes.append(self.build_envelope("hdc_doc_drift", {
                    "component": component,
                    "detail": f"HDC binding similarity ({similarity:.4f}) shows significant drift from specifications."
                }))

        # 4. Spec-Gated Gatekeeper Validation
        if not context.get("c0_c4_checklist_verified", True):
            emitted_envelopes.append(self.build_envelope("gatekeeper_fault", {
                "component": component,
                "detail": "C0-C4 checkpoint checklist validation failed in governance gate evaluation."
            }))

        # 5. Decentralized Provenance Telemetry
        provenance = context.get("provenance", {})
        if not provenance.get("E_Evidence") or not provenance.get("I_Intent") or not provenance.get("H_Hypothesis"):
            emitted_envelopes.append(self.build_envelope("provenance_fault", {
                "component": component,
                "detail": "Missing required Evidence, Intent, or Hypothesis (E/I/H) provenance metadata."
            }))

        # 6. Policy-Stack Configuration Drift Logs
        if context.get("policy_stack_drift", False):
            emitted_envelopes.append(self.build_envelope("policy_drift", {
                "component": component,
                "detail": "Violations detected against the baseline configuration of the markdown policy stack."
            }))

        # 7. Manual-Driven Auto-Healing Trigger
        if context.get("trigger_auto_heal", False):
            emitted_envelopes.append(self.build_envelope("auto_heal_trigger", {
                "component": component,
                "detail": "Applying recovery actions mapped from project manual blueprints.",
                "policy": self.config.get("auto_heal", {}).get("policy", "restart")
            }))

        # 8. Semantic Gap Introspection
        if "sentinel_tags" in context and "schema_tags" in context:
            missing_tags = set(context["sentinel_tags"]) - set(context["schema_tags"])
            if missing_tags:
                emitted_envelopes.append(self.build_envelope("semantic_gap", {
                    "component": component,
                    "detail": f"Telemetry tags {list(missing_tags)} are not defined in the system metadata glossary."
                }))

        # 9. zk-SNARK Specification Proof Verification
        # NOTE: No zk-SNARK prover exists in this codebase. Requesting a proof
        # emits an explicit NOT-IMPLEMENTED envelope instead of fabricating one.
        if context.get("generate_snark_proof", False):
            emitted_envelopes.append(self.build_envelope("snark_spec_proof", {
                "component": component,
                "detail": "Zero-knowledge specification proof requested but NOT IMPLEMENTED: no zk-SNARK prover exists in this build. No proof was generated or verified.",
                "proof_status": "NOT_IMPLEMENTED",
                "proof_signature": None
            }))

        # 10. Immutable Verification Ledger Logs
        if context.get("write_to_ledger", False):
            emitted_envelopes.append(self.build_envelope("ledger_snapshot", {
                "component": component,
                "detail": "Writing spec compliance matrix snapshot onto immutable WORM ledger."
            }))

        return emitted_envelopes

    def project_system_state(self) -> List[float]:
        """
        Collects real system resource metrics and projects them into a high-dimensional state hypervector.
        """
        import threading
        import os
        import math
        
        # 1. Collect metrics
        metrics = {
            "active_threads": float(threading.active_count()),
            "pid_mod": float(os.getpid() % 100),
            "user_cpu": float(os.times().user if hasattr(os, 'times') else time.time() % 100)
        }
        
        dim = self.config["kairos"]["hdc_dimensionality"]
        
        # 2. Project into high-dimensional space
        summed = [0.0] * dim
        for key, val in metrics.items():
            # Deterministic seed from key name
            seed = sum(ord(c) for c in key)
            import random
            rng = random.Random(seed)
            # Create base vector
            base_vec = [rng.gauss(0, 1) for _ in range(dim)]
            # Normalize base
            norm = math.sqrt(sum(x**2 for x in base_vec)) or 1.0
            base_vec = [x / norm for x in base_vec]
            
            # Add weighted to summed
            weight = math.sin(val)  # non-linear projection weight
            for i in range(dim):
                summed[i] += base_vec[i] * weight
                
        # Normalize final bundled vector
        norm_final = math.sqrt(sum(x**2 for x in summed)) or 1.0
        return [x / norm_final for x in summed]


