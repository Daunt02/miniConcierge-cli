"""Admission-bound adapter invocation (Mission 02 / C5b).

Additive seam: protected capability invocations must carry a valid
AdmissionRecord. Unadmitted invocations are denied with a signed record —
never executed. `AdapterBase` is NOT modified; this wrapper is the seam.

Q3 WIRED (ruled 2026-10-13): the mandatory DAG-node pre-execution hook is
`sentinel_gates.pre_execution_hook`, called below before `adapter.execute`.
In the MVP backend slice the "node" is the scheduled work item at this
seam — the single `adapter.execute()` call site in this package. The hook
runs the SENTINEL-canonical pre-execution gates C0 (Schema) → C1
(Capability) → ADMISSION; any gate failure denies and the adapter never
executes.

FP12 COMPOSITION (ruled 2026-10-21): after the SENTINEL gates pass, the
admitted call does NOT execute directly. It delegates to the canonical
governed lifecycle (`cli/core/lifecycle.run_s1_lifecycle`) via
`lifecycle_delegation.execute_via_lifecycle` — the adapter executes only
inside that boundary, under a signed canonical governance decision, and
its result is returned only from a verified, sealed run. There is no
direct-execution path and no flag to skip the delegation.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from mini_concierge.adapter_base import AdapterBase

from .admission import AdmissionRecord
from .grants import GrantLedger
from .lifecycle_delegation import LifecycleDelegationDenied, execute_via_lifecycle
from .sentinel_gates import GateDenied, pre_execution_hook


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
    lifecycle_store_dir: Optional[str] = None,
    lifecycle_policy_path: Optional[str] = None,
    lifecycle_key_path: Optional[str] = None,
    lifecycle_ceiling: str = "READ",
) -> dict[str, Any]:
    """Invoke `adapter.execute` only with valid admission, executed via
    the canonical governed lifecycle.

    SENTINEL-canonical pre-execution gates (Q3-ruled) run first via
    `pre_execution_hook`: C0 (Schema) → C1 (Capability) → ADMISSION. The
    ADMISSION stage re-validates the grant fresh at execution time
    (lookup, signature, time window, revocation, capability/scope match);
    a presented DENY record never proceeds. Any gate failure denies and the
    adapter never executes. ADMISSION failures raise UnadmittedInvocation
    carrying the signed DENY record; C0/C1 failures raise GateDenied.

    On gate success the call delegates to the canonical lifecycle
    (`lifecycle_delegation.execute_via_lifecycle`): the adapter executes
    inside `run_s1_lifecycle` under a signed canonical governance
    decision, and its result is returned only from a verified, sealed
    run. A canonical DENY or failed run raises LifecycleDelegationDenied
    (adapter errors are contained by the lifecycle as governed failure
    evidence, sealed as a tombstone — they no longer propagate raw).
    `lifecycle_store_dir` selects the canonical sealed-history store
    (default: an ephemeral store per call); `lifecycle_policy_path` /
    `lifecycle_key_path` / `lifecycle_ceiling` pass through to the
    canonical lifecycle.
    """
    try:
        _fresh_admission, _trace = pre_execution_hook(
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
    except GateDenied as exc:
        if exc.deny_record is not None:
            raise UnadmittedInvocation(str(exc), exc.deny_record) from exc
        raise

    # FP12 delegation: the admitted call executes ONLY inside the
    # canonical governed lifecycle. There is no direct adapter call here.
    result, _lifecycle_result = execute_via_lifecycle(
        adapter,
        capability_id,
        payload,
        _fresh_admission,
        store_dir=lifecycle_store_dir,
        policy_path=lifecycle_policy_path,
        key_path=lifecycle_key_path,
        ceiling=lifecycle_ceiling,
        signer_key_pem=signer_key_pem,
        admission_public_key_pem=admission_public_key_pem,
    )
    return result
