import pytest
from mini_concierge.cli.core.orchestrator import (
    PlannerAgent,
    ExecutorAgent,
    VerifierAgent,
    BoundedAgentOrchestrator,
    ExecutionState
)


def test_planner_agent_plan():
    planner = PlannerAgent()
    dag = planner.plan("remember this important objective")
    assert dag.version == "1.0"
    assert len(dag.nodes) >= 1
    assert dag.nodes[0].type == "MemoryWrite"


def test_bounded_agent_orchestrator_workflow(tmp_path):
    orchestrator = BoundedAgentOrchestrator(dry_run=False)
    res = orchestrator.run_workflow("scrape latest AI framework docs")

    assert "dag" in res
    assert "execution_log" in res
    assert "verification" in res

    verification = res["verification"]
    assert verification["is_verified"] is True
    assert verification["failed_nodes"] == 0
    assert len(verification["trace_hash"]) == 64


def test_orchestrator_memory_write_flow(tmp_path):
    orchestrator = BoundedAgentOrchestrator(dry_run=False)
    res = orchestrator.run_workflow("remember business target for 2026")

    assert res["verification"]["is_verified"] is True
    log = res["execution_log"]
    assert len(log) == 1
    assert log[0]["action"] == "memory:write"
    assert log[0]["status"] == "COMPLETED"
    assert log[0]["result"]["status"] == "written"
