"""miniGit L1 activity-ledger + SENTINEL bridge tests
(MINIGIT-SENTINEL-ACTIVITY-LEDGER-001, slice L1).

Every test runs against disposable scratch repositories under tmp_path.
No test touches the real miniConcierge-cli worktree. What is verified:
the invocation envelope, the durable append-only ledger, the SENTINEL
bridge, redaction, and the fail-closed ledger policy -- all additive on
top of the authority boundary verified in test_minigit_authority.py.
"""

from __future__ import annotations

import json
import subprocess
import threading
from pathlib import Path

import pytest

from mini_concierge.cli.core.minigit import (
    BLOCKED,
    FAILED,
    LEDGER_SCHEMA_VERSION,
    OBSERVED,
    REQUESTED,
    VERIFIED,
    MiniGitAuthority,
    MiniGitError,
)
from mini_concierge.cli.core.minigit_ledger import (
    MiniGitLedger,
    QUERY_DEFAULT_LIMIT,
    QUERY_MAX_LIMIT,
    join_sentinel,
)
from mini_concierge.cli.core import governance_telemetry as gt
from mini_concierge.cli.core.token_ledger import RUNTIME_REPORTED

MISSION = "MUSE-MINIGIT-LEDGER-001-TEST"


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


def _split_invocations(emitted):
    """Split emitted[] into per-invocation chunks.

    Each chunk is [invocation_started, *op receipts, invocation_completed].
    """
    chunks = []
    cur = None
    for r in emitted:
        if r["operation"] == "invocation_started":
            assert cur is None, "nested invocation_started"
            cur = [r]
        elif r["operation"] == "invocation_completed":
            assert cur is not None, "invocation_completed without start"
            cur.append(r)
            chunks.append(cur)
            cur = None
        else:
            assert cur is not None, "op receipt outside invocation"
            cur.append(r)
    assert cur is None, "unclosed invocation"
    return chunks


def _identity_ok(receipt, mg):
    assert receipt["schema_version"] == LEDGER_SCHEMA_VERSION
    assert receipt["event_id"] and receipt["event_id"].startswith("MGEVT-")
    assert isinstance(receipt["sequence"], int) and receipt["sequence"] >= 1
    assert receipt["correlation_id"] == mg.correlation_id
    assert receipt["trace_id"] == mg.trace_id
    assert receipt["timestamp"]


# ------------------------------------------------- (a) envelope, all ops
def test_envelope_all_ops(tmp_path: Path, scratch: Path):
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(bare)], timeout=60)
    _git(scratch, "remote", "add", "origin", str(bare))
    mg = MiniGitAuthority(scratch, mission_id=MISSION)

    mg.status()
    mg.branch()
    mg.branch(name="side", create=True)
    (scratch / "f.txt").write_text("f\n")
    mg.stage(["f.txt"])
    mg.commit("feat(test): f")
    mg.tag("v1")
    mg.inspect()
    mg.diff()
    (scratch / "g.txt").write_text("g\n")
    mg.stage(["g.txt"])
    mg.commit("feat(test): g")
    mg.revert("HEAD")
    _git(scratch, "checkout", "-q", "side")
    (scratch / "side.txt").write_text("side\n")
    mg.stage(["side.txt"])
    mg.commit("feat(test): side work")
    _git(scratch, "checkout", "-q", "scratch-main")
    mg.integrate("side", strategy="no-ff")
    mg.push(remote="origin", ref="scratch-main")
    mg.fetch(remote="origin")

    chunks = _split_invocations(mg.emitted)
    assert len(chunks) == 16  # one invocation per public op call above
    for chunk in chunks:
        started, completed = chunk[0], chunk[-1]
        assert started["state"] == OBSERVED
        assert started["result"]["invocation"] == "started"
        # the op's own terminal receipt is the one right before completion
        op_terminal = chunk[-2]["state"]
        assert completed["state"] == op_terminal
        assert completed["result"]["invocation"] == "completed"
        assert completed["result"]["outcome"] == op_terminal
        assert completed["result"]["duration_ms"] >= 0
        assert isinstance(completed["result"]["duration_ms"], int)
        for r in chunk:
            _identity_ok(r, mg)
    # global ordering: sequences strictly 1..N in emission order
    assert [r["sequence"] for r in mg.emitted] == list(
        range(1, len(mg.emitted) + 1))
    # every event_id distinct (no silent dedup)
    ids = [r["event_id"] for r in mg.emitted]
    assert len(set(ids)) == len(ids)
    # content-derived: recompute one and compare
    sample = mg.emitted[3]
    assert sample["event_id"] == mg._derive_event_id(sample)


# --------------------------------------- (b) BLOCKED stays BLOCKED
def _last_chunk(mg):
    return _split_invocations(mg.emitted)[-1]


def test_blocked_protected_branch(scratch: Path):
    _git(scratch, "branch", "-M", "main")
    mg = MiniGitAuthority(scratch, mission_id=MISSION)
    (scratch / "x.txt").write_text("x\n")
    mg.stage(["x.txt"])
    with pytest.raises(MiniGitError) as exc:
        mg.commit("feat(test): must not land")
    assert exc.value.receipt["state"] == BLOCKED
    chunk = _last_chunk(mg)
    ops = [r["operation"] for r in chunk]
    assert ops[0] == "invocation_started"
    assert ops[-1] == "invocation_completed"
    assert "commit" in ops
    assert REQUESTED not in [r["state"] for r in chunk
                             if r["operation"] == "commit"]
    assert chunk[-1]["state"] == BLOCKED
    assert chunk[-1]["result"]["outcome"] == BLOCKED


def test_blocked_secret_scan(scratch: Path):
    mg = MiniGitAuthority(scratch, mission_id=MISSION)
    (scratch / "id_rsa").write_text("-----BEGIN RSA PRIVATE KEY-----\n")
    with pytest.raises(MiniGitError) as exc:
        mg.stage(["id_rsa"])
    assert exc.value.receipt["state"] == BLOCKED
    assert exc.value.receipt["result"]["reason"] == "secret_detected"
    chunk = _last_chunk(mg)
    assert chunk[-1]["operation"] == "invocation_completed"
    assert chunk[-1]["state"] == BLOCKED


def test_blocked_stale_head(scratch: Path):
    mg = MiniGitAuthority(scratch, mission_id=MISSION)
    (scratch / "h.txt").write_text("h\n")
    mg.stage(["h.txt"])
    with pytest.raises(MiniGitError) as exc:
        mg.commit("feat(test): stale", expected_head="0" * 40)
    assert exc.value.receipt["state"] == BLOCKED
    assert exc.value.receipt["result"]["reason"] == "stale_head"
    chunk = _last_chunk(mg)
    assert chunk[-1]["state"] == BLOCKED
    # instrumentation did not admit the operation: no commit happened
    assert mg._head() != "0" * 40


# --------------------------------- (c) ledger append + restart survival
def test_ledger_survives_restart(tmp_path: Path, scratch: Path):
    lp = tmp_path / "ledger.jsonl"
    mg1 = MiniGitAuthority(scratch, mission_id=MISSION, ledger_path=lp)
    mg1.status()
    (scratch / "a.txt").write_text("a\n")
    mg1.stage(["a.txt"])
    n1 = len(mg1.emitted)
    assert all(r["ledger_persistence"] == "OK" for r in mg1.emitted)

    # "restart": a new authority against the same ledger path
    mg2 = MiniGitAuthority(scratch, mission_id=MISSION, ledger_path=lp)
    mg2.status()

    events, torn = MiniGitLedger.read_all(lp)
    assert torn == 0
    assert len(events) == n1 + len(mg2.emitted)
    # pre-restart events intact, in order, with identity
    assert [e["sequence"] for e in events[:n1]] == list(range(1, n1 + 1))
    assert all(e["event_id"].startswith("MGEVT-") for e in events)
    assert all(e["ledger_persistence"] == "OK" for e in events)
    # file order matches emission order
    assert [e["operation"] for e in events] == [
        r["operation"] for r in list(mg1.emitted) + list(mg2.emitted)]


def test_no_ledger_path_keeps_old_behavior(scratch: Path):
    mg = MiniGitAuthority(scratch, mission_id=MISSION)
    _, receipt = mg.status()
    assert receipt["ledger_persistence"] == "DISABLED"
    assert receipt["event_id"] and receipt["sequence"] == 2  # started=1


# -------------------------------------- (d) SENTINEL chain verifies
def test_sentinel_chain_verifies(tmp_path: Path, scratch: Path):
    store = tmp_path / "sstore"
    mg = MiniGitAuthority(scratch, mission_id=MISSION, sentinel_store=store)
    mg.status()
    (scratch / "b.txt").write_text("b\n")
    mg.stage(["b.txt"])
    mg.commit("feat(test): b")

    res = gt.verify_chain(store)
    assert res["ok"] is True
    assert res["events_checked"] == 3  # one SENTINEL event per invocation

    evs = gt.read_events(store)
    completed_ids = {r["event_id"] for r in mg.emitted
                     if r["operation"] == "invocation_completed"}
    assert {ev["receipt_id"] for ev in evs} == completed_ids
    for ev in evs:
        assert ev["event_type"] == "mission.execution_finished"
        assert ev["mission_id"] == MISSION
        assert ev["execution_id"] == mg.correlation_id
        assert ev["trace_id"] == mg.trace_id
        assert ev["lease_id"] == "none"
        assert ev["source"] == RUNTIME_REPORTED
    by_op = {ev["metrics"]["operation"]: ev for ev in evs}
    assert by_op["commit"]["metrics"]["terminal_state"] == "SUCCEEDED"
    assert by_op["status"]["metrics"]["terminal_state"] == "SUCCEEDED"
    assert all(isinstance(ev["metrics"]["duration_ms"], int)
               for ev in evs)


def test_sentinel_denied_on_blocked(tmp_path: Path, scratch: Path):
    store = tmp_path / "sstore"
    _git(scratch, "branch", "-M", "main")
    mg = MiniGitAuthority(scratch, mission_id=MISSION, sentinel_store=store)
    (scratch / "x.txt").write_text("x\n")
    mg.stage(["x.txt"])
    with pytest.raises(MiniGitError):
        mg.commit("feat(test): blocked")
    evs = gt.read_events(store)
    by_op = {ev["metrics"]["operation"]: ev for ev in evs}
    assert by_op["commit"]["metrics"]["terminal_state"] == "DENIED"
    assert gt.verify_chain(store)["ok"] is True


def test_sentinel_failure_never_alters_outcome(tmp_path: Path, scratch: Path):
    # unwritable store dir: bridge records FAILED, the op still succeeds
    blocker = tmp_path / "blocker"
    blocker.write_text("not a dir")
    bad_store = blocker / "sstore"
    mg = MiniGitAuthority(scratch, mission_id=MISSION,
                          sentinel_store=bad_store)
    _, receipt = mg.status()
    completed = mg.emitted[-1]
    assert completed["operation"] == "invocation_completed"
    assert completed["result"]["sentinel_persistence"] == "FAILED"
    assert receipt["state"] == OBSERVED  # outcome untouched


# -------------------------------------------- (e) concurrent writers
def test_concurrent_writers_no_corruption(tmp_path: Path, scratch: Path):
    lp = tmp_path / "ledger.jsonl"
    mg = MiniGitAuthority(scratch, mission_id=MISSION, ledger_path=lp)

    def work():
        for _ in range(10):
            mg.status()

    threads = [threading.Thread(target=work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    events, torn = MiniGitLedger.read_all(lp)
    assert torn == 0
    assert len(events) == 8 * 10 * 3  # started + status + completed
    seqs = [e["sequence"] for e in events]
    assert sorted(seqs) == list(range(1, len(events) + 1))
    assert len({e["event_id"] for e in events}) == len(events)
    assert [e["sequence"] for e in events] == seqs  # file order == seq order


# --------------------------------------- (f) retry: no silent dedup
def test_retry_visible_not_deduped(mg: MiniGitAuthority):
    mg.status()
    mg.status()
    started = [r for r in mg.emitted
               if r["operation"] == "invocation_started"]
    assert len(started) == 2
    # same authority correlation_id ...
    assert started[0]["correlation_id"] == started[1]["correlation_id"]
    assert started[0]["correlation_id"] == mg.correlation_id
    # ... but DISTINCT content-derived event_ids
    assert started[0]["event_id"] != started[1]["event_id"]
    completed = [r for r in mg.emitted
                 if r["operation"] == "invocation_completed"]
    assert completed[0]["event_id"] != completed[1]["event_id"]


# --------------------------------- (g) ledger failure: fail-closed policy
def test_ledger_failure_best_effort(tmp_path: Path, scratch: Path):
    blocker = tmp_path / "blocker"
    blocker.write_text("not a dir")
    bad = blocker / "ledger.jsonl"
    mg = MiniGitAuthority(scratch, mission_id=MISSION, ledger_path=bad)
    _, receipt = mg.status()  # op proceeds ...
    assert receipt["state"] == OBSERVED
    # ... but every receipt honestly records the persistence failure
    assert mg.emitted
    assert all(r["ledger_persistence"] == "FAILED" for r in mg.emitted)


def test_ledger_failure_mandatory_fail_closed(tmp_path: Path, scratch: Path):
    blocker = tmp_path / "blocker"
    blocker.write_text("not a dir")
    bad = blocker / "ledger.jsonl"
    mg = MiniGitAuthority(scratch, mission_id=MISSION, ledger_path=bad,
                          ledger_mandatory=True)
    with pytest.raises(MiniGitError) as exc:
        mg.status()
    assert exc.value.receipt["ledger_persistence"] == "FAILED"
    assert "fail-closed" in str(exc.value)


# -------------------- (h) redaction in ledger + SENTINEL payload
def test_secret_redaction_in_ledger_and_sentinel(tmp_path: Path,
                                                 scratch: Path):
    lp = tmp_path / "ledger.jsonl"
    store = tmp_path / "sstore"
    mg = MiniGitAuthority(scratch, mission_id=MISSION, ledger_path=lp,
                          sentinel_store=store)
    (scratch / "s.txt").write_text("ok\n")
    mg.stage(["s.txt"])
    token = "ghp_" + "a" * 36
    _, receipt = mg.commit(f"fix: rotate {token}")
    assert receipt["state"] == VERIFIED
    # redacted on the receipt itself ...
    assert (receipt["requested_mutation"]["message"]
            == "<redacted:secret_pattern>")
    assert receipt["result"]["message"] == "<redacted:secret_pattern>"
    # ... therefore redacted in the durable ledger ...
    raw_ledger = lp.read_text(encoding="utf-8")
    assert token not in raw_ledger
    assert "<redacted:secret_pattern>" in raw_ledger
    # ... and in the SENTINEL payload. The substrate still received the
    # raw message (redaction is an audit-surface property, not a
    # behavior change): prove it from git itself.
    out = _git(scratch, "log", "-1", "--format=%B")
    assert token in out.stdout
    evs = gt.read_events(store)
    assert token not in json.dumps(evs)


def test_long_args_truncated(tmp_path: Path, scratch: Path):
    mg = MiniGitAuthority(scratch, mission_id=MISSION)
    (scratch / "t.txt").write_text("t\n")
    mg.stage(["t.txt"])
    _, receipt = mg.commit("x" * 300)
    msg = receipt["requested_mutation"]["message"]
    assert msg == "x" * 200 + "<truncated>"
    assert len(msg) == 200 + len("<truncated>")


# ------------------------------------------------- identity edge cases
def test_bind_failure_receipt_has_identity(tmp_path: Path):
    with pytest.raises(MiniGitError) as exc:
        MiniGitAuthority(tmp_path / "nope", mission_id=MISSION)
    r = exc.value.receipt
    assert r["state"] == BLOCKED
    assert r["event_id"] and r["event_id"].startswith("MGEVT-")
    assert r["sequence"] == 1
    assert r["ledger_persistence"] == "SKIPPED"
    json.dumps(r)


def test_explicit_correlation_ids_propagate(scratch: Path):
    mg = MiniGitAuthority(scratch, mission_id=MISSION,
                          correlation_id="corr-1", trace_id="trace-9")
    _, receipt = mg.status()
    assert receipt["correlation_id"] == "corr-1"
    assert receipt["trace_id"] == "trace-9"
    started = mg.emitted[0]
    assert started["operation"] == "invocation_started"
    assert started["result"]["correlation_id"] == "corr-1"


# ------------------------------------------------- L2 query/filter view
L2_MISSION_A = "L2-QUERY-MISSION-A"
L2_MISSION_B = "L2-QUERY-MISSION-B"


def _l2_event(seq, operation, state, mission, ts, corr, trace="trace-1",
              duration_ms=None, persistence="OK"):
    ev = {
        "mission_id": mission,
        "operation": operation,
        "state": state,
        "timestamp": ts,
        "sequence": seq,
        "correlation_id": corr,
        "trace_id": trace,
        "event_id": f"MGEVT-l2-{seq:04d}",
        "ledger_persistence": persistence,
        "result": {},
    }
    if duration_ms is not None:
        ev["result"]["duration_ms"] = duration_ms
    return ev


@pytest.fixture()
def l2_ledger(tmp_path: Path) -> MiniGitLedger:
    """Fixture ledger with known events across missions/ops/states/time."""
    ledger = MiniGitLedger(tmp_path / "l2.jsonl")
    events = [
        # seq, op, state, mission, ts, corr
        _l2_event(1, "invocation_started", OBSERVED, L2_MISSION_A,
                  "2026-10-16T10:00:00+00:00", "corr-A"),
        _l2_event(2, "status", OBSERVED, L2_MISSION_A,
                  "2026-10-16T10:00:01+00:00", "corr-A"),
        _l2_event(3, "invocation_completed", VERIFIED, L2_MISSION_A,
                  "2026-10-16T10:00:02+00:00", "corr-A", duration_ms=41),
        _l2_event(4, "invocation_started", OBSERVED, L2_MISSION_B,
                  "2026-10-16T10:05:00+00:00", "corr-B"),
        _l2_event(5, "commit", BLOCKED, L2_MISSION_B,
                  "2026-10-16T10:05:01+00:00", "corr-B"),
        _l2_event(6, "invocation_completed", BLOCKED, L2_MISSION_B,
                  "2026-10-16T10:05:02+00:00", "corr-B", duration_ms=7),
        _l2_event(7, "invocation_started", OBSERVED, L2_MISSION_A,
                  "2026-10-16T10:10:00+00:00", "corr-C", trace="trace-2"),
        _l2_event(8, "invocation_completed", FAILED, L2_MISSION_A,
                  "2026-10-16T10:10:05+00:00", "corr-C", trace="trace-2",
                  duration_ms=13),
    ]
    for ev in events:
        assert ledger.append(ev) == "OK"
    return ledger


def test_l2_query_filters_each_and_combined(l2_ledger: MiniGitLedger):
    # each filter alone
    assert [e["sequence"] for e in l2_ledger.query(
        mission_id=L2_MISSION_A)] == [1, 2, 3, 7, 8]
    assert [e["sequence"] for e in l2_ledger.query(
        operation="invocation_completed")] == [3, 6, 8]
    assert [e["sequence"] for e in l2_ledger.query(
        status=BLOCKED)] == [5, 6]
    assert [e["sequence"] for e in l2_ledger.query(
        correlation_id="corr-B")] == [4, 5, 6]
    assert [e["sequence"] for e in l2_ledger.query(
        trace_id="trace-2")] == [7, 8]
    assert [e["sequence"] for e in l2_ledger.query(
        event_id="MGEVT-l2-0002")] == [2]
    # combined: AND
    assert [e["sequence"] for e in l2_ledger.query(
        mission_id=L2_MISSION_A, status=VERIFIED)] == [3]
    assert [e["sequence"] for e in l2_ledger.query(
        operation="invocation_started", correlation_id="corr-A")] == [1]
    # no match -> empty, not an error
    assert l2_ledger.query(mission_id="nope") == []
    # append order preserved
    seqs = [e["sequence"] for e in l2_ledger.query()]
    assert seqs == sorted(seqs)


def test_l2_query_time_bounds_inclusive_and_malformed(
        l2_ledger: MiniGitLedger):
    # inclusive on both ends
    got = l2_ledger.query(since="2026-10-16T10:00:01+00:00",
                          until="2026-10-16T10:05:01+00:00")
    assert [e["sequence"] for e in got] == [2, 3, 4, 5]
    # exact single instant
    got = l2_ledger.query(since="2026-10-16T10:10:05+00:00",
                          until="2026-10-16T10:10:05+00:00")
    assert [e["sequence"] for e in got] == [8]
    # Z suffix accepted
    got = l2_ledger.query(since="2026-10-16T10:10:05Z")
    assert [e["sequence"] for e in got] == [8]
    # malformed -> ValueError, fail-closed
    for bad in ("not-a-time", "", "2026-13-99T99:99:99", "   "):
        with pytest.raises(ValueError):
            l2_ledger.query(since=bad)
        with pytest.raises(ValueError):
            l2_ledger.query(until=bad)


def test_l2_query_correlation_returns_full_group(tmp_path: Path,
                                                scratch: Path):
    ledger_path = tmp_path / "corr.jsonl"
    mg = MiniGitAuthority(scratch, mission_id=MISSION, ledger_path=ledger_path)
    mg.status()
    mg.branch()
    group = MiniGitLedger(ledger_path).query(
        correlation_id=mg.correlation_id)
    # started + stage receipt + completed per invocation, in order
    assert len(group) == len(mg.emitted) == 6
    assert [e["operation"] for e in group] == [
        "invocation_started", "status", "invocation_completed",
        "invocation_started", "branch", "invocation_completed",
    ]
    assert [e["sequence"] for e in group] == [1, 2, 3, 4, 5, 6]
    assert {e["correlation_id"] for e in group} == {mg.correlation_id}


def test_l2_query_limit_default_and_max(tmp_path: Path):
    ledger = MiniGitLedger(tmp_path / "lim.jsonl")
    for i in range(1, 151):
        ledger.append(_l2_event(i, "status", OBSERVED, L2_MISSION_A,
                                "2026-10-16T10:00:00+00:00", "corr-L"))
    # default cap
    assert len(ledger.query()) == QUERY_DEFAULT_LIMIT == 100
    # explicit limit respected
    assert len(ledger.query(limit=10)) == 10
    assert ledger.query(limit=0) == []
    assert len(ledger.query(limit=None)) == QUERY_DEFAULT_LIMIT
    # negative -> fail-closed
    with pytest.raises(ValueError):
        ledger.query(limit=-1)
    with pytest.raises(ValueError):
        ledger.query(limit="many")
    # hard max enforced: clamp the ceiling down and prove the cap bites
    import mini_concierge.cli.core.minigit_ledger as ml
    old = ml.QUERY_MAX_LIMIT
    ml.QUERY_MAX_LIMIT = 7
    try:
        assert len(ledger.query(limit=10 ** 9)) == 7
    finally:
        ml.QUERY_MAX_LIMIT = old
    assert QUERY_MAX_LIMIT == 10000  # documented ceiling unchanged


def test_l2_query_excludes_torn_lines(tmp_path: Path):
    path = tmp_path / "torn.jsonl"
    ledger = MiniGitLedger(path)
    ledger.append(_l2_event(1, "status", OBSERVED, L2_MISSION_A,
                            "2026-10-16T10:00:00+00:00", "corr-T"))
    ledger.append(_l2_event(2, "status", OBSERVED, L2_MISSION_A,
                            "2026-10-16T10:00:01+00:00", "corr-T"))
    with path.open("a", encoding="utf-8") as fh:
        fh.write("this is not json at all\n")
        fh.write('{"partial": true,\n')
    ledger.append(_l2_event(3, "status", OBSERVED, L2_MISSION_A,
                            "2026-10-16T10:00:02+00:00", "corr-T"))
    events, torn = MiniGitLedger.read_all(path)
    assert torn == 2
    assert [e["sequence"] for e in events] == [1, 2, 3]
    got = MiniGitLedger(path).query()
    assert [e["sequence"] for e in got] == [1, 2, 3]


def test_l2_join_sentinel_pairs_and_orphans(tmp_path: Path, scratch: Path):
    store = tmp_path / "sstore"
    ledger_path = tmp_path / "join.jsonl"
    mg = MiniGitAuthority(scratch, mission_id=MISSION,
                          ledger_path=ledger_path, sentinel_store=store)
    mg.status()
    (scratch / "j.txt").write_text("j\n")
    mg.stage(["j.txt"])
    mg.commit("feat(test): j")

    ledger = MiniGitLedger(ledger_path)
    events = list(ledger.iter_events())
    pairs, ledger_orphans, sentinel_orphans = join_sentinel(events, store)
    # 3 invocations -> 3 pairs, no orphans
    assert len(pairs) == 3
    assert ledger_orphans == []
    assert sentinel_orphans == []
    for le, se in pairs:
        assert le["operation"] == "invocation_completed"
        assert se["receipt_id"] == le["event_id"]
        assert se["event_type"] == "mission.execution_finished"
        assert gt.verify_chain(store)["ok"] is True

    # craft orphans: a ledger completed event with no SENTINEL counterpart
    ledger.append(_l2_event(999, "invocation_completed", VERIFIED,
                            L2_MISSION_A, "2026-10-16T11:00:00+00:00",
                            "corr-orphan"))
    # and a SENTINEL event with no ledger counterpart
    sev = gt.new_event(mission_id=MISSION, execution_id="nope",
                       lease_id="none", receipt_id="MGEVT-missing",
                       trace_id="trace-nope",
                       event_type="mission.execution_finished",
                       source=RUNTIME_REPORTED,
                       metrics={"operation": "ghost"})
    gt.append_event(store, sev)

    events = list(ledger.iter_events())
    pairs, ledger_orphans, sentinel_orphans = join_sentinel(events, store)
    assert len(pairs) == 3
    assert [e["event_id"] for e in ledger_orphans] == ["MGEVT-l2-0999"]
    assert [s["receipt_id"] for s in sentinel_orphans] == ["MGEVT-missing"]
    # non-completed ledger events are not join candidates, not orphans
    assert all(e["operation"] == "invocation_completed"
               for e in ledger_orphans)


def test_l2_query_never_writes(tmp_path: Path, scratch: Path):
    import hashlib
    store = tmp_path / "sstore"
    ledger_path = tmp_path / "ro.jsonl"
    mg = MiniGitAuthority(scratch, mission_id=MISSION,
                          ledger_path=ledger_path, sentinel_store=store)
    mg.status()
    before = hashlib.sha256(ledger_path.read_bytes()).hexdigest()
    ledger = MiniGitLedger(ledger_path)
    ledger.query()
    ledger.query(mission_id=MISSION, status=VERIFIED, limit=5)
    ledger.query(since="2026-01-01T00:00:00+00:00")
    MiniGitLedger.summarize(list(ledger.iter_events()))
    join_sentinel(list(ledger.iter_events()), store)
    after = hashlib.sha256(ledger_path.read_bytes()).hexdigest()
    assert before == after


def test_l2_summarize_rows(l2_ledger: MiniGitLedger):
    rows = MiniGitLedger.summarize(l2_ledger.query(
        operation="invocation_completed"))
    assert [r["sequence"] for r in rows] == [3, 6, 8]
    assert set(rows[0].keys()) == {
        "timestamp", "sequence", "operation", "state", "mission_id",
        "correlation_id", "event_id", "duration_ms", "ledger_persistence",
    }
    by_seq = {r["sequence"]: r for r in rows}
    assert by_seq[3]["duration_ms"] == 41
    assert by_seq[3]["state"] == VERIFIED
    assert by_seq[6]["state"] == BLOCKED
    assert by_seq[8]["ledger_persistence"] == "OK"
    # duration_ms absent -> None
    rows = MiniGitLedger.summarize(l2_ledger.query(operation="status"))
    assert rows[0]["duration_ms"] is None
    assert rows[0]["operation"] == "status"
