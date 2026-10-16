"""MUSE-CONCIERGE-BRIDGE-006 receiving adapter (concierge side).

Thin boundary implementing the operational receiving path for the
validated bridge specification
(``~/workspace/miniAdapters/bridge/MUSE-CONCIERGE-BRIDGE.json``):

    bridge ConciergeExecutionRequest (SUBMITTED, miniMuse-originated)
        -> validation against the canonical bridge contract
        -> concierge intake (existing run_s1_lifecycle pipeline:
           INTAKE -> GOVERN -> EXECUTE -> VERIFY -> HISTORY)
        -> ExecutionReceipt v1 (bridge envelope, sealed by miniConcierge)
        -> deterministic, read-only replay

What this module does NOT do (hard boundaries):
  - no protocol redesign: states, fields, and envelopes come from the
    bridge contract, loaded from the canonical file (never redefined here)
  - no second receipt format: the sealed artifact is the bridge
    ``ExecutionReceipt`` definition, which IS the receipt-v1 envelope
    plus ``bridge_binding``
  - no parallel authorization: governance is the existing
    ``lifecycle.decide()``; execution is the existing ``run_s1_lifecycle``
    (ExecutorAgent); verification is the existing ``verify_run``; history
    is the existing ``seal_run`` store
  - miniMuse-originated concierge-owned states (AUTHORIZED, EXECUTING,
    VERIFIED, RECORDED) are rejected/quarantined as forgeries -- never
    executed, never sealed as valid
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import jsonschema

from .muse_adapter import canon, sha
from mini_concierge.cli.core.dag_ir import DagEdge, DagNode, ExecutionDag
from mini_concierge.cli.core.lifecycle import run_s1_lifecycle

import hashlib


def sha_bytes(payload: bytes) -> str:
    """Raw SHA-256 for byte payloads.

    The adapter's sha() canonicalizes JSON objects and cannot hash bytes;
    this is the dedicated raw-byte hash for evidence and forensic digests.
    """
    return hashlib.sha256(payload).hexdigest()

__all__ = [
    "BridgeIntakeError",
    "BridgeContractError",
    "CONCIERGE_OWNED_STATES",
    "FORGED_STATES",
    "MINIMUSE_WRITABLE_STATES",
    "SEAL_ALGORITHM",
    "intake",
    "run_bridge",
    "replay_bridge",
    "load_bridge_contract",
    "compile_bridge_dag",
    "map_ceiling",
]

#: Seal algorithm mirrors receipt.seal (seal.py): SHA-256 over canonical
#: JSON bytes (sorted keys, compact separators, UTF-8) of the receipt
#: body excluding the ``seal`` block itself.
SEAL_ALGORITHM = "sha256-canonical-json-v1"

#: States miniMuse may authoritatively produce (bridge contract §3).
MINIMUSE_WRITABLE_STATES = frozenset({"DRAFT", "REVIEW", "SUBMITTED"})

#: States owned by miniConcierge. Any inbound packet claiming miniMuse
#: origin while asserting one of these is a boundary violation.
CONCIERGE_OWNED_STATES = frozenset({
    "ACCEPTED", "AUTHORIZED", "DENIED", "EXECUTING", "VERIFIED",
    "RECORDED", "REVISE", "FAILED", "ABORTED", "INVALID_REQUEST",
})

#: The four concierge-owned states the mission names explicitly: asserting
#: any of these from the miniMuse side is forgery -> quarantine.
FORGED_STATES = frozenset({"AUTHORIZED", "EXECUTING", "VERIFIED", "RECORDED"})

#: Bridge effect ceiling -> S1 ceiling vocabulary. The existing S1 pipeline
#: grants at most READ (lifecycle.S1_MAX_CEILING); write-class ceilings are
#: passed through as WRITE so the existing C3 gate denies them with a
#: precise reason instead of the adapter inventing a verdict.
CEILING_MAP = {
    "NONE": "READ",
    "LOCAL-READ": "READ",
    "OUTWARD-READ": "READ",
    "LOCAL-WRITE": "WRITE",
    "OUTWARD-WRITE": "WRITE",
    "FINANCIAL": "WRITE",
}

_DEFAULT_CONTRACT_PATH = os.path.join(
    os.path.expanduser("~"), "workspace", "miniAdapters", "bridge",
    "MUSE-CONCIERGE-BRIDGE.json")

_SAFE_ACTION_CHARS = re.compile(r"[^A-Za-z0-9_.:/ \-]")
_SAFE_NODE_ID = re.compile(r"^[\w\-. ]{1,256}$")


class BridgeContractError(RuntimeError):
    """The canonical bridge contract file is missing or malformed."""


class BridgeIntakeError(RuntimeError):
    """A bridge request failed concierge-side intake validation."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


# --------------------------------------------------------------------------
# Contract loading / schema validation (against the canonical file)
# --------------------------------------------------------------------------

def _contract_path(explicit: Optional[str] = None) -> str:
    return explicit or os.environ.get("MUSE_BRIDGE_CONTRACT") \
        or _DEFAULT_CONTRACT_PATH


def load_bridge_contract(path: Optional[str] = None) -> Dict[str, Any]:
    """Load the canonical bridge contract. The file is the source of
    truth; nothing about the protocol is redefined here."""
    resolved = _contract_path(path)
    try:
        with open(resolved, "r", encoding="utf-8") as fh:
            contract = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise BridgeContractError(
            f"cannot load canonical bridge contract at {resolved}: {exc}")
    if not isinstance(contract.get("$defs"), dict):
        raise BridgeContractError(
            f"bridge contract at {resolved} has no $defs")
    for name in ("ConciergeExecutionRequest", "ConciergeExecutionResult",
                 "ExecutionReceipt"):
        if name not in contract["$defs"]:
            raise BridgeContractError(
                f"bridge contract at {resolved} missing $def {name}")
    contract["_source_path"] = resolved
    return contract


def _validator_for(contract: Dict[str, Any],
                   def_name: str) -> "jsonschema.Draft202012Validator":
    schema = {"$ref": f"#/$defs/{def_name}", "$defs": contract["$defs"]}
    return jsonschema.Draft202012Validator(schema)


def _schema_errors(validator, obj: Any) -> List[str]:
    return [f"{'/'.join(str(p) for p in e.absolute_path)}: {e.message}"
            for e in validator.iter_errors(obj)]


# --------------------------------------------------------------------------
# Intake: validate a raw inbound dict as a bridge ConciergeExecutionRequest
# --------------------------------------------------------------------------

def map_ceiling(bridge_level: str) -> str:
    """Map a bridge effect-ceiling level onto the S1 ceiling vocabulary."""
    try:
        return CEILING_MAP[bridge_level]
    except KeyError:
        raise BridgeIntakeError(
            "UNKNOWN_CEILING",
            f"effect_ceiling.level {bridge_level!r} is not a known bridge "
            f"ceiling {sorted(CEILING_MAP)}")


def _check_dag_binding(request: Dict[str, Any]) -> None:
    """Recompute the recomputable hashes. Raises BridgeIntakeError."""
    nodes = request["dag"]["nodes"]
    seen = set()
    for node in nodes:
        nid = node["node_id"]
        if nid in seen:
            raise BridgeIntakeError("DUPLICATE_NODE_ID",
                                    f"duplicate node_id {nid!r}")
        seen.add(nid)
        if not _SAFE_NODE_ID.match(nid):
            raise BridgeIntakeError("INVALID_NODE_ID",
                                    f"node_id {nid!r} violates the concierge "
                                    f"node-id vocabulary")
        recomputed = sha(node["parameters"])
        if recomputed != node["parameters_hash"]:
            raise BridgeIntakeError(
                "PARAMETERS_HASH_MISMATCH",
                f"node {nid!r}: parameters_hash does not recompute "
                f"(declared {node['parameters_hash'][:16]}... recomputed "
                f"{recomputed[:16]}...)")
    node_ids = {n["node_id"] for n in nodes}
    for node in nodes:
        for dep in node["depends_on"]:
            if dep == node["node_id"]:
                raise BridgeIntakeError("CYCLIC_DAG",
                                        f"node {node['node_id']!r} depends "
                                        f"on itself")
            if dep not in node_ids:
                raise BridgeIntakeError("DANGLING_EDGE",
                                        f"node {node['node_id']!r} depends on "
                                        f"unknown node {dep!r}")
    # Cycle detection (Kahn).
    indeg = {n["node_id"]: 0 for n in nodes}
    adj: Dict[str, List[str]] = {n["node_id"]: [] for n in nodes}
    for node in nodes:
        for dep in node["depends_on"]:
            adj[dep].append(node["node_id"])
            indeg[node["node_id"]] += 1
    queue = [nid for nid, d in indeg.items() if d == 0]
    visited = 0
    while queue:
        cur = queue.pop()
        visited += 1
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    if visited != len(nodes):
        raise BridgeIntakeError("CYCLIC_DAG",
                                "depends_on graph contains a cycle")
    recomputed_dag = sha({"nodes": nodes})
    if recomputed_dag != request["dag"]["dag_hash"]:
        raise BridgeIntakeError(
            "DAG_HASH_MISMATCH",
            f"dag_hash does not recompute (declared "
            f"{request['dag']['dag_hash'][:16]}... recomputed "
            f"{recomputed_dag[:16]}...)")


def _check_capability_declarations(request: Dict[str, Any]) -> None:
    """Every DAG node must be declared AVAILABLE in the request's own
    capabilities list.

    This is an intake declaration check, not a live manifest re-check:
    the S1 execution path has no capability-manifest service, and the
    compiled nodes run through the generic echo handler (no tool
    dispatch), so no entitlement is granted beyond what is declared.
    The residual gap (no live manifest service on this path) is recorded
    on the intake record.
    """
    available = {c["capability_id"] for c in request["capabilities"]
                 if c.get("status") == "AVAILABLE"}
    declared = {c["capability_id"] for c in request["capabilities"]}
    for node in request["dag"]["nodes"]:
        cid = node["capability_id"]
        if cid not in declared:
            raise BridgeIntakeError("UNKNOWN_CAPABILITY",
                                    f"node {node['node_id']!r} uses "
                                    f"capability {cid!r} not declared in "
                                    f"request.capabilities")
        if cid not in available:
            raise BridgeIntakeError("CAPABILITY_UNAVAILABLE",
                                    f"node {node['node_id']!r}: capability "
                                    f"{cid!r} declared but not AVAILABLE")


def _determinism_class(request: Dict[str, Any]) -> str:
    classes = {n["determinism_class"] for n in request["dag"]["nodes"]}
    if classes <= {"D0"}:
        return "D0"
    if "P0" in classes:
        return "P0"
    return "D1"


def intake(raw: Any,
           *,
           contract_path: Optional[str] = None,
           now: Optional[datetime] = None) -> Dict[str, Any]:
    """Validate a raw inbound bridge request at the concierge boundary.

    Returns the intake record on success; raises BridgeIntakeError on any
    failure.  Never executes, never governs, never seals.
    """
    now = now or datetime.now(timezone.utc)
    contract = load_bridge_contract(contract_path)

    if not isinstance(raw, dict):
        raise BridgeIntakeError("MALFORMED_REQUEST",
                                f"request must be a JSON object, got "
                                f"{type(raw).__name__}")
    request = raw  # the contract requires additionalProperties: false

    state = request.get("authorization_state")
    if state != "SUBMITTED":
        if state in FORGED_STATES:
            raise BridgeIntakeError(
                "FORGED_STATE",
                f"miniMuse-originated packet asserts concierge-owned state "
                f"{state!r}: rejected as a boundary violation (forgery)")
        raise BridgeIntakeError(
            "INVALID_STATE",
            f"authorization_state {state!r} is not an admissible submission "
            f"state: concierge intake accepts SUBMITTED only")

    if request.get("submitter") != "miniMuse":
        raise BridgeIntakeError(
            "INVALID_SUBMITTER",
            f"submitter must be 'miniMuse', got "
            f"{request.get('submitter')!r}")

    validator = _validator_for(contract, "ConciergeExecutionRequest")
    errors = _schema_errors(validator, request)
    if errors:
        raise BridgeIntakeError(
            "SCHEMA_VIOLATION",
            f"request does not conform to the canonical bridge contract: "
            f"{errors[0]}" + (f" (+{len(errors) - 1} more)"
                              if len(errors) > 1 else ""))

    _check_dag_binding(request)
    _check_capability_declarations(request)

    requested_ceiling = map_ceiling(
        request["constraints"]["effect_ceiling"]["level"])
    input_hash = sha(request)
    dag = compile_bridge_dag(request)

    return {
        "request_id": request["request_id"],
        "plan_id": request["plan_id"],
        "plan_hash": request["plan_hash"],
        "input_hash": input_hash,
        "request": request,
        "execution_dag": dag,
        "requested_ceiling": requested_ceiling,
        "determinism_class": _determinism_class(request),
        "intake_state": "ACCEPTED",
        "intake_at": now.isoformat(),
        "contract_source": contract["_source_path"],
        "capability_note": (
            "declaration-presence enforced at intake; no live "
            "capability-manifest service exists on the S1 path (residual "
            "gap: compiled nodes run through the generic echo handler, "
            "so no capability entitlement is exercised)"),
    }


# --------------------------------------------------------------------------
# DAG compilation: bridge DAG -> existing ExecutionDag
# --------------------------------------------------------------------------

def _safe_action(operation: str) -> str:
    return "bridge:" + _SAFE_ACTION_CHARS.sub("-", str(operation))


def compile_bridge_dag(request: Dict[str, Any]) -> ExecutionDag:
    """Compile a validated bridge DAG into the existing ExecutionDag IR.

    Nodes become SystemAction nodes handled by ExecutorAgent's generic
    handler (echo of hash-bound inputs; no tool dispatch). Edges come
    from depends_on. No new execution semantics are introduced.
    """
    nodes = []
    for node in request["dag"]["nodes"]:
        nodes.append(DagNode(
            nodeId=node["node_id"],
            type="SystemAction",
            action=_safe_action(node["operation"]),
            inputs={
                "bridge_request_id": request["request_id"],
                "bridge_node_id": node["node_id"],
                "operation": node["operation"],
                "capability_id": node["capability_id"],
                "parameters": node["parameters"],
                "parameters_hash": node["parameters_hash"],
                "determinism_class": node["determinism_class"],
                "side_effect_level": node["side_effect_level"],
            },
        ))
    edges = [DagEdge(sourceNodeId=dep, targetNodeId=node["node_id"])
             for node in request["dag"]["nodes"]
             for dep in node["depends_on"]]
    return ExecutionDag(
        dagId=f"BRIDGE-{request['request_id']}",
        nodes=nodes,
        edges=edges,
    )


# --------------------------------------------------------------------------
# Receipt sealing (bridge ExecutionReceipt v1 — the canonical envelope)
# --------------------------------------------------------------------------

def _write_once(path: Path, data: bytes) -> Path:
    if path.exists():
        raise FileExistsError(f"refusing to overwrite sealed artifact: {path}")
    path.write_bytes(data)
    return path


def _seal_body(receipt: Dict[str, Any]) -> Dict[str, Any]:
    body = {k: v for k, v in receipt.items() if k != "seal"}
    return body


def _finalize_receipt(receipt: Dict[str, Any],
                      contract: Dict[str, Any]) -> Dict[str, Any]:
    """Attach the seal, validate against the canonical contract, return."""
    receipt["seal"] = {
        "algorithm": SEAL_ALGORITHM,
        "receipt_hash": sha(_seal_body(receipt)),
    }
    validator = _validator_for(contract, "ExecutionReceipt")
    errors = _schema_errors(validator, receipt)
    if errors:
        raise BridgeContractError(
            "sealed bridge receipt violates the canonical contract "
            f"(implementation bug): {errors[0]}")
    # Seal integrity: the hash must recompute from the body.
    recomputed = sha(_seal_body(receipt))
    if recomputed != receipt["seal"]["receipt_hash"]:
        raise BridgeContractError("seal receipt_hash does not recompute")
    return receipt


def _evidence_ref(path: Path, policy: str = "full") -> Dict[str, str]:
    return {"ref": str(path), "sha256": sha_bytes(path.read_bytes()),
            "policy": policy}


def _build_result(intake_rec: Dict[str, Any],
                  run_id: str,
                  lifecycle_result: Dict[str, Any],
                  started_at: str,
                  completed_at: str) -> Optional[Dict[str, Any]]:
    """Build the ConciergeExecutionResult (raw output, never a verdict)."""
    outcome = lifecycle_result.get("outcome")
    if outcome == "denied":
        return None  # no execution occurred: no result, output_hash null
    sealed = lifecycle_result.get("sealed") or {}
    errors: List[str] = []
    unknowns: List[str] = []
    node_results: List[Dict[str, Any]] = []

    if outcome == "success":
        status = "OK"
        # execution_log retained in the stage bundle by seal_run.
        exec_log = _read_stage_execution_log(
            lifecycle_result, sealed, run_id)
        if not exec_log:
            raise BridgeContractError(
                "stage execution log missing on the success path "
                "(implementation bug: seal_run succeeded without a "
                "retained execution log)")
        for entry in exec_log:
            ok = entry.get("status") == "COMPLETED"
            payload = entry.get("result") if ok else \
                {"error": entry.get("error", "unknown")}
            node_results.append({
                "node_id": entry.get("node_id", "?"),
                "status": "OK" if ok else "FAILED",
                "output_hash": sha(payload),
                "evidence_refs": [],
                "errors": [] if ok else [str(entry.get("error", "unknown"))],
                "unknowns": [],
            })
            if not ok:
                status = "PARTIAL"
                errors.append(f"node {entry.get('node_id')}: "
                              f"{entry.get('error', 'unknown')}")
        artifacts = [sealed.get("tubz_path")] if sealed.get("tubz_path") \
            else []
        artifacts = [a for a in artifacts if a]
    else:  # "failed": tombstone path, no execution log retained
        status = "FAILED"
        reason = sealed.get("reason", "unknown")
        errors.append(f"run failed: {reason}")
        unknowns.append("execution log unavailable on the tombstone path; "
                        "node outcomes synthesized as FAILED from the "
                        "tombstone reason")
        for node in intake_rec["request"]["dag"]["nodes"]:
            node_results.append({
                "node_id": node["node_id"],
                "status": "FAILED",
                "output_hash": sha({"node_id": node["node_id"],
                                    "error": reason}),
                "evidence_refs": [],
                "errors": [reason],
                "unknowns": ["synthesized from tombstone; node never "
                             "completed"],
            })
        artifacts = []

    return {
        "request_id": intake_rec["request_id"],
        "concierge_run_id": run_id,
        "plan_hash": intake_rec["plan_hash"],
        "authorization_state": "EXECUTING",
        "status": status,
        "started_at": started_at,
        "completed_at": completed_at,
        "node_results": node_results,
        "artifacts": artifacts,
        "errors": errors,
        "unknowns": unknowns,
        "limitations": (
            "nodes execute through ExecutorAgent's generic handler "
            "(echo of hash-bound inputs; no tool dispatch); side-effect "
            "classes above READ are denied at governance by the existing "
            "C3 gate"),
    }


def _read_stage_execution_log(lifecycle_result: Dict[str, Any],
                              sealed: Dict[str, Any],
                              run_id: str) -> List[Dict[str, Any]]:
    stage_run = None
    tubz = sealed.get("tubz_path")
    if tubz:
        candidate = Path(str(tubz).replace(".tubz", ".stage")) / "run.json"
        # seal_run writes <store>/<run_id>.stage/run.json next to the .tubz
        alt = Path(str(tubz)).parent / f"{run_id}.stage" / "run.json"
        for path in (candidate, alt):
            if path.exists():
                stage_run = path
                break
    if stage_run is None:
        return []
    try:
        return json.loads(stage_run.read_text(encoding="utf-8")) \
            .get("execution_log", [])
    except (OSError, json.JSONDecodeError):
        return []


def _terminal_state(intake_error: Optional[BridgeIntakeError],
                    lifecycle_result: Optional[Dict[str, Any]]) -> str:
    if intake_error is not None:
        return "INVALID_REQUEST"
    outcome = (lifecycle_result or {}).get("outcome")
    if outcome == "denied":
        return "DENIED"
    if outcome == "failed":
        return "FAILED"
    verification = (lifecycle_result or {}).get("verification") or {}
    if verification.get("status") == "passed":
        return "RECORDED"
    return "FAILED"


def _map_verification(lifecycle_result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Project the existing verify_run outcome onto the bridge envelope.

    The verdict is authored by miniConcierge's verifier, never by the
    adapter and never by miniMuse.
    """
    if not lifecycle_result or lifecycle_result.get("outcome") == "denied":
        return {"status": "NOT_RUN", "checks": [], "plan_hash": None}
    verification = lifecycle_result.get("verification") or {}
    checks = []
    for c in verification.get("checks", []):
        outcome = "PASS" if c.get("status") == "passed" else "FAIL"
        checks.append({"check": c.get("name", "?"), "class": "D0",
                       "outcome": outcome})
    status = verification.get("status")
    return {
        "status": "PASS" if status == "passed" else "FAIL",
        "checks": checks,
        "plan_hash": sha({"checks": [c["check"] for c in checks]})
        if checks else None,
    }


def _seal_bridge_receipt(*,
                         intake_rec: Optional[Dict[str, Any]],
                         intake_error: Optional[BridgeIntakeError],
                         lifecycle_result: Optional[Dict[str, Any]],
                         result: Optional[Dict[str, Any]],
                         raw_request: Any,
                         contract: Dict[str, Any],
                         receipts_dir: Path,
                         store_dir: Optional[Path],
                         started_at: str,
                         completed_at: str,
                         now: datetime) -> Dict[str, Any]:
    """Assemble, seal (write-once), and return the bridge ExecutionReceipt."""
    receipt_id = f"bridge-rcpt-{uuid.uuid4().hex[:12]}"
    run_id = (lifecycle_result or {}).get("run_id") \
        or f"bridge-norun-{uuid.uuid4().hex[:8]}"
    governance = (lifecycle_result or {}).get("governance")
    terminal = _terminal_state(intake_error, lifecycle_result)

    # Content-addressed bundle: request / result / evidence retained next
    # to the receipt so replay recomputes hashes without trusting prose.
    req_path = receipts_dir / f"{receipt_id}.request.json"
    req_bytes = canon(raw_request if isinstance(raw_request, dict)
                      else {"unparseable": str(type(raw_request))})
    _write_once(req_path, req_bytes + b"\n")
    res_path = receipts_dir / f"{receipt_id}.result.json"
    _write_once(res_path, (canon(result) + b"\n") if result is not None
                else b"null\n")

    evidence_refs = [_evidence_ref(req_path), _evidence_ref(res_path)]
    gov_path = receipts_dir / f"{receipt_id}.governance.json"
    if governance is not None:
        _write_once(gov_path, canon(governance) + b"\n")
        evidence_refs.append(_evidence_ref(gov_path))
        decision_id = governance.get("run_id", run_id)
        decision_hash = sha(governance)
        governance_ref = {"decision_id": decision_id,
                          "decision_hash": decision_hash}
        governance_status = "APPROVED" if governance.get("decision") == \
            "ALLOW" else "DENIED"
        authorization = {
            "state": "granted" if governance.get("decision") == "ALLOW"
            else "denied",
            "required": "concierge governance ALLOW via lifecycle.decide",
            "ref": decision_id,
        }
    else:
        governance_ref = None
        governance_status = "NOT_REQUIRED"
        authorization = {
            "state": "n_a",
            "required": "concierge governance (not reached: intake "
                        "rejection)",
            "ref": None,
        }

    # Inner sealed run receipt (the concierge's own canonical run record)
    # is evidence, not a second bridge receipt.
    if store_dir is not None and lifecycle_result \
            and lifecycle_result.get("outcome") == "success":
        inner_receipt = store_dir / f"{run_id}.stage" / "receipt.json"
        if inner_receipt.exists():
            evidence_refs.append(_evidence_ref(inner_receipt))

    errors: List[str] = []
    unknowns: List[str] = []
    if intake_error is not None:
        errors.append(f"{intake_error.code}: {intake_error.detail}")
        if intake_error.code == "FORGED_STATE":
            unknowns.append("raw packet quarantined for forensics; "
                            "see quarantine_dir")
    if result is not None:
        errors.extend(result.get("errors", []))
        unknowns.extend(result.get("unknowns", []))
    if lifecycle_result and lifecycle_result.get("outcome") == "denied":
        gov = lifecycle_result.get("governance") or {}
        errors.append(f"GOVERNANCE_DENIED: concierge decide() returned "
                      f"{gov.get('decision')}; EXECUTING never entered")
        if lifecycle_result.get("trust_failure"):
            errors.append(f"trust failure: "
                          f"{lifecycle_result['trust_failure']}")

    input_hash = intake_rec["input_hash"] if intake_rec else sha_bytes(req_bytes)
    output_hash = sha(result) if result is not None else None

    receipt = {
        "receipt_id": receipt_id,
        "receipt_schema_version": "1.0.0",
        "exchange_id": run_id,
        "adapter": "miniConcierge",
        "operation": "bridge.execute",
        "determinism_class": (intake_rec["determinism_class"]
                              if intake_rec else "D1"),
        "input_hash": input_hash,
        "output_hash": output_hash,
        "governance_ref": governance_ref,
        "governance_status": governance_status,
        "authorization": authorization,
        "verification": _map_verification(lifecycle_result),
        "evidence_refs": evidence_refs,
        "artifacts": (result.get("artifacts", []) if result else []),
        "lineage": {
            "parent_exchange_id": None,
            "note": "first concierge-side exchange for this request; "
                    "miniMuse plan binding carried in bridge_binding",
        },
        "errors": errors,
        "unknowns": unknowns,
        "started_at": started_at,
        "completed_at": completed_at,
        "timestamp": now.isoformat(),
        "sealed_at": now.isoformat(),
        "bridge_binding": {
            "request_id": (intake_rec["request_id"] if intake_rec
                           else str(raw_request.get("request_id", "unknown")
                                    if isinstance(raw_request, dict)
                                    else "unknown")),
            # On the rejection path the raw packet's own hashes are
            # preserved when well-formed (lineage survives); otherwise the
            # binding commits to the input digest (content-addressed).
            "plan_hash": (intake_rec["plan_hash"] if intake_rec
                          else _bindable_hash(raw_request, "plan_hash",
                                              req_bytes)),
            "dag_hash": (intake_rec["request"]["dag"]["dag_hash"]
                         if intake_rec
                         else _bindable_hash(
                             ((raw_request or {}).get("dag") or {})
                             if isinstance(raw_request, dict) else {},
                             "dag_hash", req_bytes)),
            "concierge_run_id": run_id,
            "terminal_state": terminal,
        },
    }
    _finalize_receipt(receipt, contract)
    receipt_path = receipts_dir / f"{receipt_id}.json"
    _write_once(receipt_path, json.dumps(receipt, indent=2,
                                        sort_keys=True,
                                        ensure_ascii=False).encode("utf-8")
                + b"\n")
    return receipt


# --------------------------------------------------------------------------
# Rejection path: intake failures still seal a receipt (bridge B8)
# --------------------------------------------------------------------------

def _bindable_hash(obj: Any, key: str, req_bytes: bytes) -> str:
    """Return obj[key] when it is a well-formed 64-hex digest.

    Otherwise commit to the input digest. The bridge requires 64-hex
    bindings; a rejection receipt must not silently invent a lineage it
    cannot verify, so an unverifiable binding points at the exact bytes
    received.
    """
    candidate = obj.get(key) if isinstance(obj, dict) else None
    if (isinstance(candidate, str)
            and re.fullmatch(r"[0-9a-f]{64}", candidate)):
        return candidate
    return sha_bytes(req_bytes)


def _quarantine_packet(raw: Any, quarantine_dir: Path) -> Optional[Path]:
    """Write-once forensic copy of a forged packet. Never executed."""
    quarantine_dir.mkdir(parents=True, exist_ok=True)
    payload = canon(raw) if isinstance(raw, dict) \
        else str(raw).encode("utf-8", "replace")
    digest = sha_bytes(payload)
    path = quarantine_dir / f"forged-{digest[:16]}.json"
    if not path.exists():
        path.write_bytes(payload + b"\n")
    return path


def _find_existing_receipt(request_id: str,
                           receipts_dir: Path) -> Optional[Dict[str, Any]]:
    """Idempotency: one request_id settles at most one bridge receipt."""
    if not receipts_dir.exists():
        return None
    for path in sorted(receipts_dir.glob("bridge-rcpt-*.json")):
        try:
            receipt = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        binding = receipt.get("bridge_binding") or {}
        if binding.get("request_id") == request_id:
            return receipt
    return None


# --------------------------------------------------------------------------
# Full pipeline: receive -> validate -> run_s1_lifecycle -> seal
# --------------------------------------------------------------------------

def run_bridge(raw: Any,
               *,
               store_dir: str,
               policy_path: str,
               receipts_dir: str,
               quarantine_dir: str,
               contract_path: Optional[str] = None,
               key_path: Optional[str] = None,
               now: Optional[datetime] = None) -> Dict[str, Any]:
    """Run one bridge request through the existing concierge pipeline.

    Returns the sealed bridge ExecutionReceipt (dict). On duplicate
    submission returns {"duplicate": True, "receipt": <existing>}.
    Intake rejections and forgeries seal INVALID_REQUEST receipts;
    governance denials seal DENIED receipts. Nothing is silently dropped.
    """
    now = now or datetime.now(timezone.utc)
    receipts = Path(receipts_dir)
    receipts.mkdir(parents=True, exist_ok=True)
    quarantine = Path(quarantine_dir)
    contract = load_bridge_contract(contract_path)
    started_at = now.isoformat()

    try:
        intake_rec = intake(raw, contract_path=contract["_source_path"],
                            now=now)
    except BridgeIntakeError as exc:
        if exc.code == "FORGED_STATE":
            _quarantine_packet(raw, quarantine)
        return _seal_bridge_receipt(
            intake_rec=None, intake_error=exc, lifecycle_result=None,
            result=None, raw_request=raw, contract=contract,
            receipts_dir=receipts, store_dir=None,
            started_at=started_at, completed_at=now.isoformat(), now=now)
    except BridgeContractError:
        raise

    request_id = intake_rec["request_id"]
    existing = _find_existing_receipt(request_id, receipts)
    if existing is not None:
        return {"duplicate": True, "receipt": existing}

    run_id = f"bridge-{sha(request_id)[:16]}"
    intent = (f"bridge:{request_id} :: "
              f"{intake_rec['request']['intent']['objective']} :: "
              f"{intake_rec['request']['intent']['desired_outcome']}")[:500]

    lifecycle_result = run_s1_lifecycle(
        intent=intent,
        dag=intake_rec["execution_dag"],
        requested_ceiling=intake_rec["requested_ceiling"],
        key_path=key_path,
        store_dir=store_dir,
        policy_path=policy_path,
        run_id=run_id,
    )
    completed_at = datetime.now(timezone.utc).isoformat()

    result = _build_result(intake_rec, run_id, lifecycle_result,
                           started_at, completed_at)
    # Validate the raw result against the canonical contract before it is
    # hashed into the receipt (a malformed result is an implementation bug,
    # not a request problem).
    if result is not None:
        res_errors = _schema_errors(
            _validator_for(contract, "ConciergeExecutionResult"), result)
        if res_errors:
            raise BridgeContractError(
                "built ConciergeExecutionResult violates the canonical "
                f"contract (implementation bug): {res_errors[0]}")

    return _seal_bridge_receipt(
        intake_rec=intake_rec, intake_error=None,
        lifecycle_result=lifecycle_result, result=result, raw_request=raw,
        contract=contract, receipts_dir=receipts, store_dir=Path(store_dir),
        started_at=started_at, completed_at=completed_at, now=now)


# --------------------------------------------------------------------------
# Replay: deterministic, read-only re-verification (never re-executes)
# --------------------------------------------------------------------------

def replay_bridge(receipt: Dict[str, Any],
                  *,
                  request_bytes: bytes,
                  contract_path: Optional[str] = None) -> Dict[str, Any]:
    """Re-verify a sealed bridge receipt from retained artifacts.

    Recomputes the seal, the input hash, the output hash, and the D0
    evidence checks without re-executing anything. Read-only: creates no
    files, seals no receipts, asserts no authority. Returns a replay
    report {"replay_ok": bool, "checks": [...]}.
    """
    contract = load_bridge_contract(contract_path)
    checks: List[Dict[str, Any]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"check": name, "class": "D0",
                       "outcome": "PASS" if ok else "FAIL",
                       "detail": detail})

    # 1. Seal integrity.
    seal = receipt.get("seal") or {}
    recomputed_seal = sha(_seal_body(receipt))
    check("seal_intact", seal.get("receipt_hash") == recomputed_seal,
          f"stored={str(seal.get('receipt_hash'))[:16]}... "
          f"recomputed={recomputed_seal[:16]}...")

    # 2. Input hash recomputes from the retained request bytes.
    try:
        request_obj = json.loads(request_bytes.decode("utf-8"))
        input_ok = sha(request_obj) == receipt.get("input_hash")
        input_detail = ""
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        request_obj, input_ok, input_detail = None, False, f"unparseable: {exc}"
    check("input_hash_recomputes", input_ok, input_detail)

    # 3. Request still conforms to the canonical contract.
    if request_obj is not None:
        req_errors = _schema_errors(
            _validator_for(contract, "ConciergeExecutionRequest"), request_obj)
        check("request_conforms_to_contract", not req_errors,
              req_errors[0] if req_errors else "valid")
    else:
        check("request_conforms_to_contract", False, "no parseable request")

    # 4. Output hash recomputes from the retained result bundle.
    result_ref = next(
        (r for r in receipt.get("evidence_refs", [])
         if str(r.get("ref", "")).endswith(".result.json")), None)
    if receipt.get("output_hash") is None:
        check("output_hash_recomputes",
              result_ref is not None and _file_bytes(result_ref) == b"null\n",
              "no execution occurred; null result retained")
    elif result_ref is None:
        check("output_hash_recomputes", False, "result bundle ref missing")
    else:
        raw_result = _file_bytes(result_ref)
        if raw_result is None:
            check("output_hash_recomputes", False,
                  f"result bundle unreadable: {result_ref.get('ref')}")
        else:
            try:
                result_obj = json.loads(raw_result.decode("utf-8"))
                out_ok = sha(result_obj) == receipt.get("output_hash")
                check("output_hash_recomputes", out_ok, "")
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                check("output_hash_recomputes", False, f"unparseable: {exc}")

    # 5. Request identity binding: the receipt settles this request.
    binding = receipt.get("bridge_binding") or {}
    check("request_identity_binding",
          request_obj is not None and binding.get("request_id")
          == request_obj.get("request_id"),
          f"binding={binding.get('request_id')}")

    # 6. Governance reference integrity (when a decision occurred).
    gov_ref = next(
        (r for r in receipt.get("evidence_refs", [])
         if str(r.get("ref", "")).endswith(".governance.json")), None)
    if receipt.get("governance_ref") is None:
        check("governance_ref_integrity", gov_ref is None,
              "no governance decision occurred")
    elif gov_ref is None:
        check("governance_ref_integrity", False,
              "governance decision claimed but bundle missing")
    else:
        raw_gov = _file_bytes(gov_ref)
        if raw_gov is None:
            check("governance_ref_integrity", False, "bundle unreadable")
        else:
            try:
                gov_obj = json.loads(raw_gov.decode("utf-8"))
                gref = receipt["governance_ref"]
                check("governance_ref_integrity",
                      sha(gov_obj) == gref.get("decision_hash")
                      and gov_obj.get("run_id") == gref.get("decision_id"),
                      "")
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                check("governance_ref_integrity", False,
                      f"unparseable: {exc}")

    replay_ok = all(c["outcome"] == "PASS" for c in checks)
    return {"replay_ok": replay_ok,
            "receipt_id": receipt.get("receipt_id"),
            "request_id": binding.get("request_id"),
            "terminal_state": binding.get("terminal_state"),
            "checks": checks}


def _file_bytes(ref: Dict[str, Any]) -> Optional[bytes]:
    try:
        return Path(str(ref.get("ref", ""))).read_bytes()
    except OSError:
        return None
