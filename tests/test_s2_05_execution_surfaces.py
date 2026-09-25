"""S2-05 -- close or explicitly bound execution surfaces.

Proves the critical invariant:

    Muse-originated execution MUST NOT reach ExecutorAgent except through
    the canonical governed lifecycle (run_s1_lifecycle).

Covers:
  A. execution-surface inventory + classification (A/B/C/D/E),
  B. denylist identification of the known ungoverned kernel entry points,
  C. submit() refusing raw ExecutorAgent / run_workflow / DAGExecutor
     bindings even with a valid ALLOW membrane verdict (bypass attempts),
  D. the kernel-plane positive allowlist (unmarked executors refused),
  E. the sanctioned make_governed_muse_executor() allowed through and
     actually running the governed S1 lifecycle,
  F. the lazy bridge delegating enforcement to submit(),
  G. replay functionality retained (class C, not removed).

All verdict fixtures are generated in tmp_path (the adapter never authors
verdicts; the tests only author fixtures for the harness to consume).
"""
import functools
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytest

from cryptography.hazmat.primitives import serialization

from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.cli.core.execution_surfaces import (
    GOVERNED_LIFECYCLE_MARK,
    UNGOVERNED_SURFACE_MARK,
    SURFACE_INVENTORY,
    classify_surface,
    is_governed_muse_executor,
    make_governed_muse_executor,
    ungoverned_bypass_reason,
)
from mini_concierge.cli.core.governance_verify import (
    canonical_decision_bytes,
    fingerprint_of_pem,
)
from mini_concierge.cli.core.orchestrator import (
    BoundedAgentOrchestrator,
    DAGExecutor,
    ExecutorAgent,
)
from mini_concierge.muse_adapter import (
    build_request,
    sha,
    submit,
)
from mini_concierge.muse_lazy_bridge import (
    Interpretation,
    interpret_and_route,
)

# ---------------------------------------------------------------------------
# Test authority (mirrors test_muse_adapter.py): one hermetic Ed25519 keypair
# pinned for every membrane test via the autouse fixture.
# ---------------------------------------------------------------------------
_TEST_PRIV_PEM, _TEST_PUB_PEM = generate_keypair()
_TEST_PRIV = serialization.load_pem_private_key(_TEST_PRIV_PEM, password=None)
TEST_FP = fingerprint_of_pem(_TEST_PUB_PEM)
TEST_KEYRING = {TEST_FP: _TEST_PUB_PEM}
TEST_AUTHORITY = "miniconcierge.governor"


@pytest.fixture(autouse=True)
def _pin_test_authority(monkeypatch):
    import mini_concierge.muse_adapter as ma
    monkeypatch.setattr(ma, "resolve_governance_keyring",
                        lambda key_id="governance": dict(TEST_KEYRING))


NOW = datetime(2026, 9, 23, 14, 0, 0, tzinfo=timezone.utc)

REPO = Path(__file__).resolve().parents[1]
POLICY = str(REPO / "policy.toml")

KERNEL_ROW = {
    "id": "kernel.dagrun",
    "name": "Kernel DAG run (test)",
    "side_effect_level": "LOCAL-WRITE",
    "approval": "governance_ref required at Execute (exec-class)",
    "status": "AVAILABLE",
    "scope": "own VM",
    "execution_plane": "kernel",
}
ADAPTER_ROW = {
    "id": "test.read",
    "name": "Test read (capability-adapter plane)",
    "side_effect_level": "OUTWARD-READ",
    "approval": "governance_ref required at Execute (exec-class)",
    "status": "AVAILABLE",
    "scope": "test",
    # no execution_plane -> defaults to capability-adapter
}
ROWS = [KERNEL_ROW, ADAPTER_ROW]


def _signed_decision(decision_id, verdict):
    record = {
        "run_id": decision_id,
        "decision": verdict,
        "requested_effect_ceiling": "READ",
        "granted_effect_ceiling": "READ",
        "policy_id": "pol-test-s2-05",
        "gates": [{"gate": "test-harness", "result": "pass",
                   "detail": "signed fixture for the S2-05 harness"}],
        "civ_preflight_ref": None,
        "decided_at": NOW.isoformat(),
        "decider": TEST_AUTHORITY,
    }
    payload = canonical_decision_bytes(record)
    record["signature"] = _TEST_PRIV.sign(payload).hex()
    return record


def write_verdict(verdicts_dir, decision_id, verdict, request_id, operation,
                  scope):
    body = {
        "decision_id": decision_id,
        "verdict": verdict,
        "request_id": request_id,
        "operation": operation,
        "scope": scope,
        "constraints": {"time_bound_s": 60},
        "issued_by": TEST_AUTHORITY,
        "issued_at": NOW.isoformat(),
        "authority_id": TEST_AUTHORITY,
        "key_fingerprint": TEST_FP,
        "decision": _signed_decision(decision_id, verdict),
    }
    body["decision_hash"] = sha(
        {k: v for k, v in body.items() if k != "decision_hash"})
    with open(os.path.join(verdicts_dir, f"{decision_id}.json"), "w") as fh:
        json.dump(body, fh)
    return body


def make_request(request_id, operation, scope=None, decision_id=None,
                 decision_hash=None, parameters=None, verdict_body=None):
    raw = {
        "request_id": request_id,
        "operation": operation,
        "parameters": parameters or {},
        "scope": scope or {},
    }
    if decision_id is not None:
        gov = {"decision_id": decision_id, "decision_hash": decision_hash}
        if verdict_body is not None:
            gov["authority_id"] = verdict_body["authority_id"]
            gov["key_fingerprint"] = verdict_body["key_fingerprint"]
            gov["signature"] = verdict_body["decision"]["signature"]
        raw["governance_context"] = gov
    return build_request(raw)


def make_allow_request(verdicts_dir, request_id, operation, scope=None):
    body = write_verdict(verdicts_dir, request_id, "ALLOW", request_id,
                         operation, scope or {"mutation_level": "LOCAL-WRITE"})
    req = make_request(request_id, operation, scope=scope,
                       decision_id=request_id,
                       decision_hash=body["decision_hash"],
                       verdict_body=body)
    return req, body


@pytest.fixture()
def verdicts_dir(tmp_path):
    d = tmp_path / "verdicts"
    d.mkdir()
    return str(d)


@pytest.fixture()
def receipts_dir(tmp_path):
    d = tmp_path / "receipts"
    d.mkdir()
    return str(d)


@pytest.fixture()
def hermetic_s1(tmp_path, monkeypatch):
    """Isolate CWD and install a fresh Ed25519 keypair for the S1 run."""
    monkeypatch.chdir(tmp_path)
    priv, pub = generate_keypair()
    (tmp_path / "s1_priv.pem").write_bytes(priv)
    (tmp_path / "s1_pub.pem").write_bytes(pub)
    monkeypatch.setenv("MINICONCIERGE_PRIVATE_KEY_PEM",
                       str(tmp_path / "s1_priv.pem"))
    monkeypatch.setenv("MINICONCIERGE_PUBLIC_KEY_PEM",
                       str(tmp_path / "s1_pub.pem"))
    return tmp_path


# ---------------------------------------------------------------------------
# A. Inventory + classification
# ---------------------------------------------------------------------------

def test_inventory_covers_all_known_surfaces():
    by_name = {e["name"]: e for e in SURFACE_INVENTORY}
    assert by_name["run_s1_lifecycle"]["classification"] == "A"
    assert by_name["ExecutorAgent"]["classification"] == "B"
    assert by_name["BoundedAgentOrchestrator.run_workflow"]["classification"] == "E"
    assert by_name["DAGExecutor"]["classification"] == "E"
    assert by_name["execute_dag_replay"]["classification"] == "C"
    for entry in SURFACE_INVENTORY:
        assert entry["classification"] in ("A", "B", "C", "D", "E")
        assert entry["trust_boundary"]
        if entry["classification"] == "E":
            assert entry.get("removal_path"), entry["name"]
        if entry["classification"] == "C":
            assert entry.get("non_production") is True, entry["name"]
        if entry["classification"] == "D":
            assert entry.get("non_production") is True, entry["name"]
            assert entry["location"].startswith("tests/"), entry["name"]


def test_classify_surface_unknown_returns_none():
    assert classify_surface("no.such.surface") is None
    assert classify_surface("run_s1_lifecycle")["classification"] == "A"


def test_deprecated_surfaces_carry_ungoverned_marker():
    assert getattr(BoundedAgentOrchestrator.run_workflow,
                    UNGOVERNED_SURFACE_MARK, False) is True
    assert getattr(DAGExecutor.execute_plan,
                    UNGOVERNED_SURFACE_MARK, False) is True


def test_replay_functionality_retained():
    from mini_concierge.cli.core.dag_replay import (
        execute_dag_replay,
        replay_capsule_event_hash,
    )
    assert callable(execute_dag_replay)
    assert callable(replay_capsule_event_hash)
    assert classify_surface("execute_dag_replay")["classification"] == "C"


# ---------------------------------------------------------------------------
# B. Denylist identification
# ---------------------------------------------------------------------------

def test_denylist_identifies_known_ungoverned_entrypoints():
    agent = ExecutorAgent(dry_run=True)
    orch = BoundedAgentOrchestrator(dry_run=True)
    legacy = DAGExecutor(dry_run=True)

    assert ungoverned_bypass_reason(agent.execute_dag) is not None
    assert ungoverned_bypass_reason(orch.run_workflow) is not None
    assert ungoverned_bypass_reason(legacy.execute_plan) is not None
    # partial wrappers are unwrapped before comparison
    wrapped = functools.partial(orch.run_workflow)
    assert ungoverned_bypass_reason(wrapped) is not None


def test_denylist_passes_benign_executors(tmp_path):
    assert ungoverned_bypass_reason(None) is None
    assert ungoverned_bypass_reason(lambda r: {}) is None
    sane = make_governed_muse_executor(store_dir=str(tmp_path / "probe"))
    assert ungoverned_bypass_reason(sane) is None
    assert is_governed_muse_executor(sane) is True
    assert getattr(sane, GOVERNED_LIFECYCLE_MARK, False) is True


# ---------------------------------------------------------------------------
# C. Bypass attempts refused even with a valid ALLOW membrane verdict
# ---------------------------------------------------------------------------

def _assert_refused(receipt, calls):
    assert receipt["status"] == "GOVERNANCE_DENIED"
    assert receipt["errors"][0]["code"] == "GOVERNANCE_DENIED"
    assert "S2-05" in receipt["errors"][0]["detail"]
    assert receipt["states"][-1] == "GOVERNANCE_DENIED"
    # S2-05 invariant: a refused bypass must never reach the executor, and
    # the EXECUTING state must never be entered on refusal.
    assert "EXECUTING" not in receipt["states"], receipt["states"]
    assert calls == [], "the bypassed surface must never be entered"


def test_raw_executor_agent_binding_refused(verdicts_dir, receipts_dir,
                                            monkeypatch):
    req, _ = make_allow_request(verdicts_dir, "s2-05-raw-1", "kernel.dagrun")
    agent = ExecutorAgent(dry_run=True)
    calls = []
    original = ExecutorAgent.execute_dag

    def recording_execute_dag(self, *args, **kwargs):
        calls.append((args, kwargs))
        return original(self, *args, **kwargs)

    # Class-level patch: agent.execute_dag.__func__ is still identical to
    # ExecutorAgent.execute_dag, so the denylist identity check fires
    # exactly as it would in production, while entry is observable.
    monkeypatch.setattr(ExecutorAgent, "execute_dag", recording_execute_dag)
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=agent.execute_dag,
                     receipts_dir=receipts_dir, now=NOW)
    _assert_refused(receipt, calls)
    assert "ExecutorAgent.execute_dag" in receipt["errors"][0]["detail"]


def test_run_workflow_binding_refused(verdicts_dir, receipts_dir):
    req, _ = make_allow_request(verdicts_dir, "s2-05-raw-2", "kernel.dagrun")
    orch = BoundedAgentOrchestrator(dry_run=True)
    calls = []
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=orch.run_workflow,
                     receipts_dir=receipts_dir, now=NOW)
    _assert_refused(receipt, calls)
    # The class-E marker fires before identity comparison -- the strongest
    # refusal signal.
    assert "ungoverned" in receipt["errors"][0]["detail"]


def test_dag_executor_binding_refused(verdicts_dir, receipts_dir):
    req, _ = make_allow_request(verdicts_dir, "s2-05-raw-3", "kernel.dagrun")
    legacy = DAGExecutor(dry_run=True)
    calls = []
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=legacy.execute_plan,
                     receipts_dir=receipts_dir, now=NOW)
    _assert_refused(receipt, calls)


def test_partial_wrapped_bypass_refused(verdicts_dir, receipts_dir):
    req, _ = make_allow_request(verdicts_dir, "s2-05-raw-4", "kernel.dagrun")
    orch = BoundedAgentOrchestrator(dry_run=True)
    calls = []
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=functools.partial(orch.run_workflow),
                     receipts_dir=receipts_dir, now=NOW)
    _assert_refused(receipt, calls)


# ---------------------------------------------------------------------------
# D. Kernel-plane positive allowlist
# ---------------------------------------------------------------------------

def test_unmarked_executor_refused_for_kernel_plane(verdicts_dir, receipts_dir):
    req, _ = make_allow_request(verdicts_dir, "s2-05-kp-1", "kernel.dagrun")
    calls = []
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=lambda r: calls.append(r) or {},
                     receipts_dir=receipts_dir, now=NOW)
    _assert_refused(receipt, calls)
    assert "make_governed_muse_executor" in receipt["errors"][0]["detail"]


def test_capability_adapter_plane_unaffected(verdicts_dir, receipts_dir):
    req, _ = make_allow_request(verdicts_dir, "s2-05-ca-1", "test.read",
                               scope={"mutation_level": "OUTWARD-READ"})
    calls = []
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=lambda r: calls.append(r) or {"ok": True},
                     receipts_dir=receipts_dir, now=NOW)
    assert receipt["status"] == "OK"
    assert len(calls) == 1


# ---------------------------------------------------------------------------
# E. Sanctioned executor: allowed through, genuinely governed
# ---------------------------------------------------------------------------

def test_sanctioned_executor_runs_governed_s1_lifecycle(
        verdicts_dir, receipts_dir, hermetic_s1):
    req, _ = make_allow_request(verdicts_dir, "s2-05-ok-1", "kernel.dagrun")
    store = str(hermetic_s1 / "store")
    executor = make_governed_muse_executor(store_dir=store, policy_path=POLICY)
    assert is_governed_muse_executor(executor) is True

    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=executor,
                     receipts_dir=receipts_dir, now=NOW)

    assert receipt["status"] == "OK"
    result = receipt["result"]
    # The request actually traversed the canonical governed lifecycle:
    assert result["outcome"] == "success"
    assert result["executed"] is True
    assert result["governance"]["decision"] == "ALLOW"
    assert result["governance"]["run_id"] == result["run_id"]
    # ... and the ceiling was not escalated by the sanctioned path.
    assert result["governance"]["granted_effect_ceiling"] == "READ"
    # ... and the run sealed evidence into the store.
    sealed_names = [p.name for p in (hermetic_s1 / "store").rglob("*")]
    assert any(result["run_id"] in name for name in sealed_names)


def test_sanctioned_executor_deny_still_denies(
        verdicts_dir, receipts_dir, hermetic_s1):
    # A membrane ALLOW does not force the kernel: the S1 decide() inside
    # run_s1_lifecycle governs independently. Here the compiled DAG is
    # structurally invalid (edge to a nonexistent node), so the kernel's
    # structural gate denies -- the run never executes.
    req, _ = make_allow_request(verdicts_dir, "s2-05-ok-2", "kernel.dagrun")
    store = str(hermetic_s1 / "store")

    def compile_broken(_request):
        from mini_concierge.cli.core.dag_ir import (
            DagEdge,
            DagNode,
            ExecutionDag,
        )
        return ExecutionDag(
            dagId="BROKEN",
            nodes=[DagNode(nodeId="n1", type="SystemAction",
                           action="muse:broken", inputs={})],
            edges=[DagEdge(sourceNodeId="n1", targetNodeId="ghost")],
        )

    executor = make_governed_muse_executor(
        store_dir=store, policy_path=POLICY, compile_dag=compile_broken)
    receipt = submit(req, verdict_dir=verdicts_dir, manifest_rows=ROWS,
                     executor=executor,
                     receipts_dir=receipts_dir, now=NOW)
    # The membrane executed (executor entered); the kernel denied before
    # the executor was entered -- S1 governance is preserved, not
    # overridden by the sanctioned binding.  GATE C: the inner DENY is
    # projected to an outer GOVERNANCE_DENIED, never laundered into OK.
    assert receipt["status"] == "GOVERNANCE_DENIED"
    assert receipt["errors"][0]["code"] == "GOVERNANCE_DENIED"
    # No capability result exists: the denied payload must not be
    # presented as output.
    assert receipt["result"] is None
    assert receipt["output_hash"] is None
    # The denial handling was verified, and the state trail records the
    # terminal denial.
    assert receipt["verification"]["status"] == "VERIFIED"
    assert "GOVERNANCE_DENIED" in receipt["states"]
    # The signed inner governance decision is recorded: why it was denied
    # (gates) and which inner run it belongs to.
    inner = receipt["inner_governance"]
    assert inner["decision"] == "DENY"
    assert inner["run_id"] is not None
    assert inner["governance"]["decision"] == "DENY"
    assert any(g["result"] == "fail"
               for g in inner["governance"]["gates"])


# ---------------------------------------------------------------------------
# F. Lazy bridge delegates enforcement
# ---------------------------------------------------------------------------

def test_bridge_refuses_bypass_executor(verdicts_dir, receipts_dir):
    body = write_verdict(verdicts_dir, "s2-05-br-1", "ALLOW", "s2-05-br-1",
                         "kernel.dagrun", {"mutation_level": "LOCAL-WRITE"})

    def interpreter(intent: str) -> Interpretation:
        return Interpretation(operation="kernel.dagrun", deterministic=True,
                              parameters={}, scope={},
                              reason="test deterministic")

    agent = ExecutorAgent(dry_run=True)
    out = interpret_and_route(
        "run the kernel dag",
        interpreter=interpreter,
        verdict_dir=verdicts_dir,
        manifest_rows=ROWS,
        executor=agent.execute_dag,
        receipts_dir=receipts_dir,
        governance_context={
            "decision_id": "s2-05-br-1",
            "decision_hash": body["decision_hash"],
            "authority_id": body["authority_id"],
            "key_fingerprint": body["key_fingerprint"],
            "signature": body["decision"]["signature"],
        },
        request_id="s2-05-br-1",
        now=NOW,
    )
    assert out["type"] == "receipt"
    receipt = out["receipt"]
    assert receipt["status"] == "GOVERNANCE_DENIED"
    assert "S2-05" in receipt["errors"][0]["detail"]
