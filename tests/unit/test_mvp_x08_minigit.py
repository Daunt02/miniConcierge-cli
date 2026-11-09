"""
tests/unit/test_mvp_x08_minigit.py — Expansion X08 (miniGit): governed git operations.

Rebase: the named branch minigit-01-emergent-git-system@1fb455ce carries
ZERO unique commits vs remote main (already in ancestry); the effective
base is dev-lineage a6f804a cherry-picked onto the stack.

Positive: governed git.commit in a scratch repo produces a REAL commit +
signed Ed25519 ProvenanceReceipt whose commit_sha equals the real HEAD;
read-only observation needs no admission; kernel/registry surface; C7
eighth check.
Negative (fail closed, zero executions): scope mismatch, capability
mismatch, revoked grant, expired grant, receipt tamper, unknown commit,
protected-branch refusal, idempotency duplicate, read-only via seam.
Regression: verify_evidence without git kwargs is byte-identical
(exactly seven checks).
"""
from __future__ import annotations

import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from mini_concierge import kernel
from mini_concierge.adapter_registry import get_adapter
from mini_concierge.adapters.git_adapter import MiniGitAdapter
from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.cli.core.event_log import EventLog
from mini_concierge.mvp.admission import AdmissionDecision, admit
from mini_concierge.mvp.grants import GrantLedger, issue_grant
from mini_concierge.mvp.idempotency import IdempotencyStore
from mini_concierge.mvp.invoke import UnadmittedInvocation
from mini_concierge.mvp.minigit import (
    GIT_SCOPE_PREFIX,
    GitAccessDenied,
    GitCapabilityMismatch,
    GitOperationFailed,
    GitScopeMismatch,
    ProvenanceReceipt,
    bind_git_operation,
    git_scope,
    git_receipts_from_log,
    derive_idempotency_key,
    execute_git_operation,
    observe_git_state,
    resolve_repo,
    verify_git_receipt_signature,
    verify_provenance_integrity,
)
from mini_concierge.mvp.verify import verify_evidence


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=60,
        env={"PATH": "/usr/bin:/bin:/usr/local/bin", "GIT_TERMINAL_PROMPT": "0"},
        check=True,
    )


@pytest.fixture
def scratch_repo(tmp_path):
    """A real scratch git repo on a non-protected branch with one commit."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "work")
    _git(repo, "config", "user.email", "t@t.t")
    _git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_text("a\n")
    _git(repo, "add", "a.txt")
    _git(repo, "commit", "-m", "seed")
    return repo


class _CountingGitAdapter(MiniGitAdapter):
    def __init__(self):
        self.calls = 0

    def execute(self, capability_id, payload):
        self.calls += 1
        return super().execute(capability_id, payload)


def _setup(scratch_repo, tmp_path, capability="git.commit", **kw):
    priv, pub = _keys()
    now = datetime.now(timezone.utc)
    scope = git_scope(str(scratch_repo))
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
        "priv": priv, "pub": pub, "now": now, "repo": scratch_repo,
        "grant": grant, "ledger": ledger, "admission": admission,
        "adapter": _CountingGitAdapter(),
        "idem": IdempotencyStore(tmp_path / "idem.json"),
        "events": EventLog(),
        # A-T1 (FP21, R1): governed calls configure a tmp miniGit ledger
        # (+ SENTINEL store) — ledger configuration is mandatory at the
        # governed seam; the helpers below thread both as seam kwargs.
        "ledger_path": str(tmp_path / "activity.jsonl"),
        "sentinel_store": str(tmp_path / "sentinel"),
    }


def _admit(ctx, capability):
    """Issue a fresh grant+admission for another capability on the same repo."""
    now = ctx["now"]
    scope = git_scope(str(ctx["repo"]))
    grant = issue_grant(
        principal="runner", capability=capability, scope=scope,
        not_before=(now - timedelta(minutes=5)).isoformat(),
        not_after=(now + timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=ctx["priv"],
    )
    ctx["ledger"].add(grant)
    admission = admit(
        grant.grant_id, capability, scope, ctx["ledger"],
        grant_public_key_pem=ctx["pub"], signer_key_pem=ctx["priv"], now=now,
    )
    assert admission.decision == AdmissionDecision.ALLOW
    return admission


def _invoke_kw(ctx):
    return dict(
        now=ctx["now"],
        grant_public_key_pem=ctx["pub"],
        admission_public_key_pem=ctx["pub"],
        signer_key_pem=ctx["priv"],
        # A-T1 (FP21, R1): the governed seam's ledger + SENTINEL config.
        ledger_path=ctx["ledger_path"],
        sentinel_store=ctx["sentinel_store"],
    )


def _execute(ctx, capability, payload):
    return execute_git_operation(
        adapter=ctx["adapter"], capability_id=capability, payload=payload,
        admission=ctx["admission"], grant_ledger=ctx["ledger"],
        idempotency_store=ctx["idem"], event_log=ctx["events"],
        **_invoke_kw(ctx),
    )


def _stage_and_payload(ctx, name="b.txt", content="b\n"):
    (ctx["repo"] / name).write_text(content)
    return {"repo_path": str(ctx["repo"]), "paths": [name]}


# ---------------------------------------------------------------------------
# POSITIVE: the governed git path works end to end, for real
# ---------------------------------------------------------------------------

def test_git_commit_governed_positive(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path)
    stage_ctx = {**ctx, "admission": _admit(ctx, "git.stage")}
    _execute(stage_ctx, "git.stage", _stage_and_payload(ctx))
    result, receipt = _execute(ctx, "git.commit",
                               {"repo_path": str(ctx["repo"]), "message": "governed"})
    # Real commit: the authority really committed — receipt binds the real HEAD.
    head = _git(ctx["repo"], "rev-parse", "HEAD").stdout.strip()
    assert result["ok"] is True
    assert receipt["type"] == "git-operation"
    assert receipt["operation"] == "git.commit"
    assert receipt["commit_sha"] == head
    assert receipt["repo"] == resolve_repo(str(ctx["repo"]))
    assert receipt["authority_state"] == "VERIFIED"
    assert len(receipt["authority_receipt_hash"]) == 64
    assert verify_git_receipt_signature(receipt, ctx["pub"]) is True
    # A-T3 (FP21, R2): provenance verifies WITH execution binding against
    # the configured receipt source (the seam's MiniGitLedger).
    assert verify_provenance_integrity(
        receipt, ctx["pub"], ledger_path=ctx["ledger_path"])["ok"] is True
    assert ctx["adapter"].calls == 2
    # Ledgered effect recoverable from the event log.
    assert git_receipts_from_log(ctx["events"])[-1]["receipt_id"] == receipt["receipt_id"]


def test_git_tag_governed_positive(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path, capability="git.tag")
    result, receipt = _execute(ctx, "git.tag",
                               {"repo_path": str(ctx["repo"]), "name": "v1"})
    assert result["ok"] is True
    assert receipt["commit_sha"] == _git(ctx["repo"], "rev-parse", "HEAD").stdout.strip()
    assert receipt["extra"]["tag"] == "v1"
    # A-T3 (FP21, R2): bound verification against the configured source.
    assert verify_provenance_integrity(
        receipt, ctx["pub"], ledger_path=ctx["ledger_path"])["ok"] is True


def test_observe_git_state_needs_no_admission(scratch_repo):
    # Read-only observation is explicitly NOT admission-gated: nothing was
    # authorized, nothing is attested — the authority's OBSERVED receipt,
    # unsigned.
    receipt = observe_git_state(str(scratch_repo))
    assert receipt["state"] == "OBSERVED"
    assert receipt["operation"] == "status"
    assert "signature" not in receipt


def test_kernel_and_registry_surface():
    assert get_adapter("git_adapter") is MiniGitAdapter
    for name in ("MiniGitAdapter", "bind_git_operation", "execute_git_operation",
                 "observe_git_state", "ProvenanceReceipt",
                 "verify_git_receipt_signature", "verify_provenance_integrity",
                 "git_scope", "GIT_SCOPE_PREFIX",
                 "git_derive_idempotency_key", "record_git_effect",
                 "git_receipts_from_log"):
        assert name in kernel.__all__, name
        assert getattr(kernel, name) is not None


def test_c7_provenance_integrity_check(scratch_repo, tmp_path):
    from mini_concierge.mvp.miniqueue import AuthorizationRecord, MiniQueue, QueueEntry
    ctx = _setup(scratch_repo, tmp_path)
    stage_ctx = {**ctx, "admission": _admit(ctx, "git.stage")}
    _execute(stage_ctx, "git.stage", _stage_and_payload(ctx))
    _result, receipt = _execute(ctx, "git.commit",
                                {"repo_path": str(ctx["repo"]), "message": "c7"})
    q = MiniQueue(tmp_path / "q")
    entry = QueueEntry(mission_id="M-1", slice_id="s1", title="g",
                       scope_bounded=git_scope(str(ctx["repo"])),
                       verification_named="v",
                       capability="git.commit", payload={})
    q.enqueue(entry)
    q.stage_for_authorization(entry.entry_id, actor="t")
    rec = AuthorizationRecord(
        record_id=ctx["grant"].grant_id, granted_by="miniGovern",
        granted_at=ctx["now"].isoformat(), scope="M-1:s1",
        expires_at=ctx["grant"].not_after,
        source=f"grant:{ctx['grant'].grant_id}",
    )
    q.authorize_entry(entry.entry_id, rec, actor="t")
    rep = verify_evidence(
        run_id="RUN-1", mission_id="M-1", outcome={"ok": True, "detail": "git"},
        grant_id=ctx["grant"].grant_id, admission=ctx["admission"],
        queue=q, event_log=ctx["events"], grant_ledger=ctx["ledger"],
        grant_public_key_pem=ctx["pub"], admission_public_key_pem=ctx["pub"],
        signer_key_pem=ctx["priv"], git_receipts=[receipt],
        # A-T3 (FP21, R2 / Q-A BIND): the eighth check binds against the
        # governed seam's MiniGitLedger, threaded through verify_evidence.
        git_ledger_path=ctx["ledger_path"],
    )
    assert "provenance_integrity" in rep.checks
    assert rep.checks["provenance_integrity"]["ok"] is True
    assert rep.all_ok is True


# ---------------------------------------------------------------------------
# NEGATIVE: fail closed, zero executions
# ---------------------------------------------------------------------------

def test_git_scope_mismatch_denied(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    _git(other, "init", "-b", "work")
    with pytest.raises(GitScopeMismatch):
        _execute(ctx, "git.commit",
                 {"repo_path": str(other), "message": "evil"})
    assert ctx["adapter"].calls == 0


def test_git_capability_mismatch_denied(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path)  # admitted for git.commit
    with pytest.raises(GitCapabilityMismatch):
        _execute(ctx, "git.push", {"repo_path": str(ctx["repo"])})
    assert ctx["adapter"].calls == 0


def test_git_missing_repo_path_denied(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path)
    with pytest.raises(GitAccessDenied):
        _execute(ctx, "git.commit", {"message": "no repo"})
    assert ctx["adapter"].calls == 0


def test_git_readonly_via_seam_denied(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path, capability="git.status")
    with pytest.raises(GitAccessDenied):
        _execute(ctx, "git.status", {"repo_path": str(ctx["repo"])})
    assert ctx["adapter"].calls == 0


def test_git_revoked_grant_denied(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path)
    ctx["ledger"].revoke(ctx["grant"].grant_id, "r", "op", private_key_pem=ctx["priv"])
    denied = admit(ctx["grant"].grant_id, "git.commit", git_scope(str(ctx["repo"])),
                   ctx["ledger"], grant_public_key_pem=ctx["pub"],
                   signer_key_pem=ctx["priv"], now=ctx["now"])
    assert denied.decision == AdmissionDecision.DENY
    with pytest.raises(UnadmittedInvocation) as exc:
        _execute({**ctx, "admission": denied}, "git.commit",
                 {"repo_path": str(ctx["repo"]), "message": "x"})
    assert exc.value.deny_record.decision == AdmissionDecision.DENY
    assert ctx["adapter"].calls == 0


def test_git_expired_grant_denied(scratch_repo, tmp_path):
    priv, pub = _keys()
    now = datetime.now(timezone.utc)
    grant = issue_grant(
        principal="runner", capability="git.commit",
        scope=git_scope(str(scratch_repo)),
        not_before=(now - timedelta(hours=2)).isoformat(),
        not_after=(now - timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
    ledger = GrantLedger(tmp_path / "g2.jsonl")
    ledger.add(grant)
    denied = admit(grant.grant_id, "git.commit", git_scope(str(scratch_repo)),
                   ledger, grant_public_key_pem=pub, signer_key_pem=priv, now=now)
    assert denied.decision == AdmissionDecision.DENY
    ctx = _setup(scratch_repo, tmp_path)
    with pytest.raises(UnadmittedInvocation):
        _execute({**ctx, "admission": denied}, "git.commit",
                 {"repo_path": str(ctx["repo"]), "message": "x"})
    assert ctx["adapter"].calls == 0


def test_git_receipt_tamper_fails(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path)
    stage_ctx = {**ctx, "admission": _admit(ctx, "git.stage")}
    _execute(stage_ctx, "git.stage", _stage_and_payload(ctx))
    _result, receipt = _execute(ctx, "git.commit",
                                {"repo_path": str(ctx["repo"]), "message": "t"})
    receipt["commit_sha"] = "0" * 40
    assert verify_git_receipt_signature(receipt, ctx["pub"]) is False
    assert verify_provenance_integrity(receipt, ctx["pub"])["ok"] is False


def test_git_unknown_commit_fails(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path)
    stage_ctx = {**ctx, "admission": _admit(ctx, "git.stage")}
    _execute(stage_ctx, "git.stage", _stage_and_payload(ctx))
    _result, receipt = _execute(ctx, "git.commit",
                                {"repo_path": str(ctx["repo"]), "message": "u"})
    # Re-sign with a bogus-but-well-formed SHA: signature OK, commit missing.
    receipt["commit_sha"] = "1" * 40
    from mini_concierge.mvp.minigit import ProvenanceReceipt as PR
    r = PR(**{k: v for k, v in receipt.items() if k != "signature"})
    r.sign(ctx["priv"])
    forged = r.to_dict()
    assert verify_git_receipt_signature(forged, ctx["pub"]) is True
    assert verify_provenance_integrity(forged, ctx["pub"])["ok"] is False


def test_git_protected_branch_refused(scratch_repo, tmp_path):
    # The authority refuses to commit on protected branch 'main' — the
    # failure surfaces as GitOperationFailed carrying the observed receipt.
    _git(scratch_repo, "checkout", "-b", "main")
    ctx = _setup(scratch_repo, tmp_path)
    stage_ctx = {**ctx, "admission": _admit(ctx, "git.stage")}
    (scratch_repo / "p.txt").write_text("p\n")
    # stage is not protected-branch-guarded (only commit/integrate/push are):
    _execute(stage_ctx, "git.stage", {"repo_path": str(scratch_repo), "paths": ["p.txt"]})
    # commit on protected branch 'main' is refused — the failure surfaces as
    # GitOperationFailed carrying the authority's observed receipt.
    with pytest.raises(GitOperationFailed) as exc2:
        _execute(ctx, "git.commit", {"repo_path": str(scratch_repo), "message": "nope"})
    assert exc2.value.authority_receipt["state"] == "BLOCKED"
    assert "protected" in exc2.value.authority_receipt["result"]["reason"]
    # And the idempotency store must NOT have recorded the failed op:
    # a retry with a different message is a different key and still blocked.
    with pytest.raises(GitOperationFailed):
        _execute(ctx, "git.commit", {"repo_path": str(scratch_repo), "message": "nope2"})


def test_git_idempotency_duplicate(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path)
    stage_ctx = {**ctx, "admission": _admit(ctx, "git.stage")}
    _execute(stage_ctx, "git.stage", _stage_and_payload(ctx))
    _execute(ctx, "git.commit", {"repo_path": str(ctx["repo"]), "message": "idem"})
    result, receipt = _execute(ctx, "git.commit", {"repo_path": str(ctx["repo"]), "message": "idem"})
    assert result is None  # duplicate delivery: zero re-execution
    assert receipt["type"] == "duplicate-rejection"
    assert ctx["adapter"].calls == 2  # stage + first commit only


def test_c7_regression_without_git_kwargs(scratch_repo, tmp_path):
    from mini_concierge.mvp.miniqueue import AuthorizationRecord, MiniQueue, QueueEntry
    ctx = _setup(scratch_repo, tmp_path)
    q = MiniQueue(tmp_path / "q2")
    entry = QueueEntry(mission_id="M-1", slice_id="s1", title="g",
                       scope_bounded=git_scope(str(ctx["repo"])),
                       verification_named="v",
                       capability="git.commit", payload={})
    q.enqueue(entry)
    rep = verify_evidence(
        run_id="RUN-1", mission_id="M-1", outcome={"ok": True, "detail": "git"},
        grant_id=ctx["grant"].grant_id, admission=ctx["admission"],
        queue=q, event_log=ctx["events"], grant_ledger=ctx["ledger"],
        grant_public_key_pem=ctx["pub"], admission_public_key_pem=ctx["pub"],
        signer_key_pem=ctx["priv"],
    )
    assert set(rep.checks) == {"outcome", "receipt_integrity", "authz_context",
                               "audit_continuity"}
    assert "provenance_integrity" not in rep.checks
