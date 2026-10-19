"""MVP operator CLI — expose the §6 reference-mission backend path (Mission 02 UI/CLI slice).

Additive only. Every command is a thin operator wrapper over
``mini_concierge.mvp.*`` — no backend contract changes. The operator review
surface is rich terminal rendering (tables/panels), reusing the existing CLI
stack (typer + rich); no new UI framework is introduced.

State model: all durable state lives under ``--workdir`` (default
``./.mvp-work``): missions.jsonl, grants.jsonl, queue/, idempotency.json,
eventlog.json, plus CLI-kept admissions/, runs/, receipts/ and an
operator.json pointer to the current mission/grant/run. This matches the
layout ``run_reference_mission()`` uses, so ``mvp run`` artifacts are
reviewable with ``mvp review``.

Exit codes: 0 = ok; 1 = operator/usage error (fail closed); 3 = admission
evaluated and DENIED (a valid check outcome, script-detectable).
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from mini_concierge.adapter_registry import get_adapter
from mini_concierge.cli.core import crypto as _crypto
from mini_concierge.cli.core.event_log import EventLog, EventType
from mini_concierge.mvp.admission import AdmissionDecision, AdmissionRecord, admit
from mini_concierge.mvp.grants import GrantLedger, _env_keys, issue_grant
from mini_concierge.mvp.idempotency import IdempotencyStore
from mini_concierge.mvp.invoke import UnadmittedInvocation, invoke_admitted
from mini_concierge.mvp.mission import MissionState, MissionStore, create_mission
from mini_concierge.mvp.miniqueue import AuthorizationRecord, QueueEntry
from mini_concierge.mvp.miniqueue.service import MiniQueue as MiniQueueService
from mini_concierge.mvp.plan import emit_plan
from mini_concierge.mvp.reference import run_reference_mission
from mini_concierge.mvp.review import close_mission, get_review
from mini_concierge.mvp.verify import verify_evidence

app = typer.Typer(help="MVP reference-mission operator path (Mission 02 UI/CLI slice)")
console = Console()

mission_app = typer.Typer(help="Mission intake, planning, and status")
grant_app = typer.Typer(help="Grant issuance, inspection, revocation")
app.add_typer(mission_app, name="mission")
app.add_typer(grant_app, name="grant")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _workdir(path: Optional[str]) -> Path:
    wd = Path(path) if path else Path("./.mvp-work")
    wd.mkdir(parents=True, exist_ok=True)
    return wd


def _stores(wd: Path) -> dict[str, Any]:
    return {
        "mission_store": MissionStore(wd / "missions.jsonl"),
        "grant_ledger": GrantLedger(wd / "grants.jsonl"),
        "queue": MiniQueueService(wd / "queue"),
        "idem": IdempotencyStore(wd / "idempotency.json"),
        "wd": wd,
    }


def _op_state(wd: Path) -> dict[str, Any]:
    p = wd / "operator.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def _save_op_state(wd: Path, **kw: Any) -> dict[str, Any]:
    st = _op_state(wd)
    st.update(kw)
    (wd / "operator.json").write_text(json.dumps(st, indent=2, sort_keys=True), encoding="utf-8")
    return st


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _fail(msg: str) -> "typer.Exit":
    console.print(Panel(f"[bold red]Denied / failed:[/bold red] {msg}", border_style="red"))
    raise typer.Exit(1)


def _load_keypair(key_file: Optional[str]) -> tuple[str, str]:
    """Return (private_pem, public_pem). Fail closed when no key is available."""
    from cryptography.hazmat.primitives import serialization

    priv_pem: Optional[str] = None
    if key_file:
        p = Path(key_file)
        if not p.exists():
            _fail(f"key file not found: {key_file}")
        priv_pem = p.read_text(encoding="utf-8")
    else:
        priv_pem = os.environ.get("MINICONCIERGE_PRIVATE_KEY_PEM")
    if not priv_pem:
        _fail("operator signing key required: pass --key-file or set MINICONCIERGE_PRIVATE_KEY_PEM")
    pw_env = os.environ.get("MINICONCIERGE_KEY_PASSPHRASE")
    password = pw_env.encode("utf-8") if pw_env else None
    try:
        priv = serialization.load_pem_private_key(priv_pem.encode("utf-8"), password=password)
        pub = priv.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        ).decode("utf-8")
    except Exception as exc:
        _fail(f"cannot load operator key: {exc}")
    return priv_pem, pub


def _load_pubkey(pubkey_file: Optional[str], key_file: Optional[str]) -> str:
    """Return the operator public PEM for verification paths."""
    if pubkey_file:
        p = Path(pubkey_file)
        if not p.exists():
            _fail(f"public key file not found: {pubkey_file}")
        return p.read_text(encoding="utf-8")
    env_pub = os.environ.get("MINICONCIERGE_PUBLIC_KEY_PEM")
    if env_pub:
        return env_pub
    if key_file:
        _, pub = _load_keypair(key_file)
        return pub
    _fail("public key required: pass --pubkey-file, --key-file, or set MINICONCIERGE_PUBLIC_KEY_PEM")


def _elog(wd: Path) -> EventLog:
    p = wd / "eventlog.json"
    return EventLog.load(p) if p.exists() else EventLog(name="mvp-operator")


def _elog_save(wd: Path, log: EventLog) -> None:
    log.save(wd / "eventlog.json")


def _resolve(wd: Path, explicit: Optional[str], key: str, what: str) -> str:
    if explicit:
        return explicit
    v = _op_state(wd).get(key)
    if not v:
        _fail(f"no {what} given and none recorded in this workdir (pass the explicit option)")
    return v


def _sign_doc(doc: dict[str, Any], private_pem: str) -> dict[str, Any]:
    canonical = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("utf-8")
    with _env_keys(private_pem, None):
        doc["signature"] = _crypto.sign_payload(canonical)
    return doc


def _mission_scope(mission_id: str) -> str:
    return f"{mission_id}:operator-slice"


# ---------------------------------------------------------------------------
# mvp run — full §6 path, one shot
# ---------------------------------------------------------------------------

@app.command("run")
def run_reference(
    operator: str = typer.Option(..., "--operator", help="Operator identity (grant issuer)"),
    title: str = typer.Option("MVP reference mission", "--title", help="Mission title"),
    workdir: Optional[str] = typer.Option(None, "--workdir", help="Durable state dir (default ./.mvp-work)"),
    capability: str = typer.Option("test.noop", "--capability", help="Capability to invoke (default test.noop)"),
    key_file: Optional[str] = typer.Option(None, "--key-file", help="Operator Ed25519 private key PEM file"),
):
    """Run the complete §6 reference-mission path end to end (backend proof)."""
    wd = _workdir(workdir)
    try:
        priv_pem, pub_pem = _load_keypair(key_file)
    except typer.Exit as exc:
        raise exc
    try:
        report = run_reference_mission(
            wd, operator=operator, title=title, capability=capability,
            private_key_pem=priv_pem, public_key_pem=pub_pem,
        )
    except Exception as exc:
        _fail(f"reference mission failed: {exc}")
    _save_op_state(wd, mission_id=report["mission_id"], grant_id=report["grant_id"],
                   run_id=report["run_id"])
    table = Table(title="Reference mission — run report", show_header=True, header_style="bold magenta")
    table.add_column("Field", style="cyan")
    table.add_column("Value", style="green")
    for k in ("run_id", "mission_id", "final_state", "grant_id", "admission_id",
              "receipt_id", "verification_id"):
        table.add_row(k, str(report[k]))
    table.add_row("checks", json.dumps(report["checks"]))
    table.add_row("remaining_work", json.dumps(report["review_remaining_work"]))
    console.print(table)
    console.print(f"[dim]workdir: {report['workdir']}[/dim]")


# ---------------------------------------------------------------------------
# mvp mission — intake, plan, show
# ---------------------------------------------------------------------------

@mission_app.command("create")
def mission_create(
    title: str = typer.Option(..., "--title", help="Mission title"),
    scope: str = typer.Option(..., "--scope", help="Bounded scope statement"),
    operator: str = typer.Option(..., "--operator", help="Requesting operator identity"),
    criteria: str = typer.Option("backend §6 path executes on the test adapter with a signed receipt",
                                 "--criteria", help="Comma-separated success criteria"),
    workdir: Optional[str] = typer.Option(None, "--workdir", help="Durable state dir"),
):
    """§6 'Create mission' — submit a bounded task (intake only, no authorization)."""
    wd = _workdir(workdir)
    s = _stores(wd)
    rec = create_mission(
        s["mission_store"], title=title, scope=scope,
        success_criteria=[c.strip() for c in criteria.split(",") if c.strip()],
        operator=operator,
    )
    log = _elog(wd)
    log.append(EventType.EVIDENCE_ADD.value, operator,
               {"step": "create", "mission_id": rec.mission_id}, deterministic=True)
    _elog_save(wd, log)
    _save_op_state(wd, mission_id=rec.mission_id)
    console.print(Panel(f"[bold green]Mission created[/bold green]\nmission_id: [yellow]{rec.mission_id}[/yellow]\n"
                        f"state: {rec.state.value} (planning does not authorize execution)",
                        border_style="green"))


@mission_app.command("plan")
def mission_plan(
    mission_id: Optional[str] = typer.Option(None, "--mission-id", help="Mission id (default: current)"),
    description: str = typer.Option(..., "--description", help="Specification text"),
    slice_title: str = typer.Option("governed test-adapter invocation", "--slice-title"),
    workdir: Optional[str] = typer.Option(None, "--workdir", help="Durable state dir"),
):
    """§6 'Plan and review' — emit a PROPOSED plan artifact (never authorizes)."""
    wd = _workdir(workdir)
    s = _stores(wd)
    mid = _resolve(wd, mission_id, "mission_id", "mission id")
    try:
        rec = s["mission_store"].get(mid)
    except Exception:
        _fail(f"unknown mission: {mid}")
    scope = _mission_scope(mid)
    plan = emit_plan(
        mid, description,
        [{"slice_id": "operator-slice", "title": slice_title, "scope": scope,
          "verification_named": "verify_evidence all_ok"}],
    )
    s["mission_store"].transition(mid, MissionState.PLANNED, rec.operator,
                                  reason="plan emitted (PROPOSED, not authorized)")
    rec = s["mission_store"].get(mid)
    rec.refs["plan_ref"] = plan.plan_id
    s["mission_store"].put(rec)
    log = _elog(wd)
    log.append(EventType.PLAN_PROPOSAL.value, rec.operator,
               {"step": "plan", "mission_id": mid, "plan_id": plan.plan_id}, deterministic=True)
    _elog_save(wd, log)
    console.print(Panel(f"[bold green]Plan emitted[/bold green] (PROPOSED — not authorized)\n"
                        f"plan_id: [yellow]{plan.plan_id}[/yellow]\nmission: {mid} → PLANNED",
                        border_style="green"))


@mission_app.command("show")
def mission_show(
    mission_id: Optional[str] = typer.Option(None, "--mission-id", help="Mission id (default: current)"),
    workdir: Optional[str] = typer.Option(None, "--workdir", help="Durable state dir"),
):
    """Show a mission record: state, history, and refs."""
    wd = _workdir(workdir)
    s = _stores(wd)
    mid = _resolve(wd, mission_id, "mission_id", "mission id")
    try:
        rec = s["mission_store"].get(mid)
    except Exception:
        _fail(f"unknown mission: {mid}")
    table = Table(title=f"Mission {mid}", show_header=True, header_style="bold magenta")
    table.add_column("Field", style="cyan")
    table.add_column("Value", style="white")
    table.add_row("title", rec.title)
    table.add_row("state", f"[bold]{rec.state.value}[/bold]")
    table.add_row("operator", rec.operator)
    table.add_row("scope", rec.scope)
    table.add_row("refs", json.dumps(rec.refs))
    table.add_row("history steps", str(len(rec.history)))
    console.print(table)


# ---------------------------------------------------------------------------
# mvp grant — issue (authorize), show, revoke
# ---------------------------------------------------------------------------

@grant_app.command("issue")
def grant_issue(
    principal: str = typer.Option(..., "--principal", help="Grantee principal"),
    capability: str = typer.Option("test.noop", "--capability", help="Granted capability"),
    scope: str = typer.Option(..., "--scope", help="Bounded scope statement"),
    issuer: str = typer.Option(..., "--issuer", help="Operator identity issuing the grant"),
    ttl_hours: float = typer.Option(1.0, "--ttl-hours", help="Grant lifetime in hours"),
    mission_id: Optional[str] = typer.Option(None, "--mission-id", help="Mission to authorize (default: current)"),
    key_file: Optional[str] = typer.Option(None, "--key-file", help="Issuer Ed25519 private key PEM file"),
    workdir: Optional[str] = typer.Option(None, "--workdir", help="Durable state dir"),
):
    """§6 'Authorize' — operator issues a signed, time-bound grant (ruled Q1 v0 fields).

    Fails closed without an operator signing key.
    """
    wd = _workdir(workdir)
    s = _stores(wd)
    priv_pem, _ = _load_keypair(key_file)
    mid = _resolve(wd, mission_id, "mission_id", "mission id")
    try:
        rec = s["mission_store"].get(mid)
    except Exception:
        _fail(f"unknown mission: {mid}")
    if rec.state != MissionState.PLANNED:
        _fail(f"authorize requires PLANNED state; mission {mid} is {rec.state.value} "
              f"(planning does not authorize execution)")
    now = _utcnow()
    grant = issue_grant(
        principal=principal, capability=capability, scope=scope,
        not_before=(now - timedelta(minutes=5)).isoformat(),
        not_after=(now + timedelta(hours=ttl_hours)).isoformat(),
        issuer=issuer, private_key_pem=priv_pem,
    )
    s["grant_ledger"].add(grant)
    s["mission_store"].transition(mid, MissionState.AUTHORIZED, issuer,
                                  reason=f"operator grant {grant.grant_id}")
    rec = s["mission_store"].get(mid)
    rec.refs.setdefault("grant_refs", []).append(grant.grant_id)
    s["mission_store"].put(rec)
    log = _elog(wd)
    log.append(EventType.EVIDENCE_ADD.value, issuer,
               {"step": "authorize", "mission_id": mid, "grant_id": grant.grant_id},
               deterministic=True)
    _elog_save(wd, log)
    _save_op_state(wd, mission_id=mid, grant_id=grant.grant_id)
    console.print(Panel(f"[bold green]Grant issued and recorded[/bold green]\n"
                        f"grant_id: [yellow]{grant.grant_id}[/yellow]\n"
                        f"principal: {principal} | capability: {capability}\n"
                        f"valid: {grant.not_before} → {grant.not_after}\n"
                        f"mission {mid} → AUTHORIZED", border_style="green"))


@grant_app.command("show")
def grant_show(
    grant_id: Optional[str] = typer.Option(None, "--grant-id", help="Grant id (default: current)"),
    workdir: Optional[str] = typer.Option(None, "--workdir", help="Durable state dir"),
):
    """Show a grant's ruled v0 fields and revocation status."""
    wd = _workdir(workdir)
    s = _stores(wd)
    gid = _resolve(wd, grant_id, "grant_id", "grant id")
    try:
        g = s["grant_ledger"].get(gid)
    except Exception:
        _fail(f"unknown grant: {gid}")
    table = Table(title=f"Grant {gid}", show_header=True, header_style="bold magenta")
    table.add_column("Field", style="cyan")
    table.add_column("Value", style="white")
    for f in ("grant_id", "principal", "capability", "scope", "not_before", "not_after", "issuer"):
        table.add_row(f, str(getattr(g, f)))
    table.add_row("signature", (g.signature[:32] + "…") if g.signature else "")
    console.print(table)


@grant_app.command("revoke")
def grant_revoke(
    grant_id: Optional[str] = typer.Option(None, "--grant-id", help="Grant id (default: current)"),
    reason: str = typer.Option(..., "--reason", help="Revocation reason"),
    issuer: str = typer.Option(..., "--issuer", help="Revoking operator identity"),
    key_file: Optional[str] = typer.Option(None, "--key-file", help="Issuer Ed25519 private key PEM file"),
    workdir: Optional[str] = typer.Option(None, "--workdir", help="Durable state dir"),
):
    """Revoke a grant. Revoked grants fail admission and execution (fail closed)."""
    wd = _workdir(workdir)
    s = _stores(wd)
    priv_pem, _ = _load_keypair(key_file)
    gid = _resolve(wd, grant_id, "grant_id", "grant id")
    try:
        rev = s["grant_ledger"].revoke(gid, reason=reason, issuer=issuer, private_key_pem=priv_pem)
    except Exception as exc:
        _fail(f"revoke failed: {exc}")
    console.print(Panel(f"[bold yellow]Grant revoked[/bold yellow]\ngrant_id: {gid}\n"
                        f"revoked_at: {rev.revoked_at}\nreason: {reason}", border_style="yellow"))


# ---------------------------------------------------------------------------
# mvp admit — backend admission check
# ---------------------------------------------------------------------------

@app.command("admit")
def admit_check(
    grant_id: Optional[str] = typer.Option(None, "--grant-id", help="Grant id (default: current)"),
    capability: str = typer.Option("test.noop", "--capability", help="Capability under admission"),
    scope: Optional[str] = typer.Option(None, "--scope", help="Scope under admission"),
    key_file: Optional[str] = typer.Option(None, "--key-file", help="Backend signing key PEM file"),
    pubkey_file: Optional[str] = typer.Option(None, "--pubkey-file", help="Grant issuer public key PEM file"),
    workdir: Optional[str] = typer.Option(None, "--workdir", help="Durable state dir"),
):
    """§6 'Admit' — backend independently validates the grant before protected work.

    Prints ALLOW or DENY. Exit 3 on DENY (valid check outcome); a DENY record
    is itself the signed error receipt.
    """
    wd = _workdir(workdir)
    s = _stores(wd)
    gid = _resolve(wd, grant_id, "grant_id", "grant id")
    priv_pem, _ = _load_keypair(key_file)
    pub_pem = _load_pubkey(pubkey_file, key_file)
    try:
        grant = s["grant_ledger"].get(gid)
    except Exception:
        _fail(f"unknown grant: {gid}")
    scope = scope or grant.scope
    rec: AdmissionRecord = admit(
        gid, capability, scope, s["grant_ledger"],
        grant_public_key_pem=pub_pem, signer_key_pem=priv_pem,
    )
    (wd / "admissions").mkdir(parents=True, exist_ok=True)
    (wd / "admissions" / f"{rec.admission_id}.json").write_text(
        rec.model_dump_json(indent=2), encoding="utf-8")
    log = _elog(wd)
    log.append(EventType.EVIDENCE_ADD.value, "miniGovern-backend",
               {"step": "admit", "grant_id": gid, "admission_id": rec.admission_id,
                "decision": rec.decision.value}, deterministic=True)
    _elog_save(wd, log)
    if rec.decision == AdmissionDecision.ALLOW:
        console.print(Panel(f"[bold green]ADMISSION: ALLOW[/bold green]\n"
                            f"admission_id: [yellow]{rec.admission_id}[/yellow]\n"
                            f"grant: {gid} | capability: {capability}",
                            border_style="green"))
    else:
        console.print(Panel(f"[bold red]ADMISSION: DENY[/bold red]\n"
                            f"admission_id: {rec.admission_id}\nreason: {rec.reason}\n"
                            f"Protected work is NOT permitted past C1.",
                            border_style="red"))
        raise typer.Exit(3)


# ---------------------------------------------------------------------------
# mvp execute — schedule + invoke via the test adapter
# ---------------------------------------------------------------------------

@app.command("execute")
def execute_path(
    mission_id: Optional[str] = typer.Option(None, "--mission-id", help="Mission id (default: current)"),
    grant_id: Optional[str] = typer.Option(None, "--grant-id", help="Grant id (default: current)"),
    capability: str = typer.Option("test.noop", "--capability", help="Capability to invoke"),
    operator: str = typer.Option("mvp-operator", "--operator", help="Executing operator identity"),
    key_file: Optional[str] = typer.Option(None, "--key-file", help="Operator Ed25519 private key PEM file"),
    pubkey_file: Optional[str] = typer.Option(None, "--pubkey-file", help="Grant issuer public key PEM file"),
    workdir: Optional[str] = typer.Option(None, "--workdir", help="Durable state dir"),
):
    """§6 'Schedule and execute' — admitted invocation of the test adapter.

    Fails closed: revoked/expired/denied grants never reach the adapter.
    """
    wd = _workdir(workdir)
    s = _stores(wd)
    priv_pem, _ = _load_keypair(key_file)
    pub_pem = _load_pubkey(pubkey_file, key_file)
    mid = _resolve(wd, mission_id, "mission_id", "mission id")
    gid = _resolve(wd, grant_id, "grant_id", "grant id")
    try:
        mission = s["mission_store"].get(mid)
        grant = s["grant_ledger"].get(gid)
    except Exception as exc:
        _fail(str(exc))
    if mission.state != MissionState.AUTHORIZED:
        _fail(f"execute requires AUTHORIZED state; mission {mid} is {mission.state.value}")
    now = _utcnow()
    scope = _mission_scope(mid)

    # Fresh admission at execution time (the hook re-validates again inside invoke).
    admission: AdmissionRecord = admit(
        gid, capability, scope, s["grant_ledger"],
        now=now, grant_public_key_pem=pub_pem, signer_key_pem=priv_pem,
    )
    if admission.decision != AdmissionDecision.ALLOW:
        console.print(Panel(f"[bold red]Execution denied at admission[/bold red]\n"
                            f"reason: {admission.reason}\nThe adapter was not invoked.",
                            border_style="red"))
        raise typer.Exit(1)

    run_id = f"RUN-{uuid4().hex[:12]}"
    queue = s["queue"]
    s["mission_store"].transition(mid, MissionState.EXECUTING, operator, reason="admitted; scheduling work")
    entry = QueueEntry(
        mission_id=mid, slice_id="operator-slice", title="governed test-adapter invocation",
        scope_bounded=scope, verification_named="verify_evidence all_ok",
        capability=capability, payload={},
    )
    queue.enqueue(entry, actor=operator)
    queue.stage_for_authorization(entry.entry_id, actor=operator)
    auth_record = AuthorizationRecord(
        record_id=grant.grant_id, granted_by="miniGovern", granted_at=now.isoformat(),
        scope=scope, expires_at=grant.not_after,
        source=f"grant:{grant.grant_id} admission:{admission.admission_id}",
    )
    queue.authorize_entry(entry.entry_id, auth_record, actor=operator, now=now,
                          grant_ledger=s["grant_ledger"], grant_public_key_pem=pub_pem,
                          signer_key_pem=priv_pem)
    # X03 / R-2: claim re-validates the grant against the LIVE ledger.
    claimed = queue.claim_next(operator, auth_record, now=now,
                               grant_ledger=s["grant_ledger"],
                               grant_public_key_pem=pub_pem, signer_key_pem=priv_pem)
    if claimed is None or claimed.entry_id != entry.entry_id:
        _fail("queue claim failed: entry not claimable")
    # X03 / slice-2 brief #1: bounded execution context; EXECUTING requires it.
    handoff = queue.issue_handoff(entry.entry_id, operator, auth_record, now=now,
                                  grant_ledger=s["grant_ledger"],
                                  grant_public_key_pem=pub_pem, signer_key_pem=priv_pem)
    queue.begin_execution(entry.entry_id, handoff, operator, now=now)

    idem_key = f"{run_id}:{capability}"
    if not s["idem"].check_and_record(idem_key, effect="INVOKE"):
        _fail(f"duplicate delivery refused by idempotency store (key {idem_key})")

    adapter = get_adapter("test_adapter")()
    try:
        outcome_payload = invoke_admitted(
            adapter, capability, {}, admission, s["grant_ledger"], now=now,
            grant_public_key_pem=pub_pem, admission_public_key_pem=pub_pem,
            signer_key_pem=priv_pem,
        )
    except UnadmittedInvocation as exc:
        console.print(Panel(f"[bold red]Execution denied by pre-execution hook[/bold red]\n{exc}\n"
                            f"The adapter recorded zero executions.", border_style="red"))
        raise typer.Exit(1)
    outcome = {"ok": True, "detail": "test adapter executed", "result": outcome_payload}
    queue.complete_entry(entry.entry_id, operator, attestation="test adapter returned ok")

    receipt = _sign_doc({
        "receipt_id": f"RCPT-{uuid4().hex[:12]}",
        "type": "execution-receipt", "run_id": run_id, "mission_id": mid,
        "capability": capability, "grant_id": gid, "admission_id": admission.admission_id,
        # X03 / brief #3: the receipt closes the chain (handoff + grant + holder).
        "handoff_id": handoff["handoff_id"], "holder": operator,
        "outcome": outcome_payload, "issued_at": _utcnow().isoformat(),
        "issuer": "miniConcierge-backend",
    }, priv_pem)
    (wd / "receipts").mkdir(parents=True, exist_ok=True)
    (wd / "receipts" / f"{receipt['receipt_id']}.json").write_text(
        json.dumps(receipt, indent=2, sort_keys=True), encoding="utf-8")
    rec = s["mission_store"].get(mid)
    rec.refs.setdefault("admission_refs", []).append(admission.admission_id)
    rec.refs.setdefault("receipt_refs", []).append(receipt["receipt_id"])
    s["mission_store"].put(rec)
    (wd / "admissions").mkdir(parents=True, exist_ok=True)
    (wd / "admissions" / f"{admission.admission_id}.json").write_text(
        admission.model_dump_json(indent=2), encoding="utf-8")
    (wd / "runs").mkdir(parents=True, exist_ok=True)
    (wd / "runs" / f"{run_id}.json").write_text(json.dumps({
        "run_id": run_id, "mission_id": mid, "grant_id": gid,
        "admission_id": admission.admission_id, "entry_id": entry.entry_id,
        "receipt_id": receipt["receipt_id"], "capability": capability,
        "outcome": outcome, "operator": operator,
    }, indent=2, sort_keys=True), encoding="utf-8")
    log = _elog(wd)
    log.append(EventType.TOOL_CALL.value, operator,
               {"step": "schedule+execute", "run_id": run_id, "entry_id": entry.entry_id},
               deterministic=True)
    log.append(EventType.TOOL_RESULT.value, "test_adapter",
               {"step": "executed", "run_id": run_id, "ok": True}, deterministic=True)
    _elog_save(wd, log)
    _save_op_state(wd, mission_id=mid, grant_id=gid, run_id=run_id)
    console.print(Panel(f"[bold green]Executed[/bold green]\nrun_id: [yellow]{run_id}[/yellow]\n"
                        f"entry: {entry.entry_id}\nreceipt: {receipt['receipt_id']}\n"
                        f"mission {mid} → EXECUTING", border_style="green"))


# ---------------------------------------------------------------------------
# mvp verify — independent evidence verification
# ---------------------------------------------------------------------------

@app.command("verify")
def verify_path(
    run_id: Optional[str] = typer.Option(None, "--run-id", help="Run id (default: current)"),
    key_file: Optional[str] = typer.Option(None, "--key-file", help="Operator Ed25519 private key PEM file"),
    pubkey_file: Optional[str] = typer.Option(None, "--pubkey-file", help="Grant issuer public key PEM file"),
    workdir: Optional[str] = typer.Option(None, "--workdir", help="Durable state dir"),
):
    """§6 'Verify evidence' — verifier checks outcome, receipt integrity,
    authorization context, and audit continuity. Emits a signed report."""
    wd = _workdir(workdir)
    s = _stores(wd)
    priv_pem, _ = _load_keypair(key_file)
    pub_pem = _load_pubkey(pubkey_file, key_file)
    rid = _resolve(wd, run_id, "run_id", "run id")
    rp = wd / "runs" / f"{rid}.json"
    if not rp.exists():
        _fail(f"unknown run: {rid}")
    ctx = json.loads(rp.read_text(encoding="utf-8"))
    ap = wd / "admissions" / f"{ctx['admission_id']}.json"
    admission = AdmissionRecord.model_validate(json.loads(ap.read_text(encoding="utf-8")))
    log = _elog(wd)
    report = verify_evidence(
        run_id=rid, mission_id=ctx["mission_id"], outcome=ctx["outcome"],
        grant_id=ctx["grant_id"], admission=admission, queue=s["queue"],
        event_log=log, grant_ledger=s["grant_ledger"],
        expected_run_hash=log.compute_run_hash(),
        grant_public_key_pem=pub_pem, admission_public_key_pem=pub_pem,
        signer_key_pem=priv_pem,
    )
    table = Table(title=f"Verification {report.verification_id}", show_header=True,
                  header_style="bold magenta")
    table.add_column("Check", style="cyan")
    table.add_column("Result", style="white")
    for name, res in report.checks.items():
        ok = res.get("ok") if isinstance(res, dict) else res
        table.add_row(name, "[green]PASS[/green]" if ok else "[red]FAIL[/red]")
    console.print(table)
    if not report.all_ok:
        console.print(Panel("[bold red]Verification FAILED[/bold red] — mission left in EXECUTING; "
                            "see check details above.", border_style="red"))
        raise typer.Exit(1)
    s["queue"].verify_entry(ctx["entry_id"], "miniConcierge-verify",
                            verification=f"verify_evidence {report.verification_id} all_ok")
    # X03 / brief #3: the entry carries a handoff, so the receipt document
    # (not just its id) must be presented to close the chain.
    receipt_doc = json.loads(
        (wd / "receipts" / f"{ctx['receipt_id']}.json").read_text(encoding="utf-8")
    )
    s["queue"].receipt_entry(ctx["entry_id"], "miniConcierge-verify",
                             receipt_ref=ctx["receipt_id"], receipt=receipt_doc)
    s["mission_store"].transition(ctx["mission_id"], MissionState.VERIFIED, "miniConcierge-verify",
                                  reason=f"verify_evidence {report.verification_id} all_ok")
    rec = s["mission_store"].get(ctx["mission_id"])
    rec.refs["verification_ref"] = report.verification_id
    s["mission_store"].put(rec)
    log.append(EventType.EVIDENCE_ADD.value, "miniConcierge-verify",
               {"step": "verify", "run_id": rid, "verification_id": report.verification_id,
                "all_ok": True}, deterministic=True)
    _elog_save(wd, log)
    console.print(Panel(f"[bold green]Verified[/bold green]\n"
                        f"verification_id: [yellow]{report.verification_id}[/yellow]\n"
                        f"mission {ctx['mission_id']} → VERIFIED", border_style="green"))


# ---------------------------------------------------------------------------
# mvp review / close — operator review surface (rich terminal UI)
# ---------------------------------------------------------------------------

@app.command("review")
def review_show(
    mission_id: Optional[str] = typer.Option(None, "--mission-id", help="Mission id (default: current)"),
    workdir: Optional[str] = typer.Option(None, "--workdir", help="Durable state dir"),
):
    """§6 'Review and close' (review) — operator inspects outcome, provenance,
    failures, receipt, and remaining work. Rich terminal rendering."""
    wd = _workdir(workdir)
    s = _stores(wd)
    mid = _resolve(wd, mission_id, "mission_id", "mission id")
    try:
        rev = get_review(mid, s["mission_store"])
    except Exception:
        _fail(f"unknown mission: {mid}")
    console.print(Panel(f"[bold cyan]{rev['title']}[/bold cyan]\n"
                        f"mission_id: {mid}\nstate: [bold]{rev['state']}[/bold]\n"
                        f"outcome: {rev['outcome'] or '—'}",
                        title="Operator review", border_style="cyan"))
    prov = Table(title="Provenance", show_header=True, header_style="bold magenta")
    prov.add_column("Ref", style="cyan")
    prov.add_column("Value", style="white")
    for k, v in rev["provenance"].items():
        prov.add_row(k, json.dumps(v))
    console.print(prov)
    receipt_id = (rev["provenance"].get("receipt_refs") or [None])[0]
    if receipt_id:
        rp = wd / "receipts" / f"{receipt_id}.json"
        if rp.exists():
            receipt = json.loads(rp.read_text(encoding="utf-8"))
            rtab = Table(title=f"Receipt {receipt_id}", show_header=True, header_style="bold magenta")
            rtab.add_column("Field", style="cyan")
            rtab.add_column("Value", style="white")
            for k in ("type", "run_id", "capability", "grant_id", "admission_id",
                      "issued_at", "issuer"):
                rtab.add_row(k, str(receipt.get(k, "")))
            rtab.add_row("signature", (str(receipt.get("signature", ""))[:32] + "…"))
            console.print(rtab)
    console.print(Panel(f"[dim]Remaining work:[/dim]\n{json.dumps(rev['remaining_work'], indent=2)}",
                        border_style="dim"))


@app.command("close")
def review_close(
    mission_id: Optional[str] = typer.Option(None, "--mission-id", help="Mission id (default: current)"),
    operator: str = typer.Option(..., "--operator", help="Closing operator identity"),
    reason: str = typer.Option("operator reviewed outcome and provenance", "--reason"),
    key_file: Optional[str] = typer.Option(None, "--key-file", help="Operator Ed25519 private key PEM file"),
    workdir: Optional[str] = typer.Option(None, "--workdir", help="Durable state dir"),
):
    """§6 'Review and close' (close) — operator-signed close. Requires VERIFIED
    (fails closed otherwise)."""
    wd = _workdir(workdir)
    s = _stores(wd)
    priv_pem, _ = _load_keypair(key_file)
    mid = _resolve(wd, mission_id, "mission_id", "mission id")
    try:
        rec = close_mission(mid, operator, s["mission_store"], private_key_pem=priv_pem,
                            reason=reason)
    except Exception as exc:
        _fail(f"close refused: {exc}")
    console.print(Panel(f"[bold green]Mission closed[/bold green]\nmission_id: {mid}\n"
                        f"state: {rec.state.value} (operator-signed by {operator})",
                        border_style="green"))
