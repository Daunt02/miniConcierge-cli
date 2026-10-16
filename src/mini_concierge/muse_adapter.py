"""Minimum Muse -> miniConcierge integration adapter.

Muse submits a governed execution request; miniConcierge alone determines
whether execution proceeds. This module is the adapter boundary defined by
the T14 contract:

    Muse -> Adapter (this module) -> miniConcierge

What it does:
  - builds a deterministic MuseExecutionRequest (generates/preserves request_id)
  - consumes a GovernanceReference through V1-V8 (V1-V7 unchanged T13
    semantics; V8-authoritative is the S2-03 signature verification at the
    trust boundary: NO VERIFIED GOVERNANCE -> NO EXECUTION)
  - re-checks capability presence at Execute time (declaration != entitlement)
  - delegates execution to an injected executor -- the existing miniConcierge
    adapter surface (AdapterBase.execute via get_adapter). This module never
    executes a capability itself and never authors a verdict.
  - seals a write-once MiniConciergeExecutionReceipt without rewriting its
    authoritative fields.

What it does NOT do:
  - no miniGovern, no verdict authorship, no signature issuance -- it
    verifies the governance authority's signature (V8) and fails closed
    without one; unsigned fixtures can no longer authorize execution
  - no remote transport, no telemetry, no second execution engine
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple

from mini_concierge.cli.core.governance_verify import (
    GOVERNANCE_AUTHORITY_ID,
    resolve_governance_keyring,
    verify_decision,
)
from mini_concierge.cli.core.execution_surfaces import (
    InnerGovernanceDenied,
    InnerLifecycleFailed,
    is_governed_muse_executor,
    make_governed_muse_executor,
    ungoverned_bypass_reason,
)

# Note for integrators: make_governed_muse_executor (imported above) is the
# sanctioned factory -- the only supported way to let Muse-originated
# execution reach the kernel executor.


# --------------------------------------------------------------------------
# Canonical helpers
# --------------------------------------------------------------------------

def canon(obj: Any) -> bytes:
    """Canonical JSON bytes: sort_keys, no insignificant whitespace, UTF-8."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def sha(obj: Any) -> str:
    """SHA-256 hex (lowercase) over canonical JSON of obj."""
    return hashlib.sha256(canon(obj)).hexdigest()


def new_request_id() -> str:
    return str(uuid.uuid4())


def _parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value)


# --------------------------------------------------------------------------
# ExecutionStatus (T14 A5) -- GOVERNANCE_DENIED is first-class.
# --------------------------------------------------------------------------

class ExecutionStatus(str, Enum):
    OK = "OK"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    GOVERNANCE_DENIED = "GOVERNANCE_DENIED"
    ADAPTER_FAILURE = "ADAPTER_FAILURE"
    MUSE_FAILURE = "MUSE_FAILURE"
    VERIFICATION_FAILURE = "VERIFICATION_FAILURE"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    AWAITING_USER_APPROVAL = "AWAITING_USER_APPROVAL"
    UNKNOWN_CAPABILITY = "UNKNOWN_CAPABILITY"


# --------------------------------------------------------------------------
# Data structures (T14 A1-A4)
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class GovernanceReference:
    """Reference to the governance authority's signed decision.

    The adapter stores the reference, never the verdict logic.  Per S2-01 the
    reference names the authority and the signing-key fingerprint; the
    signature itself is verified from the resolved decision document, not
    from this reference -- presence of a reference is never verification.
    """
    decision_id: str
    decision_hash: str
    authority_id: str = "miniconcierge.governor"
    key_fingerprint: str = ""
    signature: str = ""


@dataclass(frozen=True)
class MuseExecutionRequest:
    request_id: str
    operation: str
    parameters: Dict[str, Any]
    scope: Dict[str, Any] = field(default_factory=dict)
    constraints: Dict[str, Any] = field(default_factory=dict)
    evidence_policy: str = "hash-only"
    governance_context: Optional[GovernanceReference] = None

    @property
    def input_hash(self) -> str:
        return sha(self.parameters)


@dataclass(frozen=True)
class MiniConciergeExecutionRequest:
    """miniConcierge-side projection. trace_id := request_id (Muse)."""
    trace_id: str
    capability_id: str
    payload: Dict[str, Any]
    governance_ref: GovernanceReference


@dataclass
class VRuleOutcome:
    rule: str
    outcome: str  # "pass" | "fail"
    detail: str = ""


@dataclass
class CapabilityCheck:
    capability_id: str
    outcome: str  # "present" | "absent"
    detail: str = ""
    checked_at: str = ""


# --------------------------------------------------------------------------
# Execution-side errors. The executor (existing miniConcierge adapter
# surface) raises these; the adapter classifies them into receipt status.
# --------------------------------------------------------------------------

class AdapterInvocationError(RuntimeError):
    """Our side broke: bug, timeout, write failure."""


class CapabilityExecutionError(RuntimeError):
    """The capability itself errored: tool error, offline, revoked."""


# --------------------------------------------------------------------------
# Request construction (T14 objective 1-5)
# --------------------------------------------------------------------------

def build_request(raw: Dict[str, Any]) -> MuseExecutionRequest:
    """Normalize a raw inbound dict into a MuseExecutionRequest.

    Generates request_id when absent; preserves it when present.
    Preserves operation, scope, and governance decision_id/decision_hash.
    """
    if "operation" not in raw or "parameters" not in raw:
        raise ValueError("INVALID_REQUEST: 'operation' and 'parameters' are required")
    gov = raw.get("governance_context")
    ref = None
    if gov is not None:
        if "decision_id" not in gov or "decision_hash" not in gov:
            raise ValueError("INVALID_REQUEST: governance_context needs decision_id + decision_hash")
        ref = GovernanceReference(decision_id=gov["decision_id"],
                                  decision_hash=gov["decision_hash"],
                                  authority_id=gov.get("authority_id")
                                  or "miniconcierge.governor",
                                  key_fingerprint=gov.get("key_fingerprint") or "",
                                  signature=gov.get("signature") or "")
    return MuseExecutionRequest(
        request_id=raw.get("request_id") or new_request_id(),
        operation=raw["operation"],
        parameters=raw["parameters"],
        scope=dict(raw.get("scope") or {}),
        constraints=dict(raw.get("constraints") or {}),
        evidence_policy=raw.get("evidence_policy") or "hash-only",
        governance_context=ref,
    )


# --------------------------------------------------------------------------
# Governance consumption: V1-V8 (V1-V7 unchanged T13 semantics;
# V8-authoritative is the S2-03 trust-boundary signature verification)
# --------------------------------------------------------------------------

_VERDICT_FIELDS = ("decision_id", "verdict", "request_id", "operation",
                   "scope", "issued_by", "issued_at", "authority_note")


def _verdict_body(verdict: Dict[str, Any]) -> Dict[str, Any]:
    return {k: verdict[k] for k in verdict if k != "decision_hash"}


def _scope_ceiling(scope: Dict[str, Any]) -> Optional[str]:
    """Derive the expected requested ceiling from the request scope.

    Implements the S2-02 §4 scope vocabulary.  Returns "READ", or None when
    the scope demands -- or obscures -- anything above READ.  Callers fail
    closed on None.
    """
    allowed_keys = {"mutation_level", "target_branch", "ceiling"}
    for key in scope:
        if key not in allowed_keys:
            return None
    mutation = scope.get("mutation_level")
    if mutation is not None and mutation not in (
            "NONE", "INWARD-READ", "OUTWARD-READ"):
        return None
    if "target_branch" in scope:
        return None  # branch targeting implies mutation
    ceiling = scope.get("ceiling")
    if ceiling is not None and ceiling != "READ":
        return None
    return "READ"


def _v8_verify_authority(verdict: Dict[str, Any],
                         ref: GovernanceReference,
                         *,
                         expected_run_id: str,
                         expected_ceiling: Optional[str],
                         expected_policy_id: Optional[str],
                         authority_keyring: Optional[Dict[str, bytes]],
                         v) -> Optional[str]:
    """V8-authoritative: verify the governance authority's signature.

    Runs BEFORE the executor can be entered.  Returns None on success, else
    the failure detail.  Presence of a signature, a governance reference, or
    a decision hash is never treated as successful verification.
    """
    decision = verdict.get("decision")
    if not isinstance(decision, dict) or not decision:
        v("V8-authoritative", False, "no embedded signed GovernanceDecision")
        return "V8: verdict carries no signed GovernanceDecision (fail closed)"
    embedded_sig = decision.get("signature") or ""
    if ref.signature and ref.signature != embedded_sig:
        v("V8-authoritative", False,
          "governance reference signature != decision signature")
        return "V8: reference signature does not match the signed decision"
    if expected_ceiling is None:
        v("V8-authoritative", False,
          "request scope demands an unsupported ceiling")
        return "V8: cannot derive a supported expected ceiling from scope"
    keyring = authority_keyring
    if keyring is None:
        try:
            keyring = resolve_governance_keyring()
        except Exception as exc:
            keyring = {}
    claimed_fp = ref.key_fingerprint or verdict.get("key_fingerprint") or None
    result = verify_decision(
        decision,
        expected_run_id=expected_run_id,
        expected_requested_ceiling=expected_ceiling,
        expected_policy_id=expected_policy_id,
        expected_authority_id=ref.authority_id or GOVERNANCE_AUTHORITY_ID,
        claimed_key_fingerprint=claimed_fp,
        pinned_keys=keyring,
    )
    for check in result.checks:
        v(f"V8-{check.name}", check.ok, check.detail)
    if not result.ok:
        return f"V8: governance verification failed ({result.failure_code})"
    return None


def consume_verdict(request: MuseExecutionRequest,
                    verdict_dir: str,
                    now: Optional[datetime] = None,
                    *,
                    expected_policy_id: Optional[str] = None,
                    authority_keyring: Optional[Dict[str, bytes]] = None
                    ) -> Tuple[Optional[Dict[str, Any]], List[VRuleOutcome], Optional[str]]:
    """Validate the request's GovernanceReference against the verdict file.

    Returns (verdict_dict_or_None, v_rule_outcomes, failure_or_None).
    Any V-rule failure => failure is set; the caller must terminate the
    request in GOVERNANCE_DENIED (never retry, never reinterpret).

    ``authority_keyring`` overrides the pinned governance-authority keys
    (fingerprint -> public-PEM bytes); when omitted they resolve from the
    kernel keystore's ``governance`` key family.  An unresolvable/empty
    keyring fails closed.
    """
    now = now or datetime.now(timezone.utc)
    ref = request.governance_context
    outcomes: List[VRuleOutcome] = []

    def v(rule: str, ok: bool, detail: str = "") -> bool:
        outcomes.append(VRuleOutcome(rule=rule,
                                     outcome="pass" if ok else "fail",
                                     detail=detail))
        return ok

    path = os.path.join(verdict_dir, f"{ref.decision_id}.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            verdict = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        v("V1-resolvable", False, f"{ref.decision_id}: {exc}")
        return None, outcomes, f"V1: verdict not resolvable: {ref.decision_id}"

    if not v("V1-resolvable", verdict.get("decision_id") == ref.decision_id,
             f"decision_id={verdict.get('decision_id')}"):
        return None, outcomes, "V1: decision_id mismatch"

    recomputed = sha(_verdict_body(verdict))
    if not v("V2-intact",
             recomputed == verdict.get("decision_hash") == ref.decision_hash,
             f"recomputed={recomputed[:16]}... stored={str(verdict.get('decision_hash'))[:16]}..."):
        return None, outcomes, "V2: decision_hash mismatch (tampered or stale reference)"

    if not v("V3-request-binding",
             verdict.get("request_id") == request.request_id,
             f"verdict.request_id={verdict.get('request_id')}"):
        return None, outcomes, "V3: request binding failed"

    if not v("V4-operation-binding",
             verdict.get("operation") == request.operation,
             f"verdict.operation={verdict.get('operation')}"):
        return None, outcomes, "V4: operation binding failed"

    if not v("V5-verdict-class", verdict.get("verdict") in ("ALLOW", "DENY"),
             f"verdict={verdict.get('verdict')}"):
        return None, outcomes, "V5: verdict not in {ALLOW, DENY}"

    try:
        issued = _parse_ts(verdict["issued_at"])
        temporal_ok = issued <= now
        temporal_detail = f"issued_at={verdict['issued_at']}"
        if verdict.get("expires_at"):
            expires = _parse_ts(verdict["expires_at"])
            temporal_ok = temporal_ok and now <= expires
            temporal_detail += f" expires_at={verdict['expires_at']}"
    except (KeyError, ValueError) as exc:
        temporal_ok, temporal_detail = False, f"bad timestamp: {exc}"
    if not v("V6-temporal", temporal_ok, temporal_detail):
        return None, outcomes, "V6: verdict outside temporal validity"

    scope = verdict.get("scope") or {}
    scope_ok, scope_detail = True, "no declared mutation parameters"
    for key in ("mutation_level", "target_branch"):
        if key in request.scope:
            covered = scope.get(key) == request.scope[key]
            scope_ok = scope_ok and covered
            scope_detail = f"{key}: request={request.scope[key]} verdict={scope.get(key)}"
            if not covered:
                break
    if not v("V7-scope-binding", scope_ok, scope_detail):
        return None, outcomes, "V7: scope binding failed"

    # V8-authoritative (S2-03): the governance authority's signature is
    # verified BEFORE the executor can be entered.  A verdict that is valid
    # under V1-V7 but unverifiable under V8 is GOVERNANCE_DENIED -- presence
    # of a signature, reference, or hash is never verification.
    v8_failure = _v8_verify_authority(
        verdict, ref,
        expected_run_id=request.request_id,
        expected_ceiling=_scope_ceiling(request.scope),
        expected_policy_id=expected_policy_id,
        authority_keyring=authority_keyring,
        v=v,
    )
    if v8_failure is not None:
        return None, outcomes, v8_failure

    return verdict, outcomes, None


# --------------------------------------------------------------------------
# Capability re-check (declaration != entitlement)
# --------------------------------------------------------------------------

def is_exec_class(row: Dict[str, Any]) -> bool:
    """True when the manifest row requires a governance reference at Execute."""
    return "governance_ref required" in str(row.get("approval", ""))


def default_capability_check(operation: str,
                             manifest_rows: List[Dict[str, Any]],
                             now: Optional[datetime] = None) -> CapabilityCheck:
    rows = {r["id"]: r for r in manifest_rows}
    row = rows.get(operation)
    checked_at = (now or datetime.now(timezone.utc)).isoformat()
    if row is None or row.get("status") != "AVAILABLE":
        return CapabilityCheck(capability_id=operation, outcome="absent",
                               detail="not in manifest or not AVAILABLE",
                               checked_at=checked_at)
    return CapabilityCheck(capability_id=operation, outcome="present",
                           detail="manifest row AVAILABLE at Execute",
                           checked_at=checked_at)


# --------------------------------------------------------------------------
# Receipt sealing (write-once)
# --------------------------------------------------------------------------

def seal_receipt(receipt: Dict[str, Any], receipts_dir: str) -> str:
    """Write the receipt JSON exactly once. Raises if the id already exists."""
    os.makedirs(receipts_dir, exist_ok=True)
    path = os.path.join(receipts_dir, f"{receipt['receipt_id']}.json")
    if os.path.exists(path):
        raise FileExistsError(f"receipt already sealed: {receipt['receipt_id']}")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(receipt, fh, sort_keys=True, indent=2, ensure_ascii=False)
        fh.write("\n")
    return path


# --------------------------------------------------------------------------
# Submission: Muse -> Adapter -> miniConcierge
# --------------------------------------------------------------------------

Executor = Callable[[MiniConciergeExecutionRequest], Dict[str, Any]]
Checker = Callable[[str, List[Dict[str, Any]]], CapabilityCheck]


def _check_entry(check: str, klass: str, outcome: str, detail: str = "") -> Dict[str, Any]:
    return {"check": check, "class": klass, "outcome": outcome, "detail": detail}


def submit(request: MuseExecutionRequest,
           *,
           verdict_dir: str,
           manifest_rows: List[Dict[str, Any]],
           executor: Optional[Executor] = None,
           capability_checker: Optional[Checker] = None,
           receipts_dir: Optional[str] = None,
           now: Optional[datetime] = None,
           expected_policy_id: Optional[str] = None,
           authority_keyring: Optional[Dict[str, bytes]] = None) -> Dict[str, Any]:
    """Run the full pipeline and return the canonical receipt (dict).

    State path: DISCOVERED -> ACCEPTED -> GOVERNED -> EXECUTING ->
    RETURNED -> VERIFIED -> RECORDED. Denials terminate at GOVERNED and are
    classified GOVERNANCE_DENIED -- never retried, never reinterpreted.
    `executor` is the existing miniConcierge adapter surface
    (AdapterBase.execute via get_adapter); the adapter never executes itself.

    `authority_keyring` pins the governance authority's verification keys
    (fingerprint -> public-PEM bytes) for the V8 trust-boundary check; when
    omitted they resolve from the kernel keystore's ``governance`` family.
    """
    now = now or datetime.now(timezone.utc)
    states: List[str] = ["DISCOVERED"]
    checks: List[Dict[str, Any]] = []
    evidence_refs: List[Dict[str, Any]] = []
    verdict_info: Optional[Dict[str, Any]] = None
    v_outcomes: List[Dict[str, Any]] = []
    cap_check: Optional[Dict[str, Any]] = None
    status = ExecutionStatus.FAILED
    result: Optional[Dict[str, Any]] = None
    output_hash: Optional[str] = None
    tool_output_hash: Optional[str] = None
    errors: List[Dict[str, Any]] = []
    inner_governance_info: Optional[Dict[str, Any]] = None

    def _finish() -> Dict[str, Any]:
        failed = [c for c in checks if c["outcome"] != "pass"]
        receipt = {
            "receipt_id": f"mc-receipt-{uuid.uuid4().hex[:12]}",
            "trace_id": request.request_id,
            "request_id": request.request_id,
            "operation": request.operation,
            "scope": dict(request.scope),
            "input_hash": request.input_hash,
            "output_hash": output_hash,
            "tool_output_hash": tool_output_hash,
            "governance": verdict_info,
            "inner_governance": inner_governance_info,
            "capability_check": cap_check,
            "status": status.value,
            "result": result,
            "verification": {
                "status": "VERIFIED" if not failed else "VERIFICATION_FAILURE",
                "checks": checks,
            },
            "evidence_refs": evidence_refs,
            "errors": errors,
            "states": states,
            "lineage": {"parent_receipt_id": None},
            "sealed_at": now.isoformat(),
        }
        if receipts_dir is not None:
            seal_receipt(receipt, receipts_dir)
        return receipt

    rows = {r["id"]: r for r in manifest_rows}

    # ACCEPTED -- operation must be in the manifest.
    row = rows.get(request.operation)
    if row is None:
        status = ExecutionStatus.UNKNOWN_CAPABILITY
        errors.append({"code": "UNKNOWN_CAPABILITY",
                       "detail": f"operation not in manifest: {request.operation}"})
        states.append("ACCEPTED")
        return _finish()
    states.append("ACCEPTED")
    exec_class = is_exec_class(row)

    # GOVERNED -- governance reference required for exec-class ops (T12 rule).
    if request.governance_context is None:
        if exec_class:
            status = ExecutionStatus.GOVERNANCE_DENIED
            errors.append({"code": "GOVERNANCE_DENIED",
                           "detail": "exec-class operation without governance reference "
                                     "(MEMBRANE-GOVERN-03-3 structural denial)"})
            states += ["GOVERNED", "GOVERNANCE_DENIED"]
            checks.append(_check_entry("governance reference present", "D0", "fail",
                                       "missing on exec-class op"))
            return _finish()
        # side-effect-free read: explicit null is allowed; no verdict consumed.
        verdict_info = {"governance_ref": "null/not_required",
                        "detail": "side-effect-free op; no verdict required"}
    else:
        verdict, v_rules, failure = consume_verdict(
            request, verdict_dir, now=now,
            expected_policy_id=expected_policy_id,
            authority_keyring=authority_keyring)
        v_outcomes = [asdict(r) for r in v_rules]
        checks += [_check_entry(f"verdict {r.rule}", "D0", r.outcome, r.detail)
                   for r in v_rules]
        states.append("GOVERNED")
        if failure is not None:
            status = ExecutionStatus.GOVERNANCE_DENIED
            errors.append({"code": "GOVERNANCE_DENIED",
                           "detail": f"invalid governance reference: {failure}"})
            states.append("GOVERNANCE_DENIED")
            verdict_info = {
                "decision_id": request.governance_context.decision_id,
                "decision_hash": request.governance_context.decision_hash,
                "verdict": None,
                "v_rules": v_outcomes,
                "failure": failure,
            }
            return _finish()
        verdict_info = {
            "decision_id": verdict["decision_id"],
            "decision_hash": verdict["decision_hash"],
            "verdict": verdict["verdict"],
            "issued_by": verdict.get("issued_by"),
            "authority_note": verdict.get("authority_note"),
            "v_rules": v_outcomes,
        }
        evidence_refs.append({
            "kind": "verdict",
            "ref": os.path.join(verdict_dir, f"{verdict['decision_id']}.json"),
            "hash": verdict["decision_hash"],
        })
        if verdict["verdict"] == "DENY":
            status = ExecutionStatus.GOVERNANCE_DENIED
            errors.append({"code": "GOVERNANCE_DENIED",
                           "detail": f"referenced verdict DENY enforced at GOVERNED; "
                                     f"EXECUTING never entered"})
            states.append("GOVERNANCE_DENIED")
            checks.append(_check_entry("no invocation on DENY", "D0", "pass",
                                       "EXECUTING never entered; no mutation"))
            return _finish()

    # ALLOW (or side-effect-free read): live capability re-check.
    checker = capability_checker or (lambda op, rows_: default_capability_check(op, rows_, now=now))
    cc = checker(request.operation, manifest_rows)
    cap_check = asdict(cc)
    checks.append(_check_entry("capability re-check at Execute", "D1",
                               "pass" if cc.outcome == "present" else "fail",
                               cc.detail))
    # S2-05 -- execution-surface enforcement. Muse-originated execution
    # MUST NOT reach ExecutorAgent except through the canonical governed
    # lifecycle (run_s1_lifecycle). Two rules, checked before EXECUTING is
    # entered and before the executor is invoked; either refusal fails
    # closed as GOVERNANCE_DENIED with EXECUTING never entered:
    #   1. Denylist: the known ungoverned kernel entry points (a raw
    #      ExecutorAgent.execute_dag binding, the deprecated
    #      BoundedAgentOrchestrator.run_workflow / DAGExecutor.execute_plan)
    #      are never valid Muse executors, on any execution plane.
    #   2. Kernel-plane allowlist: a manifest row declaring
    #      execution_plane="kernel" may only be served by the sanctioned
    #      executor from make_governed_muse_executor().
    bypass_reason = ungoverned_bypass_reason(executor)
    if bypass_reason is None and \
            str(row.get("execution_plane", "capability-adapter")) == "kernel":
        if not is_governed_muse_executor(executor):
            bypass_reason = (
                "execution_plane='kernel' requires the sanctioned "
                "governed-lifecycle executor (make_governed_muse_executor)"
            )
    if bypass_reason is not None:
        status = ExecutionStatus.GOVERNANCE_DENIED
        errors.append({"code": "GOVERNANCE_DENIED",
                       "detail": f"S2-05 execution-surface refusal: {bypass_reason}; "
                                 "Muse-originated execution must not reach "
                                 "ExecutorAgent except through the canonical "
                                 "governed lifecycle; EXECUTING never entered"})
        checks.append(_check_entry("executor surface is governed", "D0",
                                   "fail", bypass_reason))
        states.append("GOVERNANCE_DENIED")
        return _finish()
    states.append("EXECUTING")
    if cc.outcome != "present":
        status = ExecutionStatus.ADAPTER_FAILURE
        errors.append({"code": "ADAPTER_FAILURE",
                       "detail": f"capability unavailable at Execute: {cc.detail}"})
        states.append("ADAPTER_FAILURE")
        return _finish()

    # EXECUTING -- delegate to the existing miniConcierge adapter surface.
    # The adapter never executes itself; with no executor bound, the request
    # cannot proceed (it must not fall back to Muse-side tooling).
    mc_request = MiniConciergeExecutionRequest(
        trace_id=request.request_id,
        capability_id=request.operation,
        payload=request.parameters,
        governance_ref=request.governance_context or
        GovernanceReference(decision_id="not_required", decision_hash=""),
    )
    if executor is None:
        status = ExecutionStatus.ADAPTER_FAILURE
        errors.append({"code": "ADAPTER_FAILURE",
                       "detail": "no executor bound: the adapter never executes itself"})
        states.append("ADAPTER_FAILURE")
        return _finish()
    try:
        result = executor(mc_request)
    except AdapterInvocationError as exc:
        status = ExecutionStatus.ADAPTER_FAILURE
        errors.append({"code": "ADAPTER_FAILURE", "detail": str(exc)})
        states.append("ADAPTER_FAILURE")
        return _finish()
    except CapabilityExecutionError as exc:
        status = ExecutionStatus.MUSE_FAILURE
        errors.append({"code": "MUSE_FAILURE", "detail": str(exc)})
        states.append("MUSE_FAILURE")
        return _finish()
    except InnerGovernanceDenied as exc:
        # GATE C projection: the inner S1 governed lifecycle denied the
        # request (its own decide(), independent of the membrane verdict).
        # The denial is projected to an outer GOVERNANCE_DENIED -- it is
        # never success, never an execution failure, never unknown.  The
        # signed inner decision is recorded in inner_governance (why it was
        # denied, which run it belongs to); no capability result exists, so
        # result/output_hash stay None.  Checks pass because the denial
        # handling itself was verified -- same pattern as the membrane's
        # own DENY path above.
        status = ExecutionStatus.GOVERNANCE_DENIED
        errors.append({"code": "GOVERNANCE_DENIED",
                       "detail": "inner S1 governance DENY projected to outer "
                                 "result; causal execution never performed; "
                                 "denial preserved, not laundered into success"})
        states.append("GOVERNANCE_DENIED")
        inner_governance_info = {
            "run_id": exc.run_id,
            "decision": (exc.governance or {}).get("decision"),
            "governance": exc.governance,
        }
        checks.append(_check_entry("inner governance decision recorded", "D0",
                                   "pass",
                                   f"run {exc.run_id}: decision "
                                   f"{(exc.governance or {}).get('decision')}"))
        checks.append(_check_entry("no causal execution on inner DENY", "D0",
                                   "pass",
                                   "inner executed=False; kernel executor "
                                   "never entered"))
        return _finish()
    except InnerLifecycleFailed as exc:
        # GATE C projection: the inner lifecycle failed without denying --
        # a kernel-side execution failure, classified ADAPTER_FAILURE and
        # kept distinct from governance denial.
        status = ExecutionStatus.ADAPTER_FAILURE
        errors.append({"code": "ADAPTER_FAILURE",
                       "detail": f"inner S1 lifecycle did not succeed: {exc}"})
        states.append("ADAPTER_FAILURE")
        return _finish()
    except Exception as exc:  # noqa: BLE001 -- unclassified executor bug:
        # a failed execution still seals a receipt (alpha1/03 §3)
        status = ExecutionStatus.ADAPTER_FAILURE
        errors.append({"code": "ADAPTER_FAILURE",
                       "detail": f"unclassified executor error: {type(exc).__name__}: {exc}"})
        states.append("ADAPTER_FAILURE")
        return _finish()
    states.append("RETURNED")

    # RETURNED -- capture hashes. Tool-output hash where applicable.
    output_hash = sha(result)
    if "tool_output" in result:
        tool_output_hash = sha(result["tool_output"])
        evidence_refs.append({"kind": "tool_output",
                              "ref": f"{request.operation} (tool output)",
                              "hash": tool_output_hash})
    checks.append(_check_entry("result received from capability", "D1", "pass",
                               f"output_hash={output_hash[:16]}..."))

    # VERIFIED -- all declared checks must pass; Execute never self-certifies.
    failed = [c for c in checks if c["outcome"] != "pass"]
    if failed:
        status = ExecutionStatus.VERIFICATION_FAILURE
        errors.append({"code": "VERIFICATION_FAILURE",
                       "detail": f"{len(failed)} check(s) failed"})
        states.append("VERIFICATION_FAILURE")
        return _finish()
    states.append("VERIFIED")

    status = ExecutionStatus.OK
    states.append("RECORDED")
    return _finish()