"""miniGovern backend — grant schema, issuance, ledger, revocation (Mission 02 / C3).

Additive MVP slice implementing the §6 "Authorize" step. Canonical grant v0
field set per ruled Q1: grant_id, principal, capability, scope,
not_before/not_after, issuer/operator identity, signature.

Signing uses the repo's Ed25519 crypto (mini_concierge.cli.core.crypto) via
its documented environment-key path; no keystore writes are performed here.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator

from mini_concierge.cli.core import crypto as _crypto


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class Grant(BaseModel):
    """Operator-issued, scope- and time-bound authorization (grant v0)."""

    grant_id: str = Field(..., min_length=1)
    principal: str = Field(..., min_length=1, description="Who is authorized")
    capability: str = Field(..., min_length=1, description="Which capability is authorized")
    scope: str = Field(..., min_length=1, description="Bounded scope of the authorization")
    not_before: str = Field(..., description="ISO-8601: grant valid from")
    not_after: str = Field(..., description="ISO-8601: grant valid until")
    issuer: str = Field(..., min_length=1, description="Operator identity issuing the grant")
    signature: str = Field(..., min_length=1, description="Ed25519 hex signature over canonical grant bytes")

    @field_validator("not_before", "not_after")
    @classmethod
    def _validate_ts(cls, v: str) -> str:
        datetime.fromisoformat(v)  # raises on malformed
        return v


class RevocationRecord(BaseModel):
    """Revocation of a previously issued grant."""

    grant_id: str = Field(..., min_length=1)
    revoked_at: str = Field(default_factory=_utcnow)
    reason: str = Field(..., min_length=1)
    issuer: str = Field(..., min_length=1)
    signature: str = Field(..., min_length=1)


def _canonical_bytes(fields: dict[str, Any]) -> bytes:
    """Deterministic canonical encoding of signature-covered fields."""
    return json.dumps(fields, sort_keys=True, separators=(",", ":")).encode("utf-8")


def canonical_grant_bytes(grant: Grant) -> bytes:
    """Deterministic canonical encoding of the grant fields covered by the
    signature (everything except `signature` itself)."""
    return _canonical_bytes(grant.model_dump(exclude={"signature"}))


def canonical_revocation_bytes(rev: RevocationRecord) -> bytes:
    return _canonical_bytes(rev.model_dump(exclude={"signature"}))


@contextmanager
def _env_keys(private_pem: Optional[str], public_pem: Optional[str]) -> Iterator[None]:
    """Temporarily deliver Ed25519 keys via the crypto module's documented
    environment path (no keystore writes)."""
    old_priv = os.environ.get("MINICONCIERGE_PRIVATE_KEY_PEM")
    old_pub = os.environ.get("MINICONCIERGE_PUBLIC_KEY_PEM")
    try:
        if private_pem is not None:
            os.environ["MINICONCIERGE_PRIVATE_KEY_PEM"] = private_pem
        if public_pem is not None:
            os.environ["MINICONCIERGE_PUBLIC_KEY_PEM"] = public_pem
        yield
    finally:
        if old_priv is None:
            os.environ.pop("MINICONCIERGE_PRIVATE_KEY_PEM", None)
        else:
            os.environ["MINICONCIERGE_PRIVATE_KEY_PEM"] = old_priv
        if old_pub is None:
            os.environ.pop("MINICONCIERGE_PUBLIC_KEY_PEM", None)
        else:
            os.environ["MINICONCIERGE_PUBLIC_KEY_PEM"] = old_pub


def issue_grant(
    *,
    principal: str,
    capability: str,
    scope: str,
    not_before: str,
    not_after: str,
    issuer: str,
    grant_id: Optional[str] = None,
    private_key_pem: Optional[str] = None,
) -> Grant:
    """Operator-signed grant issuance (§6 'Authorize'). The issuer signs the
    canonical grant bytes with Ed25519."""
    gid = grant_id or f"GRANT-{uuid4().hex[:12]}"
    fields: dict[str, Any] = {
        "grant_id": gid,
        "principal": principal,
        "capability": capability,
        "scope": scope,
        "not_before": not_before,
        "not_after": not_after,
        "issuer": issuer,
    }
    with _env_keys(private_key_pem, None):
        sig = _crypto.sign_payload(_canonical_bytes(fields))
    return Grant(**fields, signature=sig)


def verify_grant_signature(grant: Grant, public_key_pem: Optional[str] = None) -> bool:
    """Verify the grant's Ed25519 signature over its canonical bytes."""
    with _env_keys(None, public_key_pem):
        return _crypto.verify_payload(canonical_grant_bytes(grant), grant.signature)


class GrantLedger:
    """Append-only grant ledger + revocation list (JSONL, atomic writes)."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._grants: dict[str, Grant] = {}
        self._revocations: dict[str, RevocationRecord] = {}
        if self.path.exists():
            self._load()

    def _load(self) -> None:
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if rec.get("record_type") == "revocation":
                rev = RevocationRecord.model_validate(rec["record"])
                self._revocations[rev.grant_id] = rev
            else:
                grant = Grant.model_validate(rec.get("record", rec))
                self._grants[grant.grant_id] = grant

    def _append_line(self, obj: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(obj, sort_keys=True) + "\n")

    def add(self, grant: Grant) -> Grant:
        if grant.grant_id in self._grants:
            raise ValueError(f"grant {grant.grant_id!r} already recorded")
        self._grants[grant.grant_id] = grant
        self._append_line({"record_type": "grant", "record": grant.model_dump()})
        return grant

    def get(self, grant_id: str) -> Grant:
        try:
            return self._grants[grant_id]
        except KeyError as exc:
            raise KeyError(f"grant {grant_id!r} not found") from exc

    def revoke(
        self,
        grant_id: str,
        reason: str,
        issuer: str,
        private_key_pem: Optional[str] = None,
    ) -> RevocationRecord:
        self.get(grant_id)  # must exist to revoke
        if grant_id in self._revocations:
            raise ValueError(f"grant {grant_id!r} already revoked")
        rev_fields: dict[str, Any] = {
            "grant_id": grant_id,
            "revoked_at": _utcnow(),
            "reason": reason,
            "issuer": issuer,
        }
        with _env_keys(private_key_pem, None):
            sig = _crypto.sign_payload(_canonical_bytes(rev_fields))
        rev = RevocationRecord(**rev_fields, signature=sig)
        self._revocations[grant_id] = rev
        self._append_line({"record_type": "revocation", "record": rev.model_dump()})
        return rev

    def is_revoked(self, grant_id: str) -> bool:
        return grant_id in self._revocations

    def verify_revocation_signature(
        self, grant_id: str, public_key_pem: Optional[str] = None
    ) -> bool:
        rev = self._revocations[grant_id]
        with _env_keys(None, public_key_pem):
            return _crypto.verify_payload(canonical_revocation_bytes(rev), rev.signature)
