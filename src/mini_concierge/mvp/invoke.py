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
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from typing import TYPE_CHECKING

from mini_concierge.adapter_base import AdapterBase

from .admission import AdmissionRecord
from .grants import GrantLedger
from .sentinel_gates import GateDenied, pre_execution_hook

if TYPE_CHECKING:  # X01: avoid import cycles; duck-typed at runtime
    from mini_concierge.sentinel.epistemic_causal import DualControlGate


class UnadmittedInvocation(Exception):
    """Raised when an adapter invocation lacks valid admission. Carries the
    signed DENY admission record as the error receipt."""

    def __init__(self, message: str, deny_record: AdmissionRecord):
        super().__init__(message)
        self.deny_record = deny_record


class DualControlHalt(Exception):
    """Raised when a required dual-control gate does not pass.

    X01 (miniGovern consolidation): distinct from UnadmittedInvocation —
    admission passed; the multi-party halt is a *complementary* constraint
    evaluated behind the admission boundary, reusing the proven
    DualControlGate mechanism unchanged. The adapter never executes.
    """

    def __init__(self, message: str, gate_result: dict):
        super().__init__(message)
        self.gate_result = gate_result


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
    dual_control_gate: Optional["DualControlGate"] = None,
    dual_control_tx: Optional[str] = None,
) -> dict[str, Any]:
    """Invoke `adapter.execute` only with valid admission.

    SENTINEL-canonical pre-execution gates (Q3-ruled) run first via
    `pre_execution_hook`: C0 (Schema) → C1 (Capability) → ADMISSION. The
    ADMISSION stage re-validates the grant fresh at execution time
    (lookup, signature, time window, revocation, capability/scope match);
    a presented DENY record never proceeds. Any gate failure denies and the
    adapter never executes. ADMISSION failures raise UnadmittedInvocation
    carrying the signed DENY record; C0/C1 failures raise GateDenied.

    X01: when ``dual_control_gate`` is provided, the proven multi-party halt
    is evaluated behind the admission boundary after ADMISSION passes — the
    caller decides when dual control applies by providing the gate (no grant
    schema change). Insufficient approvals raise DualControlHalt and the
    adapter never executes. Omitted by default; existing callers unaffected.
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

    # X01: optional dual-control halt behind the admission boundary.
    if dual_control_gate is not None:
        if dual_control_tx is None:
            raise DualControlHalt(
                "dual-control gate provided without a transaction id",
                {"passed": False, "reason": "missing transaction id"},
            )
        gate_result = dual_control_gate.evaluate_gate(dual_control_tx, "TRANSACT")
        if not gate_result.get("passed"):
            raise DualControlHalt(
                f"dual-control halt: {gate_result.get('reason')}",
                gate_result,
            )

    return adapter.execute(capability_id, payload)
