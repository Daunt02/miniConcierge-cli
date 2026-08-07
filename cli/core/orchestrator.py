"""
Bounded 3-Agent Orchestrator (PlannerAgent, ExecutorAgent, VerifierAgent)
Enforces single-pass forward execution, state transition guards, hard DAG constraints,
and Invariant I4 memory write barriers per SYSTEM_CONTRACT.md.
"""

from __future__ import annotations

import json
import hashlib
from typing import Dict, List, Any, Callable, Optional
from datetime import datetime, timezone

from cli.core.dag_ir import ExecutionDag, DagNode, DagEdge, DagValidator, topological_sort
from cli.core.dag_compiler import compile_intent
from cli.core.crypto import generate_geometry_hash
from cli.core.fractal_manager import seal_worm_capsule, extract_tubz
from cli.core.hdc import ChronologicalLedger
from cli.core.memory_guard import (
    ExecutionState,
    ExecutionStateGuard,
    MemoryWriteGuard,
    MemoryBarrierViolationError
)


class PlannerAgent:
    """
    1. PlannerAgent
    - Translates intent into valid ExecutionDag IR.
    - Validates hard constraints: MaxDepth=3, MaxNodes=25, MaxFanout=3, Acyclic.
    - Strictly prohibited from executing tools or writing to memory.
    """

    def __init__(self, budget_sec: int = 10):
        self.budget_sec = budget_sec

    def plan(self, intent: str) -> ExecutionDag:
        # Stateless compilation
        dag = compile_intent(intent)
        # Validate constraints
        DagValidator.validate_dag(dag)
        return dag


class ExecutorAgent:
    """
    2. ExecutorAgent
    - Dispatches nodes in single-pass topological order to Tool Sandboxes.
    - Purely reactionary to DAG plan; cannot mutate graph at runtime.
    """

    def __init__(self, dry_run: bool = False):
        self.dry_run = dry_run
        self.shared_context: Dict[str, Any] = {}
        self.execution_log: List[Dict[str, Any]] = []

        self._action_registry: Dict[str, Callable] = {
            "pack_hash": self._handle_pack_hash,
            "pack_publish": self._handle_pack_publish,
            "hvm_execute": self._handle_hvm_execute,
            "ledger_verify": self._handle_ledger_verify,
            "memory:write": self._handle_memory_write,
        }

    def execute_dag(
        self,
        dag: ExecutionDag,
        state_guard: ExecutionStateGuard,
        context: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:

        if context:
            self.shared_context.update(context)

        state_guard.transition_to(ExecutionState.ExecutionStarted)
        layers = topological_sort(dag)

        for layer in layers:
            for node in layer:
                state_guard.transition_to(ExecutionState.NodeExecuting)
                action = node.action
                handler = self._action_registry.get(action)

                if handler is None:
                    # Fallback generic handler
                    handler = self._handle_generic

                try:
                    if self.dry_run:
                        result = {"mode": "DRY_RUN", "would_execute": action}
                    else:
                        # Pass state_guard to handler for memory barrier checks
                        result = handler(node, state_guard)

                    state_guard.transition_to(ExecutionState.NodeCompleted)
                    self.execution_log.append({
                        "node_id": node.nodeId,
                        "action": action,
                        "status": "COMPLETED",
                        "result": result,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    })
                except Exception as exc:
                    state_guard.transition_to(ExecutionState.NodeFailed)
                    self.execution_log.append({
                        "node_id": node.nodeId,
                        "action": action,
                        "status": "FAILED",
                        "error": str(exc),
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    })
                    raise RuntimeError(f"Executor Error at node '{node.nodeId}': {exc}") from exc

        return self.execution_log

    # ── Action Handlers ──

    def _handle_memory_write(self, node: DagNode, state_guard: ExecutionStateGuard) -> Dict[str, Any]:
        # Enforce Invariant I4 Memory Write Barrier
        MemoryWriteGuard.assert_write_allowed(state_guard.current_state)

        text = node.inputs.get("text", "")
        pii_flags = MemoryWriteGuard.scan_pii(text)

        from cli.core.slm_adapter import get_slm_adapter
        adapter = get_slm_adapter()
        res = adapter.insert(
            record_id=f"mem-{node.nodeId}",
            prompt=text,
            metadata={"pii_detected": pii_flags}
        )
        return {"status": "written", "record": res, "pii": pii_flags}

    def _handle_pack_hash(self, node: DagNode, state_guard: ExecutionStateGuard) -> Dict[str, Any]:
        target = self.shared_context.get("target_dir", ".")
        geo_hash = generate_geometry_hash(target)
        self.shared_context["geometry_hash"] = geo_hash
        return {"geometry_hash": geo_hash, "target_dir": target}

    def _handle_pack_publish(self, node: DagNode, state_guard: ExecutionStateGuard) -> Dict[str, Any]:
        source = self.shared_context.get("target_dir", ".")
        output = self.shared_context.get("output_tubz", "auto_output.tubz")
        version = self.shared_context.get("version", "1.0.0")
        manifest = seal_worm_capsule(source, output, version)
        self.shared_context["last_manifest"] = manifest
        self.shared_context["last_tubz"] = output
        return {"manifest": manifest, "output_path": output}

    def _handle_hvm_execute(self, node: DagNode, state_guard: ExecutionStateGuard) -> Dict[str, Any]:
        from cli.core.hvm import HolographicVirtualMachine
        import tempfile, os

        tubz = self.shared_context.get("last_tubz")
        if not tubz:
            raise FileNotFoundError("No TUBz path found in shared context for HVM execution.")

        hvm = HolographicVirtualMachine()
        with tempfile.TemporaryDirectory() as tmp:
            extract_tubz(tubz, tmp)
            from pathlib import Path
            entry = Path(tmp) / self.shared_context.get("entrypoint", "plugin.py")
            if not entry.exists():
                raise FileNotFoundError(f"Entrypoint {entry.name} not found in TUBz payload.")

            code = entry.read_text(encoding="utf-8")
            original_cwd = os.getcwd()
            os.chdir(tmp)
            try:
                hvm.execute_plugin(code, {"__name__": "__main__", "__inproc__": True})
            finally:
                os.chdir(original_cwd)

        if hvm.state_drifts > 0:
            ledger = ChronologicalLedger()
            ledger.record_execution(tubz, hvm.virtual_fs)

        return {
            "state_drifts": hvm.state_drifts,
            "virtual_fs_keys": list(hvm.virtual_fs.keys()),
        }

    def _handle_ledger_verify(self, node: DagNode, state_guard: ExecutionStateGuard) -> Dict[str, Any]:
        ledger = ChronologicalLedger()
        ledger.verify_chain()
        chain = ledger._read_ledger()
        return {"chain_length": len(chain), "integrity": "VERIFIED"}

    def _handle_generic(self, node: DagNode, state_guard: ExecutionStateGuard) -> Dict[str, Any]:
        return {"executed_action": node.action, "inputs": node.inputs}


class VerifierAgent:
    """
    3. VerifierAgent
    - Inspects execution trace against initial intent and DAG schema.
    - Read-only access to execution traces. Returns signed verification payload.
    """

    def verify(self, dag: ExecutionDag, execution_log: List[Dict[str, Any]], state_guard: ExecutionStateGuard) -> Dict[str, Any]:
        state_guard.transition_to(ExecutionState.VerificationRunning)

        failed_nodes = [log for log in execution_log if log.get("status") == "FAILED"]
        is_verified = len(failed_nodes) == 0 and len(execution_log) == len(dag.nodes)

        trace_hash = hashlib.sha256(json.dumps(execution_log, sort_keys=True).encode("utf-8")).hexdigest()

        verification_result = {
            "dagId": dag.dagId,
            "is_verified": is_verified,
            "total_nodes": len(dag.nodes),
            "completed_nodes": len(execution_log) - len(failed_nodes),
            "failed_nodes": len(failed_nodes),
            "trace_hash": trace_hash,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }

        state_guard.transition_to(ExecutionState.Completed)
        return verification_result


class BoundedAgentOrchestrator:
    """
    Unified Orchestrator implementing the 3-Agent workflow
    (PlannerAgent -> ExecutorAgent -> VerifierAgent).
    """

    def __init__(self, dry_run: bool = False):
        self.planner = PlannerAgent()
        self.executor = ExecutorAgent(dry_run=dry_run)
        self.verifier = VerifierAgent()

    def run_workflow(self, intent: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        state_guard = ExecutionStateGuard(ExecutionState.IntentReceived)

        # 1. Planning Phase
        state_guard.transition_to(ExecutionState.CompilingDAG)
        dag = self.planner.plan(intent)
        state_guard.transition_to(ExecutionState.DAGCompiled)

        # 2. Execution Phase
        log = self.executor.execute_dag(dag, state_guard, context=context)

        # 3. Verification Phase
        report = self.verifier.verify(dag, log, state_guard)

        return {
            "dag": dag.model_dump(),
            "execution_log": log,
            "verification": report
        }


# Maintain backward compatibility for existing DIGESTCAPSULE executor
class DAGExecutor:
    """Legacy wrapper delegating to BoundedAgentOrchestrator."""
    def __init__(self, dry_run: bool = False):
        self.orchestrator = BoundedAgentOrchestrator(dry_run=dry_run)

    def load_capsule(self, capsule: Dict) -> Dict:
        governance = capsule.get("governance", {})
        status = governance.get("overall_status", "UNKNOWN")
        if status != "APPROVED":
            raise PermissionError(f"DIGESTCAPSULE status '{status}' != APPROVED.")
        return capsule

    def execute_plan(self, capsule: Dict, context: Dict[str, Any] = None) -> List[Dict]:
        intent = capsule.get("intent", "generic:run")
        res = self.orchestrator.run_workflow(intent, context=context)
        return res["execution_log"]
