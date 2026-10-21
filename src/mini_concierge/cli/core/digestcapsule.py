from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from mini_concierge.cli.core.crypto import sign_payload, verify_payload
from mini_concierge.cli.core.dag_ir import ExecutionDag


class DigestCapsule:
    @staticmethod
    def produce_digest_capsule(
        dag: ExecutionDag,
        execution_trace_hash: str,
        c4_approval_token: str | None = None,
        key_path: str | None = None,
        signer_id: str = "default_signer",
        adapter_manifest: dict[str, Any] | None = None,
        environment_fingerprint: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """
        Formats the terminal immutable DIGESTCAPSULE following system constraints.
        """
        payload: dict[str, Any] = {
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

        if adapter_manifest is not None:
            payload["adapterManifest"] = adapter_manifest
        if environment_fingerprint is not None:
            payload["environmentFingerprint"] = environment_fingerprint

        # Manifest hash captures the core identity of the execution run
        serialized = json.dumps(payload, sort_keys=True, separators=(',', ':'))
        manifest_hash = hashlib.sha256(serialized.encode('utf-8')).hexdigest()

        payload["manifestHash"] = manifest_hash

        # Cryptographic seal
        final_serialized = json.dumps(payload, sort_keys=True, separators=(',', ':'))
        payload["signature"] = sign_payload(final_serialized.encode('utf-8'), key_path=key_path)

        return payload

    @staticmethod
    def verify_digest_capsule(capsule: dict[str, Any], public_key_path: str | None = None) -> bool:
        """Verifies the integrity of a sealed Digest Capsule."""
        payload_to_verify = capsule.copy()
        sig = payload_to_verify.pop("signature", "")

        serialized = json.dumps(payload_to_verify, sort_keys=True, separators=(',', ':'))
        return verify_payload(serialized.encode('utf-8'), sig, public_key_path=public_key_path)


class ShortDigestCapsule:
    """
    A compact, minimal version of DigestCapsule containing only the core identity,
    cryptographic hashes, and validation tokens.
    """
    @staticmethod
    def produce(
        dag_id: str,
        intent_hash: str,
        execution_trace_hash: str,
        c4_approval_token: str | None = None,
        timestamp: str | None = None,
        signature: str | None = None
    ) -> dict[str, Any]:
        return {
            "capsule_id": f"CAP-SHORT-{hashlib.sha256((dag_id + intent_hash).encode('utf-8')).hexdigest()[:8].upper()}",
            "dagId": dag_id,
            "intentHash": intent_hash,
            "executionTraceHash": execution_trace_hash,
            "c4ApprovalToken": c4_approval_token,
            "timestamp": timestamp or datetime.now(timezone.utc).isoformat(),
            "signature": signature
        }


class DossierCapsule:
    """
    The full, detailed longer version of the DIGESTCAPSULE.
    Contains the complete DAG plan, AST metadata, provenance details,
    and governance checkpoint logs.
    """
    @staticmethod
    def produce(
        dag: ExecutionDag,
        execution_trace_hash: str,
        c4_approval_token: str | None = None,
        key_path: str | None = None,
        signer_id: str = "default_signer",
        governance_report: dict[str, Any] | None = None,
        adapter_manifest: dict[str, Any] | None = None,
        environment_fingerprint: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        # Standard capsule payload
        payload = DigestCapsule.produce_digest_capsule(
            dag=dag,
            execution_trace_hash=execution_trace_hash,
            c4_approval_token=c4_approval_token,
            key_path=key_path,
            signer_id=signer_id,
            adapter_manifest=adapter_manifest,
            environment_fingerprint=environment_fingerprint
        )
        # Remove signature and manifestHash temporarily to update with extended info
        payload.pop("signature", None)
        payload.pop("manifestHash", None)

        # Extend with detailed info
        payload.update({
            "extended_provenance": {
                "E_Evidence": f"ALPOmega System Evidence Verification (Trace: {execution_trace_hash})",
                "I_Intent": getattr(dag, "intent", ""),
                "H_Hypothesis": f"Successful execution of DAG {dag.dagId} with verification token {c4_approval_token}"
            },
            "governance_report": governance_report or {},
            "dag_details": {
                "nodes": [node.dict() if hasattr(node, "dict") else (node.model_dump() if hasattr(node, "model_dump") else (node.to_dict() if hasattr(node, "to_dict") else node)) for node in dag.nodes] if hasattr(dag, "nodes") else []
            }
        })

        # Update manifest hash & signature with the full payload
        serialized = json.dumps(payload, sort_keys=True, separators=(',', ':'))
        payload["manifestHash"] = hashlib.sha256(serialized.encode('utf-8')).hexdigest()

        # Cryptographic seal
        final_serialized = json.dumps(payload, sort_keys=True, separators=(',', ':'))
        payload["signature"] = sign_payload(final_serialized.encode('utf-8'), key_path=key_path)
        return payload

    @staticmethod
    def verify(capsule: dict[str, Any], public_key_path: str | None = None) -> bool:
        """Verifies the integrity of a sealed DossierCapsule."""
        return DigestCapsule.verify_digest_capsule(capsule, public_key_path=public_key_path)


