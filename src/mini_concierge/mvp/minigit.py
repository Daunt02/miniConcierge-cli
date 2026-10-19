"""Governed git operations (Expansion X08 / miniGit).

miniGit's MVP role is provenance — binding receipts to commits. This module
puts the rebased miniGit mutation authority behind the proven contracts:

- Canonical scope form: ``git:<resolved-repo-path>`` (exact-match with
  `admit()`'s scope semantics). A grant for repo A cannot operate on repo B.
- `bind_git_operation()`: binds (admission, capability, payload-repo) — the
  access-control check. Deliberately does NOT check the admission decision
  (X05 D-X05-3 / X06 D-X06-4 / X07 precedent): denial is enforced at the
  invoke seam as `UnadmittedInvocation` carrying the signed DENY, so denial
  evidence is never shadowed by a binding error.
- `ProvenanceReceipt`: the MVP's Ed25519-signed attestation binding
  (operation, repo, commit SHA, authority-receipt hash). Distinct from the
  authority's own receipts, which are structured, unsigned, observed-state
  evidence.
- Read-only operations (`git.status`, `git.branch.list`) are NOT
  admission-gated: `observe_git_state()` returns the authority's OBSERVED
  receipt unsigned — nothing was authorized, nothing is attested. Saying so
  explicitly (slice authorization allows this).
- `execute_git_operation()`: bind → idempotency → `invoke_admitted`
  (admission re-checked at invoke, C5b) → signed receipt → ledgered effect
  (event log, TOOL_RESULT). Authority failure (BLOCKED/FAILED with its
  observed receipt) surfaces as `GitOperationFailed` carrying the receipt —
  failure is evidence, never silence.
- `verify_provenance_integrity()`: recompute from the live repo — the
  receipt's commit SHA must exist (`git cat-file -e`) and the Ed25519
  signature must verify. Binds the receipt to a REAL commit, never a claim
  about a commit that doesn't exist.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

from mini_concierge.cli.core import crypto as _crypto
from mini_concierge.cli.core.event_log import EventLog
from mini_concierge.cli.core.minigit import MiniGitAuthority, MiniGitError

from .admission import AdmissionRecord
from .grants import GrantLedger, _env_keys
from .idempotency import IdempotencyStore, duplicate_rejection_receipt
from .invoke import invoke_admitted

GIT_SCOPE_PREFIX = "git:"
GIT_ISSUER = "miniConcierge-minigit"

# Capabilities the governed path admits through the seam (mutating only).
# Read-only capabilities (git.status, git.branch.list) are observe-only.
MUTATING_CAPABILITIES = (
    "git.branch.create",
    "git.stage",
    "git.commit",
    "git.tag",
    "git.integrate",
    "git.push",
)
READ_ONLY_CAPABILITIES = ("git.status", "git.branch.list")


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def resolve_repo(repo_path: str) -> str:
    """Resolve a payload repo path to its canonical absolute form."""
    if not isinstance(repo_path, str) or not repo_path:
        raise ValueError("repo_path must be a non-empty string")
    return str(Path(repo_path).expanduser().resolve())


def git_scope(repo_path: str) -> str:
    """Canonical scope string for a repository: ``git:<resolved-path>``."""
    resolved = resolve_repo(repo_path)
    if ":" in resolved:
        raise ValueError("resolved repo path must not contain ':' (scope form is git:<path>)")
    return f"{GIT_SCOPE_PREFIX}{resolved}"


class GitAccessDenied(Exception):
    """Base for git binding failures."""


class GitCapabilityMismatch(GitAccessDenied):
    """Invoked capability != admitted capability."""


class GitScopeMismatch(GitAccessDenied):
    """Payload repo != admitted scope."""


class GitOperationFailed(Exception):
    """A governed git operation failed at the authority.

    Carries the authority's observed receipt — failure is evidence.
    """

    def __init__(self, message: str, authority_receipt: dict[str, Any]):
        super().__init__(message)
        self.authority_receipt = authority_receipt


def bind_git_operation(
    admission: AdmissionRecord,
    capability_id: str,
    payload: dict[str, Any],
) -> str:
    """Bind an admitted git operation to its actual repository target.

    Returns the bound resolved repo path. Raises `GitAccessDenied` (with
    the specific subclass) on ANY mismatch — the caller must not execute.
    Read-only capabilities are rejected here: they are observe-only and
    must not pass the admission seam (use `observe_git_state()`).
    """
    if capability_id in READ_ONLY_CAPABILITIES:
        raise GitAccessDenied(
            f"capability {capability_id!r} is read-only: observe-only, "
            "not admission-gated (use observe_git_state())"
        )
    if capability_id not in MUTATING_CAPABILITIES:
        raise GitAccessDenied(f"unknown git capability {capability_id!r}")
    repo_path = payload.get("repo_path")
    resolved = resolve_repo(repo_path) if isinstance(repo_path, str) else ""
    if not resolved:
        raise GitAccessDenied("git operation payload missing non-empty 'repo_path'")
    if admission.capability != capability_id:
        raise GitCapabilityMismatch(
            f"capability mismatch: invoked {capability_id!r}, admitted {admission.capability!r}"
        )
    expected = git_scope(resolved)
    if admission.scope != expected:
        raise GitScopeMismatch(
            f"scope mismatch: payload targets repo {resolved!r} "
            f"(scope {expected!r}), admitted scope {admission.scope!r}"
        )
    return resolved


def observe_git_state(repo_path: str, capability_id: str = "git.status") -> dict[str, Any]:
    """Read-only git observation — explicitly NOT admission-gated.

    Returns the authority's OBSERVED receipt unsigned: nothing was
    authorized, nothing is attested. Only read-only capabilities allowed.
    """
    if capability_id not in READ_ONLY_CAPABILITIES:
        raise GitAccessDenied(
            f"capability {capability_id!r} is mutating: use execute_git_operation()"
        )
    resolved = resolve_repo(repo_path)
    try:
        mg = MiniGitAuthority(resolved)
    except MiniGitError as exc:
        raise GitOperationFailed(f"git observation failed: {exc}", exc.receipt) from exc
    try:
        if capability_id == "git.status":
            _result, receipt = mg.status()
        else:
            _result, receipt = mg.branch()
    except MiniGitError as exc:
        raise GitOperationFailed(f"git observation failed: {exc}", exc.receipt) from exc
    return receipt


@dataclass
class ProvenanceReceipt:
    """Signed attestation binding a governed git operation to a commit.

    This is the MVP's governed receipt (Ed25519-signed), distinct from the
    authority's own receipts (structured, unsigned, observed-state
    evidence). It attests that the operation REALLY executed through the
    governed path: `commit_sha` is the post-operation HEAD observed from
    the live repository, and `authority_receipt_hash` pins the authority's
    observed receipt.
    """

    receipt_id: str = field(default_factory=lambda: f"GIT-{uuid4().hex[:12]}")
    type: str = "git-operation"
    operation: str = ""
    repo: str = ""
    requested_path: str = ""
    commit_sha: str = ""
    parent_sha: str = ""
    authority_receipt_hash: str = ""
    authority_state: str = ""
    admission_id: str = ""
    grant_id: str = ""
    extra: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=_utcnow)
    signature: str = ""

    def to_dict(self, *, include_signature: bool = True) -> dict[str, Any]:
        d = {
            "receipt_id": self.receipt_id,
            "type": self.type,
            "operation": self.operation,
            "repo": self.repo,
            "requested_path": self.requested_path,
            "commit_sha": self.commit_sha,
            "parent_sha": self.parent_sha,
            "authority_receipt_hash": self.authority_receipt_hash,
            "authority_state": self.authority_state,
            "admission_id": self.admission_id,
            "grant_id": self.grant_id,
            "extra": self.extra,
            "timestamp": self.timestamp,
        }
        if include_signature:
            d["signature"] = self.signature
        return d

    def sign(self, signer_key_pem: Optional[str] = None) -> "ProvenanceReceipt":
        with _env_keys(signer_key_pem, None):
            self.signature = _crypto.sign_payload(_canonical(self.to_dict(include_signature=False)))
        return self


def verify_git_receipt_signature(
    receipt: dict[str, Any], public_key_pem: Optional[str] = None
) -> bool:
    """Verify a provenance receipt's Ed25519 signature."""
    sig = receipt.get("signature")
    if not sig:
        return False
    d = dict(receipt)
    d.pop("signature", None)
    with _env_keys(None, public_key_pem):
        return _crypto.verify_payload(_canonical(d), sig)


def _commit_exists(repo: str, sha: str) -> bool:
    import subprocess

    proc = subprocess.run(
        ["git", "-C", repo, "cat-file", "-e", sha],
        capture_output=True,
        timeout=30,
        env={"PATH": "/usr/bin:/bin:/usr/local/bin", "GIT_TERMINAL_PROMPT": "0"},
    )
    return proc.returncode == 0


def verify_provenance_integrity(
    receipt: dict[str, Any],
    public_key_pem: Optional[str] = None,
) -> dict[str, Any]:
    """Recompute provenance integrity from the live repository.

    Checks: (1) Ed25519 signature verifies; (2) the receipt's commit SHA
    exists in the bound repo (`git cat-file -e`) — binding the receipt to
    a REAL commit, never a claim about a commit that doesn't exist;
    (3) the authority receipt hash is present and well-formed.
    """
    if not verify_git_receipt_signature(receipt, public_key_pem):
        return {"ok": False, "detail": "provenance receipt signature invalid"}
    repo = receipt.get("repo", "")
    sha = receipt.get("commit_sha", "")
    if not repo or not sha:
        return {"ok": False, "detail": "provenance receipt missing repo/commit_sha"}
    if not _commit_exists(repo, sha):
        return {"ok": False, "detail": f"commit {sha[:12]} not found in repo {repo}"}
    arh = receipt.get("authority_receipt_hash", "")
    if not isinstance(arh, str) or len(arh) != 64:
        return {"ok": False, "detail": "authority_receipt_hash malformed"}
    return {"ok": True, "detail": "provenance integrity verified"}


def record_git_effect(event_log: EventLog, receipt: dict[str, Any]) -> Any:
    """Ledger a governed git operation's effect in the mission event log.

    Uses the existing TOOL_RESULT event type (actor miniConcierge-minigit);
    no EventType enum change, no verified component touched. The receipt is
    carried in `extra` (retrievable) and its id in the hashed payload.
    """
    return event_log.append(
        "TOOL_RESULT",
        GIT_ISSUER,
        {"git_receipt_id": receipt["receipt_id"], "operation": receipt["operation"]},
        deterministic=True,
        extra={"git_receipt": receipt},
    )


def git_receipts_from_log(event_log: EventLog) -> list[dict[str, Any]]:
    """Recover git-operation receipts previously recorded in an event log."""
    return [
        e.extra["git_receipt"]
        for e in event_log.events
        if e.extra.get("git_receipt", {}).get("type") == "git-operation"
    ]


def derive_idempotency_key(capability_id: str, payload: dict[str, Any]) -> str:
    """Deterministic idempotency key for a git operation."""
    return _sha256_hex(_canonical({"capability": capability_id, "payload": payload}))


def execute_git_operation(
    *,
    adapter: Any,
    capability_id: str,
    payload: dict[str, Any],
    admission: AdmissionRecord,
    grant_ledger: GrantLedger,
    idempotency_store: IdempotencyStore,
    event_log: EventLog,
    now: Optional[datetime] = None,
    grant_public_key_pem: Optional[str] = None,
    admission_public_key_pem: Optional[str] = None,
    signer_key_pem: Optional[str] = None,
) -> tuple[Optional[dict[str, Any]], dict[str, Any]]:
    """The governed git-operation path.

    bind (access control) → idempotency → `invoke_admitted` (admission
    re-checked at invoke, C5b) → signed provenance receipt → ledgered
    effect. Returns (result, receipt). A duplicate delivery returns
    (None, signed duplicate-rejection receipt) with zero re-execution.
    Raises `GitAccessDenied` on binding mismatch and `UnadmittedInvocation`
    (carrying the signed DENY) when admission fails at invoke time — in
    both cases the adapter never executes. Authority failure (the op was
    admitted but the authority BLOCKED/FAILED it) raises
    `GitOperationFailed` carrying the authority's observed receipt.
    """
    resolved = bind_git_operation(admission, capability_id, payload)

    idem_key = derive_idempotency_key(capability_id, payload)
    if idempotency_store.seen(idem_key):
        return None, duplicate_rejection_receipt(idem_key, f"git:{capability_id}",
                                                 signer_key_pem=signer_key_pem)

    result = invoke_admitted(
        adapter,
        capability_id,
        payload,
        admission,
        grant_ledger,
        now=now,
        grant_public_key_pem=grant_public_key_pem,
        admission_public_key_pem=admission_public_key_pem,
        signer_key_pem=signer_key_pem,
    )

    idempotency_store.check_and_record(idem_key, f"git:{capability_id}")

    if not result.get("ok"):
        # Admitted and invoked, but the authority refused or failed:
        # surface its observed receipt as evidence, never silence.
        raise GitOperationFailed(
            f"git operation {capability_id} failed at the authority: {result.get('error')}",
            result.get("authority_receipt", {}),
        )

    inner = result.get("result", {})
    authority_receipt = result.get("authority_receipt", {})
    # The commit SHA this receipt binds to: post-operation HEAD. For ops
    # whose result carries it explicitly (commit/tag/integrate), prefer the
    # result; otherwise read the live HEAD.
    commit_sha = (
        inner.get("commit_sha")
        or inner.get("new_head")
        or inner.get("target_sha")
        or _live_head(resolved)
    )
    receipt = (
        ProvenanceReceipt(
            operation=capability_id,
            repo=resolved,
            requested_path=resolved,
            commit_sha=commit_sha,
            parent_sha=inner.get("parent_sha", "") or inner.get("old_head", ""),
            authority_receipt_hash=_sha256_hex(_canonical(authority_receipt)),
            authority_state=authority_receipt.get("state", ""),
            admission_id=admission.admission_id,
            grant_id=admission.grant_id,
            extra=_receipt_extra(capability_id, payload, inner),
        )
        .sign(signer_key_pem)
        .to_dict()
    )
    record_git_effect(event_log, receipt)
    return result, receipt


def _live_head(repo: str) -> str:
    import subprocess

    proc = subprocess.run(
        ["git", "-C", repo, "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        timeout=30,
        env={"PATH": "/usr/bin:/bin:/usr/local/bin", "GIT_TERMINAL_PROMPT": "0"},
    )
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _receipt_extra(
    capability_id: str, payload: dict[str, Any], inner: dict[str, Any]
) -> dict[str, Any]:
    """Auditable op parameters (remote/ref for push, etc.). Never secrets."""
    extra: dict[str, Any] = {}
    if capability_id == "git.push":
        extra["remote"] = payload.get("remote", "origin")
        extra["ref"] = payload.get("ref", "")
        extra["remote_was"] = inner.get("remote_was")
    elif capability_id == "git.tag":
        extra["tag"] = inner.get("tag", "")
    elif capability_id == "git.integrate":
        extra["source"] = inner.get("merged", "")
        extra["fast_forward"] = inner.get("fast_forward", False)
    elif capability_id == "git.branch.create":
        extra["created"] = inner.get("created", "")
    return extra
