"""MUSE-MC-TUBZ-001 — mission layer conformance tests.

Covers authorization §14 items 1-20 plus the mandatory adversarial test:
the mission/replay surface must fail closed against (a) direct seal_run
with a fabricated {"decision": "ALLOW"} governance dict, and (b) any replay
path that skips decide()/governance.  Forged authorization references are
rejected.

All tests are hermetic: fresh Ed25519 keypair per test via env vars, CWD
isolated to tmp_path, no network.
"""

from __future__ import annotations

import json
import zipfile
import zlib
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mini_concierge.cli.core import lifecycle as L
from mini_concierge.cli.core import mission as M
from mini_concierge.cli.core.crypto import (
    generate_keypair,
    sign_payload,
    verify_payload,
)
from mini_concierge.cli.core.dag_ir import DagEdge, DagNode, ExecutionDag
from mini_concierge.cli.core.fractal_manager import extract_tubz
from mini_concierge.cli.core.mission_store import MissionStore
from mini_concierge.cli.core.run_index import RunIndex
from mini_concierge.cli.exceptions import IntegrityError
from mini_concierge.cli.commands.mission import app as mission_app

REPO = Path(__file__).resolve().parents[1]
POLICY = str(REPO / "policy.toml")

INTENT = "MC-TUBZ-001 conformance run: collect, transform, and emit."


@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    """Isolate CWD and install a fresh Ed25519 keypair."""
    monkeypatch.chdir(tmp_path)
    priv, pub = generate_keypair()
    (tmp_path / "priv.pem").write_bytes(priv)
    (tmp_path / "pub.pem").write_bytes(pub)
    monkeypatch.setenv("MINICONCIERGE_PRIVATE_KEY_PEM", str(tmp_path / "priv.pem"))
    monkeypatch.setenv("MINICONCIERGE_PUBLIC_KEY_PEM", str(tmp_path / "pub.pem"))
    return {"store": str(tmp_path / "store"), "tmp": tmp_path}


def make_dag() -> ExecutionDag:
    return ExecutionDag(
        dagId="DAG-TUBZ-001",
        nodes=[
            DagNode(nodeId="n1", type="SystemAction", action="s1:collect",
                    inputs={"source": "tubz-fixture"}),
            DagNode(nodeId="n2", type="SystemAction", action="s1:transform",
                    inputs={"op": "upper"}),
            DagNode(nodeId="n3", type="SystemAction", action="s1:emit",
                    inputs={"dest": "tubz-fixture"}),
        ],
        edges=[
            DagEdge(sourceNodeId="n1", targetNodeId="n2"),
            DagEdge(sourceNodeId="n1", targetNodeId="n3"),
        ],
    )


def make_mission(hermetic, name="tubz-001", intent=INTENT):
    mission = M.create_mission(name=name, intent=intent,
                               store_dir=hermetic["store"])
    authz = M.authorize_mission(
        mission_id=mission["mission_id"], authorized_by="test-operator",
        scope="mission:execute", store_dir=hermetic["store"])
    return mission, authz


def make_run(hermetic, dag=None, **kwargs):
    mission, authz = make_mission(hermetic)
    return M.run_mission(
        mission_id=mission["mission_id"],
        authorization_reference=authz["authorization_reference"],
        dag=dag or make_dag(),
        store_dir=hermetic["store"],
        policy_path=POLICY,
        **kwargs,
    )


def _mission_receipt_sign_input(receipt: dict) -> bytes:
    unsigned = {k: receipt[k] for k in M.MISSION_RECEIPT_FIELDS
                if k != "signature"}
    return L.canonical_json_bytes(unsigned)


# ---------------------------------------------------------------------------
# §14.1 — mission creation
# ---------------------------------------------------------------------------


def test_01_mission_creation(hermetic):
    mission = M.create_mission(name="alpha", intent=INTENT,
                               store_dir=hermetic["store"])
    assert mission["mission_id"].startswith("MISSION-")
    # Durable: a fresh store handle reads it back.
    reread = MissionStore(hermetic["store"]).get_mission(mission["mission_id"])
    assert reread == mission
    assert reread["authorizations"] == []


# ---------------------------------------------------------------------------
# §14.2 — authorized run
# ---------------------------------------------------------------------------


def test_02_authorized_run(hermetic):
    result = make_run(hermetic)
    assert result["outcome"] == "success"
    assert result["run_id"].startswith("INTAKE-")
    record = result["run_record"]
    assert record["mission_id"].startswith("MISSION-")
    assert record["run_id"] != record["mission_id"]
    assert record["authorization_reference"].startswith("AUTH-")


# ---------------------------------------------------------------------------
# §14.3 — governed execution
# ---------------------------------------------------------------------------


def test_03_governed_execution(hermetic):
    entered = []

    def _spy(dag, guard):
        entered.append(True)
        return M._default_executor(dag, guard)

    result = make_run(hermetic, executor_fn=_spy)
    assert result["outcome"] == "success"
    assert entered, "executor was never entered"
    gov = result["governance"]
    assert gov["decision"] == "ALLOW"
    assert L.verify_governance_decision(gov) is True
    assert result["run_record"]["governance"]["decision"] == "ALLOW"


# ---------------------------------------------------------------------------
# §14.4 — evidence capture
# ---------------------------------------------------------------------------


def test_04_evidence_capture(hermetic):
    result = make_run(hermetic)
    tubz = Path(result["sealed"]["tubz_path"])
    dest = hermetic["tmp"] / "extracted"
    assert extract_tubz(str(tubz), str(dest)) is True
    manifest = json.loads((dest / "run_manifest.json").read_text())
    assert manifest["execution_events"]["count"] > 0
    assert len(manifest["artifacts"]) == 3
    assert manifest["verification_results"]["status"] == "passed"
    assert manifest["receipt"]["receipt_id"].startswith("rcpt-")
    events = json.loads((dest / "events.json").read_text())
    assert any(e["event_type"] == "node_completed" for e in events)


# ---------------------------------------------------------------------------
# §14.5 — receipt creation
# ---------------------------------------------------------------------------


def test_05_receipt_creation(hermetic):
    result = make_run(hermetic)
    s1 = result["sealed"]["receipt"]
    assert list(s1.keys()) == list(L.RECEIPT_FIELDS)  # S1 receipt untouched
    assert s1["verification_status"] == "passed"

    envelope = result["mission_receipt"]
    assert list(envelope.keys()) == list(M.MISSION_RECEIPT_FIELDS)
    assert envelope["s1_receipt_id"] == s1["receipt_id"]
    assert envelope["integrity_digest"] == s1["trace_hash"]
    assert envelope["tubz_digest"] == result["tubz_digest"]
    assert envelope["parent_run_id"] is None
    # Envelope signature verifies under sha256+ed25519-v1.
    assert verify_payload(_mission_receipt_sign_input(envelope),
                         envelope["signature"])
    # Persisted envelope reads back.
    reread = MissionStore(hermetic["store"]).get_mission_receipt(
        result["run_id"])
    assert reread == envelope


# ---------------------------------------------------------------------------
# §14.6 — TUBz creation
# ---------------------------------------------------------------------------


def test_06_tubz_creation(hermetic):
    result = make_run(hermetic)
    tubz = Path(result["sealed"]["tubz_path"])
    assert tubz.is_file() and tubz.suffix == ".tubz"
    assert result["run_record"]["tubz_ref"] == str(tubz)


# ---------------------------------------------------------------------------
# §14.7 — TUBz integrity verification
# ---------------------------------------------------------------------------


def test_07_tubz_integrity_verification(hermetic):
    result = make_run(hermetic)
    verdict = M.verify_run_integrity(store_dir=hermetic["store"],
                                     run_id=result["run_id"])
    assert verdict["ok"] is True
    assert all(c["passed"] for c in verdict["checks"])
    assert {c["name"] for c in verdict["checks"]} == {
        "tubz_exists", "tubz_extracts_clean", "manifest_present",
        "manifest_digest_matches", "manifest_names_run",
        "s1_receipt_signature", "trace_hash_recomputes",
        "artifact_hashes_match", "artifacts_payload_consistent",
    }


# ---------------------------------------------------------------------------
# §14.8 — durable persistence
# ---------------------------------------------------------------------------


def test_08_durable_persistence(hermetic):
    result = make_run(hermetic)
    fresh = MissionStore(hermetic["store"])
    record = fresh.get_run(result["run_id"])
    assert record == result["run_record"]
    # Registry is append-only and records the sealing.
    events = [e["event"] for e in fresh.read_registry()]
    assert "mission_created" in events
    assert "mission_authorized" in events
    assert "run_sealed" in events


# ---------------------------------------------------------------------------
# §14.9 — run retrieval
# ---------------------------------------------------------------------------


def test_09_run_retrieval(hermetic):
    result = make_run(hermetic)
    record = result["run_record"]
    store = MissionStore(hermetic["store"])
    assert store.get_run(record["run_id"])["run_id"] == record["run_id"]
    assert store.runs_for_mission(record["mission_id"])[0]["run_id"] == \
        record["run_id"]
    assert store.find_by_receipt(
        record["receipt_id"])["run_id"] == record["run_id"]
    assert store.find_by_tubz_digest(
        record["tubz_digest"])["run_id"] == record["run_id"]
    assert store.get_run("INTAKE-DOESNOTEXIST") is None


# ---------------------------------------------------------------------------
# §14.10/11/12 — replay, lineage, replay receipt
# ---------------------------------------------------------------------------


def test_10_11_12_replay_lineage_receipt(hermetic):
    original = make_run(hermetic)
    mission_id = original["run_record"]["mission_id"]
    authz = M.authorize_mission(
        mission_id=mission_id, authorized_by="replay-operator",
        scope="mission:replay", store_dir=hermetic["store"])

    replayed = M.replay_run(
        run_id=original["run_id"],
        authorization_reference=authz["authorization_reference"],
        store_dir=hermetic["store"], policy_path=POLICY)
    assert replayed["outcome"] == "success"

    # §14.10 replay produced a new run
    assert replayed["run_id"] != original["run_id"]
    assert replayed["run_id"].startswith("INTAKE-")

    # §14.11 lineage
    assert replayed["parent_run_id"] == original["run_id"]
    assert replayed["replay_of"] == original["run_id"]
    assert replayed["run_record"]["parent_run_id"] == original["run_id"]
    registry = MissionStore(hermetic["store"]).read_registry()
    links = [e for e in registry if e["event"] == "replay"]
    assert len(links) == 1
    assert links[0]["original_run_id"] == original["run_id"]
    assert links[0]["replay_run_id"] == replayed["run_id"]

    # §14.12 replay receipt is new and references the original
    envelope = replayed["mission_receipt"]
    assert envelope["mission_receipt_id"] != \
        original["mission_receipt"]["mission_receipt_id"]
    assert envelope["parent_run_id"] == original["run_id"]
    assert envelope["replay_of"] == original["run_id"]
    assert verify_payload(_mission_receipt_sign_input(envelope),
                         envelope["signature"])


# ---------------------------------------------------------------------------
# §14.13 — original run immutability across replay
# ---------------------------------------------------------------------------


def test_13_original_run_immutability(hermetic):
    original = make_run(hermetic)
    tubz_before = Path(original["sealed"]["tubz_path"]).read_bytes()
    record_before = json.loads(
        (Path(hermetic["store"]) / ".miniconcierge" / "missions" / "runs"
         / f"{original['run_id']}.json").read_text())
    receipt_before = json.loads(
        (Path(hermetic["store"]) / ".miniconcierge" / "missions" / "receipts"
         / f"{original['run_id']}.json").read_text())

    authz = M.authorize_mission(
        mission_id=original["run_record"]["mission_id"],
        authorized_by="replay-operator", scope="mission:replay",
        store_dir=hermetic["store"])
    M.replay_run(run_id=original["run_id"],
                 authorization_reference=authz["authorization_reference"],
                 store_dir=hermetic["store"], policy_path=POLICY)

    assert Path(original["sealed"]["tubz_path"]).read_bytes() == tubz_before
    record_after = MissionStore(hermetic["store"]).get_run(original["run_id"])
    assert record_after == record_before
    receipt_after = MissionStore(hermetic["store"]).get_mission_receipt(
        original["run_id"])
    assert receipt_after == receipt_before


# ---------------------------------------------------------------------------
# §14.14 — tampered TUBz rejection
# ---------------------------------------------------------------------------


def test_14_tampered_tubz_rejection(hermetic):
    result = make_run(hermetic)
    tubz = Path(result["sealed"]["tubz_path"])
    raw = bytearray(tubz.read_bytes())
    raw[len(raw) // 2] ^= 0xFF  # flip one byte
    tampered = hermetic["tmp"] / "tampered.tubz"
    tampered.write_bytes(bytes(raw))

    # Container-level corruption is rejected at the seal boundary (zip-level
    # errors for container damage, INTEGRITY_DRIFT for seal/geometry drift).
    with pytest.raises((IntegrityError, zipfile.BadZipFile, zlib.error)):
        extract_tubz(str(tampered), str(hermetic["tmp"] / "x"))
    # The mission surface normalizes every corruption into INTEGRITY_DRIFT.
    with pytest.raises(IntegrityError, match="INTEGRITY_DRIFT"):
        M.extract_verified_capsule(str(tampered),
                                   str(hermetic["tmp"] / "x2"))

    # The mission verify path reports the drift instead of passing.
    store = MissionStore(hermetic["store"])
    record = store.get_run(result["run_id"])
    record = dict(record, tubz_ref=str(tampered))
    store.save_run(record)
    verdict = M.verify_run_integrity(store_dir=hermetic["store"],
                                     run_id=result["run_id"])
    assert verdict["ok"] is False
    assert any("INTEGRITY_DRIFT" in c["detail"]
               for c in verdict["checks"] if not c["passed"])

    # Replay of a tampered capsule fails closed before any execution.
    authz = M.authorize_mission(
        mission_id=result["run_record"]["mission_id"],
        authorized_by="replay-operator", scope="mission:replay",
        store_dir=hermetic["store"])
    with pytest.raises(IntegrityError, match="INTEGRITY_DRIFT"):
        M.replay_run(run_id=result["run_id"],
                     authorization_reference=authz["authorization_reference"],
                     store_dir=hermetic["store"], policy_path=POLICY)


# ---------------------------------------------------------------------------
# §14.15 — missing artifact detection
# ---------------------------------------------------------------------------


def test_15_missing_artifact_detection(hermetic):
    result = make_run(hermetic)
    tubz = Path(result["sealed"]["tubz_path"])

    # Remove a payload file from the capsule: the WORM seal must reject it.
    stripped = hermetic["tmp"] / "stripped.tubz"
    with zipfile.ZipFile(tubz, "r") as zin:
        with zipfile.ZipFile(stripped, "w",
                             compression=zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                if item.filename == "payload/artifacts.json":
                    continue  # artifact evidence removed
                zout.writestr(item, zin.read(item.filename))

    with pytest.raises(IntegrityError, match="INTEGRITY_DRIFT"):
        extract_tubz(str(stripped), str(hermetic["tmp"] / "y"))


# ---------------------------------------------------------------------------
# §14.16/17 — Qdrant index rebuild; loss does not destroy canonical history
# ---------------------------------------------------------------------------


def test_16_17_index_rebuild_and_loss(hermetic):
    original = make_run(hermetic)
    store = MissionStore(hermetic["store"])
    idx = RunIndex(store)
    assert idx.production_ready is False  # honest: no production Qdrant
    status = idx.status()
    assert status["production_ready"] is False
    assert "qdrant" in status["backend"] or status["backend"] == "local-json"

    idx.index_run(original["run_record"])
    snapshot_before = idx.snapshot()
    assert len(snapshot_before) == 1
    assert snapshot_before[0]["run_id"] == original["run_id"]
    assert snapshot_before[0]["tubz_digest"] == original["tubz_digest"]
    assert snapshot_before[0]["verification_status"] == "passed"

    # §14.16 wipe -> deterministic rebuild -> identical documents.
    idx.wipe()
    assert idx.snapshot() == []
    rebuilt = idx.rebuild()
    assert rebuilt["documents"] == 1
    assert idx.snapshot() == snapshot_before

    # §14.17 index file loss does not destroy canonical history.
    idx.path.unlink()
    fresh_store = MissionStore(hermetic["store"])
    assert fresh_store.get_run(original["run_id"])["tubz_digest"] == \
        original["tubz_digest"]
    assert fresh_store.get_mission_receipt(original["run_id"]) is not None
    fresh_idx = RunIndex(fresh_store)
    assert fresh_idx.rebuild()["documents"] == 1
    assert fresh_idx.snapshot() == snapshot_before


# ---------------------------------------------------------------------------
# §14.18 — unauthorized execution rejection
# ---------------------------------------------------------------------------


def test_18_unauthorized_execution_rejection(hermetic):
    mission = M.create_mission(name="locked", intent=INTENT,
                               store_dir=hermetic["store"])
    entered = []

    def _must_not_run(dag, guard):
        entered.append(True)
        return M._default_executor(dag, guard)

    # No authorization at all.
    with pytest.raises(M.AuthorizationError):
        M.run_mission(mission_id=mission["mission_id"],
                      authorization_reference="AUTH-00000000000000000000000000",
                      dag=make_dag(), store_dir=hermetic["store"],
                      policy_path=POLICY, executor_fn=_must_not_run)
    # Forged reference.
    with pytest.raises(M.AuthorizationError, match="[Ff]orged|unknown"):
        M.run_mission(mission_id=mission["mission_id"],
                      authorization_reference="AUTH-9Z9Z9Z9Z9Z9Z9Z9Z9Z9Z9Z9Z9Z",
                      dag=make_dag(), store_dir=hermetic["store"],
                      policy_path=POLICY, executor_fn=_must_not_run)
    # Cross-mission reference: authorization issued for a different mission.
    other, other_authz = make_mission(hermetic)
    with pytest.raises(M.AuthorizationError):
        M.run_mission(mission_id=mission["mission_id"],
                      authorization_reference=other_authz[
                          "authorization_reference"],
                      dag=make_dag(), store_dir=hermetic["store"],
                      policy_path=POLICY, executor_fn=_must_not_run)
    # Unknown mission entirely.
    with pytest.raises(M.MissionError):
        M.run_mission(mission_id="MISSION-DOESNOTEXIST",
                      authorization_reference="AUTH-X",
                      dag=make_dag(), store_dir=hermetic["store"],
                      policy_path=POLICY, executor_fn=_must_not_run)
    assert not entered, "executor entered without authorization"
    assert MissionStore(hermetic["store"]).all_runs() == []


# ---------------------------------------------------------------------------
# §14.19a — governance bypass rejection (fabricated ALLOW)
# ---------------------------------------------------------------------------


def test_19a_governance_bypass_fabricated_allow(hermetic):
    # Drive the S1 phases manually with a REAL governance decision, then
    # attempt to seal with a fabricated {"decision": "ALLOW"} dict.
    dag = make_dag()
    run_id = L.mint_run_id()
    real_governance = L.decide(run_id=run_id, intent=INTENT, dag=dag,
                               policy_path=POLICY)
    assert real_governance["decision"] == "ALLOW"

    from mini_concierge.cli.core.memory_guard import (
        ExecutionState, ExecutionStateGuard)
    from mini_concierge.cli.core.orchestrator import ExecutorAgent
    events, payloads = [], {}
    gov_payload = {"decision": "ALLOW",
                   "granted_effect_ceiling": "READ",
                   "policy_id": real_governance["policy_id"]}
    events.append(L.make_event(run_id, 1, "governance", "governance_recorded",
                               None, None, gov_payload))
    payloads[1] = gov_payload
    guard = ExecutionStateGuard()
    guard.transition_to(ExecutionState.CompilingDAG)
    guard.transition_to(ExecutionState.DAGCompiled)
    execution_log = ExecutorAgent(dry_run=False).execute_dag(dag, guard)
    events, payloads, artifacts = L.build_canonical_events(
        run_id, dag, execution_log, events, payloads)
    verification = L.verify_run(
        run_id=run_id, dag=dag, events=events, payloads=payloads,
        artifacts=artifacts, execution_log=execution_log,
        trace_hash=L.canonical_trace_hash(events))
    assert verification["status"] == "passed"

    store = Path(hermetic["store"])
    forged = {"decision": "ALLOW"}  # no decide() signature
    sealed = L.seal_run(
        run_id=run_id, intent=INTENT, dag=dag, events=events,
        payloads=payloads, artifacts=artifacts, execution_log=execution_log,
        verification=verification, governance=forged, store_dir=str(store))
    assert sealed["outcome"] == "failed"
    assert sealed["reason"] == "governance_untrusted"
    assert Path(sealed["tombstone"]).is_file()
    assert not list(store.glob(f"{run_id}.tubz")), \
        "no capsule may be sealed on fabricated governance"


# ---------------------------------------------------------------------------
# §14.19b — replay must not skip governance
# ---------------------------------------------------------------------------


def test_19b_replay_governance_not_skipped(hermetic, monkeypatch):
    original = make_run(hermetic)
    store = MissionStore(hermetic["store"])
    decided_for: list[str] = []
    orig_decide = L.decide

    def _spying_decide(**kwargs):
        decided_for.append(kwargs["run_id"])
        return orig_decide(**kwargs)

    monkeypatch.setattr(L, "decide", _spying_decide)
    authz = M.authorize_mission(
        mission_id=original["run_record"]["mission_id"],
        authorized_by="replay-operator", scope="mission:replay",
        store_dir=hermetic["store"])
    replayed = M.replay_run(
        run_id=original["run_id"],
        authorization_reference=authz["authorization_reference"],
        store_dir=hermetic["store"], policy_path=POLICY)
    assert replayed["outcome"] == "success"
    # Governance was decided fresh for the NEW run id — never inherited.
    assert decided_for == [replayed["run_id"]]
    assert replayed["governance"]["run_id"] == replayed["run_id"]
    assert L.verify_governance_decision(replayed["governance"]) is True


def test_19b_replay_honors_live_deny(hermetic, monkeypatch):
    """Even with a valid original ALLOW, a live DENY stops the replay."""
    original = make_run(hermetic)
    orig_decide = L.decide

    def _deny_decide(**kwargs):
        rec = orig_decide(**kwargs)
        rec["decision"] = "DENY"
        unsigned = {f: rec[f] for f in L._GOVERNANCE_DECISION_FIELDS}
        rec["signature"] = sign_payload(L.canonical_json_bytes(unsigned))
        return rec

    monkeypatch.setattr(L, "decide", _deny_decide)
    authz = M.authorize_mission(
        mission_id=original["run_record"]["mission_id"],
        authorized_by="replay-operator", scope="mission:replay",
        store_dir=hermetic["store"])
    replayed = M.replay_run(
        run_id=original["run_id"],
        authorization_reference=authz["authorization_reference"],
        store_dir=hermetic["store"], policy_path=POLICY)
    assert replayed["outcome"] == "denied"
    assert replayed["governance"]["decision"] == "DENY"
    # No new run record, no new capsule for the denied replay.
    store = MissionStore(hermetic["store"])
    assert len(store.all_runs()) == 1


# ---------------------------------------------------------------------------
# §14.19c — NON_REPLAYABLE refuses replay, fail-closed
# ---------------------------------------------------------------------------


def test_19c_non_replayable_refuses(hermetic):
    # Unit: classification from insufficient evidence.
    dag = make_dag()
    cls, reason = M.classify_replayability(dag, [])
    assert cls == "NON_REPLAYABLE"
    log = [{"node_id": "n1", "status": "COMPLETED"},
           {"node_id": "n2", "status": "FAILED"}]
    cls, _ = M.classify_replayability(dag, log)
    assert cls == "NON_REPLAYABLE"
    # Unit: external action -> CONTROLLED.
    dag2 = ExecutionDag(
        dagId="DAG-EXT", nodes=[
            DagNode(nodeId="w1", type="SystemAction",
                    action="web:fetch-url", inputs={"url": "https://x"}),
        ], edges=[])
    cls, _ = M.classify_replayability(
        dag2, [{"node_id": "w1", "status": "COMPLETED"}])
    assert cls == "CONTROLLED"
    cls, _ = M.classify_replayability(
        make_dag(),
        [{"node_id": n.nodeId, "status": "COMPLETED"}
         for n in make_dag().nodes])
    assert cls == "DETERMINISTIC"

    # Integration: a stored NON_REPLAYABLE record refuses replay.
    original = make_run(hermetic)
    store = MissionStore(hermetic["store"])
    record = dict(store.get_run(original["run_id"]))
    record["replayability"] = "NON_REPLAYABLE"
    record["replayability_reason"] = "unit-test forced"
    store.save_run(record)
    authz = M.authorize_mission(
        mission_id=original["run_record"]["mission_id"],
        authorized_by="replay-operator", scope="mission:replay",
        store_dir=hermetic["store"])
    with pytest.raises(M.ReplayError, match="NON_REPLAYABLE"):
        M.replay_run(run_id=original["run_id"],
                     authorization_reference=authz["authorization_reference"],
                     store_dir=hermetic["store"], policy_path=POLICY)
    assert len(store.all_runs()) == 1


# ---------------------------------------------------------------------------
# §14.20 — verification failure -> no VERIFIED receipt/tubz
# ---------------------------------------------------------------------------


def test_20_verification_failure_no_verified(hermetic):
    def _failing_executor(dag, guard):
        return [{"node_id": n.nodeId, "status": "FAILED",
                 "result": {"error": "boom"}} for n in dag.nodes]

    mission, authz = make_mission(hermetic)
    result = M.run_mission(
        mission_id=mission["mission_id"],
        authorization_reference=authz["authorization_reference"],
        dag=make_dag(), store_dir=hermetic["store"], policy_path=POLICY,
        executor_fn=_failing_executor)
    assert result["outcome"] == "failed"
    assert result["reason"] == "verification_failed"
    store_dir = Path(hermetic["store"])
    tombstone = store_dir / f"{result['run_id']}_REVERT.json"
    assert tombstone.is_file()
    assert not list(store_dir.glob(f"{result['run_id']}.tubz"))
    # No RunRecord and no mission receipt for the failed run.
    store = MissionStore(hermetic["store"])
    assert store.get_run(result["run_id"]) is None
    assert store.get_mission_receipt(result["run_id"]) is None


# ---------------------------------------------------------------------------
# MANDATORY ADVERSARIAL TEST — the mission/replay surface must not become
# an alternate authorization pathway.
# ---------------------------------------------------------------------------


def test_adversarial_no_alternate_authorization_pathway(hermetic, monkeypatch):
    """(a) fabricated governance -> seal fails closed.
    (b) replay cannot skip decide(): governance is re-decided live;
        a tampered capsule and a forged authorization reference are both
        rejected before any execution."""
    original = make_run(hermetic)
    mission_id = original["run_record"]["mission_id"]

    # (a) direct seal_run with fabricated {"decision": "ALLOW"}.
    dag = make_dag()
    run_id = L.mint_run_id()
    gov = L.decide(run_id=run_id, intent=INTENT, dag=dag, policy_path=POLICY)
    events, payloads = [], {}
    gp = {"decision": gov["decision"],
          "granted_effect_ceiling": gov["granted_effect_ceiling"],
          "policy_id": gov["policy_id"]}
    events.append(L.make_event(run_id, 1, "governance", "governance_recorded",
                               None, None, gp))
    payloads[1] = gp
    from mini_concierge.cli.core.memory_guard import (
        ExecutionState, ExecutionStateGuard)
    from mini_concierge.cli.core.orchestrator import ExecutorAgent
    guard = ExecutionStateGuard()
    guard.transition_to(ExecutionState.CompilingDAG)
    guard.transition_to(ExecutionState.DAGCompiled)
    elog = ExecutorAgent(dry_run=False).execute_dag(dag, guard)
    events, payloads, artifacts = L.build_canonical_events(
        run_id, dag, elog, events, payloads)
    verification = L.verify_run(
        run_id=run_id, dag=dag, events=events, payloads=payloads,
        artifacts=artifacts, execution_log=elog,
        trace_hash=L.canonical_trace_hash(events))
    forged_gov = {"decision": "ALLOW", "policy_id": gov["policy_id"]}
    sealed = L.seal_run(
        run_id=run_id, intent=INTENT, dag=dag, events=events,
        payloads=payloads, artifacts=artifacts, execution_log=elog,
        verification=verification, governance=forged_gov,
        store_dir=hermetic["store"])
    assert sealed["outcome"] == "failed"
    assert sealed["reason"] == "governance_untrusted"
    assert not list(Path(hermetic["store"]).glob(f"{run_id}.tubz"))

    # (b1) replay with a forged authorization reference -> rejected, and the
    # executor is never entered.
    entered = []
    orig_exec = M._default_executor

    def _spy_exec(d, g):
        entered.append(True)
        return orig_exec(d, g)

    monkeypatch.setattr(M, "_default_executor", _spy_exec)
    with pytest.raises(M.AuthorizationError):
        M.replay_run(run_id=original["run_id"],
                     authorization_reference="AUTH-FORGED000000000000000000",
                     store_dir=hermetic["store"], policy_path=POLICY)
    assert not entered

    # (b2) replay of a byte-tampered capsule -> INTEGRITY_DRIFT, no execution.
    tubz = Path(original["sealed"]["tubz_path"])
    raw = bytearray(tubz.read_bytes())
    raw[100] ^= 0x01
    tampered = hermetic["tmp"] / "evil.tubz"
    tampered.write_bytes(bytes(raw))
    authz = M.authorize_mission(
        mission_id=mission_id, authorized_by="replay-operator",
        scope="mission:replay", store_dir=hermetic["store"])
    with pytest.raises(IntegrityError, match="INTEGRITY_DRIFT"):
        M.replay_run(tubz_path=str(tampered),
                     authorization_reference=authz["authorization_reference"],
                     store_dir=hermetic["store"], policy_path=POLICY)
    assert not entered

    # (b3) capsule substitution: a validly-sealed DIFFERENT capsule at the
    # recorded tubz_ref is detected by the manifest-digest binding.
    other = make_run(hermetic)
    entered.clear()  # the legitimate run above entered the spied executor
    store = MissionStore(hermetic["store"])
    record = dict(store.get_run(original["run_id"]))
    record["tubz_ref"] = other["sealed"]["tubz_path"]
    store.save_run(record)
    with pytest.raises(M.ReplayError, match="[Dd]igest mismatch"):
        M.replay_run(run_id=original["run_id"],
                     authorization_reference=authz["authorization_reference"],
                     store_dir=hermetic["store"], policy_path=POLICY)
    assert not entered


# ---------------------------------------------------------------------------
# CLI surface — every command backed by a real capability
# ---------------------------------------------------------------------------


def test_cli_mission_surface(hermetic):
    runner = CliRunner()
    store = hermetic["store"]
    dag_file = hermetic["tmp"] / "dag.json"
    dag_file.write_text(
        make_dag().model_dump_json(), encoding="utf-8")

    res = runner.invoke(mission_app, ["create", "--name", "cli-m",
                                     "--intent", INTENT, "--store", store,
                                     "--json"])
    assert res.exit_code == 0, res.output
    mission_id = json.loads(res.output)["mission_id"]

    res = runner.invoke(mission_app, ["inspect", mission_id,
                                     "--store", store, "--json"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.output)["mission_id"] == mission_id

    res = runner.invoke(mission_app, ["run", mission_id, "--dag", str(dag_file),
                                     "--by", "cli-op", "--store", store,
                                     "--policy", POLICY, "--json"])
    assert res.exit_code == 0, res.output
    run_id = json.loads(res.output)["run_id"]

    res = runner.invoke(mission_app, ["run-show", run_id,
                                     "--store", store, "--json"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.output)["run_id"] == run_id

    res = runner.invoke(mission_app, ["run-receipt", run_id,
                                     "--store", store, "--json"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.output)["run_id"] == run_id

    res = runner.invoke(mission_app, ["run-verify", run_id,
                                     "--store", store, "--json"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.output)["ok"] is True

    out_tubz = hermetic["tmp"] / "exported.tubz"
    res = runner.invoke(mission_app, ["run-export", run_id, "--out",
                                     str(out_tubz), "--store", store,
                                     "--json"])
    assert res.exit_code == 0, res.output
    assert out_tubz.is_file()

    res = runner.invoke(mission_app, ["run-replay", run_id, "--by", "cli-op",
                                     "--store", store, "--policy", POLICY,
                                     "--json"])
    assert res.exit_code == 0, res.output
    payload = json.loads(res.output)
    assert payload["replay_of"] == run_id
    assert payload["replay_run_id"] != run_id

    res = runner.invoke(mission_app, ["tubz-verify", str(out_tubz), "--json"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.output)["ok"] is True

    res = runner.invoke(mission_app, ["index-status", "--store", store,
                                     "--json"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.output)["production_ready"] is False

    res = runner.invoke(mission_app, ["index-rebuild", "--store", store,
                                     "--json"])
    assert res.exit_code == 0, res.output
    assert json.loads(res.output)["documents"] == 2
