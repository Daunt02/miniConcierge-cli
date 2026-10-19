"""miniGit authority boundary tests.

Every test runs against a disposable scratch repository under tmp_path.
No test touches the real miniConcierge-cli worktree, its branches, or
any remote.  What is verified: the authority boundary itself --
preconditions refuse, postconditions hold, receipts describe reality,
and protected refs cannot be mutated through any op.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from mini_concierge.cli.core.minigit import (
    AUTHORITY,
    BLOCKED,
    FAILED,
    OBSERVED,
    VERIFIED,
    MiniGitAuthority,
    MiniGitError,
)

MISSION = "MUSE-MINIGIT-MVP-001-TEST"


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cwd), *args],
                          capture_output=True, text=True, timeout=60)


@pytest.fixture()
def scratch(tmp_path: Path) -> Path:
    repo = tmp_path / "scratch"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "minigit-test")
    _git(repo, "config", "user.email", "minigit-test@example.invalid")
    _git(repo, "branch", "-M", "scratch-main")
    (repo / "README.md").write_text("scratch\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


@pytest.fixture()
def mg(scratch: Path) -> MiniGitAuthority:
    return MiniGitAuthority(scratch, mission_id=MISSION)


def _receipt_ok(receipt: dict, operation: str, state: str) -> None:
    assert receipt["mission_id"] == MISSION
    assert receipt["operation"] == operation
    assert receipt["authority"] == AUTHORITY
    assert receipt["state"] == state
    assert receipt["repository"]
    assert receipt["timestamp"]
    assert isinstance(receipt["pre_state"], dict)
    assert isinstance(receipt["requested_mutation"], dict)
    assert isinstance(receipt["result"], dict)


# ---------------------------------------------------------------- bind
def test_bind_refuses_non_repository(tmp_path: Path):
    with pytest.raises(MiniGitError) as exc:
        MiniGitAuthority(tmp_path / "nope", mission_id=MISSION)
    assert exc.value.receipt["state"] == BLOCKED


# -------------------------------------------------------------- status
def test_status_is_observed(mg: MiniGitAuthority):
    result, receipt = mg.status()
    _receipt_ok(receipt, "status", OBSERVED)
    assert result["branch"] == "scratch-main"
    assert result["clean"] is True
    assert len(result["HEAD"]) == 40


# -------------------------------------------------------------- branch
def test_branch_list_and_create(mg: MiniGitAuthority):
    result, receipt = mg.branch()
    _receipt_ok(receipt, "branch", OBSERVED)
    assert any("scratch-main" in b for b in result["branches"])

    result, receipt = mg.branch(name="feature", create=True)
    _receipt_ok(receipt, "branch", VERIFIED)
    assert result["created"] == "feature"


def test_branch_create_existing_blocked(mg: MiniGitAuthority):
    with pytest.raises(MiniGitError) as exc:
        mg.branch(name="scratch-main", create=True)
    assert exc.value.receipt["state"] == BLOCKED
    assert "already exists" in exc.value.receipt["result"]["reason"]


def test_branch_create_protected_blocked(mg: MiniGitAuthority):
    with pytest.raises(MiniGitError) as exc:
        mg.branch(name="main", create=True)
    assert exc.value.receipt["state"] == BLOCKED


# -------------------------------------------------------- stage/commit
def test_stage_commit_roundtrip(mg: MiniGitAuthority, scratch: Path):
    (scratch / "a.txt").write_text("hello\n")
    result, receipt = mg.stage(["a.txt"])
    _receipt_ok(receipt, "stage", VERIFIED)
    assert "a.txt" in result["staged"]

    pre_head = mg._head()
    result, receipt = mg.commit("feat(test): add a.txt")
    _receipt_ok(receipt, "commit", VERIFIED)
    assert result["parent_sha"] == pre_head
    assert result["commit_sha"] == mg._head()
    assert result["commit_sha"] != pre_head


def test_commit_empty_index_blocked(mg: MiniGitAuthority):
    with pytest.raises(MiniGitError) as exc:
        mg.commit("feat(test): nothing staged")
    assert exc.value.receipt["state"] == BLOCKED
    assert "nothing staged" in exc.value.receipt["result"]["reason"]


def test_commit_on_main_blocked(scratch: Path):
    _git(scratch, "branch", "-M", "main")
    mg = MiniGitAuthority(scratch, mission_id=MISSION)
    (scratch / "b.txt").write_text("x\n")
    mg.stage(["b.txt"])
    with pytest.raises(MiniGitError) as exc:
        mg.commit("feat(test): must not land on main")
    assert exc.value.receipt["state"] == BLOCKED
    assert "protected" in exc.value.receipt["result"]["reason"]


def test_stage_missing_path_blocked(mg: MiniGitAuthority):
    with pytest.raises(MiniGitError) as exc:
        mg.stage(["does-not-exist.txt"])
    assert exc.value.receipt["state"] == BLOCKED


# ------------------------------------------------------------------ tag
def test_tag_roundtrip(mg: MiniGitAuthority):
    head = mg._head()
    result, receipt = mg.tag("v0.0.1-test", message="test tag")
    _receipt_ok(receipt, "tag", VERIFIED)
    assert result["target_sha"] == head

    with pytest.raises(MiniGitError) as exc:
        mg.tag("v0.0.1-test")
    assert exc.value.receipt["state"] == BLOCKED
    assert "already exists" in exc.value.receipt["result"]["reason"]


# ------------------------------------------------------------ integrate
def test_integrate_no_ff(mg: MiniGitAuthority, scratch: Path):
    mg.branch(name="side", create=True)
    _git(scratch, "checkout", "-q", "side")
    (scratch / "side.txt").write_text("side\n")
    mg.stage(["side.txt"])
    mg.commit("feat(test): side work")
    _git(scratch, "checkout", "-q", "scratch-main")

    result, receipt = mg.integrate("side", strategy="no-ff")
    _receipt_ok(receipt, "integrate", VERIFIED)
    assert result["merged"] == "side"
    assert result["new_head"] == mg._head()


def test_integrate_dirty_tree_blocked(mg: MiniGitAuthority, scratch: Path):
    mg.branch(name="other", create=True)
    (scratch / "dirty.txt").write_text("dirty\n")  # unstaged dirt
    with pytest.raises(MiniGitError) as exc:
        mg.integrate("other")
    assert exc.value.receipt["state"] == BLOCKED
    assert "not clean" in exc.value.receipt["result"]["reason"]


def test_integrate_into_main_blocked(scratch: Path):
    _git(scratch, "branch", "-M", "main")
    mg = MiniGitAuthority(scratch, mission_id=MISSION)
    mg.branch(name="side2", create=True)
    with pytest.raises(MiniGitError) as exc:
        mg.integrate("side2")
    assert exc.value.receipt["state"] == BLOCKED


def test_integrate_missing_source_blocked(mg: MiniGitAuthority):
    with pytest.raises(MiniGitError) as exc:
        mg.integrate("no-such-branch")
    assert exc.value.receipt["state"] == BLOCKED


# ----------------------------------------------------------------- push
def test_push_to_local_bare(mg: MiniGitAuthority, scratch: Path,
                            tmp_path: Path):
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(bare)], timeout=60)
    _git(scratch, "remote", "add", "origin", str(bare))

    result, receipt = mg.push(remote="origin", ref="scratch-main")
    _receipt_ok(receipt, "push", VERIFIED)
    assert result["sha"] == mg._head()
    # remote parity postcondition, independently re-checked
    out = subprocess.run(["git", "ls-remote", str(bare),
                          "refs/heads/scratch-main"],
                         capture_output=True, text=True, timeout=60)
    assert out.stdout.split()[0] == mg._head()


def test_push_protected_ref_blocked(scratch: Path):
    _git(scratch, "branch", "-M", "main")
    mg = MiniGitAuthority(scratch, mission_id=MISSION)
    with pytest.raises(MiniGitError) as exc:
        mg.push(remote="origin", ref="main")
    assert exc.value.receipt["state"] == BLOCKED


def test_push_non_fast_forward_blocked(mg: MiniGitAuthority, scratch: Path,
                                       tmp_path: Path):
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(bare)], timeout=60)
    _git(scratch, "remote", "add", "origin", str(bare))
    mg.push(remote="origin", ref="scratch-main")
    # Diverge the "remote": commit directly into the bare repo's ref.
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(bare), str(clone)], timeout=60)
    subprocess.run(["git", "-C", str(clone), "config", "user.name", "t"],
                   timeout=60)
    subprocess.run(["git", "-C", str(clone), "config", "user.email",
                    "t@invalid"], timeout=60)
    subprocess.run(["git", "-C", str(clone), "checkout", "-q", "-b",
                    "scratch-main", "origin/scratch-main"], timeout=60)
    (clone / "diverged.txt").write_text("diverged\n")
    subprocess.run(["git", "-C", str(clone), "add", "diverged.txt"], timeout=60)
    subprocess.run(["git", "-C", str(clone), "commit", "-q", "-m", "diverge"],
                   timeout=60)
    subprocess.run(["git", "-C", str(clone), "push", "-q", "origin",
                    "scratch-main"], timeout=60)
    # Local also advances -> push would need --force; authority must refuse.
    (scratch / "local.txt").write_text("local\n")
    mg.stage(["local.txt"])
    mg.commit("feat(test): local advance")
    with pytest.raises(MiniGitError) as exc:
        mg.push(remote="origin", ref="scratch-main")
    assert exc.value.receipt["state"] == BLOCKED
    assert "non-fast-forward" in exc.value.receipt["result"]["reason"]


# --------------------------------------------------------------- receipts
def test_receipts_are_json_serializable(mg: MiniGitAuthority, scratch: Path):
    (scratch / "c.txt").write_text("c\n")
    for _, receipt in (mg.status(), mg.branch()):
        json.dumps(receipt)
    _, r1 = mg.stage(["c.txt"])
    _, r2 = mg.commit("feat(test): c")
    for r in (r1, r2):
        json.dumps(r)
        assert r["state"] in (OBSERVED, VERIFIED, BLOCKED, FAILED)
