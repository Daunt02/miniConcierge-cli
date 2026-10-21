"""Sentinel C3 Checkpoint - Enforces policy constraints on executing tasks."""
from __future__ import annotations

import time
import json
import os
from typing import Dict, Any

LEDGER_PATH = "receipt_ledger.jsonl"

class SentinelPolicyException(Exception):
    pass

class SentinelC3:
    """Governs scraping rates and emits audit receipts.

    Rate-limit state (request_count, last_request_time) is PER-SESSION and
    in-memory by design: constructing a new SentinelC3 starts a fresh budget.
    Cross-process rate limiting is not implemented; do not rely on this class
    for distributed enforcement.
    """

    def __init__(self, max_requests: int = 5, cooldown_sec: float = 2.0,
                 ledger_path: str = LEDGER_PATH):
        self.max_requests = max_requests
        self.cooldown_sec = cooldown_sec
        self.ledger_path = ledger_path
        self.request_count = 0
        self.last_request_time = 0.0

    def request_permission(self, step_id: str, action: str, url: str) -> bool:
        """C3 Check: Assert rate limits before allowing external requests."""
        current_time = time.time()
        
        # Cooldown check
        if self.last_request_time > 0 and (current_time - self.last_request_time) < self.cooldown_sec:
            self._log_receipt(step_id, action, url, "DENIED", 429, 0, "None", reason="COOLDOWN_VIOLATION")
            raise SentinelPolicyException(f"C3 Policy Violation: Cooldown < {self.cooldown_sec}s")
            
        # Limit check
        if self.request_count >= self.max_requests:
            self._log_receipt(step_id, action, url, "DENIED", 429, 0, "None", reason="RATE_LIMIT_EXCEEDED")
            raise SentinelPolicyException(f"C3 Policy Violation: Max {self.max_requests} requests exceeded.")

        # Grant Permission
        self.request_count += 1
        self.last_request_time = current_time
        return True

    def report_success(self, step_id: str, action: str, url: str, status_code: int, bytes_received: int, checksum: str):
        """Records a PASS receipt in the ledger."""
        self._log_receipt(step_id, action, url, "PASS", status_code, bytes_received, checksum)

    def _log_receipt(self, step_id: str, action: str, url: str, status: str, status_code: int, bytes_received: int, checksum: str, reason: str = ""):
        """Appends to the forensic receipt ledger."""
        receipt = {
            "step": step_id,
            "action": action,
            "url": url,
            "status": status,
            "status_code": status_code,
            "bytes_received": bytes_received,
            "checksum": checksum
        }
        if reason:
            receipt["reason"] = reason

        with open(self.ledger_path, "a") as f:
            f.write(json.dumps(receipt) + "\n")
