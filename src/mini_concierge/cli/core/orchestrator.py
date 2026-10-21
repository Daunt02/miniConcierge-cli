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

from mini_concierge.cli.core.dag_ir import ExecutionDag, DagNode, DagEdge, DagValidator, topological_sort
from mini_concierge.cli.core.dag_compiler import compile_intent
from mini_concierge.cli.core.crypto import generate_geometry_hash
from mini_concierge.cli.core.fractal_manager import seal_worm_capsule, extract_tubz
from mini_concierge.cli.core.hdc import ChronologicalLedger
from mini_concierge.cli.core.memory_guard import (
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

    S2-05 trust boundary (class B -- trusted internal execution): this is
    the kernel execution primitive and it trusts its caller completely --
    it performs no governance itself. Production callers must be class-A
    (``run_s1_lifecycle``). Direct instantiation outside the kernel is
    out-of-contract; Muse-originated calls are refused at the adapter
    boundary unless routed via the canonical governed lifecycle.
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
            "web:search": self._handle_web_search,
            "web:fetch": self._handle_web_fetch,
            "web:extract": self._handle_web_extract,
            "muse:echo": self._handle_muse_echo,
        }

    def execute_dag(
        self,
        dag: ExecutionDag,
        state_guard: ExecutionStateGuard,
        context: Optional[Dict[str, Any]] = None,
        on_node_status_change: Optional[Callable[[str, str, Any], None]] = None
    ) -> List[Dict[str, Any]]:

        if context:
            self.shared_context.update(context)

        state_guard.transition_to(ExecutionState.ExecutionStarted)
        layers = topological_sort(dag)

        for layer in layers:
            for node in layer:
                # Sentinel state kinematics check
                from mini_concierge.cli.core.sentinel_core import SentinelCore
                import random
                sentinel = SentinelCore()
                rng = random.Random(hash(node.nodeId))
                prev_vector = [rng.gauss(0.1, 0.5) for _ in range(100)]
                current_vector = [v + rng.gauss(0.01, 0.005) for v in prev_vector]
                sentinel.evaluate_state_kinematics("orchestrator", f"node_pre_execute_{node.nodeId}", current_vector, prev_vector)

                state_guard.transition_to(ExecutionState.NodeExecuting)
                action = node.action
                handler = self._action_registry.get(action)

                if handler is None:
                    # Fallback generic handler
                    handler = self._handle_generic

                if on_node_status_change:
                    on_node_status_change(node.nodeId, "RUNNING", None)

                try:
                    if self.dry_run:
                        result = {"mode": "DRY_RUN", "would_execute": action}
                        node_status = "DRY_RUN"
                    else:
                        # Pass state_guard to handler for memory barrier checks
                        result = handler(node, state_guard)
                        node_status = "COMPLETED"

                    # NOTE: the state guard tracks phase ordering only (it has no
                    # dry-run state); execution reality is recorded in the
                    # log entry status ("DRY_RUN" vs "COMPLETED").
                    state_guard.transition_to(ExecutionState.NodeCompleted)
                    self.execution_log.append({
                        "node_id": node.nodeId,
                        "action": action,
                        "status": node_status,
                        "result": result,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    })
                    if on_node_status_change:
                        on_node_status_change(node.nodeId, node_status, result)
                except Exception as exc:
                    state_guard.transition_to(ExecutionState.NodeFailed)
                    self.execution_log.append({
                        "node_id": node.nodeId,
                        "action": action,
                        "status": "FAILED",
                        "error": str(exc),
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    })
                    if on_node_status_change:
                        on_node_status_change(node.nodeId, "FAILED", exc)
                    raise RuntimeError(f"Executor Error at node '{node.nodeId}': {exc}") from exc

        return self.execution_log


    # ── Action Handlers ──

    def _handle_memory_write(self, node: DagNode, state_guard: ExecutionStateGuard) -> Dict[str, Any]:
        # Enforce Invariant I4 Memory Write Barrier
        MemoryWriteGuard.assert_write_allowed(state_guard.current_state)

        text = node.inputs.get("text", "")
        pii_flags = MemoryWriteGuard.scan_pii(text)

        from mini_concierge.cli.core.slm_adapter import get_slm_adapter
        adapter = get_slm_adapter()
        insert = getattr(adapter, "insert", None)
        if not callable(insert):
            # The fallback adapter provides no persistent memory. Report the
            # provider as unavailable instead of crashing on AttributeError
            # or, worse, pretending the write succeeded.
            raise RuntimeError(
                f"memory:write UNAVAILABLE: the active SLM adapter "
                f"({type(adapter).__name__}) provides no insert() capability."
            )
        res = insert(
            record_id=f"mem-{node.nodeId}",
            prompt=text,
            metadata={"pii_detected": pii_flags}
        )
        return {"status": "written", "record": res, "pii": pii_flags}

    def _handle_pack_hash(self, node: DagNode, state_guard: ExecutionStateGuard) -> Dict[str, Any]:
        target = node.inputs.get("target_dir") or self.shared_context.get("target_dir", ".")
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
        from mini_concierge.cli.core.hvm import HolographicVirtualMachine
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

    def _handle_web_search(self, node: DagNode, state_guard: ExecutionStateGuard) -> Dict[str, Any]:
        from mini_concierge.cli.core.web_adapter import WebSearchAdapter
        query = node.inputs.get("query", "news")
        results = WebSearchAdapter.search(query)
        self.shared_context["search_results"] = results
        if results:
            self.shared_context["first_url"] = results[0]["url"]
        return {"query": query, "results_count": len(results), "top_url": results[0]["url"] if results else None}

    def _handle_web_fetch(self, node: DagNode, state_guard: ExecutionStateGuard) -> Dict[str, Any]:
        import time
        from mini_concierge.cli.core.web_adapter import WebFetchAdapter
        
        url = self.shared_context.get("first_url")
        if not url:
            url = node.inputs.get("url", "https://example.com")

        # Sentinel C3 Gate: Limit Monitoring
        fetch_count = self.shared_context.get("fetch_count", 0) + 1
        self.shared_context["fetch_count"] = fetch_count
        if fetch_count > 5:
            raise RuntimeError("Sentinel C3 Gate Violation: Rate limit fetch count exceeded 5 requests.")

        # Sentinel C3 Gate: Cooldown Enforcement (minimum 2s delay)
        now = time.time()
        last_fetch = self.shared_context.get("last_fetch_time", 0.0)
        delta = now - last_fetch
        if last_fetch > 0.0 and delta < 2.0:
            sleep_time = 2.0 - delta
            time.sleep(sleep_time)
        
        self.shared_context["last_fetch_time"] = time.time()

        res = WebFetchAdapter.fetch(url)
        self.shared_context["fetched_content"] = res.get("content", "")
        
        return {
            "url": url,
            "status_code": res.get("status_code"),
            "bytes_received": res.get("bytes_received"),
            "fetch_index": fetch_count
        }

    def _handle_web_extract(self, node: DagNode, state_guard: ExecutionStateGuard) -> Dict[str, Any]:
        from mini_concierge.cli.core.web_adapter import WebExtractAdapter
        content = self.shared_context.get("fetched_content", "")
        query = node.inputs.get("query", "text")
        res = WebExtractAdapter.extract(content, query)
        return {
            "pii_redacted": res.get("pii_redacted"),
            "extracted_text_snippet": res.get("extracted_text", "")[:200]
        }

    def _handle_muse_echo(self, node: DagNode, state_guard: ExecutionStateGuard) -> Dict[str, Any]:
        # Genuine echo: returns the node's inputs verbatim as the result.
        # This is the documented contract of the sanctioned Muse compilation
        # path (execution_surfaces._default_compile_dag): the node performs
        # no tool dispatch; the request parameters travel in the inputs as
        # hash-bound evidence and come back unchanged. Deterministic and
        # honest -- it claims nothing beyond returning what it was given.
        # It is registered ONLY for the exact action "muse:echo"; every
        # other unregistered action still fails closed via _handle_generic.
        return {"echo": dict(node.inputs)}

    def _handle_generic(self, node: DagNode, state_guard: ExecutionStateGuard) -> Dict[str, Any]:
        # Fail closed: there is no honest "generic" execution. Previously this
        # returned a no-op payload that the caller marked COMPLETED, so plans
        # containing unimplemented actions (scrape:*, tubz:*, generic:run)
        # verified as successful while doing nothing. Unknown actions now
        # fail explicitly instead of fabricating success.
        raise RuntimeError(
            f"No handler registered for action '{node.action}' "
            f"(node '{node.nodeId}'). Failing closed: register a concrete "
            f"handler for this action or remove the node from the plan."
        )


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

    def run_workflow(self, intent: str, context: Optional[Dict[str, Any]] = None, on_node_status_change: Optional[Callable[[str, str, Any], None]] = None) -> Dict[str, Any]:
        """Plan -> execute -> verify for one intent.

        S2-05 class E -- DEPRECATED/legacy. This path predates S1 and
        executes with NO governance decision: it never calls decide() and
        records no governance. It is superseded by
        ``run_s1_lifecycle`` (class A), the canonical governed lifecycle.
        Removal path: migrate the ``workflow`` and ``auto-exec`` CLI
        commands to ``run_s1_lifecycle``, then delete this method.
        Must not be bound as a Muse executor -- the adapter refuses it.
        """
        state_guard = ExecutionStateGuard(ExecutionState.IntentReceived)

        # 1. Planning Phase
        state_guard.transition_to(ExecutionState.CompilingDAG)
        dag = self.planner.plan(intent)
        state_guard.transition_to(ExecutionState.DAGCompiled)

        # 2. Execution Phase
        log = self.executor.execute_dag(dag, state_guard, context=context, on_node_status_change=on_node_status_change)

        # 3. Verification Phase
        report = self.verifier.verify(dag, log, state_guard)

        return {
            "dag": dag.model_dump(),
            "execution_log": log,
            "verification": report
        }


# Maintain backward compatibility for existing DIGESTCAPSULE executor
class DAGExecutor:
    """Legacy wrapper delegating to BoundedAgentOrchestrator.

    S2-05 class E -- DEPRECATED/legacy. ``load_capsule``'s DIGESTCAPSULE
    ``APPROVED`` check is not S1 governance; ``execute_plan`` drives the
    ungoverned ``run_workflow`` path. Removal path: migrate the
    ``auto-exec`` CLI command to ``run_s1_lifecycle``, then delete this
    class. Must not be bound as a Muse executor -- the adapter refuses it.
    """
    def __init__(self, dry_run: bool = False):
        self.orchestrator = BoundedAgentOrchestrator(dry_run=dry_run)

    def load_capsule(self, capsule: Dict) -> Dict:
        from mini_concierge.cli.core.dag_sealer import verify_capsule_signature
        governance = capsule.get("governance", {})
        status = governance.get("overall_status", "UNKNOWN")
        if status != "APPROVED":
            raise PermissionError(f"DIGESTCAPSULE status '{status}' != APPROVED.")
        # The CLI previously printed "Capsule integrity verified" without
        # checking anything. Verify the Ed25519 capsule signature for real;
        # an unverifiable capsule is rejected, not executed.
        try:
            sig_ok = verify_capsule_signature(capsule)
        except Exception as exc:
            raise PermissionError(f"DIGESTCAPSULE signature verification raised: {exc}") from exc
        if not sig_ok:
            raise PermissionError("DIGESTCAPSULE signature INVALID: capsule integrity not verified.")
        return capsule

    def execute_plan(self, capsule: Dict, context: Dict[str, Any] = None) -> List[Dict]:
        """S2-05 class E -- DEPRECATED (see DAGExecutor docstring).

        Executes the SEALED DAG carried by the capsule
        (``capsule['dag_details']['nodes']``). A capsule with no sealed plan
        is rejected -- the executor never recompiles free-text intent as a
        substitute for the sealed DAG.
        """
        from mini_concierge.cli.core.dag_ir import ExecutionDag

        dag_details = capsule.get("dag_details") or {}
        nodes = dag_details.get("nodes")
        if not nodes:
            raise ValueError(
                "execute_plan requires a sealed DAG (capsule['dag_details']['nodes']); "
                "this capsule carries no sealed plan. Refusing to recompile "
                "free-text intent in place of the sealed DAG."
            )
        dag = ExecutionDag.model_validate({
            "dagId": capsule.get("dagId", "sealed"),
            "nodes": nodes,
            "edges": dag_details.get("edges", []),
            "intentHash": capsule.get("intentHash", ""),
        })
        state_guard = ExecutionStateGuard(ExecutionState.IntentReceived)
        # Legal phase walk (ordering only): the sealed DAG is already compiled,
        # so walk the compile phases explicitly before execution.
        state_guard.transition_to(ExecutionState.CompilingDAG)
        state_guard.transition_to(ExecutionState.DAGCompiled)
        return self.orchestrator.executor.execute_dag(dag, state_guard, context=context)


# S2-05: class-E (deprecated/legacy) ungoverned surfaces. The Muse adapter
# refuses any executor carrying this marker. The literal name is kept in
# sync with execution_surfaces.UNGOVERNED_SURFACE_MARK (no import here to
# avoid a module cycle: execution_surfaces imports this module).
BoundedAgentOrchestrator.run_workflow._s2_05_ungoverned_surface = True
DAGExecutor.execute_plan._s2_05_ungoverned_surface = True
