"""
tests/unit/test_mvp_x10_miniorganize.py — Expansion X10 (miniOrganize): governed organize.

Green-field slice: miniOrganize was NOT-FOUND on main. The smallest
deterministic organize operation proving governed organization — LOCAL,
policy-defined classification and placement with integrity. Policies are
data; determinism is a test assertion (the plan's acceptance criterion);
no semantic auto-classification (recorded future slice).

Positive: governed organize.classify yields the deterministic placement
for (policy, artifacts), signed Ed25519 OrganizeReceipt; governed
organize.apply REALLY changes the registry; kernel/registry surface;
C7 tenth check.
Negative (fail closed, zero executions): namespace retarget, capability
mismatch, revoked grant, expired grant, receipt tamper, state tamper,
idempotency duplicate, missing namespace.
Regression: verify_evidence without organize kwargs is byte-identical
(exactly the four §6 checks).
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest

from mini_concierge import kernel
from mini_concierge.adapter_registry import get_adapter
from mini_concierge.adapters.organize_adapter import (
    OrganizeAdapter,
    classify_artifacts,
    policy_hash,
)
from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.cli.core.event_log import EventLog
from mini_concierge.mvp.admission import AdmissionDecision, admit
from mini_concierge.mvp.grants import GrantLedger, issue_grant
from mini_concierge.mvp.idempotency import IdempotencyStore
from mini_concierge.mvp.invoke import UnadmittedInvocation
from mini_concierge.mvp.miniorganize import (
    ORGANIZE_SCOPE_PREFIX,
    OrganizeAccessDenied,
    OrganizeCapabilityMismatch,
    OrganizeOperationFailed,
    OrganizeReceipt,
    OrganizeScopeMismatch,
    bind_organize_operation,
    derive_idempotency_key,
    execute_organize_operation,
    organize_receipts_from_log,
    organize_scope,
    resolve_organize_namespace,
    verify_organize_integrity,
    verify_organize_receipt_signature,
)
from mini_concierge.mvp.verify import verify_evidence


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


_POLICY = {
    "policy_id": "media-sort-v1",
    "rules": [
        {"match": {"suffixes": [".mp3", ".wav"]}, "collection": "audio"},
        {"match": {"suffixes": [".mp4", ".mov"]}, "collection": "video"},
        {"match": {"name_contains": "draft"}, "collection": "drafts"},
    ],
    "default_collection": "unsorted",
}

_ARTIFACTS = [
    {"artifact_id": "a1", "name": "track01.mp3", "kind": "file"},
    {"artifact_id": "a2", "name": "clip.mov", "kind": "file"},
    {"artifact_id": "a3", "name": "draft-notes.txt", "kind": "file"},
    {"artifact_id": "a4", "name": "readme.md", "kind": "file"},
]

# Deterministic placement for (_POLICY, _ARTIFACTS):
# a1 -> audio (.mp3), a2 -> video (.mov), a3 -> drafts (name contains
# "draft"), a4 -> unsorted (default).
_EXPECTED_PLACEMENT = {
    "a1": "audio", "a2": "video", "a3": "drafts", "a4": "unsorted",
}


class _CountingOrganizeAdapter(OrganizeAdapter):
    def __init__(self):
        super().__init__()
        self.calls = 0

    def execute(self, capability_id, payload):
        self.calls += 1
        return super().execute(capability_id, payload)


def _setup(tmp_path, capability="organize.classify", expect_allow=True, **kw):
    priv, pub = _keys()
    now = datetime.now(timezone.utc)
    namespace = "media"
    scope = organize_scope(namespace)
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
        "priv": priv, "pub": pub, "now": now, "namespace": namespace,
        "grant": grant, "ledger": ledger, "admission": admission,
        "adapter": _CountingOrganizeAdapter(),
        "idem": IdempotencyStore(tmp_path / "idem.json"),
        "events": EventLog(),
    }


def _queue(ctx, tmp_path):
    """A real MiniQueue with one authorized entry, for C7 tests."""
    from mini_concierge.mvp.miniqueue import AuthorizationRecord, MiniQueue, QueueEntry
    q = MiniQueue(tmp_path / "q")
    scope = organize_scope(ctx["namespace"])
    entry = QueueEntry(mission_id="M-1", slice_id="s1", title="org",
                       scope_bounded=scope, verification_named="v",
                       capability="organize.classify", payload={})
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


def _execute(ctx, capability=None, payload=None, **kw):
    capability = capability or "organize.classify"
    payload = payload if payload is not None else {
        "namespace": ctx["namespace"], "policy": _POLICY,
        "artifacts": _ARTIFACTS,
    }
    args = dict(
        adapter=ctx["adapter"], capability_id=capability,
        payload=payload,
        admission=ctx["admission"], grant_ledger=ctx["ledger"],
        idempotency_store=ctx["idem"], event_log=ctx["events"],
        now=ctx["now"], grant_public_key_pem=ctx["pub"],
        admission_public_key_pem=ctx["pub"], signer_key_pem=ctx["priv"],
    )
    args.update(kw)
    return execute_organize_operation(**args)


# ---------------------------------------------------------------------------
# Positive
# ---------------------------------------------------------------------------

def test_governed_classify_positive(tmp_path):
    """organize.classify yields the deterministic placement, signed receipt
    binds policy + placement, effect ledgered."""
    ctx = _setup(tmp_path)
    result, receipt = _execute(ctx)

    assert ctx["adapter"].calls == 1
    assert result["ok"] is True
    assert result["result"]["placement"] == _EXPECTED_PLACEMENT
    assert receipt["type"] == "organize-operation"
    assert receipt["operation"] == "organize.classify"
    assert receipt["namespace"] == "media"
    assert receipt["policy_id"] == "media-sort-v1"
    assert receipt["policy_hash"] == policy_hash(_POLICY)
    assert receipt["placement"] == _EXPECTED_PLACEMENT
    assert receipt["admission_id"] == ctx["admission"].admission_id
    assert receipt["grant_id"] == ctx["grant"].grant_id
    # Signature verifies and integrity recomputes from the carried policy.
    assert verify_organize_receipt_signature(receipt, ctx["pub"]) is True
    integ = verify_organize_integrity(receipt, ctx["pub"])
    assert integ["ok"] is True
    assert set(integ["checks"]) == {"signature", "policy_hash", "placement_hash", "determinism"}
    # Effect ledgered and recoverable.
    assert organize_receipts_from_log(ctx["events"]) == [receipt]


def test_classify_is_deterministic(tmp_path):
    """The plan's acceptance criterion as a test assertion: the same
    (policy, artifacts) input always yields the same placement."""
    adapter = OrganizeAdapter()
    p1 = adapter.execute("organize.classify", {
        "namespace": "n", "policy": _POLICY, "artifacts": _ARTIFACTS})
    p2 = adapter.execute("organize.classify", {
        "namespace": "n", "policy": _POLICY, "artifacts": _ARTIFACTS})
    assert p1["ok"] and p2["ok"]
    assert p1["result"]["placement"] == p2["result"]["placement"] == _EXPECTED_PLACEMENT
    # And the pure function agrees.
    assert classify_artifacts(_POLICY, _ARTIFACTS) == _EXPECTED_PLACEMENT


def test_policy_change_is_versioned(tmp_path):
    """A changed policy is a changed policy_hash — reclassification under a
    new policy can never pass as the old one."""
    ctx = _setup(tmp_path)
    _result, receipt = _execute(ctx)
    new_policy = dict(_POLICY)
    new_policy["rules"] = [{"match": {"suffixes": [".mp3"]}, "collection": "music"}]
    new_policy["default_collection"] = "rest"
    assert policy_hash(new_policy) != receipt["policy_hash"]
    # Tampering the carried policy breaks the receipt's integrity.
    tampered = dict(receipt)
    extra = dict(tampered["extra"])
    extra["policy"] = new_policy
    tampered["extra"] = extra
    integ = verify_organize_integrity(tampered, ctx["pub"])
    assert integ["ok"] is False
    assert "signature invalid" in integ["detail"]


def test_governed_apply_changes_real_state(tmp_path):
    """organize.apply REALLY changes the registry: live state agrees with
    the receipt, and the adapter observes the post-write state."""
    ctx = _setup(tmp_path, capability="organize.apply")
    payload = {"namespace": ctx["namespace"], "policy": _POLICY,
               "placement": _EXPECTED_PLACEMENT}
    result, receipt = _execute(ctx, capability="organize.apply", payload=payload)

    assert ctx["adapter"].calls == 1
    assert result["ok"] is True
    # The registry really changed — not a claim, live state.
    assert ctx["adapter"].registry_snapshot("media") == _EXPECTED_PLACEMENT
    assert result["organize_observation"]["registry_state"] == _EXPECTED_PLACEMENT
    assert receipt["operation"] == "organize.apply"
    assert receipt["placement"] == _EXPECTED_PLACEMENT
    # Integrity with the live adapter: signature + hashes + live state.
    # (Apply receipts carry placement, not artifacts — determinism is
    # skipped honestly; see the next test.)
    integ = verify_organize_integrity(receipt, ctx["pub"], adapter=ctx["adapter"])
    assert integ["ok"] is True
    assert set(integ["checks"]) == {
        "signature", "policy_hash", "placement_hash", "live_state"}


def test_apply_receipt_skips_determinism_honestly(tmp_path):
    """apply payloads carry placement, not artifacts: the determinism
    re-computation is SKIPPED and `checks` says so — never fabricated."""
    ctx = _setup(tmp_path, capability="organize.apply")
    payload = {"namespace": ctx["namespace"], "policy": _POLICY,
               "placement": _EXPECTED_PLACEMENT}
    _result, receipt = _execute(ctx, capability="organize.apply", payload=payload)
    integ = verify_organize_integrity(receipt, ctx["pub"], adapter=ctx["adapter"])
    assert integ["ok"] is True
    assert "determinism" not in integ["checks"]
    assert set(integ["checks"]) == {
        "signature", "policy_hash", "placement_hash", "live_state"}


def test_scope_form(tmp_path):
    scope = organize_scope("media")
    assert scope == f"{ORGANIZE_SCOPE_PREFIX}media"
    with pytest.raises(ValueError):
        resolve_organize_namespace("", "namespace")
    with pytest.raises(ValueError):
        resolve_organize_namespace("weird:name", "namespace")


def test_kernel_and_registry_surface(tmp_path):
    assert get_adapter("organize_adapter") is OrganizeAdapter
    assert OrganizeAdapter in (kernel.OrganizeAdapter,)
    for name in (
        "ORGANIZE_SCOPE_PREFIX", "organize_scope", "resolve_organize_namespace",
        "OrganizeAccessDenied", "OrganizeScopeMismatch",
        "OrganizeCapabilityMismatch", "OrganizeOperationFailed",
        "bind_organize_operation", "execute_organize_operation",
        "OrganizeReceipt", "verify_organize_receipt_signature",
        "verify_organize_integrity", "organize_derive_idempotency_key",
        "record_organize_effect", "organize_receipts_from_log",
        "classify_artifacts", "policy_hash",
    ):
        assert name in kernel.__all__, name
        assert getattr(kernel, name) is not None
    # Identity: kernel names ARE the miniorganize objects.
    import mini_concierge.mvp.miniorganize as mo
    assert kernel.OrganizeAdapter is OrganizeAdapter
    assert kernel.execute_organize_operation is mo.execute_organize_operation
    assert kernel.organize_derive_idempotency_key is mo.derive_idempotency_key
    assert kernel.classify_artifacts is classify_artifacts
    assert kernel.policy_hash is policy_hash


def test_c7_tenth_check(tmp_path):
    ctx = _setup(tmp_path)
    _result, receipt = _execute(ctx)
    q = _queue(ctx, tmp_path)
    rep = verify_evidence(
        run_id="r", mission_id="m", outcome={"ok": True},
        grant_id=ctx["grant"].grant_id, admission=ctx["admission"],
        queue=q, event_log=ctx["events"], grant_ledger=ctx["ledger"],
        grant_public_key_pem=ctx["pub"], admission_public_key_pem=ctx["pub"],
        organize_receipts=[receipt],
    )
    assert "organize_integrity" in rep.checks
    assert rep.checks["organize_integrity"]["ok"] is True
    assert rep.all_ok is True


# ---------------------------------------------------------------------------
# Negative — fail closed, zero executions
# ---------------------------------------------------------------------------

def test_namespace_retarget_denied(tmp_path):
    """A grant scoped organize:media cannot have its payload retargeted at
    organize:secrets."""
    ctx = _setup(tmp_path)
    with pytest.raises(OrganizeScopeMismatch):
        _execute(ctx, payload={
            "namespace": "secrets", "policy": _POLICY, "artifacts": _ARTIFACTS})
    assert ctx["adapter"].calls == 0
    assert ctx["adapter"].registry_snapshot("secrets") == {}


def test_capability_mismatch_denied(tmp_path):
    ctx = _setup(tmp_path)
    with pytest.raises(OrganizeAccessDenied):
        bind_organize_operation(ctx["admission"], "organize.delete", {
            "namespace": "media", "policy": _POLICY})
    assert ctx["adapter"].calls == 0


def test_revoked_grant_denied(tmp_path):
    ctx = _setup(tmp_path)
    ctx["ledger"].revoke(ctx["grant"].grant_id, "r", "op", private_key_pem=ctx["priv"])
    with pytest.raises(UnadmittedInvocation):
        _execute(ctx)
    assert ctx["adapter"].calls == 0


def test_expired_grant_denied(tmp_path):
    now = datetime.now(timezone.utc)
    ctx = _setup(
        tmp_path, expect_allow=False,
        not_before=(now - timedelta(hours=2)).isoformat(),
        not_after=(now - timedelta(hours=1)).isoformat(),
    )
    assert ctx["admission"].decision == AdmissionDecision.DENY
    with pytest.raises(UnadmittedInvocation):
        _execute(ctx)
    assert ctx["adapter"].calls == 0


def test_receipt_tamper_detected(tmp_path):
    ctx = _setup(tmp_path)
    _result, receipt = _execute(ctx)
    receipt = dict(receipt)
    placement = dict(receipt["placement"])
    placement["a1"] = "video"
    receipt["placement"] = placement
    integ = verify_organize_integrity(receipt, ctx["pub"])
    assert integ["ok"] is False
    assert "signature invalid" in integ["detail"]


def test_state_tamper_detected(tmp_path):
    ctx = _setup(tmp_path, capability="organize.apply")
    payload = {"namespace": ctx["namespace"], "policy": _POLICY,
               "placement": _EXPECTED_PLACEMENT}
    _result, receipt = _execute(ctx, capability="organize.apply", payload=payload)
    # Out-of-band registry mutation: live state no longer agrees.
    ctx["adapter"]._registry["media"]["a1"] = "video"
    integ = verify_organize_integrity(receipt, ctx["pub"], adapter=ctx["adapter"])
    assert integ["ok"] is False
    assert "live registry disagrees" in integ["detail"]


def test_idempotency_duplicate(tmp_path):
    ctx = _setup(tmp_path)
    result1, receipt1 = _execute(ctx)
    assert ctx["adapter"].calls == 1
    result2, receipt2 = _execute(ctx)
    assert ctx["adapter"].calls == 1  # zero re-execution
    assert result2 is None
    assert receipt2["type"] == "duplicate-rejection"


def test_missing_namespace_denied(tmp_path):
    ctx = _setup(tmp_path)
    with pytest.raises(OrganizeAccessDenied):
        _execute(ctx, payload={"policy": _POLICY, "artifacts": _ARTIFACTS})
    assert ctx["adapter"].calls == 0


def test_c7_regression_without_organize_kwargs(tmp_path):
    """verify_evidence without organize kwargs: byte-identical (four §6 checks)."""
    ctx = _setup(tmp_path)
    q = _queue(ctx, tmp_path)
    rep = verify_evidence(
        run_id="r", mission_id="m", outcome={"ok": True},
        grant_id=ctx["grant"].grant_id, admission=ctx["admission"],
        queue=q, event_log=ctx["events"], grant_ledger=ctx["ledger"],
        grant_public_key_pem=ctx["pub"],
    )
    assert set(rep.checks) == {
        "outcome", "receipt_integrity", "authz_context", "audit_continuity"}
    assert "organize_integrity" not in rep.checks
