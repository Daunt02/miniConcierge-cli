"""Admission-bound adapter invocation (Mission 02 / C5b).

Additive seam: protected capability invocations must carry a valid
AdmissionRecord. Unadmitted invocations are denied with a signed record —
never executed. `AdapterBase` is NOT modified; this wrapper is the seam.

NOTE (Q3): placement of the mandatory pre-execution hook in the gate
sequence / DAG-node execution path is BLOCKED on the open Q3 ruling. This
seam provides the adapter-level enforcement point the wiring will call.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, NoReturn, Optional

from mini_concierge.adapter_base import AdapterBase

from .admission import (
    AdmissionDecision,
    AdmissionRecord,
    admit,
    verify_admission_signature,
)
from .grants import GrantLedger


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_ts(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class UnadmittedInvocation(Exception):
    """Raised when an adapter invocation lacks valid admission. Carries the
    signed DENY admission record as the error receipt."""

    def __init__(self, message: str, deny_record: AdmissionRecord):
        super().__init__(message)
        self.deny_record = deny_record


def invoke_admitted(
    adapter: AdapterBase,
    capability_id: str,
    payload: dict[str, Any],
    admission: AdmissionRecord,
    grant_ledger: GrantLedger,
    *,
    now: Optional[datetime] = None,
    grant_public_key_pem: Optional[str] = None,
    admission_public_key_pem: Optional[str] = None,
    signer_key_pem: Optional[str] = None,
) -> dict[str, Any]:
    """Invoke `adapter.execute` only with valid admission.

    Checks (in order): admission record is ALLOW; capability matches;
    admission signature valid; grant not expired since admission. Any failure
    re-runs `admit()` for the authoritative signed DENY verdict and raises
    UnadmittedInvocation carrying it.
    """
    now = now or _utcnow()

    def _deny() -> NoReturn:
        rec = admit(
            admission.grant_id,
            capability_id,
            admission.scope,
            grant_ledger,
            now=now,
            grant_public_key_pem=grant_public_key_pem,
            signer_key_pem=signer_key_pem,
        )
        raise UnadmittedInvocation(
            f"unadmitted invocation of {capability_id!r}: {rec.reason}", rec
        )

    if admission.decision != AdmissionDecision.ALLOW:
        _deny()
    if admission.capability != capability_id:
        _deny()
    if not verify_admission_signature(admission, admission_public_key_pem):
        _deny()
    if admission.grant_not_after and _parse_ts(admission.grant_not_after) <= now:
        _deny()
    # Revocation is re-checked against the ledger at invoke time: a grant
    # revoked between admission and invocation must not execute.
    if grant_ledger.is_revoked(admission.grant_id):
        _deny()

    return adapter.execute(capability_id, payload)
