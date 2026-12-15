r"""
Pillar I: Micro-Temporal Governance (FLRT Integration)

Features implemented:
1. Cryptographic Micro-to-Macro Sealing
2. HDC Trajectory Auditing
3. Deterministic Kairos (\kappa(t)) Triggering
4. Emission-Time State Freezing
5. EDFT Tension-Reduction Enforcement
6. TLC-Checkable Temporal Invariants
"""

import hashlib
import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, List


@dataclass(frozen=True)
class FrozenEmissionState:
    event_ts: float
    kairos_score: float
    vector_snapshot_id: str
    frame_hash: str
    is_emitted: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class MicroMacroSealer:
    """Binds 20-40ms FLRT frame hashes directly to macro miniConcierge artifacts."""

    @staticmethod
    def compute_merkle_root(frame_hashes: List[str]) -> str:
        if not frame_hashes:
            return hashlib.sha256(b"EMPTY_FRAME_STREAM").hexdigest()

        current_layer = [h.encode('utf-8') if isinstance(h, str) else h for h in frame_hashes]
        while len(current_layer) > 1:
            if len(current_layer) % 2 != 0:
                current_layer.append(current_layer[-1])
            next_layer = []
            for i in range(0, len(current_layer), 2):
                combined = current_layer[i] + current_layer[i+1]
                next_layer.append(hashlib.sha256(combined).digest())
            current_layer = next_layer

        return current_layer[0].hex() if isinstance(current_layer[0], bytes) else current_layer[0]

    def seal_micro_to_macro(self, frame_hashes: List[str], macro_artifact_bytes: bytes) -> Dict[str, Any]:
        merkle_root = self.compute_merkle_root(frame_hashes)
        macro_hash = hashlib.sha256(macro_artifact_bytes).hexdigest()
        
        combined_payload = f"{merkle_root}:{macro_hash}".encode('utf-8')
        # SGI-002 digest honesty: this is an unkeyed SHA-256 digest binding
        # the merkle root to the macro hash. It is NOT a signature and
        # proves nothing about origin; renamed accordingly.
        seal_digest = hashlib.sha256(combined_payload).hexdigest()

        return {
            "micro_merkle_root": merkle_root,
            "macro_artifact_hash": macro_hash,
            "seal_digest": seal_digest,
            "frame_count": len(frame_hashes)
        }


class HDCTrajectoryAuditor:
    """Monitors continuous evolution of Hyperdimensional Computing state H(t) to detect semantic drift."""

    def __init__(self, drift_threshold: float = 0.35):
        self.drift_threshold = drift_threshold
        self.trajectory_history: List[List[float]] = []

    @staticmethod
    def _cosine_similarity(v1: List[float], v2: List[float]) -> float:
        if len(v1) != len(v2) or not v1:
            return 0.0
        dot = sum(a * b for a, b in zip(v1, v2))
        norm1 = math.sqrt(sum(a * a for a in v1))
        norm2 = math.sqrt(sum(b * b for b in v2))
        if norm1 == 0 or norm2 == 0:
            return 0.0
        return dot / (norm1 * norm2)

    def audit_frame(self, current_vector: List[float]) -> Dict[str, Any]:
        if not self.trajectory_history:
            self.trajectory_history.append(current_vector)
            return {
                "step": 0,
                "similarity_to_prev": 1.0,
                "drift_magnitude": 0.0,
                "is_drift_detected": False
            }

        prev_vector = self.trajectory_history[-1]
        sim = self._cosine_similarity(current_vector, prev_vector)
        drift = 1.0 - sim

        is_drift = drift > self.drift_threshold
        self.trajectory_history.append(current_vector)

        return {
            "step": len(self.trajectory_history) - 1,
            "similarity_to_prev": sim,
            "drift_magnitude": drift,
            "is_drift_detected": is_drift
        }


class DeterministicKairosTrigger:
    r"""Evaluates Kairos potential \kappa(t) strictly against threshold parameters using explicit elapsed time."""

    def __init__(self, threshold: float = 0.75):
        self.threshold = threshold

    def evaluate_kairos(self, delta_t_ms: float, state_delta_magnitude: float) -> Dict[str, Any]:
        # \kappa(t) calculation using deterministic elapsed time inputs rather than wall-clock variance
        if delta_t_ms <= 0:
            kappa = 0.0
        else:
            # Normalized intensity over micro-temporal window
            decay_factor = math.exp(-delta_t_ms / 1000.0)
            kappa = min(1.0, state_delta_magnitude * (1.0 + decay_factor))

        is_triggered = kappa >= self.threshold
        return {
            "delta_t_ms": delta_t_ms,
            "state_delta_magnitude": state_delta_magnitude,
            "kairos_score": round(kappa, 4),
            "threshold": self.threshold,
            "is_triggered": is_triggered
        }


class EmissionStateFreezer:
    """Freezes parameters at the exact moment of speech or gesture emission to guarantee future replayability."""

    @staticmethod
    def freeze(event_ts: float, kairos_score: float, vector_snapshot_id: str, frame_hash: str) -> FrozenEmissionState:
        return FrozenEmissionState(
            event_ts=event_ts,
            kairos_score=kairos_score,
            vector_snapshot_id=vector_snapshot_id,
            frame_hash=frame_hash,
            is_emitted=True
        )


class EDFTScorer:
    """Applies Elastic Dialogue Field Theory stress penalties during candidate scoring to favor de-escalation."""

    def __init__(self, stress_penalty_weight: float = 0.25):
        self.weight = stress_penalty_weight

    def score_candidate(self, raw_score: float, tension_level: float, trajectory_drift: float) -> Dict[str, Any]:
        # EDFT stress penalty = weight * (tension_level + trajectory_drift)
        stress_penalty = self.weight * (tension_level + trajectory_drift)
        edft_score = max(0.0, raw_score - stress_penalty)
        return {
            "raw_score": raw_score,
            "tension_level": tension_level,
            "trajectory_drift": trajectory_drift,
            "stress_penalty": round(stress_penalty, 4),
            "adjusted_score": round(edft_score, 4)
        }


class TLCInvariantChecker:
    """Continuously validates emission-time receipts against mathematical invariants."""

    def validate_invariants(self, receipt: Dict[str, Any], Kairos_threshold: float = 0.75) -> Dict[str, Any]:
        violations = []

        # Invariant 1: Inv_NoSpeechBelowThreshold
        kairos_score = receipt.get("kairos_score", 0.0)
        is_emitted = receipt.get("is_emitted", False)
        if is_emitted and kairos_score < Kairos_threshold:
            violations.append(
                f"Inv_NoSpeechBelowThreshold broken: emitted speech with kairos_score={kairos_score} < threshold={Kairos_threshold}"
            )

        # Invariant 2: Inv_StateFrozenOnEmission
        if is_emitted and not receipt.get("vector_snapshot_id"):
            violations.append("Inv_StateFrozenOnEmission broken: emitted without valid vector_snapshot_id")

        # Invariant 3: Inv_StrictMonotonicTime
        delta_t = receipt.get("delta_t_ms", 1.0)
        if delta_t <= 0:
            violations.append(f"Inv_StrictMonotonicTime broken: delta_t_ms={delta_t} <= 0")

        is_valid = len(violations) == 0
        return {
            "is_valid": is_valid,
            "violations": violations,
            "checked_count": 3
        }
