"""Idempotency enforcement (Mission 02 / C6a).

The existing `IdempotencyRollbackManager.validate_effect` only *requires* an
idempotency key on WRITE/TRANSACT/MUTATE effects — nothing dedupes. This
module enforces the mandate: the first delivery of a protected effect
records its key; a duplicate delivery is rejected with a signed receipt and
produces no second side effect.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

from mini_concierge.cli.core import crypto as _crypto

from .grants import _env_keys


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class IdempotencyStore:
    """Durable seen-key store (JSON, atomic writes)."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._seen: dict[str, dict[str, Any]] = {}
        if self.path.exists():
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._seen = raw

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), prefix=".idem-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self._seen, f, sort_keys=True)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def check_and_record(self, key: str, effect: str) -> bool:
        """Return True and record the key on first delivery; return False on
        duplicate (no second side effect may proceed)."""
        if not (key and key.strip()):
            raise ValueError("idempotency key is required for protected effects")
        if key in self._seen:
            return False
        self._seen[key] = {"first_seen": _utcnow(), "effect": effect}
        self._save()
        return True

    def seen(self, key: str) -> bool:
        return key in self._seen


def duplicate_rejection_receipt(
    idempotency_key: str,
    effect: str,
    *,
    signer_key_pem: Optional[str] = None,
) -> dict[str, Any]:
    """Signed rejection receipt for a duplicate protected-effect delivery."""
    receipt = {
        "receipt_id": f"RCPT-{uuid4().hex[:12]}",
        "type": "duplicate-rejection",
        "idempotency_key": idempotency_key,
        "effect": effect,
        "decision": "REJECTED",
        "reason": "duplicate delivery: idempotency key already recorded; no second side effect",
        "issued_at": _utcnow(),
        "issuer": "miniConcierge-idempotency",
    }
    canonical = json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode("utf-8")
    with _env_keys(signer_key_pem, None):
        receipt["signature"] = _crypto.sign_payload(canonical)
    return receipt
