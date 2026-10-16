"""S2-05 — execution-surface inventory, classification, and enforcement.

Authority: the S1 integration audit ("Bypass paths discovered", S2
precondition #3). Every path that can reach the kernel executor
(``ExecutorAgent.execute_dag``) is inventoried here and classified:

    A. governed production execution   -- verified governance before execution
    B. trusted internal execution      -- kernel primitive; trusts its caller
    C. replay verification/re-execution -- sealed-capsule replay; never production
    D. test-only execution             -- tests/ only; never shipped
    E. deprecated/legacy               -- documented deprecation + removal path

Critical invariant (S2-05):

    Muse-originated execution MUST NOT reach ExecutorAgent except through
    the canonical governed lifecycle (``run_s1_lifecycle``).

Enforcement mechanism (two layers, both applied in
``muse_adapter.submit`` before the executor is entered):

    1. Denylist: the known ungoverned kernel entry points -- a raw
       ``ExecutorAgent.execute_dag`` binding, the deprecated
       ``BoundedAgentOrchestrator.run_workflow``, and the deprecated
       ``DAGExecutor.execute_plan`` -- are refused outright. They are never
       valid Muse executors. ``functools.partial`` wrappers and bound
       methods are unwrapped before comparison; the class-E surfaces also
       carry the ``_s2_05_ungoverned_surface`` marker.
    2. Positive allowlist: a manifest row declaring
       ``execution_plane="kernel"`` may only be served by the sanctioned
       executor produced by ``make_governed_muse_executor``, which routes
       the request through ``run_s1_lifecycle`` (class A). Anything else is
       refused.

Both refusals fail closed with GOVERNANCE_DENIED before any execution.

Honest boundary of this mechanism: it is enforced at the Muse adapter
boundary for the known surfaces. In-process Python cannot prove that a
novel hand-written wrapper does not reach the executor; that residual is
covered by classification, deprecation, code review, and tests -- not by
runtime introspection.
"""

from __future__ import annotations

import functools
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from mini_concierge.cli.core.dag_ir import DagNode, ExecutionDag
from mini_concierge.cli.core.orchestrator import (
    BoundedAgentOrchestrator,
    DAGExecutor,
    ExecutorAgent,
)

# Marker set on the sanctioned Muse executor factory product: the closure
# routes through run_s1_lifecycle (class A).
GOVERNED_LIFECYCLE_MARK = "_s2_05_governed_lifecycle_executor"

# Marker set on class-E (deprecated/legacy) ungoverned surfaces. The
# adapter treats any executor carrying it as a bypass attempt.
UNGOVERNED_SURFACE_MARK = "_s2_05_ungoverned_surface"


class InnerGovernanceDenied(RuntimeError):
    """The inner S1 governed lifecycle denied the request.

    GATE C projection: raised by the sanctioned Muse executor when
    ``run_s1_lifecycle`` returns outcome "denied".  Carries the inner
    run_id and the signed governance decision so the membrane can record
    the denial truthfully (GOVERNANCE_DENIED) instead of laundering it
    into a successful result.  The adapter never authors this decision --
    it projects miniConcierge's own inner governance outcome onto the
    outer result vocabulary.
    """

    def __init__(self, run_id: Any, governance: Any) -> None:
        super().__init__(
            f"inner S1 governance DENY for run {run_id}: "
            "causal execution never performed"
        )
        self.run_id = run_id
        self.governance = governance or {}


class InnerLifecycleFailed(RuntimeError):
    """The inner S1 lifecycle failed without denying.

    Raised by the sanctioned Muse executor when ``run_s1_lifecycle``
    returns an outcome that is neither "denied" nor "success" (the
    "failed" outcome, or anything unrecognized).  The membrane classifies
    this as ADAPTER_FAILURE -- a kernel-side execution failure, kept
    distinct from governance denial (DENY != EXECUTION_FAILURE).  It must
    never be presented as a capability result.
    """

    def __init__(self, run_id: Any, outcome: Any) -> None:
        super().__init__(
            f"inner S1 lifecycle outcome {outcome!r} is not a capability "
            f"result (run {run_id}); failing closed"
        )
        self.run_id = run_id
        self.outcome = outcome


def _project_inner_outcome(
    inner: Dict[str, Any], mc_request: Any
) -> Dict[str, Any]:
    """Project the inner S1 lifecycle outcome onto the outer result channel.

    GATE C: the sanctioned executor owned the inner-lifecycle invocation
    but translated nothing, so an inner DENY was returned verbatim and the
    membrane classified it as success.  This function is total over the
    inner outcome vocabulary::

        "denied"  -> raise InnerGovernanceDenied
                     (outer: GOVERNANCE_DENIED; DENY != SUCCESS)
        "failed"  -> raise InnerLifecycleFailed
                     (outer: ADAPTER_FAILURE; DENY != EXECUTION_FAILURE)
        "success" -> return the inner dict unchanged (existing successful
                     path is untouched)

    Any unrecognized outcome fails closed via InnerLifecycleFailed: an
    unknown inner outcome must never be presented as a capability result.
    """
    outcome = inner.get("outcome")
    if outcome == "denied":
        raise InnerGovernanceDenied(inner.get("run_id"), inner.get("governance"))
    if outcome == "success":
        return inner
    raise InnerLifecycleFailed(inner.get("run_id"), outcome)

CLASSIFICATIONS = ("A", "B", "C", "D", "E")

SURFACE_INVENTORY: List[Dict[str, Any]] = [
    {
        "name": "run_s1_lifecycle",
        "location": "mini_concierge.cli.core.lifecycle:run_s1_lifecycle",
        "classification": "A",
        "trust_boundary": (
            "Canonical governed production execution. decide() (default-deny, "
            "S2-04) must return an explicit ALLOW before the executor is "
            "entered; the signed decision is canonical event 1. This is the "
            "ONLY surface through which Muse-originated execution may reach "
            "ExecutorAgent."
        ),
        "callers": [
            "make_governed_muse_executor (sanctioned Muse binding, S2-05)",
        ],
    },
    {
        "name": "ExecutorAgent",
        "location": "mini_concierge.cli.core.orchestrator:ExecutorAgent",
        "classification": "B",
        "trust_boundary": (
            "Kernel execution primitive: trusts its caller completely and "
            "performs no governance itself. Production callers must be "
            "class-A (run_s1_lifecycle). Direct instantiation outside the "
            "kernel is out-of-contract; Muse-originated calls are refused "
            "at the adapter boundary unless routed via the canonical "
            "governed lifecycle."
        ),
        "callers": [
            "run_s1_lifecycle (A, default executor_fn)",
            "BoundedAgentOrchestrator.__init__ (E)",
            "tests (D)",
        ],
    },
    {
        "name": "BoundedAgentOrchestrator.run_workflow",
        "location": (
            "mini_concierge.cli.core.orchestrator:"
            "BoundedAgentOrchestrator.run_workflow"
        ),
        "classification": "E",
        "trust_boundary": (
            "DEPRECATED. Predates S1; executes plan -> execute -> verify with "
            "no governance decision. Must not be presented, documented, or "
            "bound as a governed path. Carries the ungoverned-surface marker; "
            "the Muse adapter refuses it outright."
        ),
        "callers": [
            "cli/commands/run.py::workflow (CLI)",
            "DAGExecutor.execute_plan (E)",
        ],
        "removal_path": (
            "Migrate the `workflow` and `auto-exec` CLI commands to "
            "run_s1_lifecycle, then delete run_workflow."
        ),
    },
    {
        "name": "DAGExecutor",
        "location": "mini_concierge.cli.core.orchestrator:DAGExecutor",
        "classification": "E",
        "trust_boundary": (
            "DEPRECATED legacy wrapper around BoundedAgentOrchestrator. Its "
            "load_capsule DIGESTCAPSULE APPROVED check is not S1 governance. "
            "Carries the ungoverned-surface marker; the Muse adapter refuses "
            "it outright."
        ),
        "callers": [
            "cli/commands/dag.py::auto-exec (CLI)",
        ],
        "removal_path": (
            "Migrate `auto-exec` to run_s1_lifecycle, then delete DAGExecutor."
        ),
    },
    {
        "name": "execute_dag_replay",
        "location": "mini_concierge.cli.core.dag_replay:execute_dag_replay",
        "classification": "C",
        "trust_boundary": (
            "Replay verification only -- NOT a production execution path. "
            "Requires a sealed capsule whose signature verifies; re-emulates "
            "each node as a synthetic script inside the simulated HVM "
            "sandbox. Never reproduces original node side effects; never "
            "seals receipts or capsules. No governance decision is involved "
            "because no governed actions are performed."
        ),
        "callers": [
            "cli/commands/dag.py::replay (CLI)",
            "tests (D)",
        ],
        "non_production": True,
    },
    {
        "name": "replay_capsule_event_hash",
        "location": "mini_concierge.cli.core.dag_replay:replay_capsule_event_hash",
        "classification": "C",
        "trust_boundary": (
            "Same trust boundary as execute_dag_replay: sealed-capsule "
            "signature check, sandboxed synthetic re-emulation, "
            "verification-only."
        ),
        "callers": ["tests (D)"],
        "non_production": True,
    },
    {
        "name": "muse_adapter.submit / muse_lazy_bridge.interpret_and_route",
        "location": "mini_concierge.muse_adapter:submit",
        "classification": "B",
        "trust_boundary": (
            "Trusted internal boundary: the enforcement point. Applies the "
            "S2-05 denylist + kernel-plane allowlist before the executor is "
            "entered. Never executes itself; with no executor bound the "
            "request fails closed."
        ),
        "callers": ["Muse-originated requests"],
    },
    {
        "name": "tests/test_s1_governed_run.py (ExecutorAgent direct use)",
        "location": "tests/test_s1_governed_run.py",
        "classification": "D",
        "trust_boundary": (
            "Test-only. Instantiates ExecutorAgent directly to prove S1 "
            "governance semantics. Never shipped; never reachable from "
            "Muse-originated requests."
        ),
        "callers": ["pytest only"],
        "non_production": True,
    },
    {
        "name": "tests/test_s2_04_failure_semantics.py (ExecutorAgent direct use)",
        "location": "tests/test_s2_04_failure_semantics.py",
        "classification": "D",
        "trust_boundary": (
            "Test-only. Instantiates ExecutorAgent directly to prove "
            "failure containment. Never shipped; never reachable from "
            "Muse-originated requests."
        ),
        "callers": ["pytest only"],
        "non_production": True,
    },
    {
        "name": "tests/test_s2_05_execution_surfaces.py (bypass probes)",
        "location": "tests/test_s2_05_execution_surfaces.py",
        "classification": "D",
        "trust_boundary": (
            "Test-only. Binds raw ExecutorAgent.execute_dag, "
            "BoundedAgentOrchestrator.run_workflow, DAGExecutor.execute_plan, "
            "and unmarked lambdas to prove the adapter refuses them. The "
            "bindings exist only to be refused; never shipped."
        ),
        "callers": ["pytest only"],
        "non_production": True,
    },
    {
        "name": "tests/unit/test_orchestrator.py (run_workflow driver)",
        "location": "tests/unit/test_orchestrator.py",
        "classification": "D",
        "trust_boundary": (
            "Test-only. Drives the deprecated class-E run_workflow to pin "
            "its legacy behaviour pending removal. Never shipped."
        ),
        "callers": ["pytest only"],
        "non_production": True,
    },
    {
        "name": "tests/test_web_allowed.py (run_workflow driver)",
        "location": "tests/test_web_allowed.py",
        "classification": "D",
        "trust_boundary": (
            "Test-only. Drives the deprecated class-E run_workflow. "
            "Never shipped."
        ),
        "callers": ["pytest only"],
        "non_production": True,
    },
    {
        "name": "tests/unit/test_dossier_pipeline.py (replay driver)",
        "location": "tests/unit/test_dossier_pipeline.py",
        "classification": "D",
        "trust_boundary": (
            "Test-only. Drives the class-C replay surface. Never shipped."
        ),
        "callers": ["pytest only"],
        "non_production": True,
    },
]


def classify_surface(name: str) -> Optional[Dict[str, Any]]:
    """Return the inventory entry for a surface name, or None."""
    for entry in SURFACE_INVENTORY:
        if entry["name"] == name:
            return entry
    return None


# Known ungoverned kernel entry points: (owner class, method name). Compared
# by underlying-function identity after unwrapping bound methods/partials.
_KNOWN_UNGOVERNED_ENTRYPOINTS: Tuple[Tuple[type, str], ...] = (
    (ExecutorAgent, "execute_dag"),
    (BoundedAgentOrchestrator, "run_workflow"),
    (DAGExecutor, "execute_plan"),
)


def _underlying_function(fn: Any) -> Any:
    target = fn
    while isinstance(target, functools.partial):
        target = target.func
    return getattr(target, "__func__", target)


def ungoverned_bypass_reason(executor: Any) -> Optional[str]:
    """Return a refusal reason if ``executor`` is a known ungoverned kernel
    entry point, else None.

    This is the S2-05 denylist: a raw ``ExecutorAgent.execute_dag``
    binding, the deprecated ``BoundedAgentOrchestrator.run_workflow``, and
    the deprecated ``DAGExecutor.execute_plan`` are never valid Muse
    executors, on any execution plane.
    """
    if executor is None:
        return None
    if getattr(executor, UNGOVERNED_SURFACE_MARK, False):
        return (
            "executor carries the S2-05 ungoverned-surface marker "
            "(deprecated class-E execution surface)"
        )
    target = _underlying_function(executor)
    for owner, method_name in _KNOWN_UNGOVERNED_ENTRYPOINTS:
        if target is getattr(owner, method_name, None):
            return (
                f"executor is {owner.__name__}.{method_name}, a known "
                "ungoverned kernel entry point (S2-05 denylist)"
            )
    return None


def is_governed_muse_executor(executor: Any) -> bool:
    """True only for executors produced by make_governed_muse_executor."""
    return bool(getattr(executor, GOVERNED_LIFECYCLE_MARK, False))


_SAFE_ACTION_CHARS = re.compile(r"[^A-Za-z0-9_.:/ \-]")


def _default_compile_dag(request: Any) -> ExecutionDag:
    """Compile a Muse execution request into a minimal single-node DAG.

    The node is a SystemAction handled by ExecutorAgent's generic handler
    (echo); it performs no tool dispatch. The request parameters travel in
    the node inputs as hash-bound evidence.
    """
    action = "muse:" + _SAFE_ACTION_CHARS.sub("-", str(request.capability_id))
    return ExecutionDag(
        dagId=f"MUSE-{request.trace_id}",
        nodes=[
            DagNode(
                nodeId="muse-node-1",
                type="SystemAction",
                action=action,
                inputs={
                    "parameters": dict(request.payload),
                    "trace_id": request.trace_id,
                },
            )
        ],
        edges=[],
    )


def make_governed_muse_executor(
    *,
    store_dir: str | Path,
    policy_path: str | Path = "policy.toml",
    key_path: Optional[str | Path] = None,
    compile_dag: Optional[Callable[[Any], ExecutionDag]] = None,
) -> Callable[[Any], Dict[str, Any]]:
    """Build the sanctioned executor for Muse-originated kernel execution.

    The returned closure has the ``muse_adapter.Executor`` signature
    ``(MiniConciergeExecutionRequest) -> dict`` and routes the request
    through ``run_s1_lifecycle`` -- the canonical governed lifecycle
    (class A). Governance (decide(), default-deny) runs before the kernel
    executor is entered; DENY returns without execution.

    The effect ceiling is hard-capped at READ on this path: S2-05 does not
    enable additional effect ceilings.

    ``compile_dag`` may substitute the default single-node compilation
    (e.g. a real MuseRequest -> DAG compiler once the S2 precondition on
    the compilation contract is resolved); it does not bypass governance.
    """
    from mini_concierge.cli.core.lifecycle import run_s1_lifecycle

    _compile = compile_dag or _default_compile_dag

    def _governed_executor(mc_request: Any) -> Dict[str, Any]:
        dag = _compile(mc_request)
        inner = run_s1_lifecycle(
            intent=(
                "muse-originated:"
                f"{mc_request.capability_id}:{mc_request.trace_id}"
            ),
            dag=dag,
            requested_ceiling="READ",
            key_path=key_path,
            store_dir=store_dir,
            policy_path=policy_path,
        )
        # GATE C: project the inner lifecycle outcome onto the outer
        # result channel.  An inner DENY must never be returned verbatim
        # as a capability result (it would be classified as success by
        # the membrane); it raises InnerGovernanceDenied, and any other
        # non-success outcome raises InnerLifecycleFailed.  Only a true
        # inner success flows through as a result.
        return _project_inner_outcome(inner, mc_request)

    setattr(_governed_executor, GOVERNED_LIFECYCLE_MARK, True)
    _governed_executor.__doc__ = (
        "Sanctioned S2-05 Muse executor: routes through run_s1_lifecycle "
        "(class A). Muse-originated execution reaches ExecutorAgent only "
        "via this binding."
    )
    return _governed_executor
