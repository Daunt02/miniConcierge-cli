"""Mission 02 / C7 tests: unified verify_evidence procedure."""

from datetime import datetime, timedelta, timezone

from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.cli.core.event_log import EventLog, EventType
from mini_concierge.mvp.admission import admit
from mini_concierge.mvp.grants import GrantLedger, issue_grant
from mini_concierge.mvp.miniqueue import AuthorizationRecord, MiniQueue, QueueEntry
from mini_concierge.mvp.verify import verify_evidence, verify_report_signature


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


def _good_run(tmp_path):
    """Build a fully-valid run context; returns dict of components."""
    priv, pub = _keys()
    now = datetime.now(timezone.utc)
    grant = issue_grant(
        principal="runner", capability="test.noop", scope="M-1:s1",
        not_before=(now - timedelta(minutes=5)).isoformat(),
        not_after=(now + timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
    ledger = GrantLedger(tmp_path / "g.jsonl")
    ledger.add(grant)
    admission = admit(
        grant.grant_id, grant.capability, grant.scope, ledger,
        grant_public_key_pem=pub, signer_key_pem=priv,
    )
    q = MiniQueue(tmp_path / "q")
    entry = QueueEntry(mission_id="M-1", slice_id="s1", title="w",
                       scope_bounded="M-1:s1", verification_named="v",
                       capability="test.noop", payload={})
    q.enqueue(entry)
    q.stage_for_authorization(entry.entry_id, actor="t")
    rec = AuthorizationRecord(
        record_id=grant.grant_id, granted_by="miniGovern",
        granted_at=now.isoformat(), scope="M-1:s1",
        expires_at=grant.not_after, source=f"grant:{grant.grant_id}",
    )
    q.authorize_entry(entry.entry_id, rec, actor="t")
    log = EventLog(name="run")
    log.append(EventType.EVIDENCE_ADD.value, "op", {"step": "create"}, deterministic=True)
    log.append(EventType.TOOL_RESULT.value, "test_adapter", {"ok": True}, deterministic=True)
    return dict(priv=priv, pub=pub, grant=grant, ledger=ledger,
                admission=admission, queue=q, log=log)


def _verify(ctx, **kw):
    args = dict(
        run_id="RUN-1", mission_id="M-1",
        outcome={"ok": True, "detail": "executed"},
        grant_id=ctx["grant"].grant_id,
        admission=ctx["admission"],
        queue=ctx["queue"],
        event_log=ctx["log"],
        grant_ledger=ctx["ledger"],
        grant_public_key_pem=ctx["pub"],
        admission_public_key_pem=ctx["pub"],
        signer_key_pem=ctx["priv"],
    )
    args.update(kw)
    return verify_evidence(**args)


def test_verify_all_ok(tmp_path):
    ctx = _good_run(tmp_path)
    rep = _verify(ctx, expected_run_hash=ctx["log"].compute_run_hash())
    assert rep.all_ok is True
    assert all(v["ok"] for v in rep.checks.values())
    assert set(rep.checks) == {"outcome", "receipt_integrity", "authz_context", "audit_continuity"}
    assert verify_report_signature(rep, ctx["pub"]) is True


def test_verify_failed_outcome(tmp_path):
    ctx = _good_run(tmp_path)
    rep = _verify(ctx, outcome={"ok": False, "detail": "boom"})
    assert rep.all_ok is False
    assert rep.checks["outcome"]["ok"] is False
    assert rep.checks["authz_context"]["ok"] is True  # other legs still fine


def test_verify_revoked_grant_fails_authz(tmp_path):
    ctx = _good_run(tmp_path)
    ctx["ledger"].revoke(ctx["grant"].grant_id, "r", "op", private_key_pem=ctx["priv"])
    rep = _verify(ctx)
    assert rep.all_ok is False
    assert rep.checks["authz_context"]["ok"] is False
    assert "revoked" in rep.checks["authz_context"]["detail"]


def test_verify_tampered_admission_fails(tmp_path):
    ctx = _good_run(tmp_path)
    ctx["admission"].scope = "M-1:other"  # tamper after signing
    rep = _verify(ctx)
    assert rep.checks["authz_context"]["ok"] is False


def test_verify_broken_audit_chain_fails(tmp_path):
    ctx = _good_run(tmp_path)
    rep = _verify(ctx, expected_run_hash="deadbeef" * 8)
    assert rep.checks["audit_continuity"]["ok"] is False
    assert rep.all_ok is False


def test_verify_report_signature_tamper_detected(tmp_path):
    ctx = _good_run(tmp_path)
    rep = _verify(ctx)
    rep.checks["outcome"]["ok"] = False  # tamper after signing
    assert verify_report_signature(rep, ctx["pub"]) is False
