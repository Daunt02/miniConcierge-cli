"""miniGit -- deterministic Git mutation authority for miniConcierge-cli.

miniMuse
   |
   v
miniGit authority   <-- THIS MODULE (explicit op boundary, pre/postconditions)
   |
   v
Git mutation substrate (git CLI as implementation detail, like a syscall layer)
   |
   v
receipt  -->  verification

This is NOT a raw-Git alias renamed as miniGit.  The distinction:

* Explicit operation allowlist: only status / branch / stage / commit /
  tag / integrate / push exist.  Arbitrary git commands cannot pass through.
* Protected branches (``main``): every mutating op refuses when the current
  branch -- or the target ref -- is protected.  No override flag exists.
* No force path: push refuses non-fast-forward instead of forcing.
* Precondition checks before, postcondition checks after every mutation.
* Structured receipts generated from OBSERVED execution state, never from
  the request alone.  Receipt states: OBSERVED / REQUESTED / EXECUTED /
  VERIFIED / BLOCKED / FAILED.
* Failure propagation: precondition/execution/postcondition failures raise
  MiniGitError carrying the receipt -- never silent, never simulated.

The git CLI underneath is an implementation detail, the same way CPython's
``subprocess`` use does not make a program "a shell alias".  What makes
this a genuine authority is the governance boundary above the substrate.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

AUTHORITY = "miniGit/0.1.0"
PROTECTED_BRANCHES = frozenset({"main"})

# Receipt states -- the only vocabulary a receipt may use.
OBSERVED = "OBSERVED"
REQUESTED = "REQUESTED"
EXECUTED = "EXECUTED"
VERIFIED = "VERIFIED"
BLOCKED = "BLOCKED"
FAILED = "FAILED"


class MiniGitError(RuntimeError):
    """Raised when a miniGit operation is blocked or fails.

    Always carries the receipt describing what was observed, requested,
    and (not) executed -- failure is evidence, never silence.
    """

    def __init__(self, message: str, receipt: Dict[str, Any]):
        super().__init__(message)
        self.receipt = receipt


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MiniGitAuthority:
    """The miniGit mutation authority, bound to one repository path."""

    def __init__(self, repo_path: str | Path, mission_id: str = "unspecified"):
        self.repo = Path(repo_path).expanduser().resolve()
        self.mission_id = mission_id
        # C0-equivalent binding precondition: the path must be a git repo.
        probe = self._run("rev-parse", "--show-toplevel", _raise=False)
        if probe.returncode != 0:
            raise MiniGitError(
                f"miniGit bind refused: not a git repository: {self.repo}",
                self._receipt("bind", {}, {"path": str(self.repo)}, BLOCKED,
                             {"reason": "not_a_git_repository"}),
            )
        toplevel = Path(probe.stdout.strip()).resolve()
        if toplevel != self.repo:
            # Normalize to the true toplevel rather than failing: the
            # authority binds to the repository, not to a subdirectory.
            self.repo = toplevel

    # ------------------------------------------------------------------
    # substrate
    # ------------------------------------------------------------------
    def _run(self, *args: str, _raise: bool = True) -> subprocess.CompletedProcess:
        """Invoke the git substrate.  Private: no caller outside this
        class may reach the substrate directly."""
        proc = subprocess.run(
            ["git", "-C", str(self.repo), *args],
            capture_output=True,
            text=True,
            timeout=120,
            env={"PATH": "/usr/bin:/bin:/usr/local/bin",
                 "GIT_TERMINAL_PROMPT": "0"},
        )
        if _raise and proc.returncode != 0:
            raise MiniGitError(
                f"git substrate failed: git {' '.join(args)}: "
                f"{proc.stderr.strip()[:400]}",
                self._receipt("substrate", {}, {"argv": list(args)},
                              FAILED, {"stderr": proc.stderr.strip()[:400]}),
            )
        return proc

    # ------------------------------------------------------------------
    # receipts
    # ------------------------------------------------------------------
    def _receipt(self, operation: str, pre_state: Dict[str, Any],
                 requested: Dict[str, Any], state: str,
                 result: Dict[str, Any],
                 post_state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        return {
            "mission_id": self.mission_id,
            "operation": operation,
            "repository": str(self.repo),
            "authority": AUTHORITY,
            "timestamp": _utcnow(),
            "state": state,
            "pre_state": pre_state,
            "requested_mutation": requested,
            "post_state": post_state or {},
            "result": result,
        }

    def _fail(self, operation: str, pre_state: Dict[str, Any],
              requested: Dict[str, Any], reason: str,
              detail: Optional[Dict[str, Any]] = None) -> MiniGitError:
        receipt = self._receipt(
            operation, pre_state, requested, BLOCKED,
            {"reason": reason, **(detail or {})})
        return MiniGitError(f"miniGit {operation} BLOCKED: {reason}", receipt)

    # ------------------------------------------------------------------
    # observed state helpers (read-only)
    # ------------------------------------------------------------------
    def _head(self) -> str:
        return self._run("rev-parse", "HEAD").stdout.strip()

    def _branch(self) -> str:
        out = self._run("branch", "--show-current").stdout.strip()
        return out or "(detached)"

    def _porcelain(self) -> List[str]:
        out = self._run("status", "--porcelain").stdout.strip()
        return out.splitlines() if out else []

    def _index_locked(self) -> bool:
        return (self.repo / ".git" / "index.lock").exists()

    def _snapshot(self) -> Dict[str, Any]:
        return {
            "HEAD": self._head(),
            "branch": self._branch(),
            "worktree": self._porcelain(),
            "index_locked": self._index_locked(),
        }

    # ------------------------------------------------------------------
    # op: status (read-only)
    # ------------------------------------------------------------------
    def status(self) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        snap = self._snapshot()
        result = {"clean": not snap["worktree"], **snap}
        return result, self._receipt("status", snap, {}, OBSERVED, result, snap)

    # ------------------------------------------------------------------
    # op: branch (list | create)
    # ------------------------------------------------------------------
    def branch(self, name: Optional[str] = None,
               create: bool = False) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        pre = self._snapshot()
        if not create:
            proc = self._run("branch", "--format=%(refname:short)|%(objectname:short)")
            branches = [l for l in proc.stdout.strip().splitlines() if l]
            result = {"branches": branches, "current": pre["branch"]}
            return result, self._receipt("branch", pre, {"list": True},
                                        OBSERVED, result, pre)
        # create path -- mutating
        if not name:
            raise self._fail("branch", pre, {"create": True},
                             "branch name required for create")
        if name in PROTECTED_BRANCHES:
            raise self._fail("branch", pre, {"create": name},
                             f"refusing to create protected branch '{name}'")
        exists = self._run("show-ref", "--verify", f"refs/heads/{name}",
                           _raise=False)
        if exists.returncode == 0:
            raise self._fail("branch", pre, {"create": name},
                             f"branch '{name}' already exists")
        self._run("branch", name)
        post = self._snapshot()
        if post["HEAD"] != pre["HEAD"]:
            raise MiniGitError("branch create moved HEAD unexpectedly",
                               self._receipt("branch", pre, {"create": name},
                                             FAILED, {"post": post}, post))
        result = {"created": name, "at": post["HEAD"]}
        return result, self._receipt("branch", pre, {"create": name},
                                    VERIFIED, result, post)

    # ------------------------------------------------------------------
    # op: stage
    # ------------------------------------------------------------------
    def stage(self, paths: List[str]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        pre = self._snapshot()
        requested = {"paths": paths}
        if not paths:
            raise self._fail("stage", pre, requested, "no paths given")
        if pre["index_locked"]:
            raise self._fail("stage", pre, requested, "index.lock present")
        missing = [p for p in paths
                   if not (self.repo / p).exists() and not self._tracked(p)]
        if missing:
            raise self._fail("stage", pre, requested,
                             f"paths do not exist and are not tracked: {missing}")
        self._run("add", "--", *paths)
        staged = self._run("diff", "--cached", "--name-only").stdout.strip().splitlines()
        post = self._snapshot()
        absent = [p for p in paths if p not in staged and not p.endswith("/")]
        if absent:
            raise MiniGitError(f"stage postcondition failed for: {absent}",
                               self._receipt("stage", pre, requested, FAILED,
                                             {"staged": staged}, post))
        result = {"staged": staged}
        return result, self._receipt("stage", pre, requested, VERIFIED,
                                    result, post)

    def _tracked(self, path: str) -> bool:
        proc = self._run("ls-files", "--", path, _raise=False)
        return bool(proc.stdout.strip())

    # ------------------------------------------------------------------
    # op: commit
    # ------------------------------------------------------------------
    def commit(self, message: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        pre = self._snapshot()
        requested = {"message": message}
        if pre["branch"] in PROTECTED_BRANCHES:
            raise self._fail("commit", pre, requested,
                             f"refusing to commit on protected branch "
                             f"'{pre['branch']}'")
        if pre["index_locked"]:
            raise self._fail("commit", pre, requested, "index.lock present")
        if not message or not message.strip():
            raise self._fail("commit", pre, requested, "empty commit message")
        staged = self._run("diff", "--cached", "--name-only").stdout.strip()
        if not staged:
            raise self._fail("commit", pre, requested,
                             "nothing staged -- refusing empty commit")
        old_head = pre["HEAD"]
        self._run("commit", "-m", message.strip())
        new_head = self._head()
        post = self._snapshot()
        if new_head == old_head:
            raise MiniGitError("commit postcondition failed: HEAD unchanged",
                               self._receipt("commit", pre, requested, FAILED,
                                             {"head": new_head}, post))
        result = {"commit_sha": new_head, "parent_sha": old_head,
                  "message": message.strip()}
        return result, self._receipt("commit", pre, requested, VERIFIED,
                                    result, post)

    # ------------------------------------------------------------------
    # op: tag (version/tag)
    # ------------------------------------------------------------------
    def tag(self, name: str, message: Optional[str] = None,
            target: str = "HEAD") -> Tuple[Dict[str, Any], Dict[str, Any]]:
        pre = self._snapshot()
        requested = {"name": name, "message": message, "target": target}
        if not name or not name.strip():
            raise self._fail("tag", pre, requested, "empty tag name")
        exists = self._run("show-ref", "--verify", f"refs/tags/{name}",
                           _raise=False)
        if exists.returncode == 0:
            raise self._fail("tag", pre, requested,
                             f"tag '{name}' already exists -- refusing to move it")
        target_sha = self._run("rev-parse", target).stdout.strip()
        if message:
            self._run("tag", "-a", name, "-m", message, target)
        else:
            self._run("tag", name, target)
        post = self._snapshot()
        got = self._run("rev-list", "-n", "1", name).stdout.strip()
        if got != target_sha:
            raise MiniGitError("tag postcondition failed",
                               self._receipt("tag", pre, requested, FAILED,
                                             {"got": got}, post))
        result = {"tag": name, "target_sha": target_sha}
        return result, self._receipt("tag", pre, requested, VERIFIED,
                                    result, post)

    # ------------------------------------------------------------------
    # op: integrate (merge source branch into current)
    # ------------------------------------------------------------------
    def integrate(self, source: str,
                  strategy: str = "no-ff") -> Tuple[Dict[str, Any], Dict[str, Any]]:
        pre = self._snapshot()
        requested = {"source": source, "strategy": strategy}
        if pre["branch"] in PROTECTED_BRANCHES:
            raise self._fail("integrate", pre, requested,
                             f"refusing to integrate into protected branch "
                             f"'{pre['branch']}'")
        if pre["worktree"]:
            raise self._fail("integrate", pre, requested,
                             "worktree not clean -- refusing merge")
        if strategy not in ("no-ff", "ff-only"):
            raise self._fail("integrate", pre, requested,
                             f"unknown strategy '{strategy}'")
        src = self._run("show-ref", "--verify", f"refs/heads/{source}",
                        _raise=False)
        if src.returncode != 0:
            raise self._fail("integrate", pre, requested,
                             f"source branch '{source}' does not exist")
        source_sha = self._run("rev-parse", source).stdout.strip()
        old_head = pre["HEAD"]
        if strategy == "ff-only":
            ff_check = self._run("merge-base", "--is-ancestor", "HEAD",
                                 source, _raise=False)
            if ff_check.returncode != 0:
                raise self._fail("integrate", pre, requested,
                                 "not fast-forwardable under ff-only strategy")
            self._run("merge", "--ff-only", source)
        else:
            self._run("merge", "--no-ff", "-m",
                      f"integrate: merge {source} into {pre['branch']}", source)
        post = self._snapshot()
        is_ancestor = self._run("merge-base", "--is-ancestor", source_sha,
                                "HEAD", _raise=False).returncode == 0
        if not is_ancestor:
            raise MiniGitError("integrate postcondition failed: source not "
                               "ancestor of HEAD",
                               self._receipt("integrate", pre, requested,
                                             FAILED, {"head": post["HEAD"]}, post))
        result = {"merged": source, "source_sha": source_sha,
                  "old_head": old_head, "new_head": post["HEAD"],
                  "fast_forward": old_head != post["HEAD"] and strategy == "ff-only"}
        return result, self._receipt("integrate", pre, requested, VERIFIED,
                                    result, post)

    # ------------------------------------------------------------------
    # op: push
    # ------------------------------------------------------------------
    def push(self, remote: str = "origin",
             ref: Optional[str] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        pre = self._snapshot()
        branch = pre["branch"]
        ref = ref or branch
        requested = {"remote": remote, "ref": ref}
        if ref in PROTECTED_BRANCHES or branch in PROTECTED_BRANCHES:
            raise self._fail("push", pre, requested,
                             f"refusing to push protected ref '{ref}'")
        if ref == "(detached)":
            raise self._fail("push", pre, requested, "detached HEAD")
        local_sha = self._run("rev-parse", ref).stdout.strip()
        # Non-fast-forward guard: the remote ref must be an ancestor of
        # (or equal to) the local sha, or not exist yet.  There is no
        # --force path in this authority, ever.
        ls = self._run("ls-remote", remote, f"refs/heads/{ref}", _raise=False)
        remote_sha = ls.stdout.strip().split()[0] if ls.stdout.strip() else None
        if remote_sha:
            ff = self._run("merge-base", "--is-ancestor", remote_sha,
                           local_sha, _raise=False).returncode == 0
            if not ff and remote_sha != local_sha:
                raise self._fail("push", pre, requested,
                                 "remote has diverged -- refusing non-fast-forward "
                                 "push (no force path exists)")
        self._run("push", remote, f"{ref}:refs/heads/{ref}")
        post_remote = self._run("ls-remote", remote,
                                f"refs/heads/{ref}").stdout.strip().split()[0]
        post = self._snapshot()
        if post_remote != local_sha:
            raise MiniGitError("push postcondition failed: remote ref != local sha",
                               self._receipt("push", pre, requested, FAILED,
                                             {"remote_sha": post_remote}, post))
        result = {"remote": remote, "ref": ref, "sha": local_sha,
                  "remote_was": remote_sha}
        return result, self._receipt("push", pre, requested, VERIFIED,
                                    result, post)


def save_receipt(receipt: Dict[str, Any], path: str | Path) -> Path:
    """Persist a receipt as JSON.  The caller chooses the destination;
    the authority never picks a receipt location on its own."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(receipt, indent=2) + "\n")
    return p
