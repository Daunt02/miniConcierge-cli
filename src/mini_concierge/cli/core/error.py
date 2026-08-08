"""
Error receipt generator for deontic gate compliance failures (v3.0).
Generates cryptographically signed ErrorReceipt objects.
"""

import json
from datetime import datetime, timezone
from mini_concierge.cli.core.tpm_wrapper import get_tpm_wrapper
from mini_concierge.cli.core.crypto import get_current_key_id, sign_payload

def generate_signed_error_receipt(stage: str, reason: str) -> dict:
    """
    Constructs and signs an ErrorReceipt for a compliance failure at a given stage.
    """
    receipt = {
        "type": "ErrorReceipt",
        "stage": stage,
        "reason": reason,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    
    # Try to sign receipt
    try:
        tpm = get_tpm_wrapper()
        # Fetch current private key if registered
        from mini_concierge.cli.core.crypto import KEYSTORE_DIR, KEYSTORE_FILE
        if KEYSTORE_FILE.exists():
            with open(KEYSTORE_FILE, "r") as f:
                ks = json.load(f)
            curr_id = ks.get("current_key_id")
            if curr_id and curr_id in ks.get("keys", {}):
                priv_hex = ks["keys"][curr_id]["private_key"]
                priv_bytes = bytes.fromhex(priv_hex)
                
                # Sign serialized receipt payload
                payload = json.dumps(receipt, sort_keys=True)
                sig = tpm.sign(priv_bytes, payload.encode("utf-8"))
                
                receipt["key_id"] = curr_id
                receipt["signature"] = sig.hex()
    except Exception as e:
        receipt["signing_error"] = str(e)
        
    return receipt
