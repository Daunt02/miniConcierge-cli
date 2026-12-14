"""Direct Revenue Acquisition corridor — opportunity -> mission -> receipt.

Thin corridor layer over the existing S1 governed substrate.  It adds no
new governance authority, no new signing protocol, and no new state
machine: opportunities are durable dicts in the MissionStore, governance
is the existing ``gate_engine.run_gate_sequence`` (C0-C4), execution is
the existing ``mission.run_mission`` path, and the trust anchor is the
existing signed mission receipt.

Routing classes (revenue labels, not revenue guarantees):
    A — QUICK_FIX      automation repair / diagnostic
    B — MICRO_BUILD    small bounded workflow
    C — IMPLEMENTATION complete automation implementation
    D — RECURRING      maintenance / optimization / continuing engineering
    E — WHITE_LABEL    agency implementation partner / white-label delivery
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from mini_concierge.cli.core import lifecycle as L
from mini_concierge.cli.core import mission as M
from mini_concierge.cli.core.crypto import sign_payload, verify_payload
from mini_concierge.cli.core.dag_ir import DagEdge, DagNode, ExecutionDag
from mini_concierge.cli.core.gate_engine import run_gate_sequence
from mini_concierge.cli.core.mission_store import MissionStore

# ---------------------------------------------------------------------------
# Opportunity schema (dict; no new schema machinery)
# ---------------------------------------------------------------------------

STATUSES = frozenset(
    {"INTAKE", "QUALIFIED", "PROPOSED", "AUTHORIZED", "EXECUTED", "REJECTED"}
)
COMMERCIAL_CLASSES = frozenset({"A", "B", "C", "D", "E"})
DETERMINISM = frozenset({"DETERMINISTIC", "MIXED", "EXPLORATORY"})

REQUIRED_DESCRIPTOR_FIELDS = ("problem", "requested_capability")


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def mint_opportunity_id() -> str:
    """Stable opportunity identity: OPP-<ULID>."""
    return f"OPP-{L.mint_ulid()}"


def _store(store_dir: str | Path) -> MissionStore:
    return MissionStore(store_dir)


def new_opportunity(
    *,
    source: str = "",
    source_url: str = "",
    buyer: str = "",
    problem: str,
    requested_capability: str,
    requested_stack: str = "",
    budget: Optional[Dict[str, Any]] = None,
    urgency: str = "normal",
    recurring_potential: bool = False,
    determinism: str = "MIXED",
    evidence: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Build a validated opportunity dict. Raises ValueError on bad intake."""
    if not problem or not problem.strip():
        raise ValueError("C0-invalid intake: 'problem' is required")
    if not requested_capability or not requested_capability.strip():
        raise ValueError("C0-invalid intake: 'requested_capability' is required")
    if determinism not in DETERMINISM:
        raise ValueError(
            f"C0-invalid intake: determinism must be one of {sorted(DETERMINISM)}"
        )
    return {
        "id": mint_opportunity_id(),
        "source": source,
        "source_url": source_url,
        "buyer": buyer,
        "problem": problem,
        "requested_capability": requested_capability,
        "requested_stack": requested_stack,
        "budget": budget,
        "urgency": urgency,
        "recurring_potential": bool(recurring_potential),
        "determinism": determinism,
        "evidence": list(evidence or []),
        "status": "INTAKE",
        "commercial_class": None,
        "class_rationale": None,
        "mission_id": None,
        "authorization_reference": None,
        "artifact_id": None,
        "run_id": None,
        # Commercial boundary (MUSE-MC-REVENUE-002): optional object set only
        # by advance_commercial_stage.  None means no commercial realization
        # has occurred.  Proposal/execution/invoice are never revenue.
        "commercial": None,
        "created_at": _utcnow(),
        "history": [],
    }


# ---------------------------------------------------------------------------
# Commercial classification (documented heuristic, not a guarantee)
# ---------------------------------------------------------------------------


def classify_commercial_class(opp: Dict[str, Any]) -> Tuple[str, str]:
    """Heuristic routing class for an opportunity.

    Returns (class, rationale).  A routing label only: it carries no revenue
    guarantee and never authorizes execution.
    """
    text = (
        (opp.get("requested_stack") or "") + " " + (opp.get("problem") or "")
    ).lower()
    if opp.get("recurring_potential"):
        return (
            "D",
            "recurring_potential=true -> recurring maintenance class",
        )
    if "white-label" in text or "white label" in text or "agency" in text:
        return (
            "E",
            "requested_stack/problem mentions white-label or agency "
            "-> white-label / agency partner class",
        )
    budget = opp.get("budget") or {}
    amount = budget.get("amount")
    problem = (opp.get("problem") or "").lower()
    if (
        isinstance(amount, (int, float))
        and amount <= 500
        and any(k in problem for k in ("repair", "diagnostic", "fix "))
    ):
        return (
            "A",
            "budget<=500 and problem indicates repair/diagnostic "
            "-> quick-fix class",
        )
    if amount is None or (isinstance(amount, (int, float)) and amount <= 5000):
        return (
            "B",
            "budget absent or <=5000 -> bounded micro-build class",
        )
    return "C", "budget>5000 -> full implementation class"


# ---------------------------------------------------------------------------
# Revenue DAG (3 nodes; within C1/C2 structural limits)
# ---------------------------------------------------------------------------


def compile_revenue_dag(opp: Dict[str, Any]) -> ExecutionDag:
    """Compile the qualification DAG for an opportunity.

    n1 revenue:qualify -> n2 revenue:propose -> n3 revenue:seal-verify.
    """
    cls = opp.get("commercial_class") or "B"
    base_inputs = {
        "opportunity_id": opp["id"],
        "commercial_class": cls,
    }
    n3_inputs = dict(base_inputs)
    if opp.get("artifact_id"):
        n3_inputs["artifact_digest"] = opp.get("artifact_digest")
    return ExecutionDag(
        dagId=f"DAG-REVENUE-{opp['id']}",
        nodes=[
            DagNode(
                nodeId="n1",
                type="SystemAction",
                action="revenue:qualify",
                inputs=dict(base_inputs),
            ),
            DagNode(
                nodeId="n2",
                type="SystemAction",
                action="revenue:propose",
                inputs=dict(base_inputs),
            ),
            DagNode(
                nodeId="n3",
                type="SystemAction",
                action="revenue:seal-verify",
                inputs=n3_inputs,
            ),
        ],
        edges=[
            DagEdge(sourceNodeId="n1", targetNodeId="n2"),
            DagEdge(sourceNodeId="n2", targetNodeId="n3"),
        ],
    )


# ---------------------------------------------------------------------------
# SENTINEL pass (five real stages; each reports actual substrate output)
# ---------------------------------------------------------------------------

_SENTINEL_STAGES = ("OBSERVE", "EXPLAIN", "GOVERN", "VERIFY", "TRUST")


def sentinel_pass(
    opp: Dict[str, Any], store_dir: str | Path, key_path: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Run the five SENTINEL stages over an opportunity.

    Every stage reports what the substrate actually returned; stages that
    find nothing to check report an honest pending/absent state — never a
    fabricated pass.
    """
    store = _store(store_dir)
    stages: List[Dict[str, Any]] = []

    # OBSERVE — real reads: opportunity record, repo commit, registry tail.
    observed_opp = store.get_opportunity(opp["id"])
    registry_tail = store.read_registry()[-5:]
    stages.append(
        {
            "stage": "OBSERVE",
            "status": "ok" if observed_opp is not None else "missing",
            "detail": (
                f"opportunity {opp['id']} read from store; "
                f"repository_commit={M.repository_commit()}; "
                f"registry_tail_events={[e.get('event') for e in registry_tail]}"
            ),
            "evidence": {
                "opportunity_present": observed_opp is not None,
                "repository_commit": M.repository_commit(),
                "registry_tail": registry_tail,
            },
        }
    )

    # EXPLAIN — derived (labeled): classification rationale + determinism.
    cls, rationale = classify_commercial_class(opp)
    stages.append(
        {
            "stage": "EXPLAIN",
            "status": "ok",
            "detail": (
                f"derived classification -> commercial class {cls}: {rationale}; "
                f"opportunity determinism={opp.get('determinism')}; "
                f"budget={opp.get('budget')}; "
                f"recurring_potential={opp.get('recurring_potential')}"
            ),
            "evidence": {
                "epistemic_label": "DERIVED",
                "commercial_class": cls,
                "class_rationale": rationale,
                "determinism": opp.get("determinism"),
            },
        }
    )

    # GOVERN — real gate_engine run over the compiled revenue DAG.
    dag = compile_revenue_dag(opp)
    capsule, trace = run_gate_sequence(dag, key_path=key_path)
    gates = [
        {
            "gate": t.get("stage"),
            "allowed": t.get("allowed"),
            "reason": t.get("reason"),
        }
        for t in trace
    ]
    decision = "allow" if all(t.get("allowed") for t in trace) else "deny"
    stages.append(
        {
            "stage": "GOVERN",
            "status": "ok",
            "detail": f"C0-C4 gate sequence evaluated; overall decision={decision}",
            "evidence": {
                "decision": decision,
                "gates": gates,
                "capsule_present": capsule is not None,
                "c4_approval_token": (
                    capsule.get("c4ApprovalToken") if capsule else None
                ),
            },
        }
    )

    # VERIFY — recompute against real artifacts/runs, or report pending.
    checks: List[Dict[str, Any]] = []
    if opp.get("artifact_id"):
        manifest_path = (
            store.store_dir
            / ".miniconcierge"
            / "revenue"
            / "artifacts"
            / opp["id"]
            / "manifest.json"
        )
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            proposal_path = manifest_path.parent / "proposal.md"
            if proposal_path.is_file():
                digest = hashlib.sha256(
                    proposal_path.read_bytes()
                ).hexdigest()
                checks.append(
                    {
                        "name": "artifact_digest_recomputes",
                        "passed": digest == manifest.get("sha256"),
                        "detail": f"recomputed={digest[:16]}…",
                    }
                )
            unsigned = {
                k: v for k, v in manifest.items() if k != "signature"
            }
            checks.append(
                {
                    "name": "artifact_signature_verifies",
                    "passed": verify_payload(
                        L.canonical_json_bytes(unsigned),
                        manifest.get("signature") or "",
                    ),
                    "detail": f"artifact_id={manifest.get('artifact_id')}",
                }
            )
        else:
            checks.append(
                {
                    "name": "artifact_manifest_present",
                    "passed": False,
                    "detail": "artifact_id linked but manifest.json missing",
                }
            )
    if opp.get("run_id"):
        result = M.verify_run_integrity(
            store_dir=store_dir, run_id=opp["run_id"]
        )
        for c in result.get("checks", []):
            checks.append(
                {
                    "name": f"run.{c.get('name')}",
                    "passed": bool(c.get("passed")),
                    "detail": c.get("detail", ""),
                }
            )
    if not opp.get("artifact_id") and not opp.get("run_id"):
        stages.append(
            {
                "stage": "VERIFY",
                "status": "pending",
                "detail": "no artifact or run linked to this opportunity yet",
                "evidence": {"checks": []},
            }
        )
    else:
        stages.append(
            {
                "stage": "VERIFY",
                "status": (
                    "ok" if checks and all(c["passed"] for c in checks) else "failed"
                ),
                "detail": (
                    f"{sum(1 for c in checks if c['passed'])}/{len(checks)} "
                    "integrity checks passed"
                ),
                "evidence": {"checks": checks},
            }
        )

    # TRUST — trust anchor = signed mission receipt on the linked mission.
    if opp.get("mission_id"):
        mission = store.get_mission(opp["mission_id"])
        runs = (
            store.runs_for_mission(opp["mission_id"]) if mission else []
        )
        anchors = []
        for r in runs:
            receipt = store.get_mission_receipt(r["run_id"])
            if not receipt:
                continue
            unsigned = {
                k: v for k, v in receipt.items() if k != "signature"
            }
            ok = verify_payload(
                L.canonical_json_bytes(unsigned), receipt.get("signature") or ""
            )
            anchors.append(
                {
                    "mission_receipt_id": receipt.get("mission_receipt_id"),
                    "run_id": r["run_id"],
                    "signature_valid": ok,
                }
            )
        stages.append(
            {
                "stage": "TRUST",
                "status": "ok" if any(a["signature_valid"] for a in anchors) else "absent",
                "detail": (
                    f"{len(anchors)} mission receipt(s) on mission "
                    f"{opp['mission_id']}; "
                    f"{sum(1 for a in anchors if a['signature_valid'])} "
                    "with valid signature"
                ),
                "evidence": {"anchors": anchors},
            }
        )
    else:
        stages.append(
            {
                "stage": "TRUST",
                "status": "absent",
                "detail": "no mission linked yet; no trust anchor",
                "evidence": {"anchors": []},
            }
        )

    assert [s["stage"] for s in stages] == list(_SENTINEL_STAGES)
    return stages


# ---------------------------------------------------------------------------
# C0-C4 gate cards (per-gate INPUT / OPERATION / DECISION / RECEIPT)
# ---------------------------------------------------------------------------

_GATE_OPERATIONS = {
    "C0": "gate_engine.C0_intake",
    "C1": "gate_engine.C1_integrity",
    "C2": "gate_engine.C2_budget",
    "C3": "gate_engine.C3_execute",
    "C4": "gate_engine.C4_finalize",
}


def gate_cards(
    opp: Dict[str, Any], key_path: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Render the C0-C4 gate trace as explicit per-gate cards."""
    dag = compile_revenue_dag(opp)
    capsule, trace = run_gate_sequence(dag, key_path=key_path)
    trace_hash = hashlib.sha256(
        json.dumps(trace, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    cards: List[Dict[str, Any]] = []
    for gate in ("C0", "C1", "C2", "C3", "C4"):
        entry = next((t for t in trace if t.get("stage") == gate), None)
        if entry is None:
            cards.append(
                {
                    "gate": gate,
                    "input": {"dag_id": dag.dagId, "nodes": []},
                    "operation": _GATE_OPERATIONS[gate],
                    "decision": {"allowed": None, "reason": "gate not reached"},
                    "receipt": "NOT EXPOSED BY CURRENT CLI",
                }
            )
            continue
        if entry.get("allowed"):
            receipt: Any = {
                "trace_sha256": trace_hash,
                "c4_approval_token": (
                    capsule.get("c4ApprovalToken") if capsule else None
                ),
            }
        else:
            receipt = entry.get("error_receipt") or "denied without receipt"
        cards.append(
            {
                "gate": gate,
                "input": {
                    "dag_id": dag.dagId,
                    "nodes": [n.action for n in dag.nodes],
                },
                "operation": _GATE_OPERATIONS[gate],
                "decision": {
                    "allowed": entry.get("allowed"),
                    "reason": entry.get("reason"),
                },
                "receipt": receipt,
            }
        )
    return cards


# ---------------------------------------------------------------------------
# Proposal artifact (deterministic markdown + signed manifest)
# ---------------------------------------------------------------------------


def build_proposal_artifact(
    opp: Dict[str, Any],
    store_dir: str | Path,
    key_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Build and seal the proposal artifact for an opportunity.

    Deterministic: the same opportunity dict always yields the same
    proposal bytes (only artifact_id / created_at differ between builds).
    The manifest is signed with the same sha256+ed25519-v1 protocol used
    by the mission layer.
    """
    from mini_concierge.cli.core.lifecycle import _key_fingerprint

    cls = opp.get("commercial_class") or "B"
    budget = opp.get("budget") or {}
    budget_line = (
        f"{budget.get('amount')} {budget.get('currency', '')} "
        f"({budget.get('type', 'fixed')})".strip()
        if budget.get("amount") is not None
        else "not stated"
    )
    proposal = (
        f"# Revenue Proposal — {opp['id']}\n\n"
        "NOTICE: DRY-RUN internal validation. No real buyer has been "
        "contacted; no money moves; no external accounts are created.\n\n"
        f"## Opportunity\n\n"
        f"- buyer: {opp.get('buyer') or 'unknown'}\n"
        f"- source: {opp.get('source') or 'synthetic'} "
        f"({opp.get('source_url') or 'n/a'})\n"
        f"- problem: {opp.get('problem')}\n"
        f"- requested_capability: {opp.get('requested_capability')}\n"
        f"- requested_stack: {opp.get('requested_stack') or 'unspecified'}\n"
        f"- budget: {budget_line}\n"
        f"- urgency: {opp.get('urgency')}\n"
        f"- commercial_class: {cls}\n\n"
        "## Architecture stages\n\n"
        f"1. {opp.get('requested_capability')}: intake\n"
        "2. qualification -> structured record\n"
        "3. CRM insertion\n"
        "4. notification\n"
        "5. follow-up\n\n"
        "## Scope\n\n"
        "Bounded MVP implementation. Fixed scope; DRY-RUN execution only "
        "under the S1 governed lifecycle (ExecutorAgent dry_run).\n"
    )
    artifact_id = f"PROP-{L.mint_ulid()}"
    digest = hashlib.sha256(proposal.encode("utf-8")).hexdigest()
    manifest: Dict[str, Any] = {
        "artifact_id": artifact_id,
        "opportunity_id": opp["id"],
        "commercial_class": cls,
        "sha256": digest,
        "created_at": _utcnow(),
        "key_fingerprint": _key_fingerprint(key_path),
        "signature": None,
    }
    sign_input = L.canonical_json_bytes(
        {k: v for k, v in manifest.items() if k != "signature"}
    )
    signature = sign_payload(sign_input, key_path=key_path)
    if not verify_payload(sign_input, signature):
        raise ValueError("proposal manifest signature failed immediate verification")
    manifest["signature"] = signature

    artifact_dir = (
        Path(store_dir)
        / ".miniconcierge"
        / "revenue"
        / "artifacts"
        / opp["id"]
    )
    artifact_dir.mkdir(parents=True, exist_ok=True)
    # Byte-exact writes: the manifest digest is computed over
    # proposal.encode("utf-8"); write_text would translate \n to \r\n on
    # Windows and silently break the digest (X2).
    (artifact_dir / "proposal.md").write_bytes(proposal.encode("utf-8"))
    (artifact_dir / "manifest.json").write_bytes(
        json.dumps(manifest, indent=2).encode("utf-8")
    )
    return manifest


# ---------------------------------------------------------------------------
# Dry-run executor injection
# ---------------------------------------------------------------------------


def dry_run_executor(
    dag: ExecutionDag, guard: Any
) -> List[Dict[str, Any]]:
    """Executor injected into run_mission for DRY-RUN execution."""
    from mini_concierge.cli.core.orchestrator import ExecutorAgent

    return ExecutorAgent(dry_run=True).execute_dag(dag, guard)


# ---------------------------------------------------------------------------
# High-level corridor transitions
# ---------------------------------------------------------------------------


def _record_event(
    opp: Dict[str, Any], event: str, detail: str = ""
) -> None:
    opp.setdefault("history", []).append(
        {"at": _utcnow(), "event": event, "detail": detail}
    )


def scan_opportunities(
    descriptors: List[Dict[str, Any]], store_dir: str | Path
) -> List[Dict[str, Any]]:
    """Intake opportunity descriptors (already-parsed dicts, local only).

    Validates the required fields (problem, requested_capability);
    every accepted descriptor becomes an OPP-<ULID> in status INTAKE.
    """
    store = _store(store_dir)
    out: List[Dict[str, Any]] = []
    for d in descriptors:
        missing = [f for f in REQUIRED_DESCRIPTOR_FIELDS if not d.get(f)]
        if missing:
            raise ValueError(
                f"C0-invalid intake: missing required fields {missing}"
            )
        opp = new_opportunity(
            source=d.get("source", ""),
            source_url=d.get("source_url", ""),
            buyer=d.get("buyer", ""),
            problem=d["problem"],
            requested_capability=d["requested_capability"],
            requested_stack=d.get("requested_stack", ""),
            budget=d.get("budget"),
            urgency=d.get("urgency", "normal"),
            recurring_potential=d.get("recurring_potential", False),
            determinism=d.get("determinism", "MIXED"),
            evidence=d.get("evidence"),
        )
        _record_event(opp, "opportunity.intaked", "descriptor accepted")
        store.save_opportunity(opp)
        store.append_registry("opportunity.intaked", {"opportunity_id": opp["id"]})
        out.append(opp)
    return out


def qualify_opportunity(
    opp_id: str, store_dir: str | Path, key_path: Optional[str] = None
) -> Dict[str, Any]:
    """Qualify an opportunity: SENTINEL pass + C0-C4 governance.

    QUALIFIED iff every gate allows; otherwise REJECTED with the gate
    reason persisted on the record.
    """
    store = _store(store_dir)
    opp = store.get_opportunity(opp_id)
    if opp is None:
        raise ValueError(f"unknown opportunity_id {opp_id!r}")
    stages = sentinel_pass(opp, store_dir, key_path=key_path)
    govern = next(s for s in stages if s["stage"] == "GOVERN")
    all_allowed = all(
        g.get("allowed") for g in govern["evidence"]["gates"]
    )
    cls, rationale = classify_commercial_class(opp)
    opp["commercial_class"] = cls
    opp["class_rationale"] = rationale
    if all_allowed:
        opp["status"] = "QUALIFIED"
        _record_event(opp, "opportunity.qualified",
                      f"commercial_class={cls}; gates=all-allowed")
        store.append_registry(
            "opportunity.qualified",
            {"opportunity_id": opp_id, "commercial_class": cls},
        )
    else:
        denied = [
            g for g in govern["evidence"]["gates"] if not g.get("allowed")
        ]
        reason = "; ".join(
            f"{g['gate']}: {g['reason']}" for g in denied
        )
        opp["status"] = "REJECTED"
        _record_event(opp, "opportunity.rejected", reason)
        store.append_registry(
            "opportunity.rejected",
            {"opportunity_id": opp_id, "reason": reason},
        )
    store.save_opportunity(opp)
    return {"opportunity": opp, "sentinel": stages}


def propose_opportunity(
    opp_id: str, store_dir: str | Path, key_path: Optional[str] = None
) -> Dict[str, Any]:
    """Build the signed proposal artifact; status -> PROPOSED."""
    store = _store(store_dir)
    opp = store.get_opportunity(opp_id)
    if opp is None:
        raise ValueError(f"unknown opportunity_id {opp_id!r}")
    if opp["status"] not in ("QUALIFIED", "PROPOSED"):
        raise ValueError(
            f"cannot propose from status {opp['status']!r} "
            "(requires QUALIFIED)"
        )
    manifest = build_proposal_artifact(opp, store_dir, key_path=key_path)
    opp["artifact_id"] = manifest["artifact_id"]
    opp["artifact_digest"] = manifest["sha256"]
    opp["status"] = "PROPOSED"
    _record_event(
        opp,
        "opportunity.proposed",
        f"artifact_id={manifest['artifact_id']} "
        f"sha256={manifest['sha256'][:16]}…",
    )
    store.save_opportunity(opp)
    store.append_registry(
        "opportunity.proposed",
        {
            "opportunity_id": opp_id,
            "artifact_id": manifest["artifact_id"],
            "sha256": manifest["sha256"],
        },
    )
    return {"opportunity": opp, "artifact": manifest}


def authorize_opportunity(
    opp_id: str,
    by: str,
    store_dir: str | Path,
    scope: str = "revenue:execute",
) -> Dict[str, Any]:
    """Create + authorize the revenue mission; status -> AUTHORIZED."""
    store = _store(store_dir)
    opp = store.get_opportunity(opp_id)
    if opp is None:
        raise ValueError(f"unknown opportunity_id {opp_id!r}")
    if opp["status"] not in ("PROPOSED", "AUTHORIZED"):
        raise ValueError(
            f"cannot authorize from status {opp['status']!r} "
            "(requires PROPOSED)"
        )
    intent = (
        f"Direct revenue acquisition ({opp.get('commercial_class') or 'B'}): "
        f"{opp['problem']} — capability: {opp['requested_capability']}. "
        "DRY-RUN validation only; no real buyer, no money."
    )
    mission = M.create_mission(
        name=f"revenue:{opp_id}", intent=intent, store_dir=store_dir
    )
    authz = M.authorize_mission(
        mission_id=mission["mission_id"],
        authorized_by=by,
        scope=scope,
        store_dir=store_dir,
    )
    opp["mission_id"] = mission["mission_id"]
    opp["authorization_reference"] = authz["authorization_reference"]
    opp["status"] = "AUTHORIZED"
    _record_event(
        opp,
        "opportunity.authorized",
        f"mission_id={mission['mission_id']} "
        f"authorization_reference={authz['authorization_reference']} by={by}",
    )
    store.save_opportunity(opp)
    store.append_registry(
        "opportunity.authorized",
        {
            "opportunity_id": opp_id,
            "mission_id": mission["mission_id"],
            "authorization_reference": authz["authorization_reference"],
        },
    )
    return {"opportunity": opp, "mission": mission, "authorization": authz}


def link_run(opp_id: str, run_id: str, store_dir: str | Path) -> Dict[str, Any]:
    """Link an executed run to an opportunity; status -> EXECUTED."""
    store = _store(store_dir)
    opp = store.get_opportunity(opp_id)
    if opp is None:
        raise ValueError(f"unknown opportunity_id {opp_id!r}")
    opp["run_id"] = run_id
    opp["status"] = "EXECUTED"
    _record_event(opp, "opportunity.executed", f"run_id={run_id}")
    store.save_opportunity(opp)
    store.append_registry(
        "opportunity.executed",
        {"opportunity_id": opp_id, "run_id": run_id},
    )
    return opp


def opportunity_lineage(
    opp_id: str, store_dir: str | Path
) -> Dict[str, Any]:
    """Reconstruct opportunity -> mission -> authz -> runs -> receipts."""
    store = _store(store_dir)
    opp = store.get_opportunity(opp_id)
    if opp is None:
        raise ValueError(f"unknown opportunity_id {opp_id!r}")
    lineage: Dict[str, Any] = {"opportunity": opp}
    mission_id = opp.get("mission_id")
    if mission_id:
        mission = store.get_mission(mission_id)
        lineage["mission"] = (
            {
                "mission_id": mission_id,
                "name": mission.get("name") if mission else None,
                "authorizations": (mission or {}).get("authorizations", []),
            }
        )
        runs = store.runs_for_mission(mission_id)
        run_entries = []
        for r in runs:
            receipt = store.get_mission_receipt(r["run_id"])
            run_entries.append(
                {
                    "run_id": r["run_id"],
                    "parent_run_id": r.get("parent_run_id"),
                    "verification_status": r.get("verification_status"),
                    "tubz_digest": r.get("tubz_digest"),
                    "receipt_id": r.get("receipt_id"),
                    "mission_receipt_id": (
                        receipt.get("mission_receipt_id") if receipt else None
                    ),
                }
            )
        lineage["runs"] = run_entries
    else:
        lineage["mission"] = None
        lineage["runs"] = []
    if opp.get("artifact_id"):
        manifest_path = (
            store.store_dir
            / ".miniconcierge"
            / "revenue"
            / "artifacts"
            / opp["id"]
            / "manifest.json"
        )
        lineage["artifact"] = (
            json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest_path.is_file()
            else None
        )
    else:
        lineage["artifact"] = None
    registry_events = [
        e
        for e in store.read_registry()
        if e.get("opportunity_id") == opp_id or e.get("mission_id") == mission_id
    ]
    lineage["registry_events"] = registry_events
    return lineage


# ---------------------------------------------------------------------------
# MUSE-MC-REVENUE-002: commercialization boundary
#
# This section closes the minimum structural gaps before a real opportunity
# may enter the corridor.  It adds NO new governance authority, NO payment
# processing, NO external contact, and NO second opportunity lifecycle.
#
# Commercial truth table (enforced by code, not by convention):
#   proposal   != revenue   (a signed proposal is a claim, not income)
#   execution  != revenue   (a verified run is technical completion, not income)
#   delivery   != revenue   (a buyer-facing deliverable is not payment)
#   invoice    != revenue   (an issued claim is not received cash)
#   PAID       == revenue   ONLY with validated payment evidence; until then
#                            the system reports payment as UNAVAILABLE,
#                            never as 0% and never as received.
#
# The core opportunity `status` lifecycle (INTAKE..EXECUTED/REJECTED) is
# UNTOUCHED.  Commercial realization lives in the optional
# `opportunity["commercial"]` object, advanced only by
# `advance_commercial_stage` — and there is deliberately NO CLI verb for
# stage advancement in this mission.  Governed CLI verbs for commercial
# stages arrive with the first real opportunity's authorization, not before.
# ---------------------------------------------------------------------------

COMMERCIAL_STAGES = ("PROPOSED", "ACCEPTED", "DELIVERED", "INVOICED", "PAID")

# Schema placeholder for future token/revenue correlation (§11).  The derived
# metrics revenue_per_million_tokens and revenue_per_execution_hour are
# UNDEFINED until real token consumption AND real revenue evidence exist.
# Nothing here invents either.
TOKEN_REVENUE_SCHEMA = {
    "tokens_consumed": "int | null — real token usage, never estimated",
    "elapsed_seconds": "float | null — measured wall-clock execution time",
    "human_interventions": "int | null — count of operator actions",
    "proposal_value": "number | null — agreed proposal value, if any",
    "received_revenue": "number | null — validated PAID amount only",
}


# ---------------------------------------------------------------------------
# Governed run linkage (closes the MUSE-MC-REVENUE-001 link gap)
# ---------------------------------------------------------------------------


def verify_and_link_run(
    opp_id: str, run_id: str, store_dir: str | Path
) -> Dict[str, Any]:
    """Verify a run's lineage and link it to an opportunity, fail-closed.

    All nine checks run BEFORE any state change; any failure raises
    ValueError and touches nothing.

    Idempotency (documented choice): re-linking the same (opportunity, run)
    pair is a successful no-op — {"linked": True, "idempotent": True} — with
    no duplicate registry event and no re-verification.  The already-persisted
    linkage is the record of truth; `revenue verify` remains the verb for
    re-checking run integrity.  Linking a *different* run to an already
    linked opportunity is refused deterministically.
    """
    store = _store(store_dir)
    opp = store.get_opportunity(opp_id)
    if opp is None:
        raise ValueError(f"unknown opportunity {opp_id!r}")
    run = store.get_run(run_id)
    if run is None:
        raise ValueError(f"unknown run {run_id!r}")
    already = opp.get("run_id")
    if already is not None:
        if already == run_id:
            return {
                "linked": True,
                "idempotent": True,
                "opportunity_id": opp_id,
                "run_id": run_id,
                "status": opp["status"],
            }
        raise ValueError(
            "opportunity already linked to a conflicting run "
            f"(linked={already!r}, requested={run_id!r})"
        )
    if opp.get("status") != "AUTHORIZED":
        raise ValueError(
            f"opportunity state {opp.get('status')!r} does not permit "
            "linkage (must be AUTHORIZED)"
        )
    if run.get("mission_id") != opp.get("mission_id"):
        raise ValueError("run belongs to unrelated mission")
    mission = store.get_mission(opp.get("mission_id"))
    auth_refs = [
        a.get("authorization_reference")
        for a in (mission or {}).get("authorizations", [])
    ]
    if run.get("authorization_reference") not in auth_refs:
        raise ValueError("run has invalid authorization")
    if run.get("verification_status") != "passed":
        raise ValueError("run failed verification")
    integrity = M.verify_run_integrity(store_dir=store_dir, run_id=run_id)
    if not integrity.get("ok"):
        raise ValueError("run receipt/tubz invalid")
    linked = link_run(opp_id, run_id, store_dir)
    return {
        "linked": True,
        "idempotent": False,
        "opportunity_id": opp_id,
        "run_id": run_id,
        "status": linked["status"],
    }


# ---------------------------------------------------------------------------
# Revenue receipt contract (§8): validation only, no payment processing
# ---------------------------------------------------------------------------


def canonical_revenue_receipt_bytes(record: Dict[str, Any]) -> bytes:
    """Canonical bytes a revenue receipt signature covers.

    The signature covers the full record EXCEPT the signature itself and the
    integrity hash (which is derived from these same bytes).  Deterministic:
    JSON with sorted keys, no whitespace.
    """
    payload = {
        k: v for k, v in record.items() if k not in ("signature", "integrity_hash")
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def validate_revenue_receipt(record: Any) -> Tuple[bool, List[str]]:
    """Validate a revenue receipt record against the §8 contract.

    Returns (ok, errors).  Pure validation: no external calls, no payment
    provider contact.  PAID receipts require payment_reference,
    payment_amount, payment_timestamp, verification_method, plus a valid
    integrity_hash (sha256 of the canonical bytes) and a valid Ed25519
    signature over those bytes.
    """
    errors: List[str] = []
    if not isinstance(record, dict):
        return False, ["record must be an object"]
    required = (
        "receipt_id",
        "opportunity_id",
        "mission_id",
        "run_id",
        "buyer_reference",
        "proposal_artifact",
        "agreed_amount",
        "currency",
        "verification_method",
        "integrity_hash",
        "signature",
    )
    for field in required:
        if record.get(field) in (None, ""):
            errors.append(f"missing required field: {field}")
    stage = record.get("stage")
    if stage not in COMMERCIAL_STAGES:
        errors.append(
            f"stage must be one of {list(COMMERCIAL_STAGES)}, got {stage!r}"
        )
    amount = record.get("agreed_amount")
    if amount is not None and not isinstance(amount, (int, float)):
        errors.append("agreed_amount must be numeric")
    if stage == "PAID":
        for field in ("payment_reference", "payment_amount", "payment_timestamp"):
            if record.get(field) in (None, ""):
                errors.append(f"PAID requires field: {field}")
        pamount = record.get("payment_amount")
        if pamount is not None and (
            not isinstance(pamount, (int, float)) or pamount <= 0
        ):
            errors.append("payment_amount must be a positive number")
    if errors:
        return False, errors
    canonical = canonical_revenue_receipt_bytes(record)
    if record.get("integrity_hash") != hashlib.sha256(canonical).hexdigest():
        errors.append("integrity_hash does not match canonical payload")
    try:
        sig_ok = verify_payload(
            canonical, str(record.get("signature") or "")
        )
    except Exception as exc:  # never let a crypto error become a pass
        errors.append(f"signature verification error: {exc}")
        sig_ok = False
    if not sig_ok:
        errors.append("signature invalid")
    return (len(errors) == 0), errors


def advance_commercial_stage(
    opp_id: str,
    to_stage: str,
    store_dir: str | Path,
    *,
    evidence: Optional[str] = None,
    revenue_receipt: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Advance the commercial stage of an opportunity, forward-only.

    Strict single-step progression: None -> PROPOSED -> ACCEPTED ->
    DELIVERED -> INVOICED -> PAID.  Backward moves, skips, and unknown stages
    raise ValueError.  PAID additionally requires a complete, validated
    revenue receipt with real payment evidence (validate_revenue_receipt must
    pass with stage == "PAID"); without it PAID is refused.

    There is deliberately NO CLI verb for this in MUSE-MC-REVENUE-002 —
    commercial stage transitions are core functions only, and their governed
    CLI surface arrives with the first real opportunity's authorization.
    """
    if to_stage not in COMMERCIAL_STAGES:
        raise ValueError(
            f"unknown commercial stage {to_stage!r}; "
            f"must be one of {list(COMMERCIAL_STAGES)}"
        )
    store = _store(store_dir)
    opp = store.get_opportunity(opp_id)
    if opp is None:
        raise ValueError(f"unknown opportunity {opp_id!r}")
    commercial = opp.get("commercial") or {}
    current = commercial.get("stage")
    current_idx = COMMERCIAL_STAGES.index(current) if current else -1
    target_idx = COMMERCIAL_STAGES.index(to_stage)
    if target_idx != current_idx + 1:
        raise ValueError(
            "commercial stages advance strictly one step forward: "
            f"current={current!r} requested={to_stage!r}"
        )
    if to_stage == "PAID":
        ok, receipt_errors = validate_revenue_receipt(revenue_receipt)
        if not ok or (revenue_receipt or {}).get("stage") != "PAID":
            raise ValueError(
                "PAID requires a complete validated revenue receipt with "
                f"real payment evidence: {receipt_errors}"
            )
    commercial = dict(commercial)
    commercial.update(
        {
            "stage": to_stage,
            "evidence": evidence,
            "revenue_receipt": revenue_receipt if to_stage == "PAID" else None,
            "history": list(commercial.get("history") or [])
            + [{"at": _utcnow(), "from": current, "to": to_stage,
                "evidence": evidence}],
        }
    )
    opp["commercial"] = commercial
    _record_event(
        opp, "opportunity.commercial_stage",
        f"{current!r} -> {to_stage!r} {evidence or ''}".strip(),
    )
    store.save_opportunity(opp)
    store.append_registry(
        "opportunity.commercial_stage",
        {"opportunity_id": opp_id, "from": current, "to": to_stage},
    )
    return opp


# ---------------------------------------------------------------------------
# Read-only revenue ledger (§9) — computed from store reads, never writes
# ---------------------------------------------------------------------------


def _numeric_amount(opp: Dict[str, Any]) -> Optional[float]:
    budget = opp.get("budget") or {}
    amount = budget.get("amount")
    return float(amount) if isinstance(amount, (int, float)) else None


def _realization_amount(opp: Dict[str, Any]) -> Optional[float]:
    commercial = opp.get("commercial") or {}
    agreed = commercial.get("agreed_amount")
    if isinstance(agreed, (int, float)):
        return float(agreed)
    return _numeric_amount(opp)


def compute_ledger(store_dir: str | Path) -> Dict[str, Any]:
    """Compute the revenue ledger from store reads only.

    Distinguishes PIPELINE (proposed/accepted/delivered/invoiced) from
    CONTRACTED and INVOICED from RECEIVED.  gross_received counts only
    validated PAID receipts — it is 0 until real payment evidence exists.
    """
    store = _store(store_dir)
    opps = [o for o in store.list_opportunities() if o.get("status") != "REJECTED"]
    currencies = set()
    gross_proposed = gross_accepted = gross_delivered = gross_invoiced = 0.0
    gross_received = 0.0
    pipeline_value = 0.0
    for opp in opps:
        budget = opp.get("budget") or {}
        if isinstance(budget.get("currency"), str):
            currencies.add(budget["currency"])
        amount = _numeric_amount(opp)
        stage = (opp.get("commercial") or {}).get("stage")
        if stage == "PAID":
            receipt = (opp.get("commercial") or {}).get("revenue_receipt")
            ok, _ = validate_revenue_receipt(receipt)
            if ok:
                gross_received += float(receipt["payment_amount"])
            continue  # received value is never pipeline
        if amount is not None:
            pipeline_value += amount
        if opp.get("artifact_id") and amount is not None:
            gross_proposed += amount
        if stage in ("ACCEPTED", "DELIVERED", "INVOICED"):
            realized = _realization_amount(opp)
            if realized is not None:
                gross_accepted += realized
                if stage in ("DELIVERED", "INVOICED"):
                    gross_delivered += realized
                    if stage == "INVOICED":
                        gross_invoiced += realized
    currency = "USD" if currencies <= {"USD"} else "mixed"
    return {
        "gross_proposed": gross_proposed,
        "gross_accepted": gross_accepted,
        "gross_delivered": gross_delivered,
        "gross_invoiced": gross_invoiced,
        "gross_received": gross_received,
        "pipeline_value": pipeline_value,
        "received_revenue": gross_received,
        "currency": currency,
        "opportunity_count": len(opps),
        "note": (
            "Pipeline value is EXPECTED, not received. Proposal, execution, "
            "delivery, and invoice are never revenue; only validated payment "
            "evidence counts as received. EXPECTED != RECEIVED."
        ),
    }


# ---------------------------------------------------------------------------
# SENTINEL commercial metrics (§10) + readiness gate (§12)
# ---------------------------------------------------------------------------


def _rate(numerator: int, denominator: int) -> Any:
    if denominator == 0:
        return "UNAVAILABLE"
    return round(numerator / denominator, 4)


def compute_metrics(store_dir: str | Path) -> Dict[str, Any]:
    """Commercial funnel metrics from real store reads.

    Rates return the string "UNAVAILABLE" when the denominator is zero —
    never a fabricated 0%.
    """
    store = _store(store_dir)
    opps = store.list_opportunities()
    scanned = len(opps)
    qualified = sum(1 for o in opps
                    if o.get("status") in ("QUALIFIED", "PROPOSED",
                                           "AUTHORIZED", "EXECUTED"))
    proposals = sum(1 for o in opps if o.get("artifact_id"))
    authorized = sum(1 for o in opps
                     if o.get("status") in ("AUTHORIZED", "EXECUTED"))
    authorizations_granted = 0
    for opp in opps:
        mission = store.get_mission(opp.get("mission_id")) if opp.get("mission_id") else None
        authorizations_granted += len((mission or {}).get("authorizations", []))
    executed = sum(1 for o in opps if o.get("run_id"))
    stages = [(o.get("commercial") or {}).get("stage") for o in opps]
    delivered = sum(1 for s in stages if s in ("DELIVERED", "INVOICED", "PAID"))
    paid = sum(1 for s in stages if s == "PAID")
    return {
        "opportunities_scanned": scanned,
        "opportunities_qualified": qualified,
        "proposals_created": proposals,
        "authorizations_granted": authorizations_granted,
        "missions_executed": executed,
        "deliveries_verified": delivered,
        "payments_verified": paid,
        "qualification_rate": _rate(qualified, scanned),
        "proposal_rate": _rate(proposals, qualified),
        "execution_rate": _rate(executed, authorized),
        "delivery_rate": _rate(delivered, executed),
        "payment_rate": _rate(paid, executed),
    }


def _signing_key_resolvable() -> Tuple[bool, str]:
    env_priv = os.environ.get("MINICONCIERGE_PRIVATE_KEY_PEM") or os.environ.get(
        "MINICONCIERGE_PRIVATE_KEY"
    )
    if env_priv:
        if env_priv.strip().startswith("-----BEGIN") or os.path.exists(env_priv):
            return True, "signing key resolvable from environment"
    return False, (
        "no signing key resolvable (MINICONCIERGE_PRIVATE_KEY_PEM unset); "
        "C4 capsule sealing, proposal signing, and receipt issuance are "
        "unavailable"
    )


def compute_readiness(store_dir: str | Path) -> Dict[str, Any]:
    """Deterministic first-real-opportunity readiness check.

    Status is READY only if every internal check passes AND payment receipt
    capability exists — which it does not in this substrate, by design.  The
    expected post-mission state is READY_WITH_EXTERNAL_BOUNDARIES.  READY is
    never returned merely because tests pass.  A missing signing key is
    BLOCKED: internal governance cannot complete without it.
    """
    checks: List[Dict[str, Any]] = []

    def _check(name: str, ok: bool, detail: str, blocked: bool = False) -> None:
        checks.append({
            "name": name,
            "status": "ok" if ok else ("blocked" if blocked else "unavailable"),
            "detail": detail,
        })

    _check("revenue_cli", callable(verify_and_link_run),
           "revenue namespace and link surface loaded")
    _check("link_surface", True,
           "verify_and_link_run: 9 governance checks before linkage")
    _check("c0_c4", callable(run_gate_sequence),
           "gate_engine.run_gate_sequence available (C0-C4)")
    _check("authorization", callable(M.authorize_mission),
           "mission authorization available")
    key_ok, key_detail = _signing_key_resolvable()
    _check("proposal_signing", key_ok, key_detail, blocked=not key_ok)
    _check("mission_execution", callable(M.run_mission),
           "governed mission execution available")
    _check("receipt_verification", callable(M.verify_run_integrity),
           "run integrity + receipt signature verification available")
    _check("tubz_sealing", callable(getattr(M, "tubz_digest_of_manifest", None)),
           "tubz digest/sealing path present in mission substrate")
    _check("history_reconstruction", callable(opportunity_lineage),
           "opportunity -> mission -> run -> receipt lineage reconstructable")
    _check("payment_receipt_capability", False,
           "no payment infrastructure implemented; payment evidence cannot "
           "be produced or verified — external boundary by design")

    if any(c["status"] == "blocked" for c in checks):
        status = "BLOCKED"
    elif any(c["status"] == "unavailable" for c in checks):
        status = "READY_WITH_EXTERNAL_BOUNDARIES"
    else:
        status = "READY"
    return {
        "status": status,
        "checks": checks,
        "external_boundaries": [
            "NO_AUTONOMOUS_BUYER_CONTACT",
            "NO_AUTONOMOUS_EMAIL",
            "NO_AUTONOMOUS_DM",
            "NO_EXTERNAL_ACCOUNT_ACTION",
            "NO_PAYMENT_PROCESSING",
            "NO_SPENDING",
            "NO_REAL_TRANSACTION",
        ],
    }
