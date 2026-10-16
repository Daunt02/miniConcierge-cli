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
    DESTRUCTIVE_OP_POLICY,
    EXECUTED,
    FAILED,
    OBSERVED,
    REQUESTED,
    VERIFIED,
    MiniGitAuthority,
    MiniGitError,
    query_destructive_op_policy,
)
from mini_concierge.cli.core import minigit as minigit_module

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


# ------------------------------------------------- MS-1: inspect (read)
def test_inspect_reports_repository_state(mg: MiniGitAuthority, scratch: Path):
    _git(scratch, "remote", "add", "origin", "https://example.invalid/r.git")
    result, receipt = mg.inspect()
    _receipt_ok(receipt, "inspect", OBSERVED)
    assert result["remotes"]["origin"] == ["https://example.invalid/r.git"]
    assert result["upstream"] is None
    assert isinstance(result["hooks_present"], list)
    assert result["merge_in_progress"] is False
    assert result["rebase_in_progress"] is False
    assert len(result["HEAD"]) == 40


# ---------------------------------------------------- MS-1: diff (read)
def test_diff_worktree_staged_and_range(mg: MiniGitAuthority, scratch: Path):
    (scratch / "README.md").write_text("scratch\nmore\n")
    result, receipt = mg.diff()
    _receipt_ok(receipt, "diff", OBSERVED)
    assert "README.md" in result["diff"]

    mg.stage(["README.md"])
    result, _ = mg.diff(staged=True)
    assert "README.md" in result["diff"]
    result, _ = mg.diff()
    assert "README.md" not in result["diff"]

    mg.commit("feat(test): readme")
    result, receipt = mg.diff(rev_range="HEAD~1..HEAD")
    _receipt_ok(receipt, "diff", OBSERVED)
    assert "README.md" in result["diff"]


def test_diff_bad_rev_blocked(mg: MiniGitAuthority):
    with pytest.raises(MiniGitError) as exc:
        mg.diff(rev_range="no-such-rev..HEAD")
    assert exc.value.receipt["state"] == BLOCKED


def test_diff_staged_and_range_exclusive(mg: MiniGitAuthority):
    with pytest.raises(MiniGitError) as exc:
        mg.diff(rev_range="HEAD", staged=True)
    assert exc.value.receipt["state"] == BLOCKED


# --------------------------------------------------- MS-1: fetch (read)
def test_fetch_from_local_bare(mg: MiniGitAuthority, scratch: Path,
                               tmp_path: Path):
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(bare)], timeout=60)
    _git(scratch, "remote", "add", "origin", str(bare))
    mg.push(remote="origin", ref="scratch-main")

    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(bare), str(clone)], timeout=60)
    subprocess.run(["git", "-C", str(clone), "config", "user.name", "t"],
                   timeout=60)
    subprocess.run(["git", "-C", str(clone), "config", "user.email",
                    "t@invalid"], timeout=60)
    subprocess.run(["git", "-C", str(clone), "checkout", "-q", "-b",
                    "scratch-main", "origin/scratch-main"], timeout=60)
    (clone / "r.txt").write_text("r\n")
    subprocess.run(["git", "-C", str(clone), "add", "r.txt"], timeout=60)
    subprocess.run(["git", "-C", str(clone), "commit", "-q", "-m",
                    "remote work"], timeout=60)
    subprocess.run(["git", "-C", str(clone), "push", "-q", "origin",
                    "HEAD:refs/heads/scratch-main"], timeout=60)

    result, receipt = mg.fetch(remote="origin")
    _receipt_ok(receipt, "fetch", VERIFIED)
    assert result["remote"] == "origin"
    out = _git(scratch, "rev-parse", "origin/scratch-main")
    assert out.stdout.strip() != mg._head()


def test_fetch_unknown_remote_blocked(mg: MiniGitAuthority):
    with pytest.raises(MiniGitError) as exc:
        mg.fetch(remote="nope")
    assert exc.value.receipt["state"] == BLOCKED


# ------------------------------------------------- MS-1: revert (write)
def test_revert_roundtrip(mg: MiniGitAuthority, scratch: Path):
    (scratch / "rev.txt").write_text("v1\n")
    mg.stage(["rev.txt"])
    _, r = mg.commit("feat(test): rev v1")
    target = r["result"]["commit_sha"]
    (scratch / "rev.txt").write_text("v2\n")
    mg.stage(["rev.txt"])
    _, r2 = mg.commit("feat(test): rev v2")
    target = r2["result"]["commit_sha"]

    result, receipt = mg.revert(target)
    _receipt_ok(receipt, "revert", VERIFIED)
    assert result["reverted"] == target
    assert (scratch / "rev.txt").read_text() == "v1\n"
    assert receipt["linkage"]["commits"] == [result["commit_sha"]]


def test_revert_merge_commit_blocked(mg: MiniGitAuthority, scratch: Path):
    mg.branch(name="side", create=True)
    _git(scratch, "checkout", "-q", "side")
    (scratch / "side.txt").write_text("side\n")
    mg.stage(["side.txt"])
    mg.commit("feat(test): side")
    _git(scratch, "checkout", "-q", "scratch-main")
    _, r = mg.integrate("side", strategy="no-ff")
    merge_sha = r["result"]["new_head"]
    with pytest.raises(MiniGitError) as exc:
        mg.revert(merge_sha)
    assert exc.value.receipt["state"] == BLOCKED
    assert "merge-commit" in exc.value.receipt["result"]["reason"]


def test_revert_dirty_tree_blocked(mg: MiniGitAuthority, scratch: Path):
    (scratch / "dirty.txt").write_text("dirty\n")
    with pytest.raises(MiniGitError) as exc:
        mg.revert("HEAD")
    assert exc.value.receipt["state"] == BLOCKED


def test_revert_on_main_blocked(scratch: Path):
    _git(scratch, "branch", "-M", "main")
    mg = MiniGitAuthority(scratch, mission_id=MISSION)
    with pytest.raises(MiniGitError) as exc:
        mg.revert("HEAD")
    assert exc.value.receipt["state"] == BLOCKED
    assert "protected" in exc.value.receipt["result"]["reason"]


# --------------------------------------- MS-1: EXECUTED chain emission
def test_executed_chain_emitted(mg: MiniGitAuthority, scratch: Path):
    (scratch / "e.txt").write_text("e\n")
    mg.stage(["e.txt"])
    mg.commit("feat(test): e")
    commit_chain = [r["state"] for r in mg.emitted
                    if r["operation"] == "commit"]
    assert commit_chain == [REQUESTED, EXECUTED, VERIFIED]

    mg.status()
    status_chain = [r["state"] for r in mg.emitted
                    if r["operation"] == "status"]
    assert status_chain == [OBSERVED]


def test_on_receipt_sink(scratch: Path):
    seen = []
    mg = MiniGitAuthority(scratch, mission_id=MISSION, on_receipt=seen.append)
    mg.status()
    # L1: the sink still sees exactly what emitted[] sees -- same objects,
    # same order -- now including the invocation envelope receipts.
    assert seen == mg.emitted
    assert [r["operation"] for r in seen] == [
        "invocation_started", "status", "invocation_completed"]
    assert seen[0] is mg.emitted[0]


# ------------------------------------------- MS-1: expected_head guard
def test_expected_head_stale_blocked(mg: MiniGitAuthority, scratch: Path):
    (scratch / "h.txt").write_text("h\n")
    mg.stage(["h.txt"])
    with pytest.raises(MiniGitError) as exc:
        mg.commit("feat(test): stale", expected_head="0" * 40)
    assert exc.value.receipt["state"] == BLOCKED
    assert exc.value.receipt["result"]["reason"] == "stale_head"
    assert exc.value.receipt["result"]["expected"] == "0" * 40
    # correct head proceeds
    _, receipt = mg.commit("feat(test): fresh", expected_head=mg._head())
    assert receipt["state"] == VERIFIED


def test_expected_head_enforced_on_tag(mg: MiniGitAuthority):
    with pytest.raises(MiniGitError) as exc:
        mg.tag("v-stale", expected_head="0" * 40)
    assert exc.value.receipt["state"] == BLOCKED
    assert exc.value.receipt["result"]["reason"] == "stale_head"


# ------------------------------------------------- MS-1: slice_id field
def test_slice_id_on_all_receipts(scratch: Path):
    mg = MiniGitAuthority(scratch, mission_id=MISSION, slice_id="MS-1-TEST")
    (scratch / "s.txt").write_text("s\n")
    receipts = [
        mg.status()[1],
        mg.branch()[1],
        mg.stage(["s.txt"])[1],
        mg.commit("feat(test): s")[1],
        mg.tag("v-slice")[1],
        mg.inspect()[1],
        mg.diff()[1],
    ]
    for r in receipts:
        assert r["slice_id"] == "MS-1-TEST"
        json.dumps(r)


def test_slice_id_defaults_unspecified(mg: MiniGitAuthority):
    _, receipt = mg.status()
    assert receipt["slice_id"] == "unspecified"


# ------------------------------------------- MS-1: §22 linkage skeleton
def test_linkage_fields_present(mg: MiniGitAuthority, scratch: Path):
    (scratch / "l.txt").write_text("l\n")
    mg.stage(["l.txt"])
    _, receipt = mg.commit("feat(test): linkage")
    linkage = receipt["linkage"]
    for key in ("mission", "slice", "queue_entry", "authorization",
                "execution", "workspace", "repository", "commits",
                "artifacts", "verification", "receipt"):
        assert key in linkage, key
    assert linkage["mission"] == MISSION
    assert linkage["queue_entry"] is None
    assert linkage["authorization"] is None  # miniGit never mints authority
    assert linkage["execution"] is None
    assert linkage["commits"] == [receipt["result"]["commit_sha"]]
    assert linkage["verification"]["self_attested"] is True


# --------------------------------- MS-1: D6 destructive ops stay absent
def test_no_destructive_ops(mg: MiniGitAuthority):
    for name in ("rebase", "reset", "clean", "delete_branch", "delete_tag",
                 "amend", "force_push", "push_force"):
        assert not hasattr(mg, name), name


# ------------------------------------------------- MS-2: §36 secret scan
def test_stage_blocks_on_private_key(mg: MiniGitAuthority, scratch: Path):
    (scratch / "id_rsa").write_text(
        "-----BEGIN RSA PRIVATE KEY-----\nMIIEpAIBAAKCAQEA\n")
    with pytest.raises(MiniGitError) as exc:
        mg.stage(["id_rsa"])
    receipt = exc.value.receipt
    assert receipt["state"] == BLOCKED
    assert receipt["operation"] == "stage"
    assert receipt["result"]["reason"] == "secret_detected"
    findings = receipt["result"]["findings"]
    assert "id_rsa" in findings
    assert findings["id_rsa"][0]["pattern"] == "private_key_header"
    assert receipt["slice_id"] == "unspecified"
    assert receipt["linkage"]["mission"] == MISSION
    assert receipt["linkage"]["slice"] == "unspecified"
    assert mg.emitted[-1]["state"] == BLOCKED
    json.dumps(receipt)


def test_stage_blocks_on_github_token(mg: MiniGitAuthority, scratch: Path):
    (scratch / "tok.txt").write_text("token = 'ghp_" + "a" * 36 + "'\n")
    with pytest.raises(MiniGitError) as exc:
        mg.stage(["tok.txt"])
    receipt = exc.value.receipt
    assert receipt["state"] == BLOCKED
    assert receipt["result"]["reason"] == "secret_detected"
    assert receipt["result"]["findings"]["tok.txt"][0]["pattern"] == "github_token"


def test_stage_blocks_on_secret_in_directory(mg: MiniGitAuthority,
                                             scratch: Path):
    sub = scratch / "creds"
    sub.mkdir()
    (sub / "aws.env").write_text('aws_secret_access_key="wJalrXUtnFEMI/K7MDENG/bPxRfiCY"\n')
    with pytest.raises(MiniGitError) as exc:
        mg.stage(["creds"])
    receipt = exc.value.receipt
    assert receipt["state"] == BLOCKED
    assert receipt["result"]["reason"] == "secret_detected"
    key = "creds/aws.env"
    assert key in receipt["result"]["findings"]
    assert receipt["result"]["findings"][key][0]["pattern"] == "aws_secret_assignment"


def test_stage_scanner_error_fail_closed(mg: MiniGitAuthority, scratch: Path,
                                         monkeypatch):
    (scratch / "ok.txt").write_text("clean\n")
    monkeypatch.setattr(minigit_module, "SECRET_SCAN_PATTERNS",
                        (("broken", "("),))
    with pytest.raises(MiniGitError) as exc:
        mg.stage(["ok.txt"])
    receipt = exc.value.receipt
    assert receipt["state"] == BLOCKED
    assert receipt["result"]["reason"] == "scanner_error"
    assert receipt["result"]["reason"] != "secret_detected"


def test_stage_clean_file_stages_ok(mg: MiniGitAuthority, scratch: Path):
    (scratch / "clean.txt").write_text("hello world\n")
    result, receipt = mg.stage(["clean.txt"])
    assert receipt["state"] == VERIFIED
    assert "clean.txt" in result["staged"]


def test_stage_scan_disabled_rollback(mg: MiniGitAuthority, scratch: Path):
    (scratch / "k.txt").write_text("-----BEGIN RSA PRIVATE KEY-----\n")
    mg.secret_scan_enabled = False
    try:
        _, receipt = mg.stage(["k.txt"])
    finally:
        mg.secret_scan_enabled = True
    assert receipt["state"] == VERIFIED
    assert mg.secret_scan_enabled is True


def test_stage_scan_skips_binary(mg: MiniGitAuthority, scratch: Path):
    (scratch / "b.bin").write_bytes(b"\x00\x01\x02binary-blob")
    _, receipt = mg.stage(["b.bin"])
    assert receipt["state"] == VERIFIED


# --------------------------- MS-2: D6 destructive-op policy registry
def test_destructive_op_policy_registry_contents():
    reg = query_destructive_op_policy()
    assert set(reg["ops"]) == {"reset", "clean", "branch_delete",
                               "ref_delete", "force_push"}
    for name, entry in reg["ops"].items():
        assert entry["implemented"] is False, name
        assert entry["status"] == "absent_by_design", name
        assert "§6 rule 6" in entry["gate"], name
        assert "explicit per-op authorization" in entry["gate"], name
    one = query_destructive_op_policy("reset")
    assert one["known"] is True
    assert one["implemented"] is False
    unknown = query_destructive_op_policy("teleport")
    assert unknown["known"] is False


def test_registry_ops_have_no_implementations(mg: MiniGitAuthority):
    reg = query_destructive_op_policy()
    for name in reg["ops"]:
        assert not hasattr(mg, name), name
    # plausible method-name variants stay absent too
    for name in ("reset_hard", "clean_fd", "delete_branch", "delete_ref",
                 "force_push", "push_force"):
        assert not hasattr(mg, name), name
