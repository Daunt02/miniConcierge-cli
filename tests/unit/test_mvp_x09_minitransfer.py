"""
tests/unit/test_mvp_x09_minitransfer.py — Expansion X09 (miniTransfer): governed transfer.

Green-field slice: miniTransfer was NOT-FOUND on main. The smallest
deterministic transfer that proves governed transfer — LOCAL artifact
movement with integrity. No network protocols (recorded future slice).

Positive: governed transfer.copy moves REAL bytes (source -> destination),
signed Ed25519 TransferReceipt whose content_hash equals the destination's
real sha256; kernel/registry surface; C7 ninth check.
Negative (fail closed, zero executions): source/destination scope mismatch
(retargeted destination), capability mismatch, revoked grant, expired
grant, receipt tamper, destination content tamper, idempotency duplicate,
missing source.
Regression: verify_evidence without transfer kwargs is byte-identical
(exactly the four §6 checks).
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from mini_concierge import kernel
from mini_concierge.adapter_registry import get_adapter
from mini_concierge.adapters.transfer_adapter import TransferAdapter
from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.cli.core.event_log import EventLog
from mini_concierge.mvp.admission import AdmissionDecision, admit
from mini_concierge.mvp.grants import GrantLedger, issue_grant
from mini_concierge.mvp.idempotency import IdempotencyStore
from mini_concierge.mvp.invoke import UnadmittedInvocation
from mini_concierge.mvp.minitransfer import (
    TRANSFER_SCOPE_PREFIX,
    TransferAccessDenied,
    TransferCapabilityMismatch,
    TransferOperationFailed,
    TransferReceipt,
    TransferScopeMismatch,
    bind_transfer_operation,
    derive_idempotency_key,
    execute_transfer_operation,
    resolve_transfer_path,
    transfer_receipts_from_log,
    transfer_scope,
    verify_transfer_integrity,
    verify_transfer_receipt_signature,
)
from mini_concierge.mvp.verify import verify_evidence


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


@pytest.fixture
def artifact(tmp_path):
    """A real source artifact with known content."""
    src = tmp_path / "src" / "artifact.bin"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_bytes(b"miniTransfer governed bytes\n" * 64)
    return src


class _CountingTransferAdapter(TransferAdapter):
    def __init__(self):
        self.calls = 0

    def execute(self, capability_id, payload):
        self.calls += 1
        return super().execute(capability_id, payload)


def _setup(artifact, tmp_path, capability="transfer.copy", expect_allow=True, **kw):
    priv, pub = _keys()
    now = datetime.now(timezone.utc)
    dst = tmp_path / "dst" / "artifact.bin"
    scope = transfer_scope(str(artifact), str(dst))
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
    if expect_allow:
        assert admission.decision == AdmissionDecision.ALLOW
    return {
        "priv": priv, "pub": pub, "now": now, "src": artifact, "dst": dst,
        "grant": grant, "ledger": ledger, "admission": admission,
        "adapter": _CountingTransferAdapter(),
        "idem": IdempotencyStore(tmp_path / "idem.json"),
        "events": EventLog(),
    }


def _queue(ctx, tmp_path):
    """A real MiniQueue with one authorized entry, for C7 tests."""
    from mini_concierge.mvp.miniqueue import AuthorizationRecord, MiniQueue, QueueEntry
    q = MiniQueue(tmp_path / "q")
    scope = transfer_scope(str(ctx["src"]), str(ctx["dst"]))
    entry = QueueEntry(mission_id="M-1", slice_id="s1", title="xfer",
                       scope_bounded=scope, verification_named="v",
                       capability="transfer.copy", payload={})
    q.enqueue(entry)
    q.stage_for_authorization(entry.entry_id, actor="t")
    rec = AuthorizationRecord(
        record_id=ctx["grant"].grant_id, granted_by="miniGovern",
        granted_at=ctx["now"].isoformat(), scope="M-1:s1",
        expires_at=ctx["grant"].not_after,
        source=f"grant:{ctx['grant'].grant_id}",
    )
    q.authorize_entry(entry.entry_id, rec, actor="t")
    return q


def _execute(ctx, payload=None, **kw):
    args = dict(
        adapter=ctx["adapter"], capability_id="transfer.copy",
        payload=payload or {
            "source_path": str(ctx["src"]), "destination_path": str(ctx["dst"])},
        admission=ctx["admission"], grant_ledger=ctx["ledger"],
        idempotency_store=ctx["idem"], event_log=ctx["events"],
        now=ctx["now"], grant_public_key_pem=ctx["pub"],
        admission_public_key_pem=ctx["pub"], signer_key_pem=ctx["priv"],
    )
    args.update(kw)
    return execute_transfer_operation(**args)


# ---------------------------------------------------------------------------
# Positive
# ---------------------------------------------------------------------------

def test_governed_transfer_positive(artifact, tmp_path):
    """transfer.copy moves REAL bytes: destination content == source content,
    signed receipt binds the landed content hash, effect ledgered."""
    ctx = _setup(artifact, tmp_path)
    expected = hashlib.sha256(artifact.read_bytes()).hexdigest()

    result, receipt = _execute(ctx)

    assert ctx["adapter"].calls == 1
    assert result["ok"] is True
    # Bytes actually moved.
    assert ctx["dst"].read_bytes() == artifact.read_bytes()
    assert receipt["type"] == "transfer-operation"
    assert receipt["content_hash"] == expected
    assert receipt["bytes"] == len(artifact.read_bytes())
    assert receipt["source"].endswith("artifact.bin")
    assert receipt["destination"].endswith("artifact.bin")
    assert receipt["admission_id"] == ctx["admission"].admission_id
    assert receipt["grant_id"] == ctx["grant"].grant_id
    # Signature verifies and integrity recomputes from the live destination.
    assert verify_transfer_receipt_signature(receipt, ctx["pub"]) is True
    integ = verify_transfer_integrity(receipt, ctx["pub"])
    assert integ == {"ok": True, "detail": "transfer integrity verified"}
    # Effect ledgered and recoverable.
    assert transfer_receipts_from_log(ctx["events"]) == [receipt]


def test_scope_form_binds_both_ends(tmp_path):
    scope = transfer_scope("/a/src.bin", "/b/dst.bin")
    assert scope.startswith(TRANSFER_SCOPE_PREFIX)
    assert scope == f"{TRANSFER_SCOPE_PREFIX}/a/src.bin::/b/dst.bin"
    with pytest.raises(ValueError):
        resolve_transfer_path("", "source_path")
    with pytest.raises(ValueError):
        resolve_transfer_path("/weird:path/x", "source_path")


def test_kernel_and_registry_surface(artifact, tmp_path):
    assert get_adapter("transfer_adapter") is TransferAdapter
    assert TransferAdapter in (kernel.TransferAdapter,)
    for name in (
        "TRANSFER_SCOPE_PREFIX", "TRANSFER_SCOPE_SEP", "transfer_scope",
        "resolve_transfer_path", "TransferAccessDenied", "TransferScopeMismatch",
        "TransferCapabilityMismatch", "TransferOperationFailed",
        "bind_transfer_operation", "execute_transfer_operation",
        "TransferReceipt", "verify_transfer_receipt_signature",
        "verify_transfer_integrity", "transfer_derive_idempotency_key",
        "record_transfer_effect", "transfer_receipts_from_log",
    ):
        assert name in kernel.__all__, name
        assert getattr(kernel, name) is not None
    # Identity: kernel names ARE the minitransfer objects.
    import mini_concierge.mvp.minitransfer as mt
    assert kernel.TransferAdapter is TransferAdapter
    assert kernel.execute_transfer_operation is mt.execute_transfer_operation
    assert kernel.transfer_derive_idempotency_key is mt.derive_idempotency_key


def test_c7_ninth_check(artifact, tmp_path):
    ctx = _setup(artifact, tmp_path)
    _result, receipt = _execute(ctx)
    q = _queue(ctx, tmp_path)
    rep = verify_evidence(
        run_id="r", mission_id="m", outcome={"ok": True},
        grant_id=ctx["grant"].grant_id, admission=ctx["admission"],
        queue=q, event_log=ctx["events"], grant_ledger=ctx["ledger"],
        grant_public_key_pem=ctx["pub"], admission_public_key_pem=ctx["pub"],
        transfer_receipts=[receipt],
    )
    assert "transfer_integrity" in rep.checks
    assert rep.checks["transfer_integrity"]["ok"] is True
    assert rep.all_ok is True


# ---------------------------------------------------------------------------
# Negative — fail closed, zero executions
# ---------------------------------------------------------------------------

def test_destination_retarget_denied(artifact, tmp_path):
    """A grant scoped src->dstA cannot have its payload retargeted at dstB."""
    ctx = _setup(artifact, tmp_path)
    evil_dst = tmp_path / "evil" / "artifact.bin"
    with pytest.raises(TransferScopeMismatch):
        _execute(ctx, payload={
            "source_path": str(ctx["src"]), "destination_path": str(evil_dst)})
    assert ctx["adapter"].calls == 0
    assert not evil_dst.exists()


def test_source_retarget_denied(artifact, tmp_path):
    ctx = _setup(artifact, tmp_path)
    other_src = tmp_path / "other.bin"
    other_src.write_bytes(b"other\n")
    with pytest.raises(TransferScopeMismatch):
        _execute(ctx, payload={
            "source_path": str(other_src), "destination_path": str(ctx["dst"])})
    assert ctx["adapter"].calls == 0


def test_capability_mismatch_denied(artifact, tmp_path):
    ctx = _setup(artifact, tmp_path)
    with pytest.raises(TransferAccessDenied):
        bind_transfer_operation(ctx["admission"], "transfer.verify", {
            "source_path": str(ctx["src"]), "destination_path": str(ctx["dst"])})
    assert ctx["adapter"].calls == 0


def test_revoked_grant_denied(artifact, tmp_path):
    ctx = _setup(artifact, tmp_path)
    ctx["ledger"].revoke(ctx["grant"].grant_id, "r", "op", private_key_pem=ctx["priv"])
    with pytest.raises(UnadmittedInvocation):
        _execute(ctx)
    assert ctx["adapter"].calls == 0


def test_expired_grant_denied(artifact, tmp_path):
    now = datetime.now(timezone.utc)
    ctx = _setup(
        artifact, tmp_path, expect_allow=False,
        not_before=(now - timedelta(hours=2)).isoformat(),
        not_after=(now - timedelta(hours=1)).isoformat(),
    )
    assert ctx["admission"].decision == AdmissionDecision.DENY
    with pytest.raises(UnadmittedInvocation):
        _execute(ctx)
    assert ctx["adapter"].calls == 0


def test_receipt_tamper_detected(artifact, tmp_path):
    ctx = _setup(artifact, tmp_path)
    _result, receipt = _execute(ctx)
    receipt = dict(receipt)
    receipt["content_hash"] = "0" * 64
    integ = verify_transfer_integrity(receipt, ctx["pub"])
    assert integ["ok"] is False
    assert "signature invalid" in integ["detail"]


def test_destination_content_tamper_detected(artifact, tmp_path):
    ctx = _setup(artifact, tmp_path)
    _result, receipt = _execute(ctx)
    ctx["dst"].write_bytes(b"tampered\n")
    integ = verify_transfer_integrity(receipt, ctx["pub"])
    assert integ["ok"] is False
    assert "mismatch" in integ["detail"]


def test_idempotency_duplicate(artifact, tmp_path):
    ctx = _setup(artifact, tmp_path)
    result1, receipt1 = _execute(ctx)
    assert ctx["adapter"].calls == 1
    result2, receipt2 = _execute(ctx)
    assert ctx["adapter"].calls == 1  # zero re-execution
    assert result2 is None
    assert receipt2["type"] == "duplicate-rejection"


def test_missing_source_fails_with_evidence(artifact, tmp_path):
    ctx = _setup(artifact, tmp_path)
    missing = tmp_path / "missing.bin"
    scope = transfer_scope(str(missing), str(ctx["dst"]))
    now = ctx["now"]
    grant = issue_grant(
        principal="runner", capability="transfer.copy", scope=scope,
        not_before=(now - timedelta(minutes=5)).isoformat(),
        not_after=(now + timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=ctx["priv"],
    )
    ctx["ledger"].add(grant)
    admission = admit(
        grant.grant_id, "transfer.copy", scope, ctx["ledger"],
        grant_public_key_pem=ctx["pub"], signer_key_pem=ctx["priv"], now=now,
    )
    assert admission.decision == AdmissionDecision.ALLOW
    with pytest.raises(TransferOperationFailed) as exc_info:
        _execute(ctx, payload={
            "source_path": str(missing), "destination_path": str(ctx["dst"])},
            admission=admission)
    # Failure carries the adapter's observation as evidence.
    assert exc_info.value.transfer_observation["source_exists"] is False
    assert not ctx["dst"].exists()


def test_c7_regression_without_transfer_kwargs(artifact, tmp_path):
    """verify_evidence without transfer kwargs: byte-identical (four §6 checks)."""
    ctx = _setup(artifact, tmp_path)
    q = _queue(ctx, tmp_path)
    rep = verify_evidence(
        run_id="r", mission_id="m", outcome={"ok": True},
        grant_id=ctx["grant"].grant_id, admission=ctx["admission"],
        queue=q, event_log=ctx["events"], grant_ledger=ctx["ledger"],
        grant_public_key_pem=ctx["pub"],
    )
    assert set(rep.checks) == {
        "outcome", "receipt_integrity", "authz_context", "audit_continuity"}
    assert "transfer_integrity" not in rep.checks
