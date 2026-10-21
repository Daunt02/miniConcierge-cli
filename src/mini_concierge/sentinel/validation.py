"""
Pillar III: Deterministic Validation and Intelligence (miniSLM Integration)

Features implemented:
14. Local miniSLM Veto Authority
15. Schema-Bound Evidence Extraction
16. Snapshot-Anchored Citations
17. Complete Artifact Lineage Mapping
"""

import hashlib
import json
from typing import Dict, Any, List, Optional


class MiniSLMVetoAuthority:
    """Deterministic rule-based veto authority for candidate micro-actions.

    NOTE: This is a deterministic rule check (forbidden-term substring match +
    base_score safety floor). It is NOT a miniSLM judge model — no language model
    is invoked here. The historical "miniSLM judge" naming is retained for API
    compatibility only; nothing in this class performs model inference.
    """

    def __init__(self, temperature: float = 0.0):
        self.temperature = temperature

    def evaluate_candidates(self, candidates: List[Dict[str, Any]], context: Dict[str, Any]) -> Dict[str, Any]:
        """Evaluates candidate micro-actions deterministically."""
        scored_candidates = []
        vetoed = []

        forbidden_terms = set(context.get("forbidden_terms", []))

        for c in candidates:
            action_name = c.get("action", "")
            text_payload = c.get("payload_text", "")
            base_score = c.get("base_score", 0.5)

            # Rule check: forbidden terms or unsafe patterns
            contains_forbidden = any(term in text_payload for term in forbidden_terms)
            if contains_forbidden or base_score < 0.2:
                vetoed.append({
                    "action": action_name,
                    "reason": "Vetoed by rule-based veto authority: forbidden term or score below safety floor."
                })
            else:
                # Deterministic scoring refinement (temperature = 0.0)
                veto_score = round(base_score * 1.0, 4)
                scored_candidates.append({
                    "action": action_name,
                    "candidate_data": c,
                    "veto_score": veto_score
                })

        # Rank candidates descending by score
        scored_candidates.sort(key=lambda x: x["veto_score"], reverse=True)

        return {
            "top_candidate": scored_candidates[0] if scored_candidates else None,
            "ranked_candidates": scored_candidates,
            "vetoed_actions": vetoed,
            "veto_mode": "RULE_BASED_DETERMINISTIC"
        }


class SchemaBoundExtractor:
    """Restricts WebAllowed outputs to pre-declared schemas, explicitly logging missing fields."""

    def extract_evidence(self, raw_data: Dict[str, Any], schema_definition: Dict[str, Any]) -> Dict[str, Any]:
        extracted_fields = {}
        missing_fields = []

        required_schema = schema_definition.get("properties", {})

        for field_name, spec in required_schema.items():
            if field_name in raw_data and raw_data[field_name] is not None:
                extracted_fields[field_name] = raw_data[field_name]
            else:
                missing_fields.append(field_name)

        return {
            "extracted_evidence": extracted_fields,
            "missing_fields": missing_fields,
            "schema_compliant": len(missing_fields) == 0,
            "logged_gaps": [f"Missing required schema field: '{f}'" for f in missing_fields]
        }


class SnapshotCitationAnchor:
    """Forces macro-level claims to bind cryptographically to specific, immutable WebAllowed artifact snapshots."""

    @staticmethod
    def bind_claim(
        claim_text: str,
        snapshot_bytes: bytes,
        snapshot_id: str,
        private_key_pem: Optional[bytes] = None,
    ) -> Dict[str, Any]:
        """Binds a macro claim to an immutable snapshot.

        binding_hash is an UNKEYED integrity hash (sha256), honestly labeled —
        it is not a signature. A real Ed25519 signature is produced only when
        private_key_pem is supplied; is_cryptographically_bound is True only
        in that case.
        """
        snapshot_hash = hashlib.sha256(snapshot_bytes).hexdigest()
        claim_hash = hashlib.sha256(claim_text.encode('utf-8')).hexdigest()

        binding_input = f"{claim_hash}:{snapshot_hash}".encode('utf-8')
        binding_hash = hashlib.sha256(binding_input).hexdigest()

        signature: Optional[str] = None
        if private_key_pem is not None:
            from cryptography.hazmat.primitives import serialization
            private_key = serialization.load_pem_private_key(private_key_pem, password=None)
            signature = private_key.sign(binding_input).hex()

        return {
            "claim_text": claim_text,
            "claim_hash": claim_hash,
            "snapshot_id": snapshot_id,
            "snapshot_hash": snapshot_hash,
            "binding_hash": binding_hash,
            "signature": signature,
            "signature_algorithm": "Ed25519" if signature else None,
            "is_cryptographically_bound": signature is not None
        }


class ArtifactLineageGraph:
    """Maintains a continuous, unbreakable graph from seed URL -> snapshot -> extracted table -> final macro claim."""

    def __init__(self):
        self.nodes: Dict[str, Dict[str, Any]] = {}
        self.edges: List[Dict[str, str]] = []

    def add_artifact(self, artifact_id: str, artifact_type: str, payload_hash: str, parent_id: Optional[str] = None) -> str:
        node_data = {
            "artifact_id": artifact_id,
            "type": artifact_type,
            "payload_hash": payload_hash,
            "parent_id": parent_id
        }
        self.nodes[artifact_id] = node_data

        if parent_id and parent_id in self.nodes:
            self.edges.append({"from": parent_id, "to": artifact_id})

        return artifact_id

    def trace_lineage(self, target_artifact_id: str) -> List[Dict[str, Any]]:
        path = []
        curr_id = target_artifact_id
        visited = set()

        while curr_id and curr_id in self.nodes and curr_id not in visited:
            visited.add(curr_id)
            node = self.nodes[curr_id]
            path.append(node)
            curr_id = node.get("parent_id")

        path.reverse()
        return path

    def is_lineage_unbroken(self, target_artifact_id: str, root_type: str = "SEED_URL") -> bool:
        lineage = self.trace_lineage(target_artifact_id)
        if not lineage:
            return False
        return lineage[0].get("type") == root_type
