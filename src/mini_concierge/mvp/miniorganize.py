"""Governed organize operations (Expansion X10 / miniOrganize).

miniOrganize was NOT-FOUND on main — this slice is green-field, and until
it the subsystem carried explicit fail-closed NOT-IMPLEMENTED status. Its
MVP role is bounded artifact organization under DEFINED POLICIES (the
plan's "Classification slice"). This module puts the new `OrganizeAdapter`
behind the proven contracts:

- Canonical scope form: ``organize:<namespace>`` (exact-match with
  `admit()`'s scope semantics). The scope binds the organization target:
  a grant for ``organize:media`` cannot be retargeted at
  ``organize:secrets`` (the X05–X09 binding discipline).
- `bind_organize_operation()`: binds (admission, capability, payload
  namespace) — the access-control check. Deliberately does NOT check the
  admission decision (X05 D-X05-3 precedent): denial is enforced at the
  invoke seam as `UnadmittedInvocation` carrying the signed DENY, so
  denial evidence is never shadowed by a binding error.
- `OrganizeReceipt`: the MVP's Ed25519-signed attestation binding
  (operation, namespace, policy_id, policy_hash, placement,
  placement_hash, admission_id, grant_id). The policy travels in the
  receipt (`extra`) — placement is attested WITH the policy that produced
  it, never decoupled from it.
- `execute_organize_operation()`: bind → idempotency → `invoke_admitted`
  (admission re-checked at invoke, C5b) → signed receipt → ledgered
  effect (event log, TOOL_RESULT). Adapter failure surfaces as
  `OrganizeOperationFailed` carrying the observation — failure is
  evidence, never silence.
- `verify_organize_integrity()`: recomputes organization integrity from
  live state — signature, policy hash, placement hash, deterministic
  re-classification from the receipt's policy + artifacts, and (when the
  adapter is supplied) agreement of the live registry with the placement.
  The receipt must match REAL organization state, never a claim about
  state that isn't there.
- Scope honesty (D-X10): the scope binds the collection namespace, an
  in-memory registry key — not filesystem paths, not remote systems.
  There is no semantic auto-classification in this slice (recorded future
  slice); matching inspects only caller-supplied artifact fields.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import uuid4

from mini_concierge.adapters.organize_adapter import (
    classify_artifacts,
    policy_hash,
)
from mini_concierge.cli.core import crypto as _crypto
from mini_concierge.cli.core.event_log import EventLog

from .admission import AdmissionRecord
from .grants import GrantLedger, _env_keys
from .idempotency import IdempotencyStore, duplicate_rejection_receipt
from .invoke import invoke_admitted

ORGANIZE_SCOPE_PREFIX = "organize:"
ORGANIZE_ISSUER = "miniConcierge-miniorganize"

ORGANIZE_CAPABILITIES = ("organize.classify", "organize.apply")


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def resolve_organize_namespace(namespace: Any, field_name: str = "namespace") -> str:
    """Resolve a payload organization namespace to its canonical form."""
    if not isinstance(namespace, str) or not namespace:
        raise ValueError(f"{field_name} must be a non-empty string")
    if ":" in namespace:
        raise ValueError(
            f"{field_name} must not contain ':' "
            "(scope form is organize:<namespace>)"
        )
    return namespace


def organize_scope(namespace: str) -> str:
    """Canonical scope string for organization: ``organize:<namespace>``."""
    return f"{ORGANIZE_SCOPE_PREFIX}{resolve_organize_namespace(namespace)}"


class OrganizeAccessDenied(Exception):
    """Base for organize binding failures."""


class OrganizeCapabilityMismatch(OrganizeAccessDenied):
    """Invoked capability != admitted capability."""


class OrganizeScopeMismatch(OrganizeAccessDenied):
    """Payload namespace != admitted scope."""


class OrganizeOperationFailed(Exception):
    """A governed organize operation failed at the adapter.

    Carries the adapter's organize observation — failure is evidence.
    """

    def __init__(self, message: str, organize_observation: dict[str, Any]):
        super().__init__(message)
        self.organize_observation = organize_observation


def bind_organize_operation(
    admission: AdmissionRecord,
    capability_id: str,
    payload: dict[str, Any],
) -> str:
    """Bind an admitted organize operation to its actual namespace.

    Returns the resolved namespace. Raises `OrganizeAccessDenied` (with
    the specific subclass) on ANY mismatch — the caller must not execute.
    """
    if capability_id not in ORGANIZE_CAPABILITIES:
        raise OrganizeAccessDenied(f"unknown organize capability {capability_id!r}")
    try:
        namespace = resolve_organize_namespace(payload.get("namespace"))
    except ValueError as exc:
        # Malformed namespace is a binding failure, not a crash.
        raise OrganizeAccessDenied(str(exc)) from exc
    if admission.capability != capability_id:
        raise OrganizeCapabilityMismatch(
            f"capability mismatch: invoked {capability_id!r}, admitted {admission.capability!r}"
        )
    expected = organize_scope(namespace)
    if admission.scope != expected:
        raise OrganizeScopeMismatch(
            f"scope mismatch: payload organizes {namespace!r} "
            f"(scope {expected!r}), admitted scope {admission.scope!r}"
        )
    return namespace


@dataclass
class OrganizeReceipt:
    """Signed attestation binding a governed organize operation to real state.

    `placement_hash` is the sha256 of the canonical placement the adapter
    reported; `policy_hash` versions the policy that produced it. The
    receipt attests organization that REALLY happened, never merely what
    was intended.
    """

    receipt_id: str = field(default_factory=lambda: f"ORG-{uuid4().hex[:12]}")
    type: str = "organize-operation"
    operation: str = ""
    namespace: str = ""
    policy_id: str = ""
    policy_hash: str = ""
    placement: dict[str, str] = field(default_factory=dict)
    placement_hash: str = ""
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
            "namespace": self.namespace,
            "policy_id": self.policy_id,
            "policy_hash": self.policy_hash,
            "placement": self.placement,
            "placement_hash": self.placement_hash,
            "admission_id": self.admission_id,
            "grant_id": self.grant_id,
            "extra": self.extra,
            "timestamp": self.timestamp,
        }
        if include_signature:
            d["signature"] = self.signature
        return d

    def sign(self, signer_key_pem: Optional[str] = None) -> "OrganizeReceipt":
        with _env_keys(signer_key_pem, None):
            self.signature = _crypto.sign_payload(_canonical(self.to_dict(include_signature=False)))
        return self


def verify_organize_receipt_signature(
    receipt: dict[str, Any], public_key_pem: Optional[str] = None
) -> bool:
    """Verify an organize receipt's Ed25519 signature."""
    sig = receipt.get("signature")
    if not sig:
        return False
    d = dict(receipt)
    d.pop("signature", None)
    with _env_keys(None, public_key_pem):
        return _crypto.verify_payload(_canonical(d), sig)


def verify_organize_integrity(
    receipt: dict[str, Any],
    public_key_pem: Optional[str] = None,
    adapter: Any = None,
) -> dict[str, Any]:
    """Recompute organize integrity from the receipt and live state.

    Checks: (1) Ed25519 signature verifies; (2) policy_hash matches the
    sha256 of the receipt's carried policy; (3) placement_hash matches the
    sha256 of the canonical placement; (4) when the receipt carries
    artifacts (classify), deterministic re-classification from (policy,
    artifacts) reproduces the placement — placement is attested WITH the
    policy that produced it (skipped honestly, and named in `checks`, for
    apply receipts, which carry placement but not artifacts); (5) when an
    adapter is supplied, the live registry state for the namespace agrees
    with the placement. Returns {"ok", "detail", "checks"} naming what ran.
    """
    checks: list[str] = []
    if not verify_organize_receipt_signature(receipt, public_key_pem):
        return {"ok": False, "detail": "organize receipt signature invalid", "checks": ["signature"]}
    checks.append("signature")
    extra = receipt.get("extra", {}) or {}
    policy = extra.get("policy")
    artifacts = extra.get("artifacts")
    placement = receipt.get("placement", {}) or {}
    if not isinstance(policy, dict) or "rules" not in policy:
        return {"ok": False, "detail": "organize receipt missing policy", "checks": checks}
    if policy_hash(policy) != receipt.get("policy_hash", ""):
        return {"ok": False, "detail": "policy hash mismatch (policy changed after receipt)", "checks": checks + ["policy_hash"]}
    checks.append("policy_hash")
    if _sha256_hex(_canonical(placement)) != receipt.get("placement_hash", ""):
        return {"ok": False, "detail": "placement hash mismatch", "checks": checks + ["placement_hash"]}
    checks.append("placement_hash")
    if isinstance(artifacts, list):
        # Deterministic re-classification: placement is attested WITH the
        # policy that produced it. (classify receipts always carry the
        # artifacts; apply receipts carry placement only — the check is
        # skipped, never fabricated, and `checks` says so.)
        try:
            recomputed = classify_artifacts(policy, artifacts)
        except ValueError as exc:
            return {"ok": False, "detail": f"re-classification failed: {exc}", "checks": checks}
        if recomputed != placement:
            return {"ok": False, "detail": "deterministic re-classification disagrees with receipt placement", "checks": checks + ["determinism"]}
        checks.append("determinism")
    if adapter is not None:
        live = adapter.registry_snapshot(receipt.get("namespace", ""))
        for aid, coll in placement.items():
            if live.get(aid) != coll:
                return {
                    "ok": False,
                    "detail": f"live registry disagrees with receipt for {aid!r}",
                    "checks": checks + ["live_state"],
                }
        checks.append("live_state")
    return {"ok": True, "detail": "organize integrity verified", "checks": checks}


def record_organize_effect(event_log: EventLog, receipt: dict[str, Any]) -> Any:
    """Ledger a governed organize operation's effect in the mission event log.

    Uses the existing TOOL_RESULT event type (actor miniConcierge-
    miniorganize); no EventType enum change, no verified component
    touched. The receipt is carried in `extra` (retrievable) and its id
    in the hashed payload.
    """
    return event_log.append(
        "TOOL_RESULT",
        ORGANIZE_ISSUER,
        {"organize_receipt_id": receipt["receipt_id"], "operation": receipt["operation"]},
        deterministic=True,
        extra={"organize_receipt": receipt},
    )


def organize_receipts_from_log(event_log: EventLog) -> list[dict[str, Any]]:
    """Recover organize-operation receipts previously recorded in an event log."""
    return [
        e.extra["organize_receipt"]
        for e in event_log.events
        if e.extra.get("organize_receipt", {}).get("type") == "organize-operation"
    ]


def derive_idempotency_key(capability_id: str, payload: dict[str, Any]) -> str:
    """Deterministic idempotency key for an organize operation."""
    return _sha256_hex(_canonical({"capability": capability_id, "payload": payload}))


def execute_organize_operation(
    *,
    adapter: Any,
    capability_id: str,
    payload: dict[str, Any],
    admission: AdmissionRecord,
    grant_ledger: GrantLedger,
    idempotency_store: IdempotencyStore,
    event_log: EventLog,
    now: Any = None,
    grant_public_key_pem: Optional[str] = None,
    admission_public_key_pem: Optional[str] = None,
    signer_key_pem: Optional[str] = None,
) -> tuple[Optional[dict[str, Any]], dict[str, Any]]:
    """The governed organize path.

    bind (access control) → idempotency → `invoke_admitted` (admission
    re-checked at invoke, C5b) → signed organize receipt → ledgered
    effect. Returns (result, receipt). A duplicate delivery returns (None,
    signed duplicate-rejection receipt) with zero re-execution. Raises
    `OrganizeAccessDenied` on binding mismatch and `UnadmittedInvocation`
    (carrying the signed DENY) when admission fails at invoke time — in
    both cases the adapter never executes. Adapter failure (the op was
    admitted but the organization didn't land) raises
    `OrganizeOperationFailed` carrying the organize observation.
    """
    namespace = bind_organize_operation(admission, capability_id, payload)

    idem_key = derive_idempotency_key(capability_id, payload)
    if idempotency_store.seen(idem_key):
        return None, duplicate_rejection_receipt(idem_key, f"organize:{capability_id}",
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

    idempotency_store.check_and_record(idem_key, f"organize:{capability_id}")

    if not result.get("ok"):
        # Admitted and invoked, but the adapter refused or failed:
        # surface its observation as evidence, never silence.
        raise OrganizeOperationFailed(
            f"organize operation {capability_id} failed at the adapter: {result.get('error')}",
            result.get("organize_observation", {}),
        )

    inner = result.get("result", {})
    policy = payload.get("policy", {})
    # Artifacts ride along only when the payload carried them (classify):
    # the determinism re-check recomputes from them. Apply payloads carry
    # placement, not artifacts — the check is skipped honestly there.
    extra = {
        "policy": policy,
        "adapter_observed": result.get("organize_observation", {}),
    }
    if "artifacts" in payload:
        extra["artifacts"] = payload["artifacts"]
    receipt = (
        OrganizeReceipt(
            operation=capability_id,
            namespace=namespace,
            policy_id=str(policy.get("policy_id", "")),
            policy_hash=inner.get("policy_hash", policy_hash(policy) if isinstance(policy, dict) else ""),
            placement=dict(inner.get("placement", {})),
            placement_hash=_sha256_hex(_canonical(inner.get("placement", {}))),
            admission_id=admission.admission_id,
            grant_id=admission.grant_id,
            extra=extra,
        )
        .sign(signer_key_pem)
        .to_dict()
    )
    record_organize_effect(event_log, receipt)
    return result, receipt
