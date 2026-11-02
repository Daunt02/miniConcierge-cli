"""Canonical-lifecycle delegation for MVP execution (FP12 composition).

COMPOSITION (ruled 2026-10-21): the MVP layer delegates execution to the
canonical governed lifecycle on main — `cli/core/lifecycle.py`
(`run_s1_lifecycle`, backed by `decide()` + Gate D signature verification
+ `verify_run` + `seal_run`) is the ONE enforceable execution boundary.
The sanctioned composition pattern is main's own
`execution_surfaces.make_governed_muse_executor`: compile the request
into a minimal single-node ExecutionDag and route it through
`run_s1_lifecycle`, whose documented `executor_fn` parameter performs the
actual work inside the boundary.

This module is that compilation + routing for the MVP admission seam
(`invoke.invoke_admitted`). It changes no canonical file. An admitted
capability call therefore executes ONLY as a governed canonical run:
signed ALLOW (default-deny gates) → executor entered → canonical events
hash-bound → verified → sealed receipt (or REVERT tombstone on failure).
There is no flag to skip the delegation.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Optional

from mini_concierge.cli.core.dag_ir import DagNode, ExecutionDag
from mini_concierge.cli.core.lifecycle import run_s1_lifecycle

from .admission import AdmissionRecord
from .grants import _env_keys

#: The single DAG node the admitted invocation compiles to.
MVP_NODE_ID = "mvp-node-1"


class LifecycleDelegationDenied(Exception):
    """Raised when the canonical lifecycle does not produce a successful,
    executed, sealed run for an admitted invocation.

    Carries the full lifecycle result dict (`lifecycle_result`) — a
    canonical DENY (executor never entered), a trust failure, or a failed
    run sealed as a tombstone. The adapter result is never returned in
    this state.
    """

    def __init__(self, message: str, lifecycle_result: dict[str, Any]):
        super().__init__(message)
        self.lifecycle_result = lifecycle_result


def default_store_dir() -> Path:
    """Ephemeral canonical store when the caller supplies none.

    The run still governs, verifies, and seals canonically; callers that
    want durable canonical history pass an explicit `store_dir` (the
    reference runner passes `<workdir>/lifecycle`).
    """
    return Path(tempfile.mkdtemp(prefix="mvp-lifecycle-"))


def resolve_policy_path(policy_path: str | Path | None) -> Path:
    """Deterministic policy resolution for the canonical C3 gate.

    Order: explicit argument → `policy.toml` in the current directory
    (the canonical default) → the repository-root `policy.toml` resolved
    from this package's location. Canonical `decide()` fails closed when
    no policy is readable, so an unresolvable policy denies the run —
    it never bypasses governance.
    """
    if policy_path is not None:
        return Path(policy_path)
    cwd_policy = Path("policy.toml")
    if cwd_policy.is_file():
        return cwd_policy
    return Path(__file__).resolve().parents[3] / "policy.toml"


def compile_invocation_dag(
    capability_id: str,
    payload: dict[str, Any],
    admission: AdmissionRecord,
) -> ExecutionDag:
    """Compile one admitted capability call into a single-node DAG.

    The node's inputs carry the admission context; the lifecycle hashes
    them into the canonical events and the artifact manifest, so the
    sealed run binds capability + payload + grant + admission + scope.
    """
    return ExecutionDag(
        dagId=f"MVP-{admission.admission_id}",
        nodes=[
            DagNode(
                nodeId=MVP_NODE_ID,
                type="SystemAction",
                action=f"mvp:{capability_id}",
                inputs={
                    "capability_id": capability_id,
                    "payload": dict(payload),
                    "grant_id": admission.grant_id,
                    "admission_id": admission.admission_id,
                    "scope": admission.scope,
                },
            )
        ],
        edges=[],
    )


def execute_via_lifecycle(
    adapter: Any,
    capability_id: str,
    payload: dict[str, Any],
    admission: AdmissionRecord,
    *,
    store_dir: str | Path | None = None,
    policy_path: str | Path | None = None,
    key_path: Optional[str] = None,
    ceiling: str = "READ",
    signer_key_pem: Optional[str] = None,
    admission_public_key_pem: Optional[str] = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Execute an admitted adapter call inside the canonical lifecycle.

    Returns (adapter_result, lifecycle_result) ONLY when the canonical
    run executed and sealed with outcome "success". Any other outcome —
    governance DENY (executor never entered), signature trust failure,
    or a failed run (adapter error contained by the lifecycle and sealed
    as a tombstone) — raises LifecycleDelegationDenied carrying the
    lifecycle result.

    Key handling mirrors the MVP seam's existing practice: the seam's
    signer/admission PEMs are delivered through the crypto module's
    documented environment path (`grants._env_keys`, no keystore writes)
    so canonical decide()/verify/seal use one consistent key; when no
    PEMs are supplied, canonical env/keystore resolution applies.
    """
    captured: dict[str, Any] = {}

    def _executor(dag: ExecutionDag, guard: Any) -> list[dict[str, Any]]:
        result = adapter.execute(capability_id, payload)
        captured["result"] = result
        return [{"node_id": MVP_NODE_ID, "status": "COMPLETED", "result": result}]

    dag = compile_invocation_dag(capability_id, payload, admission)
    intent = (
        f"mvp-admitted-invocation:{capability_id} "
        f"grant:{admission.grant_id} admission:{admission.admission_id} "
        f"scope:{admission.scope}"
    )
    with _env_keys(signer_key_pem, admission_public_key_pem):
        lifecycle_result = run_s1_lifecycle(
            intent=intent,
            dag=dag,
            requested_ceiling=ceiling,
            key_path=key_path,
            store_dir=Path(store_dir) if store_dir is not None else default_store_dir(),
            policy_path=resolve_policy_path(policy_path),
            executor_fn=_executor,
        )

    if lifecycle_result.get("executed") is not True or lifecycle_result.get("outcome") != "success":
        outcome = lifecycle_result.get("outcome", "unknown")
        raise LifecycleDelegationDenied(
            f"canonical lifecycle did not execute to a sealed success "
            f"(outcome={outcome!r}); the invocation is refused",
            lifecycle_result,
        )
    return captured["result"], lifecycle_result
