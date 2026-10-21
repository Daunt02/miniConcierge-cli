"""
Pillar IV: Cryptographic Replay and Auditability (Vault & Replay Integration)

Features implemented:
18. Append-Only Vault Ledgers
19. Continuous Replay Invariance Proving
20. Canned Replay Mode Execution
"""

import hashlib
import json
import os
from typing import Dict, Any, List, Optional, Callable


class AppendOnlyVaultLedger:
    """Records execution receipts in a hash-chained JSONL ledger.

    TRUST ASSUMPTION: this is a LOCAL FILE. "Append-only" and "immutable" are
    enforced by the hash chain (tampering breaks verification), NOT by the
    OS — any process with filesystem write access can rewrite the file.
    Treat this ledger as tamper-EVIDENT, not tamper-PROOF. The ledger path
    must be supplied explicitly at each call site.
    """

    def __init__(self, ledger_file_path: str = "sentinel_vault_ledger.jsonl"):
        self.ledger_file_path = ledger_file_path
        self._ensure_file()

    def _ensure_file(self):
        if not os.path.exists(self.ledger_file_path):
            with open(self.ledger_file_path, "w", encoding="utf-8") as f:
                pass

    def get_last_hash(self) -> str:
        if not os.path.exists(self.ledger_file_path) or os.path.getsize(self.ledger_file_path) == 0:
            return "0000000000000000000000000000000000000000000000000000000000000000"
        
        last_line = ""
        with open(self.ledger_file_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    last_line = line.strip()
        
        if not last_line:
            return "0000000000000000000000000000000000000000000000000000000000000000"
        
        try:
            data = json.loads(last_line)
            return data.get("record_hash", "")
        except Exception:
            return hashlib.sha256(last_line.encode('utf-8')).hexdigest()

    def append_receipt(self, receipt_data: Dict[str, Any]) -> Dict[str, Any]:
        prev_hash = self.get_last_hash()
        payload_bytes = json.dumps(receipt_data, sort_keys=True).encode('utf-8')
        payload_hash = hashlib.sha256(payload_bytes).hexdigest()

        chain_input = f"{prev_hash}:{payload_hash}".encode('utf-8')
        record_hash = hashlib.sha256(chain_input).hexdigest()

        entry = {
            "prev_hash": prev_hash,
            "payload_hash": payload_hash,
            "record_hash": record_hash,
            "receipt": receipt_data
        }

        with open(self.ledger_file_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

        return entry

    def verify_ledger_integrity(self) -> Dict[str, Any]:
        if not os.path.exists(self.ledger_file_path):
            return {"valid": True, "count": 0}

        count = 0
        expected_prev = "0000000000000000000000000000000000000000000000000000000000000000"

        with open(self.ledger_file_path, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                entry = json.loads(line)
                if entry.get("prev_hash") != expected_prev:
                    return {
                        "valid": False,
                        "broken_at_step": count,
                        "reason": f"Hash chain discrepancy at index {count}"
                    }
                # Recompute the payload hash from the stored receipt and the
                # record hash from (prev_hash, payload_hash): a tampered
                # receipt or forged record_hash is detected here, not just
                # chain-link mismatches.
                receipt = entry.get("receipt", {})
                recomputed_payload = hashlib.sha256(
                    json.dumps(receipt, sort_keys=True).encode('utf-8')
                ).hexdigest()
                if recomputed_payload != entry.get("payload_hash"):
                    return {
                        "valid": False,
                        "broken_at_step": count,
                        "reason": f"Payload hash mismatch at index {count} (receipt tampered)"
                    }
                recomputed_record = hashlib.sha256(
                    f"{entry.get('prev_hash')}:{recomputed_payload}".encode('utf-8')
                ).hexdigest()
                if recomputed_record != entry.get("record_hash"):
                    return {
                        "valid": False,
                        "broken_at_step": count,
                        "reason": f"Record hash mismatch at index {count} (record forged)"
                    }
                expected_prev = entry.get("record_hash")
                count += 1

        return {"valid": True, "count": count, "head_hash": expected_prev}


class ReplayInvarianceProver:
    """Executes background checks to ensure Replay(Inputs) == Original(Outputs)."""

    def prove_invariance(
        self,
        execution_func: Callable[[Dict[str, Any]], Dict[str, Any]],
        recorded_inputs: Dict[str, Any],
        original_outputs: Dict[str, Any]
    ) -> Dict[str, Any]:
        replayed_outputs = execution_func(recorded_inputs)

        original_hash = hashlib.sha256(json.dumps(original_outputs, sort_keys=True).encode('utf-8')).hexdigest()
        replayed_hash = hashlib.sha256(json.dumps(replayed_outputs, sort_keys=True).encode('utf-8')).hexdigest()

        match = original_hash == replayed_hash
        status = "INVARIANT" if match else "DRIFT_DETECTED"

        return {
            "status": status,
            "is_invariant": match,
            "original_hash": original_hash,
            "replayed_hash": replayed_hash,
            "divergence": None if match else {
                "original": original_outputs,
                "replayed": replayed_outputs
            }
        }


class CannedReplayEngine:
    """Allows system to run isolated verification tests using deterministic snapshot seeds and mocked clocks."""

    def run_canned_replay(
        self,
        test_seed_data: Dict[str, Any],
        handler: Callable[[Dict[str, Any], float], Dict[str, Any]],
        mock_clock_start: float = 1700000000.0,
        clock_step_sec: float = 0.04
    ) -> Dict[str, Any]:
        results = []
        current_clock = mock_clock_start

        steps = test_seed_data.get("steps", [])
        for step in steps:
            out = handler(step, current_clock)
            results.append({
                "clock": current_clock,
                "input_step": step,
                "output": out
            })
            current_clock += clock_step_sec

        canned_run_hash = hashlib.sha256(json.dumps(results, sort_keys=True).encode('utf-8')).hexdigest()

        return {
            "step_count": len(results),
            "mock_clock_start": mock_clock_start,
            "mock_clock_end": current_clock,
            "canned_run_hash": canned_run_hash,
            "results": results
        }
