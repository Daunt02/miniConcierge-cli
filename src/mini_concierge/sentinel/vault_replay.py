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
from typing import Any, Callable, Dict


class AppendOnlyVaultLedger:
    """Mandates that every execution receipt is permanently recorded in an immutable evidence vault."""

    def __init__(self, ledger_file_path: str = "sentinel_vault_ledger.jsonl"):
        self.ledger_file_path = ledger_file_path
        self._ensure_file()
        # SGI-002: O(1) amortized append via cached last-hash. The cache is
        # keyed to the file size observed when it was set; any size change
        # (external append, truncation, tamper) invalidates it and forces a
        # full scan. verify_ledger_integrity remains the authority.
        self._cached_last_hash: Optional[str] = None
        self._cached_file_size: Optional[int] = None

    def _ensure_file(self):
        if not os.path.exists(self.ledger_file_path):
            with open(self.ledger_file_path, "w", encoding="utf-8") as f:
                pass

    def get_last_hash(self) -> str:
        genesis = "0000000000000000000000000000000000000000000000000000000000000000"
        if not os.path.exists(self.ledger_file_path) or os.path.getsize(self.ledger_file_path) == 0:
            self._cached_last_hash = genesis
            self._cached_file_size = 0
            return genesis

        size = os.path.getsize(self.ledger_file_path)
        if self._cached_last_hash is not None and self._cached_file_size == size:
            return self._cached_last_hash

        last_line = ""
        with open(self.ledger_file_path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    last_line = line.strip()

        if not last_line:
            self._cached_last_hash = genesis
            self._cached_file_size = size
            return genesis

        try:
            data = json.loads(last_line)
            result = data.get("record_hash", "")
        except Exception:
            result = hashlib.sha256(last_line.encode('utf-8')).hexdigest()
        self._cached_last_hash = result
        self._cached_file_size = size
        return result

    def append_receipt(self, receipt_data: Dict[str, Any]) -> Dict[str, Any]:
        prev_hash = self.get_last_hash()
        payload_bytes = json.dumps(receipt_data, sort_keys=True).encode('utf-8')
        payload_hash = hashlib.sha256(payload_bytes).hexdigest()

        chain_input = f"{prev_hash}:{payload_hash}".encode()
        record_hash = hashlib.sha256(chain_input).hexdigest()

        entry = {
            "prev_hash": prev_hash,
            "payload_hash": payload_hash,
            "record_hash": record_hash,
            "receipt": receipt_data
        }

        with open(self.ledger_file_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

        self._cached_last_hash = record_hash
        self._cached_file_size = os.path.getsize(self.ledger_file_path)
        return entry

    def verify_ledger_integrity(self) -> Dict[str, Any]:
        """SGI-002: full recomputation verification.

        Previously this checked prev_hash linkage only — a mutated payload
        with untouched hash fields verified clean. Now every entry's
        payload_hash and record_hash are recomputed from the stored receipt
        (same formulas as append_receipt; pattern follows
        governance_telemetry.verify_chain). Malformed lines fail closed.
        """
        if not os.path.exists(self.ledger_file_path):
            return {"valid": True, "count": 0}

        count = 0
        expected_prev = "0000000000000000000000000000000000000000000000000000000000000000"

        with open(self.ledger_file_path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                except Exception:
                    return {"valid": False, "broken_at_step": count,
                            "reason": f"Malformed ledger line at index {count}"}
                if entry.get("prev_hash") != expected_prev:
                    return {
                        "valid": False,
                        "broken_at_step": count,
                        "reason": f"Hash chain discrepancy at index {count}"
                    }
                receipt = entry.get("receipt")
                recomputed_payload = hashlib.sha256(
                    json.dumps(receipt, sort_keys=True).encode('utf-8')).hexdigest()
                if recomputed_payload != entry.get("payload_hash"):
                    return {"valid": False, "broken_at_step": count,
                            "reason": f"Payload hash mismatch at index {count}: stored receipt does not match payload_hash (tamper or corruption)"}
                recomputed_record = hashlib.sha256(
                    f"{expected_prev}:{recomputed_payload}".encode('utf-8')).hexdigest()
                if recomputed_record != entry.get("record_hash"):
                    return {"valid": False, "broken_at_step": count,
                            "reason": f"Record hash mismatch at index {count}"}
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
