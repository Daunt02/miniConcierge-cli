"""Revenue corridor tests — opportunity -> mission -> receipt (DRY-RUN).

All tests are hermetic: fresh Ed25519 keypair per test via env vars, CWD
isolated to tmp_path (away from the repo keystore), no network, no real
buyer contact, no money movement.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from mini_concierge.cli.core import lifecycle as L
from mini_concierge.cli.core import mission as M
from mini_concierge.cli.core import revenue as R
from mini_concierge.cli.core.crypto import generate_keypair, verify_payload
from mini_concierge.cli.core.dag_ir import DagNode, ExecutionDag
from mini_concierge.cli.core.gate_engine import run_gate_sequence
from mini_concierge.cli.core.mission_store import MissionStore

REPO = Path(__file__).resolve().parents[1]
POLICY = str(REPO / "policy.toml")


@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    """Isolate CWD (keystore/registry) and install a fresh Ed25519 keypair."""
    monkeypatch.chdir(tmp_path)
    priv, pub = generate_keypair()
    privp = tmp_path / "rev_priv.pem"
    pubp = tmp_path / "rev_pub.pem"
    privp.write_bytes(priv)
    pubp.write_bytes(pub)
    monkeypatch.setenv("MINICONCIERGE_PRIVATE_KEY_PEM", str(privp))
    monkeypatch.setenv("MINICONCIERGE_PUBLIC_KEY_PEM", str(pubp))
    return {"store": str(tmp_path / "store")}


def _b_descriptor(**kw):
    d = {
        "source": "synthetic",
        "buyer": "Acme Widgets",
        "problem": (
            "Business receives inbound leads and wants automated "
            "qualification, CRM insertion, notification, and follow-up."
        ),
        "requested_capability": "n8n/Make lead pipeline",
        "requested_stack": "n8n",
        "budget": {"amount": 1500, "currency": "USD", "type": "fixed"},
        "urgency": "normal",
        "recurring_potential": False,
        "determinism": "MIXED",
        "evidence": ["synthetic validation descriptor"],
    }
    d.update(kw)
    return d


# ---------------------------------------------------------------------------
# Classifier
# ---------------------------------------------------------------------------


def test_classifier_b_micro_build():
    cls, rationale = R.classify_commercial_class(_b_descriptor())
    assert cls == "B"
    assert rationale


def test_classifier_d_recurring():
    cls, _ = R.classify_commercial_class(
        _b_descriptor(recurring_potential=True, budget={"amount": 20000})
    )
    assert cls == "D"


def test_classifier_e_white_label():
    cls, _ = R.classify_commercial_class(
        _b_descriptor(requested_stack="white-label n8n delivery",
                      budget={"amount": 20000})
    )
    assert cls == "E"


def test_classifier_a_small_repair():
    cls, _ = R.classify_commercial_class(
        _b_descriptor(
            problem="CRM webhook broken; needs diagnostic and repair",
            budget={"amount": 300, "currency": "USD", "type": "fixed"},
        )
    )
    assert cls == "A"


def test_classifier_c_implementation():
    cls, _ = R.classify_commercial_class(
        _b_descriptor(budget={"amount": 12000, "currency": "USD", "type": "fixed"})
    )
    assert cls == "C"


# ---------------------------------------------------------------------------
# scan -> inspect round trip
# ---------------------------------------------------------------------------


def test_scan_inspect_round_trip(hermetic):
    store = hermetic["store"]
    opps = R.scan_opportunities([_b_descriptor()], store)
    assert len(opps) == 1
    opp = opps[0]
    assert opp["id"].startswith("OPP-")
    assert opp["status"] == "INTAKE"

    read_back = MissionStore(store).get_opportunity(opp["id"])
    assert read_back is not None
    assert read_back["problem"] == opp["problem"]
    assert read_back["status"] == "INTAKE"

    events = [
        e for e in MissionStore(store).read_registry()
        if e.get("event") == "opportunity.intaked"
    ]
    assert any(e.get("opportunity_id") == opp["id"] for e in events)


def test_scan_rejects_bad_intake(hermetic):
    with pytest.raises(ValueError, match="C0-invalid intake"):
        R.scan_opportunities([{"source": "x"}], hermetic["store"])


# ---------------------------------------------------------------------------
# qualify -> QUALIFIED with 5 gates allowed and 5 sentinel stages
# ---------------------------------------------------------------------------


def test_qualify_all_gates_allowed(hermetic):
    store = hermetic["store"]
    opp = R.scan_opportunities([_b_descriptor()], store)[0]

    result = R.qualify_opportunity(opp["id"], store)
    qualified = result["opportunity"]
    assert qualified["status"] == "QUALIFIED"
    assert qualified["commercial_class"] == "B"

    stages = result["sentinel"]
    assert [s["stage"] for s in stages] == [
        "OBSERVE", "EXPLAIN", "GOVERN", "VERIFY", "TRUST",
    ]
    govern = next(s for s in stages if s["stage"] == "GOVERN")
    assert govern["evidence"]["decision"] == "allow"
    assert len(govern["evidence"]["gates"]) == 5
    assert all(g["allowed"] for g in govern["evidence"]["gates"])
    assert [g["gate"] for g in govern["evidence"]["gates"]] == [
        "C0", "C1", "C2", "C3", "C4",
    ]

    cards = R.gate_cards(qualified)
    assert len(cards) == 5
    for card in cards:
        assert set(card) == {"gate", "input", "operation", "decision", "receipt"}
        assert card["decision"]["allowed"] is True
        assert card["operation"].startswith("gate_engine.")
    assert cards[0]["operation"] == "gate_engine.C0_intake"


# ---------------------------------------------------------------------------
# propose -> sha256 recompute ok + signature verifies
# ---------------------------------------------------------------------------


def test_propose_artifact_integrity(hermetic):
    store = hermetic["store"]
    opp = R.scan_opportunities([_b_descriptor()], store)[0]
    R.qualify_opportunity(opp["id"], store)

    result = R.propose_opportunity(opp["id"], store)
    manifest = result["artifact"]
    assert result["opportunity"]["status"] == "PROPOSED"

    artifact_dir = (
        Path(store) / ".miniconcierge" / "revenue" / "artifacts" / opp["id"]
    )
    proposal_bytes = (artifact_dir / "proposal.md").read_bytes()
    assert hashlib.sha256(proposal_bytes).hexdigest() == manifest["sha256"]

    unsigned = {k: v for k, v in manifest.items() if k != "signature"}
    assert verify_payload(
        L.canonical_json_bytes(unsigned), manifest["signature"]
    )

    # Sentinel VERIFY stage must now see the artifact and pass.
    stages = R.sentinel_pass(
        MissionStore(store).get_opportunity(opp["id"]), store
    )
    verify_stage = next(s for s in stages if s["stage"] == "VERIFY")
    assert verify_stage["status"] == "ok"

# ---------------------------------------------------------------------------
# X2 regression — artifact byte identity (MINICONCIERGE-RELIABILITY-INVESTIGATION-001)
# ---------------------------------------------------------------------------


def _windows_write_text(self, data, encoding=None, errors=None, newline=None):
    """Path.write_text with Windows newline translation.

    On Windows, write_text with newline=None translates "\\n" to
    os.linesep ("\\r\\n"); newline="\\r\\n" reproduces exactly that
    translation on any platform.
    """
    with open(
        self, "w", encoding=encoding or "utf-8", errors=errors, newline="\r\n"
    ) as f:
        return f.write(data)


def _propose_and_read(hermetic):
    store = hermetic["store"]
    opp = R.scan_opportunities([_b_descriptor()], store)[0]
    R.qualify_opportunity(opp["id"], store)
    result = R.propose_opportunity(opp["id"], store)
    manifest = result["artifact"]
    artifact_dir = (
        Path(store) / ".miniconcierge" / "revenue" / "artifacts" / opp["id"]
    )
    return opp, manifest, artifact_dir


def _verify_check(store, opp_id, name):
    stages = R.sentinel_pass(MissionStore(store).get_opportunity(opp_id), store)
    verify_stage = next(s for s in stages if s["stage"] == "VERIFY")
    return next(
        c for c in verify_stage["evidence"]["checks"] if c["name"] == name
    )


def test_proposal_artifact_bytes_are_exact(hermetic):
    """X2 regression (byte identity): the written proposal bytes are the
    hashed bytes — LF only, digest recomputes, sentinel VERIFY agrees."""
    opp, manifest, artifact_dir = _propose_and_read(hermetic)
    proposal_bytes = (artifact_dir / "proposal.md").read_bytes()
    assert b"\r\n" not in proposal_bytes
    assert hashlib.sha256(proposal_bytes).hexdigest() == manifest["sha256"]
    check = _verify_check(
        hermetic["store"], opp["id"], "artifact_digest_recomputes"
    )
    assert check["passed"] is True


def test_proposal_artifact_survives_windows_newline_translation(
    hermetic, monkeypatch
):
    """X2 regression (simulated Windows write): even when Path.write_text
    performs Windows CRLF translation, the artifact bytes must remain the
    hashed bytes. Fails pre-fix on every platform (reproduces the hosted
    failure); passes post-fix because the artifact write no longer goes
    through text-mode translation."""
    monkeypatch.setattr(Path, "write_text", _windows_write_text)
    opp, manifest, artifact_dir = _propose_and_read(hermetic)
    proposal_bytes = (artifact_dir / "proposal.md").read_bytes()
    assert b"\r\n" not in proposal_bytes
    assert hashlib.sha256(proposal_bytes).hexdigest() == manifest["sha256"]
    check = _verify_check(
        hermetic["store"], opp["id"], "artifact_digest_recomputes"
    )
    assert check["passed"] is True

# ---------------------------------------------------------------------------
# authorize -> mission + AUTH linked
# ---------------------------------------------------------------------------


def test_authorize_links_mission(hermetic):
    store = hermetic["store"]
    opp = R.scan_opportunities([_b_descriptor()], store)[0]
    R.qualify_opportunity(opp["id"], store)
    R.propose_opportunity(opp["id"], store)

    result = R.authorize_opportunity(opp["id"], by="operator", store_dir=store)
    linked = result["opportunity"]
    assert linked["status"] == "AUTHORIZED"
    assert linked["mission_id"] == result["mission"]["mission_id"]
    assert linked["mission_id"].startswith("MISSION-")
    assert linked["authorization_reference"].startswith("AUTH-")

    mission = MissionStore(store).get_mission(linked["mission_id"])
    assert mission is not None
    assert any(
        a["authorization_reference"] == linked["authorization_reference"]
        for a in mission["authorizations"]
    )


# ---------------------------------------------------------------------------
# Full dry-run: mission run -> verify -> lineage
# ---------------------------------------------------------------------------


def test_full_dry_run_end_to_end(hermetic):
    store = hermetic["store"]
    opp = R.scan_opportunities([_b_descriptor()], store)[0]
    R.qualify_opportunity(opp["id"], store)
    R.propose_opportunity(opp["id"], store)
    auth = R.authorize_opportunity(opp["id"], by="operator", store_dir=store)
    opp = auth["opportunity"]
    dag = R.compile_revenue_dag(opp)

    result = M.run_mission(
        mission_id=opp["mission_id"],
        authorization_reference=opp["authorization_reference"],
        dag=dag,
        store_dir=store,
        policy_path=POLICY,
        executor_fn=R.dry_run_executor,
    )
    assert result["outcome"] == "success"
    run_id = result["run_id"]

    linked = R.link_run(opp["id"], run_id, store)
    assert linked["status"] == "EXECUTED"

    integrity = M.verify_run_integrity(store_dir=store, run_id=run_id)
    assert integrity["ok"] is True

    lin = R.opportunity_lineage(opp["id"], store)
    assert lin["mission"]["mission_id"] == opp["mission_id"]
    assert any(r["run_id"] == run_id for r in lin["runs"])
    assert lin["artifact"]["artifact_id"] == opp["artifact_id"]
    assert lin["registry_events"]

    # Sentinel TRUST stage must now find a valid trust anchor.
    stages = R.sentinel_pass(
        MissionStore(store).get_opportunity(opp["id"]), store
    )
    trust = next(s for s in stages if s["stage"] == "TRUST")
    assert trust["status"] == "ok"


# ---------------------------------------------------------------------------
# Negative: fail-closed C0 denial
# ---------------------------------------------------------------------------


def test_c0_denies_drop_action():
    dag = ExecutionDag(
        dagId="DAG-HOSTILE",
        nodes=[
            DagNode(
                nodeId="n1",
                type="SystemAction",
                action="DROP TABLE customers",
                inputs={},
            )
        ],
        edges=[],
    )
    capsule, trace = run_gate_sequence(dag)
    assert capsule is None
    assert trace[0]["stage"] == "C0"
    assert trace[0]["allowed"] is False
    assert trace[0].get("error_receipt")
    # Fail closed: later gates never evaluated.
    assert [t["stage"] for t in trace] == ["C0"]
