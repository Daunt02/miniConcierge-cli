"""Governed data-access contracts (Expansion X05 / miniData).

The gap this closes: adapter invocations that persist or read data had no
access-control layer and no integrity story. `admit()` matches capability +
scope exactly, but nothing bound the *operation's actual target* (the
namespace inside the payload) to the *admitted scope*. A grant scoped to
`data:ledger` could have its payload retargeted at `data:secrets` after a
passing admission — the seam below closes that binding gap.

Contracts:
- Canonical data scope form: ``data:<namespace>`` (exact-match with
  `admit()`'s scope semantics; namespaces may not contain `:`).
- `bind_data_operation()`: binds (admission, capability, payload-namespace)
  — the access-control check. Any mismatch denies with zero executions.
- `DataReceipt`: signed, content-hashed receipt per data operation.
- `execute_data_operation()`: the composed governed path —
  bind → idempotency → `invoke_admitted` (admission re-checked at invoke,
  C5b) → signed receipt → ledgered effect (event log, TOOL_RESULT).
- `verify_data_integrity()`: recompute the content hash from the live
  adapter store; tombstone (delete) receipts verify by absence.

`sql_adapter` was deliberately NOT conformed here: it was a non-AdapterBase
print stub with no persistence semantics (conforming it would have
manufactured a receipt for a write that never happened — verification
theater). Ruled Q-X05-1 (2026-10-15): RETIRED in favor of `DataAdapter`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import uuid4

from mini_concierge.cli.core import crypto as _crypto
from mini_concierge.cli.core.event_log import EventLog

from .admission import AdmissionDecision, AdmissionRecord
from .grants import GrantLedger, _env_keys
from .idempotency import IdempotencyStore, duplicate_rejection_receipt
from .invoke import UnadmittedInvocation, invoke_admitted


DATA_SCOPE_PREFIX = "data:"
DATA_ISSUER = "miniConcierge-minidata"


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


class DataAccessDenied(Exception):
    """Base: a data operation was denied before execution. Zero side effects."""


class DataScopeMismatch(DataAccessDenied):
    """The payload's namespace does not match the admitted scope."""


class DataCapabilityMismatch(DataAccessDenied):
    """The invoked capability does not match the admitted capability."""


def data_scope(namespace: str) -> str:
    """Canonical scope string for a data namespace: ``data:<namespace>``."""
    if not isinstance(namespace, str) or not namespace:
        raise ValueError("namespace must be a non-empty string")
    if ":" in namespace:
        raise ValueError("namespace must not contain ':' (scope form is data:<namespace>)")
    return f"{DATA_SCOPE_PREFIX}{namespace}"


def bind_data_operation(
    admission: AdmissionRecord,
    capability_id: str,
    payload: dict[str, Any],
) -> str:
    """Bind an admitted operation to its actual target namespace.

    Returns the bound namespace. Raises `DataAccessDenied` (with the
    specific subclass) on ANY mismatch — the caller must not execute.
    This is defense-in-depth behind `admit()`: admission validated the
    grant; this validates that the payload targets what was admitted.

    Deliberately does NOT check the admission decision: a DENY admission
    binds (or mismatches) on its carried capability/scope, and the denial
    itself is enforced at the invoke seam — `invoke_admitted` raises
    `UnadmittedInvocation` carrying the signed DENY record, so the denial
    evidence is preserved instead of being shadowed by a binding error.
    """
    namespace = payload.get("namespace")
    if not isinstance(namespace, str) or not namespace:
        raise DataAccessDenied("data operation payload missing non-empty 'namespace'")
    if admission.capability != capability_id:
        raise DataCapabilityMismatch(
            f"capability mismatch: invoked {capability_id!r}, admitted {admission.capability!r}"
        )
    expected = data_scope(namespace)
    if admission.scope != expected:
        raise DataScopeMismatch(
            f"scope mismatch: payload targets namespace {namespace!r} "
            f"(scope {expected!r}), admitted scope {admission.scope!r}"
        )
    return namespace


def content_hash(namespace: str, key: str, value: Any) -> str:
    """Deterministic content hash for a stored (namespace, key, value)."""
    return hashlib.sha256(_canonical({"namespace": namespace, "key": key, "value": value})).hexdigest()


@dataclass
class DataReceipt:
    """Signed receipt for one governed data operation."""

    receipt_id: str = field(default_factory=lambda: f"DREC-{uuid4().hex[:12]}")
    operation: str = ""
    namespace: str = ""
    key: str = ""
    effect: str = ""  # "stored" | "read" | "deleted"
    content_hash: str = ""
    admission_id: str = ""
    grant_id: str = ""
    issued_at: str = field(default_factory=_utcnow)
    issuer: str = DATA_ISSUER
    signature: str = ""

    def to_dict(self, *, include_signature: bool = True) -> dict[str, Any]:
        d = {
            "receipt_id": self.receipt_id,
            "type": "data-operation",
            "operation": self.operation,
            "namespace": self.namespace,
            "key": self.key,
            "effect": self.effect,
            "content_hash": self.content_hash,
            "admission_id": self.admission_id,
            "grant_id": self.grant_id,
            "issued_at": self.issued_at,
            "issuer": self.issuer,
        }
        if include_signature:
            d["signature"] = self.signature
        return d

    def sign(self, signer_key_pem: Optional[str] = None) -> "DataReceipt":
        with _env_keys(signer_key_pem, None):
            self.signature = _crypto.sign_payload(_canonical(self.to_dict(include_signature=False)))
        return self


def verify_data_receipt_signature(receipt: dict[str, Any], public_key_pem: Optional[str] = None) -> bool:
    """Verify a data receipt's Ed25519 signature."""
    sig = receipt.get("signature")
    if not sig:
        return False
    fields = {k: v for k, v in receipt.items() if k != "signature"}
    with _env_keys(None, public_key_pem):
        return _crypto.verify_payload(_canonical(fields), sig)


def verify_data_integrity(
    receipt: dict[str, Any],
    adapter: Any,
    *,
    signer_public_key_pem: Optional[str] = None,
) -> dict[str, Any]:
    """Recompute a data receipt's content hash from the live adapter store.

    - effect "stored"/"read": the key must be present and its recomputed
      hash must equal the receipt's.
    - effect "deleted": the key must be ABSENT (tombstone verified by
      absence).
    Returns {"ok", "detail"} — never raises on a bad receipt.
    """
    try:
        namespace = receipt["namespace"]
        key = receipt["key"]
        effect = receipt["effect"]
        claimed = receipt["content_hash"]
    except KeyError as exc:
        return {"ok": False, "detail": f"receipt missing field: {exc}"}

    if signer_public_key_pem is not None and not verify_data_receipt_signature(
        receipt, signer_public_key_pem
    ):
        return {"ok": False, "detail": "receipt signature invalid"}

    try:
        current = adapter.snapshot(namespace)
    except Exception as exc:  # adapter must expose snapshot(); a broken one fails the check
        return {"ok": False, "detail": f"adapter snapshot failed: {exc}"}

    if effect == "deleted":
        if key in current:
            return {"ok": False, "detail": f"tombstone violated: {key!r} present in {namespace!r}"}
        return {"ok": True, "detail": f"tombstone holds: {key!r} absent from {namespace!r}"}

    if effect in ("stored", "read"):
        if key not in current:
            return {"ok": False, "detail": f"key {key!r} absent from {namespace!r}"}
        recomputed = content_hash(namespace, key, current[key])
        if recomputed != claimed:
            return {"ok": False, "detail": "content hash mismatch: stored value differs from receipt"}
        return {"ok": True, "detail": f"content hash matches for {namespace!r}/{key!r}"}

    return {"ok": False, "detail": f"unknown receipt effect {effect!r}"}


def record_data_effect(event_log: EventLog, receipt: dict[str, Any]) -> Any:
    """Ledger a data-operation effect in the mission event log.

    Uses the existing TOOL_RESULT event type (actor miniConcierge-minidata);
    no EventType enum change, no verified component touched. The receipt is
    carried in `extra` (retrievable) and its id in the hashed payload.
    """
    return event_log.append(
        "TOOL_RESULT",
        DATA_ISSUER,
        {"data_receipt_id": receipt["receipt_id"], "operation": receipt["operation"]},
        deterministic=True,
        extra={"data_receipt": receipt},
    )


def data_receipts_from_log(event_log: EventLog) -> list[dict[str, Any]]:
    """Recover data-operation receipts previously recorded in an event log."""
    return [
        e.extra["data_receipt"]
        for e in event_log.events
        if e.extra.get("data_receipt", {}).get("type") == "data-operation"
    ]


def derive_idempotency_key(capability_id: str, payload: dict[str, Any]) -> str:
    """Deterministic idempotency key for a data operation.

    An explicit `payload["idempotency_key"]` wins (caller-assigned). Otherwise
    derived from (capability, namespace, key) — plus the value hash for
    writes, so two different values written to the same key are NOT treated
    as duplicates of each other.
    """
    explicit = payload.get("idempotency_key")
    if isinstance(explicit, str) and explicit.strip():
        return explicit
    namespace = payload.get("namespace", "")
    key = payload.get("key", "")
    if capability_id == "data.write" and "value" in payload:
        vh = hashlib.sha256(_canonical(payload["value"])).hexdigest()[:16]
        return f"data:{capability_id}:{namespace}:{key}:{vh}"
    return f"data:{capability_id}:{namespace}:{key}"


def execute_data_operation(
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
    """The governed data-operation path.

    bind (access control) → idempotency → `invoke_admitted` (admission
    re-checked at invoke, C5b) → signed content-hashed receipt → ledgered
    effect. Returns (result, receipt). A duplicate delivery returns
    (None, signed duplicate-rejection receipt) with zero re-execution.
    Raises `DataAccessDenied` on binding mismatch and `UnadmittedInvocation`
    (carrying the signed DENY) when admission fails at invoke time — in both
    cases the adapter never executes.
    """
    namespace = bind_data_operation(admission, capability_id, payload)

    idem_key = derive_idempotency_key(capability_id, payload)
    if idempotency_store.seen(idem_key):
        return None, duplicate_rejection_receipt(idem_key, f"data:{capability_id}",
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

    idempotency_store.check_and_record(idem_key, f"data:{capability_id}")

    key = payload["key"]
    effect = result.get("effect", "stored")
    receipt = (
        DataReceipt(
            operation=capability_id,
            namespace=namespace,
            key=key,
            effect=effect,
            content_hash=content_hash(namespace, key, result.get("value")),
            admission_id=admission.admission_id,
            grant_id=admission.grant_id,
        )
        .sign(signer_key_pem)
        .to_dict()
    )
    record_data_effect(event_log, receipt)
    return result, receipt
