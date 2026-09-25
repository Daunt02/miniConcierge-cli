"""MUSE-MC-TUBZ-001 — end-to-end acceptance test.

CREATE MISSION -> AUTHORIZE -> RUN -> CAPTURE -> VERIFY -> RECEIPT ->
.TUBZ -> PERSIST -> RETRIEVE -> VERIFY INTEGRITY -> REPLAY -> NEW RUN ->
NEW RECEIPT -> COMPARE ORIGINAL <-> REPLAY

Real filesystem artifacts throughout (tmp store dir).  Asserts:
original .tubz byte-identical post-replay, new run_id, parent_run_id
lineage, new receipt referencing the original, trace hashes compared and
reported (identity/lineage fields match exactly; trace hashes differ
because the replay carries a new run id — the comparison is evidence,
not an equality claim).
"""

from __future__ import annotations

import json
from pathlib import Path

from mini_concierge.cli.core import lifecycle as L
from mini_concierge.cli.core import mission as M
from mini_concierge.cli.core.crypto import generate_keypair, verify_payload
from mini_concierge.cli.core.dag_ir import DagEdge, DagNode, ExecutionDag
from mini_concierge.cli.core.mission_store import MissionStore

REPO = Path(__file__).resolve().parents[1]
POLICY = str(REPO / "policy.toml")


def _hermetic_keypair(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    priv, pub = generate_keypair()
    (tmp_path / "priv.pem").write_bytes(priv)
    (tmp_path / "pub.pem").write_bytes(pub)
    monkeypatch.setenv("MINICONCIERGE_PRIVATE_KEY_PEM",
                       str(tmp_path / "priv.pem"))
    monkeypatch.setenv("MINICONCIERGE_PUBLIC_KEY_PEM",
                       str(tmp_path / "pub.pem"))


def _dag() -> ExecutionDag:
    return ExecutionDag(
        dagId="DAG-TUBZ-ACCEPT",
        nodes=[
            DagNode(nodeId="n1", type="SystemAction", action="s1:collect",
                    inputs={"source": "accept-fixture"}),
            DagNode(nodeId="n2", type="SystemAction", action="s1:transform",
                    inputs={"op": "upper"}),
            DagNode(nodeId="n3", type="SystemAction", action="s1:emit",
                    inputs={"dest": "accept-fixture"}),
        ],
        edges=[
            DagEdge(sourceNodeId="n1", targetNodeId="n2"),
            DagEdge(sourceNodeId="n1", targetNodeId="n3"),
        ],
    )


def test_mc_tubz_001_acceptance(tmp_path, monkeypatch):
    _hermetic_keypair(tmp_path, monkeypatch)
    store = str(tmp_path / "accept-store")

    # CREATE MISSION
    mission = M.create_mission(
        name="acceptance", intent="Acceptance chain run.", store_dir=store)
    assert mission["mission_id"].startswith("MISSION-")

    # AUTHORIZE
    authz = M.authorize_mission(
        mission_id=mission["mission_id"], authorized_by="accept-op",
        scope="mission:execute", store_dir=store)
    assert authz["authorization_reference"].startswith("AUTH-")

    # RUN MINIConcierge (governed) -> CAPTURE -> VERIFY -> RECEIPT -> .TUBZ
    original = M.run_mission(
        mission_id=mission["mission_id"],
        authorization_reference=authz["authorization_reference"],
        dag=_dag(), store_dir=store, policy_path=POLICY)
    assert original["outcome"] == "success"
    run_id = original["run_id"]
    tubz_path = Path(original["sealed"]["tubz_path"])
    assert tubz_path.is_file()
    tubz_bytes_before = tubz_path.read_bytes()

    # RECEIPT: S1 canonical receipt + mission envelope, both verifiable.
    s1 = original["sealed"]["receipt"]
    assert list(s1.keys()) == list(L.RECEIPT_FIELDS)
    unsigned = {k: s1[k] for k in L.RECEIPT_FIELDS if k != "signature"}
    assert verify_payload(L.canonical_json_bytes(unsigned), s1["signature"])
    envelope = original["mission_receipt"]
    unsigned_m = {k: envelope[k] for k in M.MISSION_RECEIPT_FIELDS
                  if k != "signature"}
    assert verify_payload(L.canonical_json_bytes(unsigned_m),
                         envelope["signature"])

    # PERSIST -> RETRIEVE (fresh handle, no conversational context).
    fresh = MissionStore(store)
    record = fresh.get_run(run_id)
    assert record is not None
    assert record["tubz_digest"] == original["tubz_digest"]
    assert fresh.get_mission_receipt(run_id) == envelope

    # VERIFY INTEGRITY.
    verdict = M.verify_run_integrity(store_dir=store, run_id=run_id)
    assert verdict["ok"] is True, verdict["checks"]

    # REPLAY -> NEW RUN -> NEW RECEIPT.
    replay_authz = M.authorize_mission(
        mission_id=mission["mission_id"], authorized_by="accept-op",
        scope="mission:replay", store_dir=store)
    replayed = M.replay_run(
        run_id=run_id,
        authorization_reference=replay_authz["authorization_reference"],
        store_dir=store, policy_path=POLICY)
    assert replayed["outcome"] == "success"

    # COMPARE ORIGINAL <-> REPLAY.
    assert replayed["run_id"] != run_id
    assert replayed["parent_run_id"] == run_id
    assert replayed["replay_of"] == run_id
    assert replayed["run_record"]["parent_run_id"] == run_id

    new_envelope = replayed["mission_receipt"]
    assert new_envelope["mission_receipt_id"] != \
        envelope["mission_receipt_id"]
    assert new_envelope["parent_run_id"] == run_id
    assert new_envelope["replay_of"] == run_id
    assert new_envelope["s1_receipt_id"] != envelope["s1_receipt_id"]
    unsigned_n = {k: new_envelope[k] for k in M.MISSION_RECEIPT_FIELDS
                  if k != "signature"}
    assert verify_payload(L.canonical_json_bytes(unsigned_n),
                         new_envelope["signature"])

    # Original .tubz byte-identical post-replay (immutability).
    assert tubz_path.read_bytes() == tubz_bytes_before

    # Trace hashes compared and reported: both are valid 64-hex digests;
    # they differ because the replay carries a new run id (run_id is bound
    # into every event).  Identity/lineage fields match exactly.
    orig_hash = s1["trace_hash"]
    new_hash = replayed["sealed"]["receipt"]["trace_hash"]
    assert len(orig_hash) == 64 and len(new_hash) == 64
    assert orig_hash != new_hash
    assert replayed["sealed"]["receipt"]["run_id"] == replayed["run_id"]
    print(f"\noriginal trace_hash: {orig_hash}")
    print(f"replay   trace_hash: {new_hash}")
    print(f"original run_id: {run_id}")
    print(f"replay   run_id: {replayed['run_id']}")
    print(f"lineage: {run_id} -> {replayed['run_id']} "
          f"(parent_run_id verified)")

    # Both capsules independently verify.
    for rid in (run_id, replayed["run_id"]):
        v = M.verify_run_integrity(store_dir=store, run_id=rid)
        assert v["ok"] is True, (rid, v["checks"])
