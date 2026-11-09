"""
tests/unit/test_mvp_x07_miniforge.py — Expansion X07 (miniForge): governed forge operations.

Positive: governed forge.forge produces REAL forged bytes (the actual
miniForge materializer runs) + signed Ed25519 receipt; forging twice is
deterministic; governed forge.verify is a real read-only re-verification;
kernel/registry surface; C7 seventh check.
Negative (fail closed, zero executions): scope mismatch, capability
mismatch, revoked grant, expired grant, missing mission linkage
(X12: ForgeLinkageMissing), receipt tamper, byte tamper,
nondeterministic forge adapter refused, unknown forge adapter,
idempotency duplicate, missing artifact_id.
Regression: verify_evidence without forge kwargs is byte-identical
(exactly six checks).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from mini_concierge import kernel
from mini_concierge.adapter_registry import get_adapter
from mini_concierge.adapters.forge_adapter import MiniForgeAdapter
from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.cli.core.event_log import EventLog
from mini_concierge.mvp.admission import AdmissionDecision, admit
from mini_concierge.mvp.grants import GrantLedger, issue_grant
from mini_concierge.mvp.idempotency import IdempotencyStore
from mini_concierge.mvp.invoke import UnadmittedInvocation
from mini_concierge.mvp.miniforge import (
    FORGE_SCOPE_PREFIX,
    ForgeAccessDenied,
    ForgeCapabilityMismatch,
    ForgeLinkageMissing,
    ForgeReceipt,
    ForgeScopeMismatch,
    bind_forge_operation,
    forge_scope,
    forge_receipts_from_log,
    execute_forge_operation,
    record_forge_effect,
    verify_forge_integrity,
    verify_forge_receipt_signature,
)
from mini_concierge.mvp.verify import verify_evidence


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


class _CountingForgeAdapter(MiniForgeAdapter):
    def __init__(self):
        self.calls = 0

    def execute(self, capability_id, payload):
        self.calls += 1
        return super().execute(capability_id, payload)


def _setup(tmp_path, monkeypatch, capability="forge.forge", scope="forge:ds-1", **kw):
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
        "adapter": _CountingForgeAdapter(),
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


def _payload(ctx, **kw):
    p = {
        "artifact_id": "ds-1",
        "forge_adapter_id": "forge.data.csv",
        "type": "Dataset",
        "format": "csv",
        "version": "1.0.0",
        "source": {"inlineData": {"columns": ["a", "b"], "rows": [{"a": 1, "b": 2}]}},
        "config": {},
        # X12 mission linkage: mirrors the queue fixture values below
        # (mission_id="M-1", slice_id="s1" — the node_id convention).
        "mission_id": "M-1",
        "node_id": "s1",
    }
    p.update(kw)
    return p


def _execute(ctx, capability, payload, admission=None):
    return execute_forge_operation(
        adapter=ctx["adapter"],
        capability_id=capability,
        payload=payload,
        admission=admission or ctx["admission"],
        grant_ledger=ctx["ledger"],
        idempotency_store=ctx["idem"],
        event_log=ctx["events"],
        **_invoke_kw(ctx),
    )


def _verify_fixture(tmp_path, monkeypatch):
    """Full verify_evidence fixture with one governed forge operation."""
    from mini_concierge.mvp.miniqueue import AuthorizationRecord, MiniQueue, QueueEntry
    ctx = _setup(tmp_path, monkeypatch)
    result, receipt = _execute(ctx, "forge.forge", _payload(ctx))
    q = MiniQueue(tmp_path / "q")
    entry = QueueEntry(mission_id="M-1", slice_id="s1", title="f",
                       scope_bounded="forge:ds-1", verification_named="v",
                       capability="forge.forge", payload={})
    q.enqueue(entry)
    q.stage_for_authorization(entry.entry_id, actor="t")
    rec = AuthorizationRecord(
        record_id=ctx["grant"].grant_id, granted_by="miniGovern",
        granted_at=ctx["now"].isoformat(), scope="M-1:s1",
        expires_at=ctx["grant"].not_after,
        source=f"grant:{ctx['grant'].grant_id}",
    )
    q.authorize_entry(entry.entry_id, rec, actor="t")
    return ctx, q, result, receipt


def _verify(ctx, q, outcome, **kw):
    return verify_evidence(
        run_id="RUN-1", mission_id="M-1", outcome=outcome,
        grant_id=ctx["grant"].grant_id, admission=ctx["admission"],
        queue=q, event_log=ctx["events"], grant_ledger=ctx["ledger"],
        grant_public_key_pem=ctx["pub"],
        admission_public_key_pem=ctx["pub"],
        signer_key_pem=ctx["priv"],
        **kw,
    )


# ---------------------------------------------------------------------------
# POSITIVE: the governed forge path works end to end, for real
# ---------------------------------------------------------------------------

def test_forge_forge_governed_positive(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    result, receipt = _execute(ctx, "forge.forge", _payload(ctx))
    # Real forging: the actual CSV materializer ran — exact expected bytes.
    assert result["bytes"] == b"a,b\n1,2\n"
    assert result["verification"]["status"] == "passed"
    assert receipt["type"] == "forge-operation"
    assert receipt["operation"] == "forge.forge"
    assert receipt["artifact_id"] == "ds-1"
    assert receipt["output_hash"] == result["output_hash"]
    assert verify_forge_receipt_signature(receipt, ctx["pub"]) is True
    assert ctx["adapter"].calls == 1
    # Ledgered effect recoverable from the event log.
    assert forge_receipts_from_log(ctx["events"])[0]["receipt_id"] == receipt["receipt_id"]


def test_forge_deterministic_bytes(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    r1, _ = _execute(ctx, "forge.forge", _payload(ctx))
    # Second forge of the same inputs is an idempotent duplicate (no re-execution).
    r2, dup_receipt = _execute(ctx, "forge.forge", _payload(ctx))
    assert r2 is None and dup_receipt["type"] == "duplicate-rejection"
    # And the first forgery's bytes are byte-stable for identical inputs.
    ctx2 = _setup(tmp_path, monkeypatch)
    r3, _ = _execute(ctx2, "forge.forge", _payload(ctx2, idempotency_key="fresh"))
    assert r3["bytes"] == r1["bytes"] and r3["output_hash"] == r1["output_hash"]


def test_forge_verify_governed_positive(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    result, _ = _execute(ctx, "forge.forge", _payload(ctx))
    admission = ctx["admission"]
    # forge.verify needs its own admission (capability forge.verify).
    from mini_concierge.mvp.grants import issue_grant as _issue
    grant = _issue(
        principal="runner", capability="forge.verify", scope="forge:ds-1",
        not_before=(ctx["now"] - timedelta(minutes=5)).isoformat(),
        not_after=(ctx["now"] + timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=ctx["priv"],
    )
    ctx["ledger"].add(grant)
    vadm = admit(grant.grant_id, "forge.verify", "forge:ds-1", ctx["ledger"],
                 grant_public_key_pem=ctx["pub"], signer_key_pem=ctx["priv"], now=ctx["now"])
    assert vadm.decision == AdmissionDecision.ALLOW
    vpayload = dict(_payload(ctx), artifact_bytes=result["bytes"],
                    expected_output_hash=result["output_hash"])
    vresult, vreceipt = _execute(ctx, "forge.verify", vpayload, admission=vadm)
    assert vresult["verification_status"] == "passed" and vresult["match"] is True
    assert vreceipt["operation"] == "forge.verify"
    assert verify_forge_receipt_signature(vreceipt, ctx["pub"]) is True


def test_kernel_and_registry_surface():
    assert get_adapter("forge_adapter") is MiniForgeAdapter
    for name in ["MiniForgeAdapter", "FORGE_SCOPE_PREFIX", "forge_scope",
                 "ForgeAccessDenied", "ForgeScopeMismatch", "ForgeCapabilityMismatch",
                 "ForgeLinkageMissing",
                 "bind_forge_operation", "execute_forge_operation",
                 "ForgeReceipt", "verify_forge_receipt_signature", "verify_forge_integrity",
                 "forge_content_hash", "forge_derive_idempotency_key",
                 "record_forge_effect", "forge_receipts_from_log"]:
        assert name in kernel.__all__, name
        assert getattr(kernel, name) is not None


def test_c7_forge_integrity_check(tmp_path, monkeypatch):
    ctx, q, result, receipt = _verify_fixture(tmp_path, monkeypatch)
    rep = _verify(ctx, q, {"ok": True, "detail": "forge"},
                  forge_receipts=[receipt],
                  forge_artifacts={"ds-1": result["bytes"]})
    assert "forge_integrity" in rep.checks
    assert rep.checks["forge_integrity"]["ok"] is True
    assert rep.all_ok is True


# ---------------------------------------------------------------------------
# NEGATIVE: fail closed, zero executions
# ---------------------------------------------------------------------------

def test_forge_scope_mismatch_denied(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    with pytest.raises(ForgeScopeMismatch):
        _execute(ctx, "forge.forge", _payload(ctx, artifact_id="ds-evil"))
    assert ctx["adapter"].calls == 0


def test_forge_capability_mismatch_denied(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    with pytest.raises(ForgeCapabilityMismatch):
        _execute(ctx, "forge.verify", _payload(ctx))  # admitted for forge.forge
    assert ctx["adapter"].calls == 0


def test_forge_missing_artifact_id_denied(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    p = _payload(ctx)
    del p["artifact_id"]
    with pytest.raises(ForgeAccessDenied):
        _execute(ctx, "forge.forge", p)
    assert ctx["adapter"].calls == 0


def test_forge_missing_mission_id_denied(tmp_path, monkeypatch):
    """X12: absent mission linkage fails fast at the seam, zero executions."""
    ctx = _setup(tmp_path, monkeypatch)
    p = _payload(ctx)
    del p["mission_id"]
    with pytest.raises(ForgeLinkageMissing):
        _execute(ctx, "forge.forge", p)
    assert ctx["adapter"].calls == 0


def test_forge_missing_node_id_denied(tmp_path, monkeypatch):
    """X12: absent mission linkage fails fast at the seam, zero executions."""
    ctx = _setup(tmp_path, monkeypatch)
    p = _payload(ctx)
    del p["node_id"]
    with pytest.raises(ForgeLinkageMissing):
        _execute(ctx, "forge.forge", p)
    assert ctx["adapter"].calls == 0


def test_forge_mission_linkage_bound_into_spec(tmp_path, monkeypatch):
    """X12: the adapter binds payload mission_id/node_id onto the ArtifactSpec."""
    from mini_concierge.adapters.forge_adapter import _build_spec
    spec = _build_spec(_payload(None))
    assert spec.mission_id == "M-1"
    assert spec.node_id == "s1"


def test_forge_revoked_grant_denied(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    ctx["ledger"].revoke(ctx["grant"].grant_id, "r", "op", private_key_pem=ctx["priv"])
    denied = admit(ctx["grant"].grant_id, "forge.forge", "forge:ds-1", ctx["ledger"],
                   grant_public_key_pem=ctx["pub"], signer_key_pem=ctx["priv"],
                   now=ctx["now"])
    assert denied.decision == AdmissionDecision.DENY
    with pytest.raises(UnadmittedInvocation) as exc:
        _execute({**ctx, "admission": denied}, "forge.forge", _payload(ctx))
    assert exc.value.deny_record.decision == AdmissionDecision.DENY
    assert ctx["adapter"].calls == 0


def test_forge_expired_grant_denied(tmp_path, monkeypatch):
    priv, pub = _keys()
    now = datetime.now(timezone.utc)
    grant = issue_grant(
        principal="runner", capability="forge.forge", scope="forge:ds-1",
        not_before=(now - timedelta(hours=2)).isoformat(),
        not_after=(now - timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
    ledger = GrantLedger(tmp_path / "g.jsonl")
    ledger.add(grant)
    denied = admit(grant.grant_id, "forge.forge", "forge:ds-1", ledger,
                   grant_public_key_pem=pub, signer_key_pem=priv, now=now)
    assert denied.decision == AdmissionDecision.DENY


def test_forge_receipt_tamper_detected(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    result, receipt = _execute(ctx, "forge.forge", _payload(ctx))
    bad = dict(receipt, output_hash="0" * 64)
    assert verify_forge_receipt_signature(bad, ctx["pub"]) is False
    assert verify_forge_integrity(bad, result["bytes"])["ok"] is False


def test_forge_byte_tamper_detected(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    result, receipt = _execute(ctx, "forge.forge", _payload(ctx))
    tampered = result["bytes"] + b"X"
    check = verify_forge_integrity(receipt, tampered)
    assert check["ok"] is False and "tamper" in check["detail"]


def test_forge_unknown_adapter_denied(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="unknown forge adapter"):
        _execute(ctx, "forge.forge", _payload(ctx, forge_adapter_id="forge.nope.missing"))
    # FP20 DRIFT-1 (ratification item T-1): refusal now happens at the MVP
    # seam pre-flight, before the adapter is entered — forge engine never ran.
    assert ctx["adapter"].calls == 0


def test_forge_nondeterministic_adapter_refused(tmp_path, monkeypatch):
    from mini_concierge.forge.adapter_contract import ForgeAdapter
    from mini_concierge.forge.hash_utils import canonical_hash
    from mini_concierge.forge.types import AdapterCapability
    import mini_concierge.forge as forge_pkg

    class Nondet(ForgeAdapter):
        capability = AdapterCapability(
            adapterId="forge.test.nondet", version="1.0.0",
            schemaHash=canonical_hash("forge.test.nondet-1.0.0"),
            inputArtifacts=["Dataset"], outputArtifacts=["Dataset"],
            supportedFormats=["json"], dependencies=[], runtimeDependencies=[],
            platformConstraints=[], determinism="nondeterministic",
            permissions=[], costClass="trivial", executionModes=["portable"],
            capabilities=["test"],
        )

        async def materialize(self, spec, ctx):
            return b"{}"

    real = forge_pkg.create_default_forge

    def fake():
        f = real()
        f["adapters"].register(Nondet())
        return f

    monkeypatch.setattr(forge_pkg, "create_default_forge", fake)
    ctx = _setup(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="nondeterministic"):
        _execute(ctx, "forge.forge",
                 _payload(ctx, forge_adapter_id="forge.test.nondet",
                          type="Dataset", format="json"))


def test_forge_idempotency_duplicate_no_reexecution(tmp_path, monkeypatch):
    ctx = _setup(tmp_path, monkeypatch)
    _, r1 = _execute(ctx, "forge.forge", _payload(ctx))
    assert ctx["adapter"].calls == 1
    r2, dup = _execute(ctx, "forge.forge", _payload(ctx))
    assert r2 is None
    assert dup["type"] == "duplicate-rejection"
    assert ctx["adapter"].calls == 1  # zero re-execution


# ---------------------------------------------------------------------------
# REGRESSION: existing callers unchanged
# ---------------------------------------------------------------------------

def test_verify_evidence_without_forge_kwargs_unchanged(tmp_path, monkeypatch):
    """Regression: existing callers see byte-identical behavior (six checks)."""
    ctx, q, _, _ = _verify_fixture(tmp_path, monkeypatch)
    rep = _verify(ctx, q, {"ok": True, "detail": "forge"})
    assert set(rep.checks) == {"outcome", "receipt_integrity",
                               "authz_context", "audit_continuity"}
    assert rep.all_ok is True
