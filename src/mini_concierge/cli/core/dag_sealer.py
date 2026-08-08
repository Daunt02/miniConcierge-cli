from __future__ import annotations
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from mini_concierge.cli.core.dag_ir import ExecutionDag
from mini_concierge.cli.core.crypto import sign_payload, verify_payload
from mini_concierge.cli.core.crypto import get_current_key_id
from datetime import datetime, timezone

def seal_dag_to_capsule(
    dag: ExecutionDag, 
    key_path: str | None = None, 
    signer_id: str = "default_signer"
) -> dict:
    """
    Signs and seals a DAG structure into a DIGESTCAPSULE JSON envelope.
    """
    payload = {
        "version": "1.0",
        "dagId": dag.dagId,
        "intentHash": dag.intentHash,
        "createdAt": dag.createdAt,
        "nodes": [n.model_dump() for n in dag.nodes],
        "edges": [e.model_dump() for e in dag.edges],
        "signer": signer_id,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
    
    # Calculate geometric/structural manifest hash
    serialized_payload = json.dumps(payload, sort_keys=True, separators=(',', ':'))
    manifest_hash = hashlib.sha256(serialized_payload.encode('utf-8')).hexdigest()
    
    payload["manifestHash"] = manifest_hash
    
    # Re-serialize with manifestHash included to seal the full WORM metadata envelope
    final_payload = json.dumps(payload, sort_keys=True, separators=(',', ':'))
    
    # Signature
    signature = sign_payload(final_payload.encode('utf-8'), key_path=key_path)
    payload["signature"] = signature
    payload["signed"] = "true" if key_path else "false"
    
    return payload

def verify_capsule_signature(capsule: dict, public_key_path: str | None = None) -> bool:
    """Verifies that the sealed capsule is untouched."""
    payload_to_verify = capsule.copy()
    sig = payload_to_verify.pop("signature", "")
    payload_to_verify.pop("signed", None)
    
    serialized = json.dumps(payload_to_verify, sort_keys=True, separators=(',', ':'))
    return verify_payload(serialized.encode('utf-8'), sig, public_key_path=public_key_path)


def resign_capsule_file(capsule_path: str, key_path: str | None = None) -> dict:
    """Resign a sealed capsule JSON file with the provided key (or keystore current).

    This will move the existing `signature` into `signature_history` and write a new
    `signature` computed over the capsule payload (excluding signature fields).
    Returns the updated capsule dict.
    """
    p = Path(capsule_path)
    if not p.exists():
        raise FileNotFoundError(capsule_path)

    with open(p, 'r', encoding='utf-8') as f:
        capsule = json.load(f)

    # Verify existing signature if present
    try:
        ok = verify_capsule_signature(capsule)
    except Exception:
        ok = False

    # Move existing signature into history
    old_sig = capsule.pop('signature', None)
    capsule.pop('signed', None)
    if old_sig:
        hist = capsule.get('signature_history', [])
        hist.append({
            'signature': old_sig,
            'moved_at': datetime.now(timezone.utc).isoformat(),
            'was_valid': bool(ok)
        })
        capsule['signature_history'] = hist

    # Compute new signature over the capsule JSON (without signature fields)
    serialized = json.dumps(capsule, sort_keys=True, separators=(',', ':'))
    new_sig = sign_payload(serialized.encode('utf-8'), key_path=key_path)
    capsule['signature'] = new_sig
    capsule['signed'] = 'true' if key_path or get_current_key_id() else 'false'
    capsule['last_signed_by'] = get_current_key_id()

    # Write back
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(capsule, f, indent=2)

    return capsule


def verify_signature_history(capsule_path: str) -> list[dict]:
    """Verify signature history entries against registered keystore public keys.

    Returns list of entries: {signature, matched_key_id, valid_for_current_payload}
    """
    from mini_concierge.cli.core.crypto import get_all_keys, verify_payload

    p = Path(capsule_path)
    if not p.exists():
        raise FileNotFoundError(capsule_path)

    with open(p, 'r', encoding='utf-8') as f:
        capsule = json.load(f)

    history = capsule.get('signature_history', [])
    results = []

    # Build current payload serialization used for verification (exclude signature fields)
    payload_copy = capsule.copy()
    payload_copy.pop('signature', None)
    payload_copy.pop('signed', None)
    payload_copy.pop('signature_history', None)
    payload_copy.pop('last_signed_by', None)
    serialized = json.dumps(payload_copy, sort_keys=True, separators=(',', ':'))

    keys = get_all_keys()

    for entry in history:
        sig = entry.get('signature')
        matched = None
        valid = False
        # Try verify with each registered public key
        for kid, paths in keys.items():
            pub_path = paths.get('public')
            if not pub_path:
                continue
            try:
                ok = verify_payload(serialized.encode('utf-8'), sig, public_key_path=pub_path)
                if ok:
                    matched = kid
                    valid = True
                    break
            except Exception:
                continue

        results.append({
            'signature': sig,
            'matched_key_id': matched,
            'valid_for_current_payload': valid,
            'moved_at': entry.get('moved_at')
        })

    return results
