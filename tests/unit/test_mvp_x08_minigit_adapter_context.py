"""
tests/unit/test_mvp_x08_minigit_adapter_context.py — MINIGIT-MVP-ADAPTER-CONTEXT-PATCH-001.

New assertions for the adapter-context patch (PATCH-PROPOSAL §§1–3):

- §1: MiniGitAdapter(authority_context=...) threads ledger / mandatory /
  SENTINEL / correlation context into the authority it constructs;
  payload keys can never strip that context.
- §2: the governed seam (execute_git_operation) derives a stable
  admission-bound correlation, configures the mission ledger as mandatory
  for governed mutations, and FAILS CLOSED — adapter never executes, no
  commit — when that ledger cannot be configured.
- §3: verify_provenance_integrity with a configured receipt source
  (ledger) recomputes the execution binding: the audit's §5 fabrication
  probe (real-but-unrelated commit + dummy authority hash) now FAILS,
  while the honest-path receipt verifies.
- Negatives re-run under context: protected-branch BLOCKED, stale-head
  BLOCKED, failed push FAILED — none of them signed.
"""
from __future__ import annotations

import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from mini_concierge.adapters.git_adapter import MiniGitAdapter
from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.cli.core.event_log import EventLog
from mini_concierge.cli.core.governance_telemetry import verify_chain
from mini_concierge.cli.core.minigit import MiniGitAuthority, MiniGitError
from mini_concierge.cli.core.minigit_ledger import MiniGitLedger
from mini_concierge.mvp.admission import AdmissionDecision, admit
from mini_concierge.mvp.grants import GrantLedger, issue_grant
from mini_concierge.mvp.idempotency import IdempotencyStore
from mini_concierge.mvp.minigit import (
    GitAccessDenied,
    GitOperationFailed,
    ProvenanceReceipt,
    execute_git_operation,
    git_scope,
    observe_git_state,
    verify_provenance_integrity,
)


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
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "work")
    _git(repo, "config", "user.email", "t@t.t")
    _git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_text("a\n")
    _git(repo, "add", "a.txt")
    _git(repo, "commit", "-m", "seed")
    return repo


class _CountingAdapter(MiniGitAdapter):
    def __init__(self, authority_context=None):
        super().__init__(authority_context)
        self.calls = 0

    def execute(self, capability_id, payload):
        self.calls += 1
        return super().execute(capability_id, payload)


def _setup(scratch_repo, tmp_path, capability="git.commit"):
    priv, pub = _keys()
    now = datetime.now(timezone.utc)
    scope = git_scope(str(scratch_repo))
    grant = issue_grant(
        principal="runner", capability=capability, scope=scope,
        not_before=(now - timedelta(minutes=5)).isoformat(),
        not_after=(now + timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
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
        "adapter": _CountingAdapter(),
        "idem": IdempotencyStore(tmp_path / "idem.json"),
        "events": EventLog(),
    }


def _admit(ctx, capability):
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


def _execute(ctx, capability, payload, **extra):
    return execute_git_operation(
        adapter=ctx["adapter"], capability_id=capability, payload=payload,
        admission=ctx["admission"], grant_ledger=ctx["ledger"],
        idempotency_store=ctx["idem"], event_log=ctx["events"],
        now=ctx["now"], grant_public_key_pem=ctx["pub"],
        admission_public_key_pem=ctx["pub"], signer_key_pem=ctx["priv"],
        **extra,
    )


def _ledger_events(path):
    events, torn = MiniGitLedger.read_all(path)
    assert torn == 0
    return events


# ---------------------------------------------------------------------------
# §1 — adapter threads constructor context; payload cannot strip it
# ---------------------------------------------------------------------------

def test_adapter_context_threads_into_authority(scratch_repo, tmp_path):
    ledger_path = tmp_path / "activity.jsonl"
    store = tmp_path / "sentinel"
    adapter = MiniGitAdapter(authority_context={
        "ledger_path": str(ledger_path),
        "ledger_mandatory": True,
        "sentinel_store": str(store),
        "slice_id": "slice-x",
        "correlation_id": "corr-fixed-1",
        "trace_id": "trace-fixed-1",
    })
    (scratch_repo / "b.txt").write_text("b\n")
    r1 = adapter.execute("git.stage", {"repo_path": str(scratch_repo), "paths": ["b.txt"]})
    assert r1["ok"] is True
    r2 = adapter.execute("git.commit", {"repo_path": str(scratch_repo), "message": "ctx"})
    assert r2["ok"] is True
    receipt = r2["authority_receipt"]
    assert receipt["state"] == "VERIFIED"
    assert receipt["ledger_persistence"] == "OK"
    assert receipt["correlation_id"] == "corr-fixed-1"
    assert receipt["trace_id"] == "trace-fixed-1"
    assert receipt["slice_id"] == "slice-x"
    events = _ledger_events(ledger_path)
    ops = [e["operation"] for e in events]
    assert "invocation_started" in ops and "invocation_completed" in ops
    assert any(e["operation"] == "commit" and e["state"] == "VERIFIED" for e in events)
    assert all(e["correlation_id"] == "corr-fixed-1" for e in events)
    chain = verify_chain(store)
    assert chain["ok"] is True
    assert chain["events_checked"] >= 1


def test_payload_cannot_strip_adapter_context(scratch_repo, tmp_path):
    ledger_path = tmp_path / "activity.jsonl"
    adapter = MiniGitAdapter(authority_context={
        "ledger_path": str(ledger_path),
        "ledger_mandatory": True,
        "correlation_id": "corr-keep",
    })
    (scratch_repo / "b.txt").write_text("b\n")
    adapter.execute("git.stage", {"repo_path": str(scratch_repo), "paths": ["b.txt"]})
    # Payload attempts to strip every context key: all must be ignored.
    r = adapter.execute("git.commit", {
        "repo_path": str(scratch_repo), "message": "strip-attempt",
        "ledger_path": None, "ledger_mandatory": False,
        "correlation_id": "evil", "trace_id": "evil",
        "sentinel_store": None, "slice_id": "evil",
    })
    assert r["ok"] is True
    assert r["authority_receipt"]["ledger_persistence"] == "OK"
    assert r["authority_receipt"]["correlation_id"] == "corr-keep"
    assert ledger_path.exists() and _ledger_events(ledger_path)


def test_adapter_rejects_unknown_context_keys():
    with pytest.raises(ValueError):
        MiniGitAdapter(authority_context={"bogus_key": 1})


# ---------------------------------------------------------------------------
# §2 — governed seam: ledgered, admission-correlated, fail-closed
# ---------------------------------------------------------------------------

def test_governed_commit_ledgered_with_admission_correlation(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path)
    ledger_path = tmp_path / "activity.jsonl"
    store = tmp_path / "sentinel"
    kw = dict(ledger_path=str(ledger_path), sentinel_store=str(store))
    stage_ctx = {**ctx, "admission": _admit(ctx, "git.stage")}
    (scratch_repo / "b.txt").write_text("b\n")
    _execute(stage_ctx, "git.stage",
             {"repo_path": str(scratch_repo), "paths": ["b.txt"]}, **kw)
    result, receipt = _execute(
        ctx, "git.commit",
        {"repo_path": str(scratch_repo), "message": "governed-ctx"}, **kw)
    assert result["ok"] is True
    auth = result["authority_receipt"]
    assert auth["ledger_persistence"] == "OK"
    # Correlation is the admission identity — stable and attributable.
    assert auth["correlation_id"] == ctx["admission"].admission_id
    events = _ledger_events(ledger_path)
    assert any(e["operation"] == "invocation_started" for e in events)
    assert any(
        e["operation"] == "commit" and e["state"] == "VERIFIED"
        and e["correlation_id"] == ctx["admission"].admission_id
        for e in events
    )
    chain = verify_chain(store)
    assert chain["ok"] is True and chain["events_checked"] >= 1
    # §3 honest path: provenance verifies WITH the execution binding.
    bound = verify_provenance_integrity(receipt, ctx["pub"], ledger_path=str(ledger_path))
    assert bound["ok"] is True, bound


def test_two_ops_one_admission_share_correlation(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path, capability="git.stage")
    ledger_path = tmp_path / "activity.jsonl"
    kw = dict(ledger_path=str(ledger_path))
    (scratch_repo / "b.txt").write_text("b\n")
    (scratch_repo / "c.txt").write_text("c\n")
    r1, _ = _execute(ctx, "git.stage",
                     {"repo_path": str(scratch_repo), "paths": ["b.txt"]}, **kw)
    r2, _ = _execute(ctx, "git.stage",
                     {"repo_path": str(scratch_repo), "paths": ["c.txt"]}, **kw)
    c1 = r1["authority_receipt"]["correlation_id"]
    c2 = r2["authority_receipt"]["correlation_id"]
    assert c1 == c2 == ctx["admission"].admission_id


def test_mandatory_ledger_unwritable_fails_closed_no_commit(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path)
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory")
    bad_ledger = blocker / "activity.jsonl"  # parent is a regular file
    head_before = _git(scratch_repo, "rev-parse", "HEAD").stdout.strip()
    stage_ctx = {**ctx, "admission": _admit(ctx, "git.stage")}
    (scratch_repo / "b.txt").write_text("b\n")
    with pytest.raises(GitAccessDenied):
        _execute(stage_ctx, "git.stage",
                 {"repo_path": str(scratch_repo), "paths": ["b.txt"]},
                 ledger_path=str(bad_ledger))
    with pytest.raises(GitAccessDenied):
        _execute(ctx, "git.commit",
                 {"repo_path": str(scratch_repo), "message": "never"},
                 ledger_path=str(bad_ledger))
    assert ctx["adapter"].calls == 0  # adapter never executed
    assert _git(scratch_repo, "rev-parse", "HEAD").stdout.strip() == head_before


def test_adapter_mandatory_ledger_failure_no_commit(scratch_repo, tmp_path):
    # Direct adapter, mandatory ledger at an unwritable path: the
    # authority's fail-closed persistence turns the commit into a failure
    # result — never a silent unledgered success, never a commit.
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory")
    adapter = MiniGitAdapter(authority_context={
        "ledger_path": str(blocker / "activity.jsonl"),
        "ledger_mandatory": True,
    })
    (scratch_repo / "b.txt").write_text("b\n")
    adapter.execute("git.stage", {"repo_path": str(scratch_repo), "paths": ["b.txt"]})
    head_before = _git(scratch_repo, "rev-parse", "HEAD").stdout.strip()
    r = adapter.execute("git.commit", {"repo_path": str(scratch_repo), "message": "never"})
    assert r["ok"] is False
    assert r["authority_receipt"]["ledger_persistence"] == "FAILED"
    assert _git(scratch_repo, "rev-parse", "HEAD").stdout.strip() == head_before


# ---------------------------------------------------------------------------
# Negatives re-run under context: BLOCKED / FAILED, never signed
# ---------------------------------------------------------------------------

def test_negative_protected_branch_blocked_unsigned(scratch_repo, tmp_path):
    _git(scratch_repo, "checkout", "-b", "main")
    ctx = _setup(scratch_repo, tmp_path)
    kw = dict(ledger_path=str(tmp_path / "activity.jsonl"))
    stage_ctx = {**ctx, "admission": _admit(ctx, "git.stage")}
    (scratch_repo / "p.txt").write_text("p\n")
    _execute(stage_ctx, "git.stage",
             {"repo_path": str(scratch_repo), "paths": ["p.txt"]}, **kw)
    with pytest.raises(GitOperationFailed) as exc:
        _execute(ctx, "git.commit",
                 {"repo_path": str(scratch_repo), "message": "nope"}, **kw)
    receipt = exc.value.authority_receipt
    assert receipt["state"] == "BLOCKED"
    assert "signature" not in receipt  # authority receipts are never signed


def test_negative_stale_head_blocked_unsigned(scratch_repo, tmp_path):
    ledger_path = tmp_path / "activity.jsonl"
    adapter = MiniGitAdapter(authority_context={
        "ledger_path": str(ledger_path), "ledger_mandatory": True,
        "correlation_id": "corr-neg",
    })
    mg = adapter._authority({"repo_path": str(scratch_repo)})
    assert isinstance(mg, MiniGitAuthority)
    (scratch_repo / "b.txt").write_text("b\n")
    with pytest.raises(MiniGitError) as exc:
        mg.stage(["b.txt"], expected_head="0" * 40)
    receipt = exc.value.receipt
    assert receipt["state"] == "BLOCKED"
    assert receipt["ledger_persistence"] == "OK"  # blocked attempt is durable
    assert "signature" not in receipt


def test_negative_failed_push_failed_unsigned(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path, capability="git.push")
    kw = dict(ledger_path=str(tmp_path / "activity.jsonl"))
    with pytest.raises(GitOperationFailed) as exc:
        _execute(ctx, "git.push",
                 {"repo_path": str(scratch_repo), "remote": "no-such-remote"}, **kw)
    receipt = exc.value.authority_receipt
    assert receipt["state"] == "FAILED"
    assert "signature" not in receipt


# ---------------------------------------------------------------------------
# §3 — provenance binding: fabrication fails, honest path verifies
# ---------------------------------------------------------------------------

def test_provenance_fabrication_fails_with_ledger(scratch_repo, tmp_path):
    ctx = _setup(scratch_repo, tmp_path)
    ledger_path = tmp_path / "activity.jsonl"
    kw = dict(ledger_path=str(ledger_path))
    stage_ctx = {**ctx, "admission": _admit(ctx, "git.stage")}
    (scratch_repo / "b.txt").write_text("b\n")
    _execute(stage_ctx, "git.stage",
             {"repo_path": str(scratch_repo), "paths": ["b.txt"]}, **kw)
    _result, receipt = _execute(
        ctx, "git.commit",
        {"repo_path": str(scratch_repo), "message": "honest"}, **kw)
    # Honest path verifies with the binding enforced.
    assert verify_provenance_integrity(
        receipt, ctx["pub"], ledger_path=str(ledger_path))["ok"] is True
    # The audit §5 fabrication probe: seed commit (real, unrelated to the
    # operation) + dummy authority hash, validly signed by the same key.
    seed = _git(scratch_repo, "rev-list", "--max-parents=0", "HEAD").stdout.strip()
    forged = ProvenanceReceipt(
        operation="git.commit",
        repo=str(scratch_repo),
        requested_path=str(scratch_repo),
        commit_sha=seed,
        authority_receipt_hash="a" * 64,
        authority_state="VERIFIED",
        admission_id="fake-admission",
        grant_id="fake-grant",
    ).sign(ctx["priv"]).to_dict()
    bound = verify_provenance_integrity(forged, ctx["pub"], ledger_path=str(ledger_path))
    assert bound["ok"] is False
    assert "no authority-emitted receipt" in bound["detail"]
    # FP21 A-T3 (R2 applied at the FP21 migration step): the patch-era
    # residual — a no-source call passing on signature + existence
    # alone — is superseded by R2's fail-closed corollary. With NO
    # receipt source configured the provenance claim FAILS
    # (NOT ESTABLISHED), for fabricated and honest receipts alike.
    assert verify_provenance_integrity(forged, ctx["pub"])["ok"] is False


# ---------------------------------------------------------------------------
# §2 observe path: context passes through; absence stays honest
# ---------------------------------------------------------------------------

def test_observe_with_and_without_context(scratch_repo, tmp_path):
    ledger_path = tmp_path / "activity.jsonl"
    receipt = observe_git_state(
        str(scratch_repo),
        authority_context={"ledger_path": str(ledger_path),
                           "correlation_id": "corr-obs"},
    )
    assert receipt["state"] == "OBSERVED"
    assert receipt["ledger_persistence"] == "OK"
    assert receipt["correlation_id"] == "corr-obs"
    plain = observe_git_state(str(scratch_repo))
    assert plain["state"] == "OBSERVED"
    assert plain["ledger_persistence"] == "DISABLED"


# ---------------------------------------------------------------------------
# FP21 A-T2 — R1/R2 ruled-semantics negatives (added at the FP21
# migration step; the patch-era suite above is byte-identical except the
# A-T3 tail amendment in test_provenance_fabrication_fails_with_ledger)
# ---------------------------------------------------------------------------

def test_r1_absent_ledger_governed_call_fails_closed(scratch_repo, tmp_path):
    # R1 (A-T2(i)): a governed call with NO ledger configured anywhere —
    # no seam kwarg, and a plain adapter whose constructor context is
    # unset — fails closed at the seam: GitAccessDenied, the adapter
    # never executes, HEAD unchanged. No unledgered governed execution.
    ctx = _setup(scratch_repo, tmp_path)
    head_before = _git(scratch_repo, "rev-parse", "HEAD").stdout.strip()
    (scratch_repo / "b.txt").write_text("b\n")
    with pytest.raises(GitAccessDenied):
        _execute(ctx, "git.commit",
                 {"repo_path": str(scratch_repo), "message": "unledgered"})
    assert ctx["adapter"].calls == 0
    assert _git(scratch_repo, "rev-parse", "HEAD").stdout.strip() == head_before


def test_r2_no_source_provenance_fails(scratch_repo, tmp_path):
    # R2 (A-T2(ii)): even an HONEST governed receipt cannot verify
    # provenance with NO receipt source configured — NOT ESTABLISHED,
    # never ok. With the source configured it verifies (control).
    ctx = _setup(scratch_repo, tmp_path)
    ledger_path = tmp_path / "activity.jsonl"
    kw = dict(ledger_path=str(ledger_path))
    stage_ctx = {**ctx, "admission": _admit(ctx, "git.stage")}
    (scratch_repo / "b.txt").write_text("b\n")
    _execute(stage_ctx, "git.stage",
             {"repo_path": str(scratch_repo), "paths": ["b.txt"]}, **kw)
    _result, receipt = _execute(
        ctx, "git.commit",
        {"repo_path": str(scratch_repo), "message": "honest"}, **kw)
    nosrc = verify_provenance_integrity(receipt, ctx["pub"])
    assert nosrc["ok"] is False
    assert "NOT ESTABLISHED" in nosrc["detail"]
    assert verify_provenance_integrity(
        receipt, ctx["pub"], ledger_path=str(ledger_path))["ok"] is True


def test_qa_eighth_check_binds_and_fabrication_fails(scratch_repo, tmp_path):
    # Q-A form (a) BIND (A-T2(iii)): verify_evidence's eighth check
    # verifies the honest receipt when the receipt source is threaded
    # through (git_ledger_path), FAILS the audit §5 fabrication probe
    # through the same check, and FAILS the honest receipt when no
    # source is threaded (the check fails closed, never existence-only).
    from mini_concierge.mvp.miniqueue import (
        AuthorizationRecord,
        MiniQueue,
        QueueEntry,
    )
    from mini_concierge.mvp.verify import verify_evidence

    ctx = _setup(scratch_repo, tmp_path)
    ledger_path = tmp_path / "activity.jsonl"
    kw = dict(ledger_path=str(ledger_path))
    stage_ctx = {**ctx, "admission": _admit(ctx, "git.stage")}
    (scratch_repo / "b.txt").write_text("b\n")
    _execute(stage_ctx, "git.stage",
             {"repo_path": str(scratch_repo), "paths": ["b.txt"]}, **kw)
    _result, receipt = _execute(
        ctx, "git.commit",
        {"repo_path": str(scratch_repo), "message": "qa"}, **kw)
    q = MiniQueue(tmp_path / "q")
    entry = QueueEntry(mission_id="M-1", slice_id="s1", title="g",
                       scope_bounded=git_scope(str(scratch_repo)),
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

    def _rep(receipts, **extra):
        return verify_evidence(
            run_id="RUN-1", mission_id="M-1",
            outcome={"ok": True, "detail": "git"},
            grant_id=ctx["grant"].grant_id, admission=ctx["admission"],
            queue=q, event_log=ctx["events"], grant_ledger=ctx["ledger"],
            grant_public_key_pem=ctx["pub"],
            admission_public_key_pem=ctx["pub"],
            signer_key_pem=ctx["priv"], git_receipts=receipts, **extra,
        )

    bound = _rep([receipt], git_ledger_path=str(ledger_path))
    assert bound.checks["provenance_integrity"]["ok"] is True
    assert bound.all_ok is True
    # The audit §5 fabrication probe through the eighth check: seed
    # commit (real, unrelated) + dummy authority hash, validly signed.
    seed = _git(scratch_repo, "rev-list", "--max-parents=0", "HEAD").stdout.strip()
    forged = ProvenanceReceipt(
        operation="git.commit",
        repo=str(scratch_repo),
        requested_path=str(scratch_repo),
        commit_sha=seed,
        authority_receipt_hash="a" * 64,
        authority_state="VERIFIED",
        admission_id="fake-admission",
        grant_id="fake-grant",
    ).sign(ctx["priv"]).to_dict()
    fab = _rep([forged], git_ledger_path=str(ledger_path))
    assert fab.checks["provenance_integrity"]["ok"] is False
    assert fab.all_ok is False
    # Honest receipt, NO source threaded: the check fails closed.
    unbound = _rep([receipt])
    assert unbound.checks["provenance_integrity"]["ok"] is False
