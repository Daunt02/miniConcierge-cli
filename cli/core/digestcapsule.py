from __future__ import annotations
import json
import hashlib
from datetime import datetime, timezone
from cli.core.dag_ir import ExecutionDag
from cli.core.crypto import sign_payload, verify_payload

class DigestCapsule:
    @staticmethod
    def produce_digest_capsule(
        dag: ExecutionDag,
        execution_trace_hash: str,
        c4_approval_token: str | None = None,
        key_path: str | None = None,
        signer_id: str = "default_signer"
    ) -> dict:
        """
        Formats the terminal immutable DIGESTCAPSULE following system constraints.
        """
        payload = {
            "version": "1.0",
            "protocol": "ALPOmega",
            "provenance": ["E", "I", "H"],
            "dagId": dag.dagId,
            "intentHash": dag.intentHash,
            "executionTraceHash": execution_trace_hash,
            "c4ApprovalToken": c4_approval_token,
            "signer": signer_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "wormSealed": True
        }
        
        # Manifest hash captures the core identity of the execution run
        serialized = json.dumps(payload, sort_keys=True, separators=(',', ':'))
        manifest_hash = hashlib.sha256(serialized.encode('utf-8')).hexdigest()
        
        payload["manifestHash"] = manifest_hash
        
        # Cryptographic seal
        final_serialized = json.dumps(payload, sort_keys=True, separators=(',', ':'))
        payload["signature"] = sign_payload(final_serialized.encode('utf-8'), key_path=key_path)
        
        return payload

    @staticmethod
    def verify_digest_capsule(capsule: dict, public_key_path: str | None = None) -> bool:
        """Verifies the integrity of a sealed Digest Capsule."""
        payload_to_verify = capsule.copy()
        sig = payload_to_verify.pop("signature", "")
        
        serialized = json.dumps(payload_to_verify, sort_keys=True, separators=(',', ':'))
        return verify_payload(serialized.encode('utf-8'), sig, public_key_path=public_key_path)

