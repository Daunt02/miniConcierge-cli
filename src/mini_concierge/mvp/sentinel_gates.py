"""SENTINEL-canonical gate sequence for the MVP reference mission (Mission 02 / C4 wiring, ruled Q3).

Canonical order (SENTINEL v1.0.0-beta §1 — ruled canonical for the MVP
reference mission 2026-10-13):

    C0 Schema → C1 Capability → ADMISSION → C2 Resource → C3 Security →
    C4 Determinism → C5 Auditing → execution

The ADMISSION stage is the ruled Q3 slot: after C1, before execution. It is
a NAMED stage, not a C-number, so numbering stays clear of the deferred
miniCube C0–C7 series (accepted §9 — not touched, not reused).

SCOPE NOTES (read before modifying):
- This module does NOT modify `cli/core/gate_engine.py`. That module
  implements the legacy deontic C0–C4 pipeline
  (intake/integrity/budget/execute/finalize) — a different vocabulary and a
  verified component used by `minitest_engine.py`. Per the Q3 ruling,
  SENTINEL C0–C5 is canonical *for the MVP reference mission*; the legacy
  pipeline is left untouched for its existing callers. "Aligning" here
  means the MVP path follows SENTINEL's order and naming — not rewriting
  the legacy engine.
- `run_pre_execution_gates()` / `pre_execution_hook()` execute the
  pre-execution prefix with REAL checks: C0 validates the payload against
  the capability's declared input schema (jsonschema); C1 fails on unknown
  CapabilityID per spec §4; ADMISSION runs the `admit()` backend validation
  fresh. C2–C5 have no MVP implementation; per the accepted proposal §5
  they carry explicit NOT_IMPLEMENTED status and do not block the mission
  (they are not genuine dependencies of the test-adapter reference
  mission). Nothing here is a stub that passes silently.
- In the MVP backend slice the "DAG node" is the scheduled work item at the
  adapter invocation seam: `invoke_admitted()` is the single
  `adapter.execute()` call site in this package, and it calls
  `pre_execution_hook()` — the mandatory pre-execution hook — before any
  protected execution.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

import jsonschema

from .admission import (
    AdmissionDecision,
    AdmissionRecord,
    admit,
    verify_admission_signature,
)
from .grants import GrantLedger


# Canonical SENTINEL C0–C5 order with the ruled ADMISSION slot.
# ADMISSION is deliberately not a C-number: the deferred miniCube C0–C7
# series (accepted §9) must not collide with MVP gate numbering.
SENTINEL_SEQUENCE: tuple[tuple[str, str], ...] = (
    ("C0", "Schema"),
    ("C1", "Capability"),
    ("ADMISSION", "Admission"),  # ruled Q3 slot: after C1, before execution
    ("C2", "Resource"),
    ("C3", "Security"),
    ("C4", "Determinism"),
    ("C5", "Auditing"),
)

# Implementation status per stage in the MVP backend slice.
STAGE_IMPLEMENTATION: dict[str, str] = {
    "C0": "IMPLEMENTED",        # payload vs declared input schema (jsonschema)
    "C1": "IMPLEMENTED",        # capability registered in adapter metadata
    "ADMISSION": "IMPLEMENTED",  # admit() backend validation, signed ALLOW/DENY
    "C2": "NOT_IMPLEMENTED",    # no budget engine in the MVP slice
    "C3": "NOT_IMPLEMENTED",    # no RBAC/JWT layer in the MVP slice
    "C4": "NOT_IMPLEMENTED",    # determinism by test assertion (C5c), not a gate
    "C5": "NOT_IMPLEMENTED",    # audit trail via event log + receipts, not a gate
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class GateDenied(Exception):
    """Raised when a pre-execution gate fails.

    Carries the gate trace (list of stage dicts, in execution order).
    For ADMISSION failures, `deny_record` is the signed DENY
    AdmissionRecord — the error receipt. The caller must not execute.
    """

    def __init__(
        self,
        message: str,
        trace: list[dict[str, Any]],
        deny_record: Optional[AdmissionRecord] = None,
    ):
        super().__init__(message)
        self.trace = trace
        self.deny_record = deny_record


def _trace_entry(
    stage: str,
    name: str,
    allowed: bool,
    status: str,
    reason: str,
) -> dict[str, Any]:
    return {
        "stage": stage,
        "name": name,
        "allowed": allowed,
        "status": status,  # PASS | FAIL | NOT_APPLICABLE
        "reason": reason,
    }


def _gate_c0_schema(adapter: Any, capability_id: str, payload: Any) -> dict[str, Any]:
    """C0 — Schema (SENTINEL §3): the payload must validate against the
    capability's declared input schema."""
    try:
        schemas = getattr(adapter.metadata, "input_schemas", None) or {}
    except AttributeError:
        schemas = {}
    schema = schemas.get(capability_id)
    if schema is None:
        return _trace_entry(
            "C0", "Schema", True, "NOT_APPLICABLE",
            f"no input schema declared for {capability_id!r}; nothing to validate",
        )
    try:
        jsonschema.validate(payload, schema)
    except jsonschema.ValidationError as exc:
        return _trace_entry(
            "C0", "Schema", False, "FAIL",
            f"payload schema violation for {capability_id!r}: {exc.message}",
        )
    return _trace_entry(
        "C0", "Schema", True, "PASS",
        f"payload validates against {capability_id!r} input schema",
    )


def _gate_c1_capability(adapter: Any, capability_id: str) -> dict[str, Any]:
    """C1 — Capability (SENTINEL §4): attempted use of an unknown
    CapabilityID triggers C1 failure."""
    try:
        declared = list(getattr(adapter.metadata, "capabilities", None) or [])
    except AttributeError:
        declared = []
    if capability_id not in declared:
        return _trace_entry(
            "C1", "Capability", False, "FAIL",
            f"unknown CapabilityID {capability_id!r}: not declared by adapter",
        )
    return _trace_entry(
        "C1", "Capability", True, "PASS",
        f"{capability_id!r} is a registered capability",
    )


def describe_sequence() -> list[dict[str, str]]:
    """The canonical SENTINEL C0–C5 order with the ruled ADMISSION slot and
    per-stage MVP implementation status. C2–C5 are explicit
    NOT_IMPLEMENTED — recorded, not fabricated."""
    notes = {
        "C0": "payload vs declared input schema (jsonschema)",
        "C1": "capability registered in adapter metadata",
        "ADMISSION": "ruled Q3 slot: after C1, before execution; admit() backend validation",
        "C2": "no budget engine in the MVP slice",
        "C3": "no RBAC/JWT layer in the MVP slice",
        "C4": "determinism by test assertion (C5c), not a gate",
        "C5": "audit trail via event log + receipts, not a gate",
    }
    return [
        {
            "stage": stage,
            "name": name,
            "mvp_status": STAGE_IMPLEMENTATION[stage],
            "note": notes[stage],
        }
        for stage, name in SENTINEL_SEQUENCE
    ]


def pre_execution_hook(
    adapter: Any,
    capability_id: str,
    payload: Any,
    admission: AdmissionRecord,
    grant_ledger: GrantLedger,
    *,
    now: Optional[datetime] = None,
    grant_public_key_pem: Optional[str] = None,
    admission_public_key_pem: Optional[str] = None,
    signer_key_pem: Optional[str] = None,
) -> tuple[AdmissionRecord, list[dict[str, Any]]]:
    """DAG-node pre-execution hook (SENTINEL-canonical, Q3-ruled).

    Runs C0 → C1 → ADMISSION in order; the first failure stops the
    sequence. Returns (fresh ALLOW AdmissionRecord, trace) on success.
    Raises GateDenied on any gate failure — the caller must not execute.

    ADMISSION re-validates the grant fresh at execution time (lookup,
    signature, time window, revocation, capability/scope match). A
    presented DENY record never proceeds: the presented verdict stands and
    is carried as the error receipt.
    """
    now = now or _utcnow()
    trace: list[dict[str, Any]] = []

    # C0 — Schema.
    c0 = _gate_c0_schema(adapter, capability_id, payload)
    trace.append(c0)
    if not c0["allowed"]:
        raise GateDenied(f"C0 Schema gate failed: {c0['reason']}", trace)

    # C1 — Capability.
    c1 = _gate_c1_capability(adapter, capability_id)
    trace.append(c1)
    if not c1["allowed"]:
        raise GateDenied(f"C1 Capability gate failed: {c1['reason']}", trace)

    # ADMISSION — ruled Q3 slot: after C1, before execution.
    def _deny_with(
        record: AdmissionRecord, reason_override: Optional[str] = None
    ) -> GateDenied:
        reason = reason_override or record.reason or "admission denied"
        entry = _trace_entry("ADMISSION", "Admission", False, "FAIL", reason)
        entry["admission_id"] = record.admission_id
        trace.append(entry)
        return GateDenied(f"ADMISSION gate failed: {reason}", trace, deny_record=record)

    # (i) A presented DENY verdict stands — it never proceeds.
    if admission.decision != AdmissionDecision.ALLOW:
        raise _deny_with(admission)

    # (ii) Presented record must cover the requested capability; otherwise
    # the authoritative fresh verdict decides.
    if admission.capability != capability_id:
        fresh = admit(
            admission.grant_id, capability_id, admission.scope, grant_ledger,
            now=now, grant_public_key_pem=grant_public_key_pem,
            signer_key_pem=signer_key_pem,
        )
        raise _deny_with(
            fresh,
            reason_override=(
                f"presented admission covers {admission.capability!r}, not requested "
                f"{capability_id!r}; backend verdict: {fresh.reason}"
            ),
        )

    # (iii) Presented record signature must verify.
    if not verify_admission_signature(admission, admission_public_key_pem):
        fresh = admit(
            admission.grant_id, capability_id, admission.scope, grant_ledger,
            now=now, grant_public_key_pem=grant_public_key_pem,
            signer_key_pem=signer_key_pem,
        )
        raise _deny_with(
            fresh,
            reason_override="presented admission record signature invalid",
        )

    # (iv) Fresh backend validation immediately before protected work:
    # grant lookup, grant signature, time window, revocation,
    # capability/scope match.
    fresh = admit(
        admission.grant_id, capability_id, admission.scope, grant_ledger,
        now=now, grant_public_key_pem=grant_public_key_pem,
        signer_key_pem=signer_key_pem,
    )
    if fresh.decision != AdmissionDecision.ALLOW:
        raise _deny_with(fresh)

    trace.append(
        _trace_entry(
            "ADMISSION", "Admission", True, "PASS",
            f"admission {fresh.admission_id} ALLOW: grant {fresh.grant_id} valid "
            f"for {capability_id!r} in scope {fresh.scope!r}",
        )
    )
    return fresh, trace
