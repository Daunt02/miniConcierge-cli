"""Governed transfer operations (Expansion X09 / miniTransfer).

miniTransfer was NOT-FOUND on main — this slice is green-field. Its MVP
role is bounded artifact movement with integrity. This module puts the new
`TransferAdapter` behind the proven contracts:

- Canonical scope form: ``transfer:<resolved-src>::<resolved-dst>``
  (exact-match with `admit()`'s scope semantics). The scope binds BOTH
  ends: a grant for src→dstA cannot be retargeted at dstB (the X05/X06/X07
  binding discipline, extended to source+destination). Resolved paths must
  not contain ':' (X08 precedent).
- `bind_transfer_operation()`: binds (admission, capability, payload
  source, payload destination) — the access-control check. Deliberately
  does NOT check the admission decision (X05 D-X05-3 precedent): denial is
  enforced at the invoke seam as `UnadmittedInvocation` carrying the
  signed DENY, so denial evidence is never shadowed by a binding error.
- `TransferReceipt`: the MVP's Ed25519-signed attestation binding
  (operation, source, destination, content_hash, bytes). The content hash
  is the adapter's read-back-verified destination hash — the receipt
  attests what LANDED, not what was sent.
- `execute_transfer_operation()`: bind → idempotency → `invoke_admitted`
  (admission re-checked at invoke, C5b) → signed receipt → ledgered
  effect (event log, TOOL_RESULT). Adapter failure (source missing,
  unwritable destination, read-back mismatch) surfaces as
  `TransferOperationFailed` carrying the observation — failure is
  evidence, never silence.
- `verify_transfer_integrity()`: recompute the content hash from the live
  destination file — the receipt must match REAL bytes on disk, never a
  claim about bytes that aren't there.
- Scope honesty (D-X09-3): the scope binds resolved local paths, not
  remotes or identities — there are no remotes in this slice (D-X09-1:
  local-only; network transfer is a recorded future slice).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

from mini_concierge.cli.core import crypto as _crypto
from mini_concierge.cli.core.event_log import EventLog

from .admission import AdmissionRecord
from .grants import GrantLedger, _env_keys
from .idempotency import IdempotencyStore, duplicate_rejection_receipt
from .invoke import invoke_admitted

TRANSFER_SCOPE_PREFIX = "transfer:"
TRANSFER_SCOPE_SEP = "::"
TRANSFER_ISSUER = "miniConcierge-minitransfer"

TRANSFER_CAPABILITIES = ("transfer.copy",)


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def resolve_transfer_path(path: Any, field_name: str) -> str:
    """Resolve a payload transfer path to its canonical absolute form."""
    if not isinstance(path, str) or not path:
        raise ValueError(f"{field_name} must be a non-empty string")
    resolved = str(Path(path).expanduser().resolve())
    if ":" in resolved:
        raise ValueError(
            f"{field_name} resolved path must not contain ':' "
            "(scope form is transfer:<src>::<dst>)"
        )
    return resolved


def transfer_scope(source_path: str, destination_path: str) -> str:
    """Canonical scope string for a transfer: ``transfer:<src>::<dst>``."""
    src = resolve_transfer_path(source_path, "source_path")
    dst = resolve_transfer_path(destination_path, "destination_path")
    return f"{TRANSFER_SCOPE_PREFIX}{src}{TRANSFER_SCOPE_SEP}{dst}"


class TransferAccessDenied(Exception):
    """Base for transfer binding failures."""


class TransferCapabilityMismatch(TransferAccessDenied):
    """Invoked capability != admitted capability."""


class TransferScopeMismatch(TransferAccessDenied):
    """Payload source/destination != admitted scope."""


class TransferOperationFailed(Exception):
    """A governed transfer failed at the adapter.

    Carries the adapter's transfer observation — failure is evidence.
    """

    def __init__(self, message: str, transfer_observation: dict[str, Any]):
        super().__init__(message)
        self.transfer_observation = transfer_observation


def bind_transfer_operation(
    admission: AdmissionRecord,
    capability_id: str,
    payload: dict[str, Any],
) -> tuple[str, str]:
    """Bind an admitted transfer to its actual source and destination.

    Returns (resolved_src, resolved_dst). Raises `TransferAccessDenied`
    (with the specific subclass) on ANY mismatch — the caller must not
    execute. Both ends are bound: a scope mismatch on EITHER end denies.
    """
    if capability_id not in TRANSFER_CAPABILITIES:
        raise TransferAccessDenied(f"unknown transfer capability {capability_id!r}")
    src = resolve_transfer_path(payload.get("source_path"), "source_path")
    dst = resolve_transfer_path(payload.get("destination_path"), "destination_path")
    if admission.capability != capability_id:
        raise TransferCapabilityMismatch(
            f"capability mismatch: invoked {capability_id!r}, admitted {admission.capability!r}"
        )
    expected = transfer_scope(src, dst)
    if admission.scope != expected:
        raise TransferScopeMismatch(
            f"scope mismatch: payload moves {src!r} -> {dst!r} "
            f"(scope {expected!r}), admitted scope {admission.scope!r}"
        )
    return src, dst


@dataclass
class TransferReceipt:
    """Signed attestation binding a governed transfer to landed bytes.

    `content_hash` is the adapter's read-back-verified DESTINATION hash —
    the receipt attests what LANDED, never merely what was sent.
    """

    receipt_id: str = field(default_factory=lambda: f"XFER-{uuid4().hex[:12]}")
    type: str = "transfer-operation"
    operation: str = ""
    source: str = ""
    destination: str = ""
    content_hash: str = ""
    bytes: int = 0
    admission_id: str = ""
    grant_id: str = ""
    extra: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=_utcnow)
    signature: str = ""

    def to_dict(self, *, include_signature: bool = True) -> dict[str, Any]:
        d = {
            "receipt_id": self.receipt_id,
            "type": self.type,
            "operation": self.operation,
            "source": self.source,
            "destination": self.destination,
            "content_hash": self.content_hash,
            "bytes": self.bytes,
            "admission_id": self.admission_id,
            "grant_id": self.grant_id,
            "extra": self.extra,
            "timestamp": self.timestamp,
        }
        if include_signature:
            d["signature"] = self.signature
        return d

    def sign(self, signer_key_pem: Optional[str] = None) -> "TransferReceipt":
        with _env_keys(signer_key_pem, None):
            self.signature = _crypto.sign_payload(_canonical(self.to_dict(include_signature=False)))
        return self


def verify_transfer_receipt_signature(
    receipt: dict[str, Any], public_key_pem: Optional[str] = None
) -> bool:
    """Verify a transfer receipt's Ed25519 signature."""
    sig = receipt.get("signature")
    if not sig:
        return False
    d = dict(receipt)
    d.pop("signature", None)
    with _env_keys(None, public_key_pem):
        return _crypto.verify_payload(_canonical(d), sig)


def verify_transfer_integrity(
    receipt: dict[str, Any],
    public_key_pem: Optional[str] = None,
) -> dict[str, Any]:
    """Recompute transfer integrity from the live destination file.

    Checks: (1) Ed25519 signature verifies; (2) the destination file
    exists and its sha256 matches the receipt's content_hash — binding the
    receipt to REAL bytes on disk, never a claim about bytes that aren't
    there; (3) the byte count matches.
    """
    if not verify_transfer_receipt_signature(receipt, public_key_pem):
        return {"ok": False, "detail": "transfer receipt signature invalid"}
    dst = receipt.get("destination", "")
    expected_hash = receipt.get("content_hash", "")
    expected_bytes = receipt.get("bytes", -1)
    if not dst or not expected_hash:
        return {"ok": False, "detail": "transfer receipt missing destination/content_hash"}
    try:
        content = Path(dst).read_bytes()
    except OSError:
        return {"ok": False, "detail": f"destination not readable: {dst}"}
    actual_hash = _sha256_hex(content)
    if actual_hash != expected_hash:
        return {"ok": False, "detail": "destination content hash mismatch (bytes tampered or moved)"}
    if len(content) != expected_bytes:
        return {"ok": False, "detail": "destination byte count mismatch"}
    return {"ok": True, "detail": "transfer integrity verified"}


def record_transfer_effect(event_log: EventLog, receipt: dict[str, Any]) -> Any:
    """Ledger a governed transfer's effect in the mission event log.

    Uses the existing TOOL_RESULT event type (actor miniConcierge-
    minitransfer); no EventType enum change, no verified component
    touched. The receipt is carried in `extra` (retrievable) and its id
    in the hashed payload.
    """
    return event_log.append(
        "TOOL_RESULT",
        TRANSFER_ISSUER,
        {"transfer_receipt_id": receipt["receipt_id"], "operation": receipt["operation"]},
        deterministic=True,
        extra={"transfer_receipt": receipt},
    )


def transfer_receipts_from_log(event_log: EventLog) -> list[dict[str, Any]]:
    """Recover transfer-operation receipts previously recorded in an event log."""
    return [
        e.extra["transfer_receipt"]
        for e in event_log.events
        if e.extra.get("transfer_receipt", {}).get("type") == "transfer-operation"
    ]


def derive_idempotency_key(capability_id: str, payload: dict[str, Any]) -> str:
    """Deterministic idempotency key for a transfer operation."""
    return _sha256_hex(_canonical({"capability": capability_id, "payload": payload}))


def execute_transfer_operation(
    *,
    adapter: Any,
    capability_id: str,
    payload: dict[str, Any],
    admission: AdmissionRecord,
    grant_ledger: GrantLedger,
    idempotency_store: IdempotencyStore,
    event_log: EventLog,
    now: Optional[datetime] = None,
    grant_public_key_pem: Optional[str] = None,
    admission_public_key_pem: Optional[str] = None,
    signer_key_pem: Optional[str] = None,
) -> tuple[Optional[dict[str, Any]], dict[str, Any]]:
    """The governed transfer path.

    bind (access control, both ends) → idempotency → `invoke_admitted`
    (admission re-checked at invoke, C5b) → signed transfer receipt →
    ledgered effect. Returns (result, receipt). A duplicate delivery
    returns (None, signed duplicate-rejection receipt) with zero
    re-execution. Raises `TransferAccessDenied` on binding mismatch and
    `UnadmittedInvocation` (carrying the signed DENY) when admission fails
    at invoke time — in both cases the adapter never executes. Adapter
    failure (the op was admitted but the bytes didn't land) raises
    `TransferOperationFailed` carrying the transfer observation.
    """
    src, dst = bind_transfer_operation(admission, capability_id, payload)

    idem_key = derive_idempotency_key(capability_id, payload)
    if idempotency_store.seen(idem_key):
        return None, duplicate_rejection_receipt(idem_key, f"transfer:{capability_id}",
                                                 signer_key_pem=signer_key_pem)

    result = invoke_admitted(
        adapter,
        capability_id,
        payload,
        admission,
        grant_ledger,
        now=now,
        grant_public_key_pem=grant_public_key_pem,
        admission_public_key_pem=admission_public_key_pem,
        signer_key_pem=signer_key_pem,
    )

    idempotency_store.check_and_record(idem_key, f"transfer:{capability_id}")

    if not result.get("ok"):
        # Admitted and invoked, but the adapter refused or failed:
        # surface its observation as evidence, never silence.
        raise TransferOperationFailed(
            f"transfer operation {capability_id} failed at the adapter: {result.get('error')}",
            result.get("transfer_observation", {}),
        )

    inner = result.get("result", {})
    receipt = (
        TransferReceipt(
            operation=capability_id,
            source=src,
            destination=dst,
            content_hash=inner.get("content_hash", ""),
            bytes=inner.get("bytes", 0),
            admission_id=admission.admission_id,
            grant_id=admission.grant_id,
            extra={"adapter_observed": result.get("transfer_observation", {})},
        )
        .sign(signer_key_pem)
        .to_dict()
    )
    record_transfer_effect(event_log, receipt)
    return result, receipt
