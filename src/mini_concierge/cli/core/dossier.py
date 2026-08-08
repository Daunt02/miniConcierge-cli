from __future__ import annotations
import json
import uuid
import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from mini_concierge.cli.core.crypto import sign_payload, verify_payload

class Dossier:
    def __init__(self, data: Dict[str, Any] | None = None):
        if data is None:
            data = {}
        
        self.schema = data.get("$schema", "https://dipf.io/schemas/v1/dossier.json")
        self.dossier_id = data.get("DossierID", f"urn:uuid:{uuid.uuid4()}")
        self.intelligence_id = data.get("IntelligenceID", f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, 'dipf.io')}")
        self.base_capsule = data.get("BaseCapsule", {})
        self.context_graph = data.get("ContextGraph", {"nodes": [], "edges": []})
        self.evidence_matrix = data.get("EvidenceMatrix", {"claims": [], "contradictions": []})
        
        self.analysis_engine_output = data.get("AnalysisEngineOutput", {
            "CurrentState": "Draft under public review",
            "Drivers": ["Regulatory pressure", "Public concern"],
            "Risks": ["Compliance cost", "Market disruption"],
            "Opportunities": ["Early-mover advantage"]
        })
        
        self.future_projection = data.get("FutureProjection", {
            "6M": "Final regulation published",
            "12M": "Member-state transposition",
            "18M": "Full enforcement"
        })
        
        self.action_intelligence = data.get("ActionIntelligence", {
            "RecommendedActions": [
                "Initiate internal policy review",
                "Allocate budget for compliance tooling"
            ],
            "DecisionPoints": [
                {"point": "Scope of affected products", "deadline": "2026-10-01"}
            ],
            "MonitoringSignals": [
                {"signal": "Regulation tracking RSS", "frequency": "hourly"}
            ]
        })
        
        self.provenance = data.get("provenance", {
            "E_Evidence": "ALPOmega LL(1) Lexer & Parser Engine v2.35",
            "I_Intent": "Begin implementing all of these features",
            "H_Hypothesis": "Successful evaluation and generation of the Dossier structure."
        })
        
        # Meta block
        self.version = data.get("version", "1.0")
        self.intent = data.get("intent", "Begin implementing all of these features")
        self.created_at = data.get("createdAt", datetime.now(timezone.utc).isoformat())
        self.manifest_hash = data.get("manifestHash", "")
        self.status = data.get("status", "COMPLETED")
        self.signed = data.get("signed", "false")
        self.signer = data.get("signer", "Antigravity-Agent")
        self.signature = data.get("signature", "")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "$schema": self.schema,
            "DossierID": self.dossier_id,
            "IntelligenceID": self.intelligence_id,
            "BaseCapsule": self.base_capsule,
            "ContextGraph": self.context_graph,
            "EvidenceMatrix": self.evidence_matrix,
            "AnalysisEngineOutput": self.analysis_engine_output,
            "FutureProjection": self.future_projection,
            "ActionIntelligence": self.action_intelligence,
            "provenance": self.provenance,
            "version": self.version,
            "intent": self.intent,
            "createdAt": self.created_at,
            "manifestHash": self.manifest_hash,
            "status": self.status,
            "signed": self.signed,
            "signer": self.signer,
            "signature": self.signature
        }

    def update_field(self, dot_key: str, value: Any) -> None:
        """
        Updates nested fields using dot notation, e.g. 'AnalysisEngineOutput.CurrentState'.
        """
        parts = dot_key.split(".")
        
        # If the root part matches a standard property but in snake_case, map it appropriately
        prop_mapping = {
            "dossierid": "dossier_id",
            "intelligenceid": "intelligence_id",
            "basecapsule": "base_capsule",
            "contextgraph": "context_graph",
            "evidencematrix": "evidence_matrix",
            "analysisengineoutput": "analysis_engine_output",
            "futureprojection": "future_projection",
            "actionintelligence": "action_intelligence",
            "createdat": "created_at",
            "manifesthash": "manifest_hash"
        }
        
        first = parts[0]
        mapped_attr = prop_mapping.get(first.lower(), first)
        
        if len(parts) == 1:
            if hasattr(self, mapped_attr):
                setattr(self, mapped_attr, value)
            else:
                raise AttributeError(f"Dossier has no attribute {first}")
            return
            
        current = getattr(self, mapped_attr, None)
        if current is None or not isinstance(current, dict):
            raise AttributeError(f"Attribute {first} is not a dictionary or does not exist")
            
        for part in parts[1:-1]:
            if part not in current or not isinstance(current[part], dict):
                raise AttributeError(f"Dossier field {dot_key} does not exist")
            current = current[part]
            
        if parts[-1] not in current:
            raise AttributeError(f"Dossier field {dot_key} does not exist")
            
        current[parts[-1]] = value
        
        # Invalidate signature & manifest hash after modification
        self.signed = "false"
        self.signature = ""
        self.manifest_hash = ""

    def calculate_manifest_hash(self) -> str:
        """
        Calculates SHA-256 manifest hash capturing the core identity and content of the dossier.
        """
        d = self.to_dict()
        # Pop signature-related items to get stable content hash
        for k in ["manifestHash", "signed", "signer", "signature"]:
            d.pop(k, None)
        serialized = json.dumps(d, sort_keys=True, separators=(',', ':'))
        return hashlib.sha256(serialized.encode('utf-8')).hexdigest()

    def sign(self, key_path: str | None = None) -> None:
        """
        Signs the dossier, updating signature status and manifest hash.
        """
        self.manifest_hash = self.calculate_manifest_hash()
        self.signed = "true"
        
        # Serialize dossier content for signature (including manifestHash, status, signed, signer)
        d = self.to_dict()
        d.pop("signature", None)
        serialized = json.dumps(d, sort_keys=True, separators=(',', ':'))
        
        self.signature = sign_payload(serialized.encode('utf-8'), key_path=key_path)

    def verify(self, public_key_path: str | None = None) -> Dict[str, Any]:
        """
        Executes C0-C4 gate compliance checks.
        Returns check statuses.
        """
        results = {
            "C0_schema_conformance": True,
            "C1_namespace_correctness": self.intelligence_id.startswith("urn:uuid:"),
            "C2_confidence_bounds": True,
            "C3_temporal_coherence": True,
            "C4_deterministic_projection": False,
            "errors": []
        }
        
        # C0 Check schema format
        if not self.schema or not self.dossier_id:
            results["C0_schema_conformance"] = False
            results["errors"].append("Missing required schema or DossierID fields.")
            
        # C1 Check IntelligenceID namespace uses dipf.io correct format or uuid format
        if not self.intelligence_id.startswith("urn:uuid:"):
            results["C1_namespace_correctness"] = False
            results["errors"].append("IntelligenceID must start with 'urn:uuid:'.")

        # C2 Check confidence scores inside evidence matrix / claims if any
        claims = self.evidence_matrix.get("claims", [])
        for c in claims:
            conf = c.get("confidence", 1.0)
            if not (0.0 <= conf <= 1.0):
                results["C2_confidence_bounds"] = False
                results["errors"].append(f"Confidence score {conf} out of range [0, 1].")
                
        # C3 Check temporal coherence
        try:
            # check createdAt format
            datetime.fromisoformat(self.created_at.replace("Z", "+00:00"))
        except Exception:
            results["C3_temporal_coherence"] = False
            results["errors"].append("Invalid createdAt timestamp format.")

        # C4 Verify cryptographic signature and manifest hash
        if self.signed == "true" and self.signature:
            d = self.to_dict()
            sig = d.pop("signature", "")
            serialized = json.dumps(d, sort_keys=True, separators=(',', ':'))
            try:
                sig_valid = verify_payload(serialized.encode('utf-8'), sig, public_key_path=public_key_path)
                m_hash_valid = (self.manifest_hash == self.calculate_manifest_hash())
                results["C4_deterministic_projection"] = sig_valid and m_hash_valid
                if not sig_valid:
                    results["errors"].append("Cryptographic signature verification failed.")
                if not m_hash_valid:
                    results["errors"].append("Manifest hash mismatch.")
            except Exception as e:
                results["errors"].append(f"Verification error: {e}")
        else:
            results["errors"].append("Dossier is not signed or signature is missing.")
            
        return results
