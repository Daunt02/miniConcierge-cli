"""X05 — miniData expansion: governed data-access contract tests.

Positive + negative split. Every test exercises the data path through the
proven contracts (admit → bind → invoke_admitted → receipt → integrity);
nothing bypasses the seam.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from mini_concierge import kernel
from mini_concierge.adapter_registry import get_adapter
from mini_concierge.adapters.data_adapter import DataAdapter
from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.cli.core.event_log import EventLog
from mini_concierge.mvp.admission import AdmissionDecision, admit
from mini_concierge.mvp.grants import GrantLedger, issue_grant
from mini_concierge.mvp.idempotency import IdempotencyStore
from mini_concierge.mvp.invoke import UnadmittedInvocation
from mini_concierge.mvp.minidata import (
    DataAccessDenied,
    DataCapabilityMismatch,
    DataScopeMismatch,
    bind_data_operation,
    data_scope,
    execute_data_operation,
    verify_data_integrity,
)
from mini_concierge.mvp.verify import verify_evidence


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


def _setup(tmp_path, capability="data.write", scope="data:ledger", **kw):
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
    return {
        "priv": priv, "pub": pub, "now": now,
        "grant": grant, "ledger": ledger, "admission": admission,
        "adapter": DataAdapter(),
        "idem": IdempotencyStore(tmp_path / "idem.json"),
        "events": EventLog(),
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


def _execute(ctx, capability, payload, admission=None):
    return execute_data_operation(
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
# POSITIVE: the governed data path works end to end
# ---------------------------------------------------------------------------

def test_data_write_governed_positive(tmp_path):
    ctx = _setup(tmp_path)
    result, receipt = _execute(ctx, "data.write",
                               {"namespace": "ledger", "key": "k1", "value": {"a": 1}})
    assert result["ok"] is True and result["effect"] == "stored"
    assert receipt["type"] == "data-operation"
    assert receipt["operation"] == "data.write"
    assert receipt["namespace"] == "ledger" and receipt["key"] == "k1"
    assert receipt["grant_id"] == ctx["grant"].grant_id
    assert receipt["signature"]  # signed
    # integrity verifies against the live store
    check = verify_data_integrity(receipt, ctx["adapter"])
    assert check["ok"] is True
    # effect ledgered in the event log (recoverable via extra)
    logged = [e.extra["data_receipt"] for e in ctx["events"].events
              if e.extra.get("data_receipt", {}).get("receipt_id") == receipt["receipt_id"]]
    assert len(logged) == 1


def test_data_read_roundtrip_positive(tmp_path):
    ctx = _setup(tmp_path)
    _execute(ctx, "data.write", {"namespace": "ledger", "key": "k1", "value": [1, 2, 3]})
    read_adm = _admit_for(ctx, "data.read", "data:ledger")
    result, receipt = _execute(ctx, "data.read", {"namespace": "ledger", "key": "k1"},
                               admission=read_adm)
    assert result["value"] == [1, 2, 3]
    assert verify_data_integrity(receipt, ctx["adapter"])["ok"] is True


def test_data_delete_tombstone_positive(tmp_path):
    ctx = _setup(tmp_path)
    _execute(ctx, "data.write", {"namespace": "ledger", "key": "k1", "value": "v"})
    del_adm = _admit_for(ctx, "data.delete", "data:ledger")
    _execute(ctx, "data.delete", {"namespace": "ledger", "key": "k1"},
             admission=del_adm)
    assert "k1" not in ctx["adapter"].snapshot("ledger")
    # tombstone receipt verifies by absence
    delete_receipt = [e.extra["data_receipt"] for e in ctx["events"].events
                      if e.extra.get("data_receipt", {}).get("effect") == "deleted"][0]
    check = verify_data_integrity(delete_receipt, ctx["adapter"])
    assert check["ok"] is True


def test_kernel_and_registry_surface(tmp_path):
    assert get_adapter("data_adapter") is DataAdapter
    assert kernel.DataAdapter is DataAdapter
    for name in ("data_scope", "bind_data_operation", "execute_data_operation",
                 "DataReceipt", "verify_data_integrity", "verify_data_receipt_signature",
                 "content_hash", "derive_idempotency_key", "record_data_effect",
                 "DataAccessDenied", "DataScopeMismatch", "DataCapabilityMismatch",
                 "DATA_SCOPE_PREFIX"):
        assert name in kernel.__all__ and hasattr(kernel, name), name
    assert data_scope("ledger") == "data:ledger"


# ---------------------------------------------------------------------------
# NEGATIVE: denials fail closed with zero executions
# ---------------------------------------------------------------------------

def test_data_scope_mismatch_denied_zero_executions(tmp_path):
    """Grant scoped to data:ledger cannot touch namespace 'secrets'."""
    ctx = _setup(tmp_path)
    with pytest.raises(DataScopeMismatch):
        _execute(ctx, "data.write",
                 {"namespace": "secrets", "key": "k1", "value": "x"})
    assert ctx["adapter"].snapshot("ledger") == {}
    assert ctx["adapter"].snapshot("secrets") == {}


def test_data_capability_mismatch_denied_at_admit(tmp_path):
    """A data.read grant cannot authorize a data.write invocation: admit()
    denies, and the seam refuses the presented DENY with the signed record."""
    ctx = _setup(tmp_path, capability="data.read", scope="data:ledger")
    denied = admit(ctx["grant"].grant_id, "data.write", "data:ledger", ctx["ledger"],
                   grant_public_key_pem=ctx["pub"], signer_key_pem=ctx["priv"],
                   now=ctx["now"])
    assert denied.decision == AdmissionDecision.DENY
    assert "capability mismatch" in (denied.reason or "")
    with pytest.raises(UnadmittedInvocation) as exc:
        _execute({**ctx, "admission": denied}, "data.write",
                 {"namespace": "ledger", "key": "k", "value": 1})
    assert exc.value.deny_record.decision == AdmissionDecision.DENY
    assert ctx["adapter"].snapshot("ledger") == {}


def test_bind_capability_mismatch_direct(tmp_path):
    """bind_data_operation itself rejects a capability that differs from the
    admitted one (defense-in-depth, independent of the admit decision)."""
    ctx = _setup(tmp_path, capability="data.read", scope="data:ledger")
    with pytest.raises(DataCapabilityMismatch):
        bind_data_operation(ctx["admission"], "data.write",
                            {"namespace": "ledger", "key": "k"})


def test_data_revoked_grant_denied(tmp_path):
    ctx = _setup(tmp_path)
    ctx["ledger"].revoke(ctx["grant"].grant_id, "r", "op", private_key_pem=ctx["priv"])
    denied = admit(ctx["grant"].grant_id, "data.write", "data:ledger", ctx["ledger"],
                   grant_public_key_pem=ctx["pub"], signer_key_pem=ctx["priv"],
                   now=ctx["now"])
    assert denied.decision == AdmissionDecision.DENY
    with pytest.raises(UnadmittedInvocation) as exc:
        _execute({**ctx, "admission": denied}, "data.write",
                 {"namespace": "ledger", "key": "k", "value": 1})
    assert exc.value.deny_record.decision == AdmissionDecision.DENY
    assert ctx["adapter"].snapshot("ledger") == {}


def test_data_expired_grant_denied(tmp_path):
    priv, pub = _keys()
    now = datetime.now(timezone.utc)
    grant = issue_grant(
        principal="runner", capability="data.write", scope="data:ledger",
        not_before=(now - timedelta(hours=2)).isoformat(),
        not_after=(now - timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
    ledger = GrantLedger(tmp_path / "g.jsonl")
    ledger.add(grant)
    denied = admit(grant.grant_id, "data.write", "data:ledger", ledger,
                   grant_public_key_pem=pub, signer_key_pem=priv, now=now)
    assert denied.decision == AdmissionDecision.DENY
    adapter = DataAdapter()
    with pytest.raises(UnadmittedInvocation):
        execute_data_operation(
            adapter=adapter, capability_id="data.write",
            payload={"namespace": "ledger", "key": "k", "value": 1},
            admission=denied, grant_ledger=ledger,
            idempotency_store=IdempotencyStore(tmp_path / "idem.json"),
            event_log=EventLog(),
            now=now, grant_public_key_pem=pub,
            admission_public_key_pem=pub, signer_key_pem=priv,
        )
    assert adapter.snapshot("ledger") == {}


def test_data_receipt_tamper_fails_integrity(tmp_path):
    ctx = _setup(tmp_path)
    _, receipt = _execute(ctx, "data.write",
                          {"namespace": "ledger", "key": "k1", "value": "v"})
    tampered = dict(receipt, content_hash="0" * 64)
    check = verify_data_integrity(tampered, ctx["adapter"])
    assert check["ok"] is False


def test_data_store_mutation_fails_integrity(tmp_path):
    """Integrity binds the receipt to the actual stored value."""
    ctx = _setup(tmp_path)
    _, receipt = _execute(ctx, "data.write",
                          {"namespace": "ledger", "key": "k1", "value": "v"})
    ctx["adapter"]._store["ledger"]["k1"] = "tampered"
    check = verify_data_integrity(receipt, ctx["adapter"])
    assert check["ok"] is False


def test_data_idempotency_duplicate_rejected(tmp_path):
    ctx = _setup(tmp_path)
    payload = {"namespace": "ledger", "key": "k1", "value": "v",
               "idempotency_key": "op-1"}
    result1, receipt1 = _execute(ctx, "data.write", payload)
    assert result1["ok"] is True
    result2, receipt2 = _execute(ctx, "data.write", dict(payload))
    assert result2 is None  # zero re-execution
    assert receipt2["decision"] == "REJECTED"
    assert receipt2["type"] == "duplicate-rejection"
    # exactly one effect recorded
    from mini_concierge.mvp.minidata import data_receipts_from_log
    assert len(data_receipts_from_log(ctx["events"])) == 1


def test_data_missing_namespace_denied(tmp_path):
    ctx = _setup(tmp_path)
    with pytest.raises(DataAccessDenied):
        bind_data_operation(ctx["admission"], "data.write", {"key": "k"})
    assert ctx["adapter"].snapshot("ledger") == {}


# ---------------------------------------------------------------------------
# C7 COMPOSITION: data_integrity as the optional fifth check
# ---------------------------------------------------------------------------

def _verify_fixture(tmp_path):
    """Full verify_evidence fixture with one governed data write."""
    from mini_concierge.mvp.miniqueue import AuthorizationRecord, MiniQueue, QueueEntry
    ctx = _setup(tmp_path)
    _, receipt = _execute(ctx, "data.write",
                          {"namespace": "ledger", "key": "k1", "value": "v"})
    q = MiniQueue(tmp_path / "q")
    entry = QueueEntry(mission_id="M-1", slice_id="s1", title="w",
                       scope_bounded="data:ledger", verification_named="v",
                       capability="data.write", payload={})
    q.enqueue(entry)
    q.stage_for_authorization(entry.entry_id, actor="t")
    # NOTE: the queue's authorization vocabulary is slice scopes ("M-1:s1"),
    # distinct from the data scope vocabulary ("data:ledger"). The queue entry
    # here is scaffolding for the receipt_integrity check; the data grant's
    # own scope is what governed the data operation above.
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
        outcome={"ok": True, "detail": "data write"},
        grant_id=ctx["grant"].grant_id,
        admission=ctx["admission"],
        queue=q, event_log=ctx["events"], grant_ledger=ctx["ledger"],
        grant_public_key_pem=ctx["pub"], admission_public_key_pem=ctx["pub"],
        signer_key_pem=ctx["priv"],
    )
    args.update(kw)
    return verify_evidence(**args)


def test_verify_evidence_data_integrity_fifth_check(tmp_path):
    ctx, q, receipt = _verify_fixture(tmp_path)
    rep = _verify(ctx, q, data_receipts=[receipt], data_adapter=ctx["adapter"])
    assert rep.checks["data_integrity"]["ok"] is True
    assert rep.all_ok is True


def test_verify_evidence_data_integrity_tampered(tmp_path):
    ctx, q, receipt = _verify_fixture(tmp_path)
    tampered = dict(receipt, content_hash="0" * 64)
    rep = _verify(ctx, q, data_receipts=[tampered], data_adapter=ctx["adapter"])
    assert rep.checks["data_integrity"]["ok"] is False
    assert rep.all_ok is False


def test_verify_evidence_without_data_kwargs_unchanged(tmp_path):
    """Regression: existing callers see byte-identical behavior (4 checks)."""
    ctx, q, _ = _verify_fixture(tmp_path)
    rep = _verify(ctx, q)
    assert set(rep.checks) == {"outcome", "receipt_integrity",
                               "authz_context", "audit_continuity"}
    assert rep.all_ok is True


# ---------------------------------------------------------------------------
# RETIREMENT RECORD: sql_adapter retired in favor of DataAdapter (ruled Q-X05-1)
# ---------------------------------------------------------------------------

def test_sql_adapter_retired():
    """Executable record of ruled Q-X05-1 (2026-10-15): the non-AdapterBase
    print stub `sql_adapter` is retired — no longer registered, module gone.
    `DataAdapter` is the governed data vehicle."""
    import importlib.util
    from pathlib import Path
    with pytest.raises(KeyError):
        get_adapter("sql_adapter")
    assert importlib.util.find_spec("mini_concierge.adapters.sql_adapter") is None
    assert not Path("src/mini_concierge/adapters/sql_adapter.py").exists()
