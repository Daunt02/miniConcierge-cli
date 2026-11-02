"""Reference mission runner — the canonical end-to-end demonstration (Mission 02).

Executes the §6 reference mission path at the backend level on the ruled
test adapter: intake → spec → authorize → admit → schedule/execute →
receipt → verify → review/close. Deterministic: same inputs produce the
same path (the test adapter is side-effect-free by test assertion).

This is the integration proof of the vertical slice. UI/CLI exposure is a
separate authorization and is not built here.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

from mini_concierge.cli.core import crypto as _crypto
from mini_concierge.cli.core.event_log import EventLog, EventType

from .mission import MissionState, MissionStore, create_mission
from .plan import emit_plan
from .grants import GrantLedger, _env_keys, issue_grant
from .admission import AdmissionDecision, admit
from .miniqueue import (
    AuthorizationRecord,
    MiniQueue,
    QueueEntry,
    claim_entry,
    intake_packet,
)
from .miniqueue.service import MiniQueue as MiniQueueService
from .invoke import invoke_admitted, UnadmittedInvocation
from .idempotency import IdempotencyStore
from .verify import verify_evidence
from .review import get_review, close_mission


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _sign_receipt(doc: dict[str, Any], signer_key_pem: Optional[str]) -> dict[str, Any]:
    canonical = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("utf-8")
    with _env_keys(signer_key_pem, None):
        doc["signature"] = _crypto.sign_payload(canonical)
    return doc


def run_reference_mission(
    workdir: str | Path,
    *,
    operator: str,
    title: str = "MVP reference mission",
    scope: str = "reference vertical slice",
    private_key_pem: Optional[str] = None,
    public_key_pem: Optional[str] = None,
    capability: str = "test.noop",
) -> dict[str, Any]:
    """Run the full §6 backend path. Returns the run report.

    All durable state lands under `workdir` (mission store, grant ledger,
    queue dir, idempotency store, event log).
    """
    workdir = Path(workdir)
    run_id = f"RUN-{uuid4().hex[:12]}"
    now = _utcnow()
    not_before = (now - timedelta(minutes=5)).isoformat()
    not_after = (now + timedelta(hours=1)).isoformat()

    mission_store = MissionStore(workdir / "missions.jsonl")
    grant_ledger = GrantLedger(workdir / "grants.jsonl")
    queue = MiniQueueService(workdir / "queue")
    idem = IdempotencyStore(workdir / "idempotency.json")
    event_log = EventLog(name=run_id)

    def log(event_type: str, actor: str, payload: dict[str, Any]) -> None:
        event_log.append(event_type, actor, payload, deterministic=True)

    # 1. Create mission (intake).
    mission = create_mission(
        mission_store,
        title=title,
        scope=scope,
        success_criteria=["backend §6 path executes on the test adapter with a signed receipt"],
        operator=operator,
    )
    mission_scope = f"{mission.mission_id}:reference-slice"
    log(EventType.EVIDENCE_ADD.value, operator, {"step": "create", "mission_id": mission.mission_id})

    # 2. Plan and review (planning does not authorize).
    plan = emit_plan(
        mission.mission_id,
        "Reference mission: prove the governed backend path on test.noop.",
        [
            {
                "slice_id": "reference-slice",
                "title": "governed test-adapter invocation",
                "scope": mission_scope,
                "verification_named": "verify_evidence all_ok",
            }
        ],
    )
    mission_store.transition(mission.mission_id, MissionState.PLANNED, operator,
                             reason="plan emitted (PROPOSED, not authorized)")
    mission.refs["plan_ref"] = plan.plan_id
    mission_store.put(mission)
    log(EventType.PLAN_PROPOSAL.value, operator, {"step": "plan", "plan_id": plan.plan_id})

    # 3. Authorize: operator issues the grant.
    grant = issue_grant(
        principal="mvp-runner",
        capability=capability,
        scope=mission_scope,
        not_before=not_before,
        not_after=not_after,
        issuer=operator,
        private_key_pem=private_key_pem,
    )
    grant_ledger.add(grant)
    mission_store.transition(mission.mission_id, MissionState.AUTHORIZED, operator,
                             reason=f"operator grant {grant.grant_id}")
    mission.refs.setdefault("grant_refs", []).append(grant.grant_id)
    mission_store.put(mission)
    log(EventType.EVIDENCE_ADD.value, operator, {"step": "authorize", "grant_id": grant.grant_id})

    # 4. Admit: backend independently validates before protected work.
    admission = admit(
        grant.grant_id, capability, mission_scope, grant_ledger,
        now=now, grant_public_key_pem=public_key_pem, signer_key_pem=private_key_pem,
    )
    if admission.decision != AdmissionDecision.ALLOW:
        raise RuntimeError(f"reference mission denied at admission: {admission.reason}")
    mission.refs.setdefault("admission_refs", []).append(admission.admission_id)
    mission_store.put(mission)
    log(EventType.EVIDENCE_ADD.value, "miniGovern-backend",
        {"step": "admit", "admission_id": admission.admission_id})

    # 5. Schedule and execute.
    mission_store.transition(mission.mission_id, MissionState.EXECUTING, "mvp-runner",
                             reason="admitted; scheduling work")
    entry = QueueEntry(
        mission_id=mission.mission_id,
        slice_id="reference-slice",
        title="governed test-adapter invocation",
        scope_bounded=mission_scope,
        verification_named="verify_evidence all_ok",
        capability=capability,
        payload={},
    )
    queue.enqueue(entry, actor="mvp-runner")
    queue.stage_for_authorization(entry.entry_id, actor="mvp-runner")
    auth_record = AuthorizationRecord(
        record_id=grant.grant_id,
        granted_by="miniGovern",
        granted_at=now.isoformat(),
        scope=mission_scope,
        expires_at=grant.not_after,
        source=f"grant:{grant.grant_id} admission:{admission.admission_id}",
    )
    queue.authorize_entry(entry.entry_id, auth_record, actor="mvp-runner", now=now,
                          grant_ledger=grant_ledger, grant_public_key_pem=public_key_pem,
                          signer_key_pem=private_key_pem)
    # X03 / R-2: claim re-validates the grant against the LIVE ledger.
    claimed = queue.claim_next("mvp-runner", auth_record, now=now,
                               grant_ledger=grant_ledger,
                               grant_public_key_pem=public_key_pem,
                               signer_key_pem=private_key_pem)
    assert claimed is not None and claimed.entry_id == entry.entry_id
    # X03 / slice-2 brief #1: bounded execution context; EXECUTING requires it.
    handoff = queue.issue_handoff(entry.entry_id, "mvp-runner", auth_record, now=now,
                                  grant_ledger=grant_ledger,
                                  grant_public_key_pem=public_key_pem,
                                  signer_key_pem=private_key_pem)
    queue.begin_execution(entry.entry_id, handoff, "mvp-runner", now=now)
    log(EventType.TOOL_CALL.value, "mvp-runner",
        {"step": "schedule+execute", "entry_id": entry.entry_id, "capability": capability})

    # Idempotency: first delivery proceeds; duplicates would be rejected.
    idem_key = f"{run_id}:{capability}"
    assert idem.check_and_record(idem_key, effect="INVOKE"), "fresh run must be first delivery"

    from mini_concierge.adapter_registry import get_adapter
    adapter = get_adapter("test_adapter")()
    try:
        outcome_payload = invoke_admitted(
            adapter, capability, {}, admission, grant_ledger,
            now=now, grant_public_key_pem=public_key_pem,
            admission_public_key_pem=public_key_pem, signer_key_pem=private_key_pem,
            # FP12: the canonical sealed history for this run lands with
            # the run's other durable state.
            lifecycle_store_dir=str(workdir / "lifecycle"),
        )
    except UnadmittedInvocation as exc:
        raise RuntimeError(f"reference mission invocation denied: {exc}") from exc
    outcome = {"ok": True, "detail": "test adapter executed", "result": outcome_payload}
    log(EventType.TOOL_RESULT.value, "test_adapter", {"step": "executed", "ok": True})

    queue.complete_entry(entry.entry_id, "mvp-runner", attestation="test adapter returned ok")

    # 6. Durable receipt.
    receipt = _sign_receipt(
        {
            "receipt_id": f"RCPT-{uuid4().hex[:12]}",
            "type": "execution-receipt",
            "run_id": run_id,
            "mission_id": mission.mission_id,
            "capability": capability,
            "grant_id": grant.grant_id,
            "admission_id": admission.admission_id,
            # X03 / brief #3: the receipt closes the chain (handoff + grant + holder).
            "handoff_id": handoff["handoff_id"],
            "holder": "mvp-runner",
            "outcome": outcome_payload,
            "issued_at": _utcnow().isoformat(),
            "issuer": "miniConcierge-backend",
        },
        private_key_pem,
    )
    (workdir / f"{receipt['receipt_id']}.json").write_text(
        json.dumps(receipt, indent=2, sort_keys=True), encoding="utf-8"
    )
    mission.refs.setdefault("receipt_refs", []).append(receipt["receipt_id"])
    mission_store.put(mission)

    # 7. Verify evidence (four §6 checks).
    event_log.save(str(workdir / "eventlog.json"))
    report = verify_evidence(
        run_id=run_id,
        mission_id=mission.mission_id,
        outcome=outcome,
        grant_id=grant.grant_id,
        admission=admission,
        queue=queue,
        event_log=event_log,
        grant_ledger=grant_ledger,
        expected_run_hash=event_log.compute_run_hash(),
        grant_public_key_pem=public_key_pem,
        admission_public_key_pem=public_key_pem,
        signer_key_pem=private_key_pem,
    )
    if not report.all_ok:
        raise RuntimeError(f"reference mission verification failed: {report.checks}")
    queue.verify_entry(entry.entry_id, "miniConcierge-verify",
                       verification=f"verify_evidence {report.verification_id} all_ok")
    queue.receipt_entry(entry.entry_id, "miniConcierge-verify", receipt_ref=receipt["receipt_id"],
                        receipt=receipt)
    mission_store.transition(mission.mission_id, MissionState.VERIFIED, "miniConcierge-verify",
                             reason=f"verify_evidence {report.verification_id} all_ok")
    mission.refs["verification_ref"] = report.verification_id
    mission_store.put(mission)
    log(EventType.EVIDENCE_ADD.value, "miniConcierge-verify",
        {"step": "verify", "verification_id": report.verification_id, "all_ok": True})

    # 8. Review and close.
    review = get_review(mission.mission_id, mission_store)
    close_mission(mission.mission_id, operator, mission_store, private_key_pem=private_key_pem)

    final = mission_store.get(mission.mission_id)
    return {
        "run_id": run_id,
        "mission_id": mission.mission_id,
        "final_state": final.state.value,
        "grant_id": grant.grant_id,
        "admission_id": admission.admission_id,
        "receipt_id": receipt["receipt_id"],
        "verification_id": report.verification_id,
        "checks": report.checks,
        "review_remaining_work": review["remaining_work"],
        "workdir": str(workdir),
    }
