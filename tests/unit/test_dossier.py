from __future__ import annotations
import pytest
from pathlib import Path
from mini_concierge.cli.core.dossier import Dossier
from mini_concierge.cli.core.crypto import generate_keypair

def test_dossier_initialization():
    dossier = Dossier()
    assert dossier.dossier_id.startswith("urn:uuid:")
    assert dossier.intelligence_id.startswith("urn:uuid:")
    assert dossier.analysis_engine_output["CurrentState"] == "Draft under public review"
    assert dossier.signed == "false"

def test_dossier_update_field():
    dossier = Dossier()
    dossier.update_field("AnalysisEngineOutput.CurrentState", "Approved State")
    assert dossier.analysis_engine_output["CurrentState"] == "Approved State"

    dossier.update_field("version", "2.0")
    assert dossier.version == "2.0"

    with pytest.raises(AttributeError):
        dossier.update_field("NonExistentField", "Value")

    with pytest.raises(AttributeError):
        dossier.update_field("AnalysisEngineOutput.NonExistentChild", "Value")

def test_dossier_sign_and_verify(tmp_path):
    dossier = Dossier()
    
    priv_pem, pub_pem = generate_keypair()
    priv_path = tmp_path / "private.pem"
    pub_path = tmp_path / "public.pem"
    priv_path.write_bytes(priv_pem)
    pub_path.write_bytes(pub_pem)
    
    dossier.sign(key_path=str(priv_path))
    assert dossier.signed == "true"
    assert dossier.signature != ""
    assert dossier.manifest_hash != ""
    
    # Verify signature
    results = dossier.verify(public_key_path=str(pub_path))
    assert results["C0_schema_conformance"] is True
    assert results["C1_namespace_correctness"] is True
    assert results["C2_confidence_bounds"] is True
    assert results["C3_temporal_coherence"] is True
    assert results["C4_deterministic_projection"] is True
    assert not results["errors"]

def test_dossier_verification_failures(tmp_path):
    priv_pem, pub_pem = generate_keypair()
    priv_path = tmp_path / "private.pem"
    pub_path = tmp_path / "public.pem"
    priv_path.write_bytes(priv_pem)
    pub_path.write_bytes(pub_pem)

    # 1. Namespace failure
    dossier = Dossier()
    dossier.intelligence_id = "invalid-namespace"
    results = dossier.verify(public_key_path=str(pub_path))
    assert results["C1_namespace_correctness"] is False
    assert any("IntelligenceID must start with" in e for e in results["errors"])

    # 2. Confidence bounds failure
    dossier = Dossier()
    dossier.evidence_matrix = {
        "claims": [{"claim_id": "c1", "confidence": 1.5}],
        "contradictions": []
    }
    results = dossier.verify(public_key_path=str(pub_path))
    assert results["C2_confidence_bounds"] is False
    assert any("Confidence score" in e for e in results["errors"])

    # 3. Signature verification failure (e.g. tampered data)
    dossier = Dossier()
    dossier.sign(key_path=str(priv_path))
    dossier.analysis_engine_output["CurrentState"] = "Tampered State"
    # We directly bypass the update_field method to not reset signed status
    results = dossier.verify(public_key_path=str(pub_path))
    assert results["C4_deterministic_projection"] is False
    assert any("Cryptographic signature verification failed" in e or "Manifest hash mismatch" in e for e in results["errors"])
