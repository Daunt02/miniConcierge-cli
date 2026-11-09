"""
tests/unit/test_mvp_x06_minibuild.py — Expansion X06 (miniBuild): governed build operations.

Positive: governed compile produces a real sealed artifact + signed receipt;
integrity verifies against the live source tree; governed inspect is
read-only; kernel/registry surface; C7 sixth check.
Negative (fail closed, zero executions): scope mismatch, capability
mismatch, revoked grant, expired grant, receipt tamper, source drift,
idempotency duplicate, missing target.
Regression: existing test_build_engine.py behavior unchanged.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from mini_concierge import kernel
from mini_concierge.adapter_registry import get_adapter
from mini_concierge.adapters.build_adapter import BuildAdapter
from mini_concierge.cli.core.crypto import generate_keypair, generate_geometry_hash
from mini_concierge.cli.core.event_log import EventLog
from mini_concierge.mvp.admission import AdmissionDecision, admit
from mini_concierge.mvp.grants import GrantLedger, issue_grant
from mini_concierge.mvp.idempotency import IdempotencyStore
from mini_concierge.mvp.invoke import UnadmittedInvocation
from mini_concierge.mvp.minibuild import (
    BUILD_SCOPE_PREFIX,
    BuildAccessDenied,
    BuildCapabilityMismatch,
    BuildReceipt,
    BuildScopeMismatch,
    bind_build_operation,
    build_scope,
    build_receipts_from_log,
    execute_build_operation,
    record_build_effect,
    verify_build_integrity,
    verify_build_receipt_signature,
)
from mini_concierge.mvp.verify import verify_evidence


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


def _source(tmp_path, name="pack-a"):
    src = tmp_path / name
    src.mkdir(exist_ok=True)
    (src / "run.py").write_text("print('hello')\n", encoding="utf-8")
    (src / "cfg.json").write_text('{"v": 1}\n', encoding="utf-8")
    return src


class _CountingBuildAdapter(BuildAdapter):
    def __init__(self):
        self.calls = 0

    def execute(self, capability_id, payload):
        self.calls += 1
        return super().execute(capability_id, payload)


def _setup(tmp_path, monkeypatch, capability="build.compile", scope="build:pack-a", **kw):
    monkeypatch.chdir(tmp_path)  # .tubz artifacts land in tmp, never the repo
    priv, pub = _keys()
    now = datetime.now(timezone.utc)
    args = dict(
        principal="runner", capability=capability, scope=scope,
        not_before=(now - timedelta(minutes=5)).isoformat(),
        not_after=(now + timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
    args.update(kw)
    grant = issue_grant(**args)
    ledger = GrantLedger(tmp_path / "g.jsonl")
    ledger.add(grant)
    admission = admit(
        grant.grant_id, capability, scope, ledger,
        grant_public_key_pem=pub, signer_key_pem=priv, now=now,
    )
    assert admission.decision == AdmissionDecision.ALLOW
    src = _source(tmp_path)
    return {
        "priv": priv, "pub": pub, "now": now,
        "grant": grant, "ledger": ledger, "admission": admission,
        "adapter": _CountingBuildAdapter(),
        "idem": IdempotencyStore(tmp_path / "idem.json"),
        "events": EventLog(),
        "src": src,
    }


def _invoke_kw(ctx):
    return dict(
        now=ctx["now"],
        grant_public_key_pem=ctx["pub"],
        admission_public_key_pem=ctx["pub"],
        signer_key_pem=ctx["priv"],
    )


def _admit_for(ctx, capability, scope):
    """Issue + admit an additional grant on the context's ledger (ALLOW)."""
    priv, pub, now = ctx["priv"], ctx["pub"], ctx["now"]
    grant = issue_grant(
        principal="runner", capability=capability, scope=scope,
        not_before=(now - timedelta(minutes=5)).isoformat(),
        not_after=(now + timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
    ctx["ledger"].add(grant)
    admission = admit(grant.grant_id, capability, scope, ctx["ledger"],
                      grant_public_key_pem=pub, signer_key_pem=priv, now=now)
    assert admission.decision == AdmissionDecision.ALLOW
    return admission


def _payload(ctx, **kw):
    p = {"target": "pack-a", "source_dir": str(ctx["src"]), "version": "1.0.0"}
    p.update(kw)
    return p


def _execute(ctx, capability, payload, admission=None):
    return execute_build_operation(
        adapter=ctx["adapter"],
        capability_id=capability,
        payload=payload,
        admission=admission or ctx["admission"],
        grant_ledger=ctx["ledger"],
        idempotency_store=ctx["idem"],
        event_log=ctx["events"],
        **_invoke_kw(ctx),
    )


# ---------------------------------------------------------------------------
# POSITIVE: the governed build path works end to end
# ---------------------------------------------------------------------------

def test_build_compile_governed_positive(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    result, receipt = _execute(ctx, "build.compile", _payload(ctx))
    assert result["ok"] is True and result["status"] == "SEALED_WORM"
    assert receipt["type"] == "build-operation"
    assert receipt["operation"] == "build.compile"
    assert receipt["target"] == "pack-a" and receipt["version"] == "1.0.0"
    assert receipt["geometry_hash"] == generate_geometry_hash(str(ctx["src"]))
    assert receipt["grant_id"] == ctx["grant"].grant_id
    assert receipt["signature"]  # signed
    assert verify_build_receipt_signature(receipt, ctx["pub"]) is True
    # integrity verifies against the live source tree
    check = verify_build_integrity(receipt, str(ctx["src"]))
    assert check["ok"] is True
    # effect ledgered in the event log (recoverable via extra)
    logged = [e.extra["build_receipt"] for e in ctx["events"].events
              if e.extra.get("build_receipt", {}).get("receipt_id") == receipt["receipt_id"]]
    assert len(logged) == 1
    assert build_receipts_from_log(ctx["events"])[0]["receipt_id"] == receipt["receipt_id"]


def test_build_inspect_positive(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    _, compile_receipt = _execute(ctx, "build.compile", _payload(ctx))
    insp_adm = _admit_for(ctx, "build.inspect", "build:pack-a")
    result, receipt = _execute(ctx, "build.inspect",
                               {"target": "pack-a",
                                "tubz_path": compile_receipt["output_path"]},
                               admission=insp_adm)
    assert result["ok"] is True
    assert result["manifest"]["status"] == "SEALED_WORM"
    assert "payload/run.py" in result["geometry"]
    assert ctx["adapter"].calls == 2  # inspect is read-only but still governed


def test_kernel_and_registry_surface(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    assert get_adapter("build_adapter") is BuildAdapter
    assert kernel.BuildAdapter is BuildAdapter
    for name in ("build_scope", "bind_build_operation", "execute_build_operation",
                 "BuildReceipt", "verify_build_integrity",
                 "verify_build_receipt_signature", "BUILD_SCOPE_PREFIX",
                 "build_content_hash", "build_derive_idempotency_key",
                 "record_build_effect", "build_receipts_from_log",
                 "BuildAccessDenied", "BuildScopeMismatch", "BuildCapabilityMismatch"):
        assert name in kernel.__all__ and getattr(kernel, name) is not None


# ---------------------------------------------------------------------------
# NEGATIVE: fail closed, zero executions
# ---------------------------------------------------------------------------

def test_build_scope_mismatch_denied(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    with pytest.raises(BuildScopeMismatch):
        _execute(ctx, "build.compile", _payload(ctx, target="pack-b"))
    assert ctx["adapter"].calls == 0  # zero executions


def test_build_capability_mismatch_denied(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    with pytest.raises(BuildCapabilityMismatch):
        bind_build_operation(ctx["admission"], "build.inspect", _payload(ctx))
    assert ctx["adapter"].calls == 0


def test_build_missing_target_denied(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    with pytest.raises(BuildAccessDenied):
        bind_build_operation(ctx["admission"], "build.compile",
                             {"source_dir": str(ctx["src"]), "version": "1.0.0"})
    assert ctx["adapter"].calls == 0


def test_build_revoked_grant_denied(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    ctx["ledger"].revoke(ctx["grant"].grant_id, "r", "op", private_key_pem=ctx["priv"])
    denied = admit(ctx["grant"].grant_id, "build.compile", "build:pack-a", ctx["ledger"],
                   grant_public_key_pem=ctx["pub"], signer_key_pem=ctx["priv"],
                   now=ctx["now"])
    assert denied.decision == AdmissionDecision.DENY
    with pytest.raises(UnadmittedInvocation) as exc:
        _execute({**ctx, "admission": denied}, "build.compile", _payload(ctx))
    assert exc.value.deny_record.decision == AdmissionDecision.DENY
    assert ctx["adapter"].calls == 0


def test_build_expired_grant_denied(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    priv, pub = _keys()
    now = datetime.now(timezone.utc)
    grant = issue_grant(
        principal="runner", capability="build.compile", scope="build:pack-a",
        not_before=(now - timedelta(hours=2)).isoformat(),
        not_after=(now - timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
    ledger = GrantLedger(tmp_path / "g.jsonl")
    ledger.add(grant)
    denied = admit(grant.grant_id, "build.compile", "build:pack-a", ledger,
                   grant_public_key_pem=pub, signer_key_pem=priv, now=now)
    assert denied.decision == AdmissionDecision.DENY
    adapter = _CountingBuildAdapter()
    with pytest.raises(UnadmittedInvocation):
        execute_build_operation(
            adapter=adapter, capability_id="build.compile",
            payload={"target": "pack-a", "source_dir": str(_source(tmp_path)), "version": "1.0.0"},
            admission=denied, grant_ledger=ledger,
            idempotency_store=IdempotencyStore(tmp_path / "idem.json"),
            event_log=EventLog(),
            now=now, grant_public_key_pem=pub,
            admission_public_key_pem=pub, signer_key_pem=priv,
        )
    assert adapter.calls == 0


def test_build_receipt_tamper_detected(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    _, receipt = _execute(ctx, "build.compile", _payload(ctx))
    tampered = dict(receipt, geometry_hash="0" * 64)
    assert verify_build_receipt_signature(tampered, ctx["pub"]) is False
    check = verify_build_integrity(tampered, str(ctx["src"]))
    assert check["ok"] is False


def test_build_source_drift_detected(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    _, receipt = _execute(ctx, "build.compile", _payload(ctx))
    # source changes AFTER the build -> integrity must fail (honest drift)
    (ctx["src"] / "run.py").write_text("print('changed')\n", encoding="utf-8")
    check = verify_build_integrity(receipt, str(ctx["src"]))
    assert check["ok"] is False
    assert "drift" in check["detail"]


def test_build_idempotency_duplicate_no_reexecution(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    payload = _payload(ctx)
    result1, receipt1 = _execute(ctx, "build.compile", dict(payload))
    assert result1 is not None
    result2, receipt2 = _execute(ctx, "build.compile", dict(payload))
    assert result2 is None  # zero re-execution
    assert receipt2["decision"] == "REJECTED"
    assert receipt2["type"] == "duplicate-rejection"
    assert ctx["adapter"].calls == 1
    # exactly one effect recorded
    assert len(build_receipts_from_log(ctx["events"])) == 1


# ---------------------------------------------------------------------------
# C7 COMPOSITION: build_integrity as the optional sixth check
# ---------------------------------------------------------------------------

def _verify_fixture(tmp_path, monkeypatch):
    """Full verify_evidence fixture with one governed build compile."""
    from mini_concierge.mvp.miniqueue import AuthorizationRecord, MiniQueue, QueueEntry
    monkeypatch.chdir(tmp_path)
    ctx = _setup(tmp_path, monkeypatch)
    _, receipt = _execute(ctx, "build.compile", _payload(ctx))
    q = MiniQueue(tmp_path / "q")
    entry = QueueEntry(mission_id="M-1", slice_id="s1", title="b",
                       scope_bounded="build:pack-a", verification_named="v",
                       capability="build.compile", payload={})
    q.enqueue(entry)
    q.stage_for_authorization(entry.entry_id, actor="t")
    rec = AuthorizationRecord(
        record_id=ctx["grant"].grant_id, granted_by="miniGovern",
        granted_at=ctx["now"].isoformat(), scope="M-1:s1",
        expires_at=ctx["grant"].not_after,
        source=f"grant:{ctx['grant'].grant_id}",
    )
    q.authorize_entry(entry.entry_id, rec, actor="t")
    return ctx, q, receipt


def _verify(ctx, q, **kw):
    args = dict(
        run_id="RUN-1", mission_id="M-1",
        outcome={"ok": True, "detail": "build compile"},
        grant_id=ctx["grant"].grant_id,
        admission=ctx["admission"],
        queue=q, event_log=ctx["events"], grant_ledger=ctx["ledger"],
        grant_public_key_pem=ctx["pub"], admission_public_key_pem=ctx["pub"],
        signer_key_pem=ctx["priv"],
    )
    args.update(kw)
    return verify_evidence(**args)


def test_verify_evidence_build_integrity_sixth_check(tmp_path, monkeypatch):
    ctx, q, receipt = _verify_fixture(tmp_path, monkeypatch)
    rep = _verify(ctx, q, build_receipts=[receipt],
                  build_sources={"pack-a": str(ctx["src"])})
    assert rep.checks["build_integrity"]["ok"] is True
    assert rep.all_ok is True


def test_verify_evidence_build_integrity_tampered(tmp_path, monkeypatch):
    ctx, q, receipt = _verify_fixture(tmp_path, monkeypatch)
    tampered = dict(receipt, geometry_hash="0" * 64)
    rep = _verify(ctx, q, build_receipts=[tampered],
                  build_sources={"pack-a": str(ctx["src"])})
    assert rep.checks["build_integrity"]["ok"] is False
    assert rep.all_ok is False


def test_verify_evidence_without_build_kwargs_unchanged(tmp_path, monkeypatch):
    """Regression: existing callers see byte-identical behavior (4 checks)."""
    ctx, q, _ = _verify_fixture(tmp_path, monkeypatch)
    rep = _verify(ctx, q)
    assert set(rep.checks) == {"outcome", "receipt_integrity",
                               "authz_context", "audit_continuity"}
    assert rep.all_ok is True
