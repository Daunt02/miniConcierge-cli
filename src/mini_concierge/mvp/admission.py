"""miniGovern backend — admission-time validation (Mission 02 / C4).

Additive MVP slice implementing the §6 "Admit" step: the backend
independently validates the grant and policy immediately before protected
work. MVP admission boundary = miniGovern backend (ruled Q2).

Q3 WIRED (ruled 2026-10-13): `admit()` is the ADMISSION stage of the
SENTINEL-canonical gate sequence, slotted after C1 and before execution
(see `sentinel_gates.py`). The DAG-node pre-execution hook
(`pre_execution_hook`) calls `admit()` fresh at execution time; the signed
ALLOW/DENY records are the gate's pass/fail receipts.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from enum import Enum
from typing import Optional
from typing import TYPE_CHECKING
from uuid import uuid4

from pydantic import BaseModel, Field

from mini_concierge.cli.core import crypto as _crypto

from .grants import Grant, GrantLedger, _canonical_bytes, _env_keys, canonical_grant_bytes

if TYPE_CHECKING:  # X01: avoid import cycles; duck-typed at runtime
    from mini_concierge.cli.core.policy_compiler import EffectivePolicy


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_ts(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class AdmissionDecision(str, Enum):
    ALLOW = "ALLOW"
    DENY = "DENY"


class AdmissionRecord(BaseModel):
    """Signed allow/deny verdict from backend admission validation."""

    admission_id: str = Field(..., min_length=1)
    grant_id: str = Field(..., min_length=1)
    principal: str = Field(..., min_length=1)
    capability: str = Field(..., min_length=1)
    scope: str = Field(..., min_length=1)
    grant_not_after: str = Field(..., description="Grant expiry, for invoke-time freshness")
    decided_at: str = Field(..., description="ISO-8601 decision time")
    decision: AdmissionDecision
    reason: Optional[str] = Field(default=None, description="Deny reason; None on ALLOW")
    backend_id: str = Field(default="miniGovern-backend")
    signature: str = Field(..., min_length=1, description="Backend Ed25519 signature over canonical bytes")


def canonical_admission_bytes(rec: AdmissionRecord) -> bytes:
    payload = rec.model_dump(exclude={"signature"})
    # Enum -> value for stable canonical form
    payload["decision"] = rec.decision.value
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _admission_fields(
    grant_id: str,
    principal: str,
    capability: str,
    scope: str,
    grant_not_after: str,
    decided_at: str,
    decision: AdmissionDecision,
    reason: Optional[str],
    backend_id: str,
) -> dict:
    return {
        "admission_id": f"ADM-{uuid4().hex[:12]}",
        "grant_id": grant_id,
        "principal": principal,
        "capability": capability,
        "scope": scope,
        "grant_not_after": grant_not_after,
        "decided_at": decided_at,
        "decision": decision.value,
        "reason": reason,
        "backend_id": backend_id,
    }


def _signed_record(fields: dict, signer_key_pem: Optional[str]) -> AdmissionRecord:
    with _env_keys(signer_key_pem, None):
        sig = _crypto.sign_payload(_canonical_bytes(fields))
    fields = dict(fields)
    fields["decision"] = AdmissionDecision(fields["decision"])
    return AdmissionRecord(**fields, signature=sig)


def verify_admission_signature(rec: AdmissionRecord, public_key_pem: Optional[str] = None) -> bool:
    with _env_keys(None, public_key_pem):
        return _crypto.verify_payload(canonical_admission_bytes(rec), rec.signature)


def admit(
    grant_id: str,
    capability: str,
    scope: str,
    grant_ledger: GrantLedger,
    *,
    now: Optional[datetime] = None,
    grant_public_key_pem: Optional[str] = None,
    signer_key_pem: Optional[str] = None,
    backend_id: str = "miniGovern-backend",
    policy: Optional["EffectivePolicy"] = None,
    adapter_id: Optional[str] = None,
) -> AdmissionRecord:
    """Backend admission validation: grant lookup → signature → time window →
    revocation → capability/scope match → [effective policy] → signed
    allow/deny record.

    Independent of the issuer: the backend re-validates everything at
    admission time. A DENY record is itself the signed error receipt.

    X01 (miniGovern consolidation): the optional ``policy`` is the
    dev-lineage ``EffectivePolicy`` (MC-070) evaluated *behind* the admission
    boundary — the grant says who may act, the policy says what the system
    permits at all (deny-by-default adapter allow-list). Omitted by default;
    existing callers are unaffected.
    """
    now = now or _utcnow()
    decided_at = now.isoformat()

    def deny(reason: str, grant: Optional[Grant] = None) -> AdmissionRecord:
        return _signed_record(
            _admission_fields(
                grant_id=grant_id,
                principal=grant.principal if grant else "unknown",
                capability=capability,
                scope=scope,
                grant_not_after=grant.not_after if grant else "",
                decided_at=decided_at,
                decision=AdmissionDecision.DENY,
                reason=reason,
                backend_id=backend_id,
            ),
            signer_key_pem,
        )

    # 1. Grant lookup.
    try:
        grant = grant_ledger.get(grant_id)
    except KeyError:
        return deny("unknown grant: no such grant_id in the ledger")

    # 2. Signature verification (independent of the issuer).
    with _env_keys(None, grant_public_key_pem):
        if not _crypto.verify_payload(canonical_grant_bytes(grant), grant.signature):
            return deny("grant signature invalid", grant)

    # 3. Time window.
    if _parse_ts(grant.not_before) > now:
        return deny("grant not yet valid (not_before in the future)", grant)
    if _parse_ts(grant.not_after) <= now:
        return deny("grant expired (not_after passed)", grant)

    # 4. Revocation.
    if grant_ledger.is_revoked(grant_id):
        return deny("grant revoked", grant)

    # 5. Capability match (exact).
    if grant.capability != capability:
        return deny(
            f"capability mismatch: grant allows {grant.capability!r}, "
            f"requested {capability!r}",
            grant,
        )

    # 6. Scope match (exact; MVP rule).
    if grant.scope != scope:
        return deny(
            f"scope mismatch: grant scopes {grant.scope!r}, requested {scope!r}",
            grant,
        )

    # 7. EffectivePolicy (optional; X01). System-level constraint behind the
    #    admission boundary: deny-by-default adapter allow-list. Evaluated
    #    after grant validation so deny-reason precedence is stable.
    if policy is not None and adapter_id is not None:
        if not policy.allows_adapter(adapter_id):
            return deny(
                f"adapter {adapter_id!r} denied by effective policy "
                f"(not in allow-list; policy {policy.policy_id})",
                grant,
            )

    return _signed_record(
        _admission_fields(
            grant_id=grant_id,
            principal=grant.principal,
            capability=capability,
            scope=scope,
            grant_not_after=grant.not_after,
            decided_at=decided_at,
            decision=AdmissionDecision.ALLOW,
            reason=None,
            backend_id=backend_id,
        ),
        signer_key_pem,
    )
