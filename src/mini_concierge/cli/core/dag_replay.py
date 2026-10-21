from __future__ import annotations
import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from mini_concierge.cli.core.dag_ir import ExecutionDag, topological_sort
from mini_concierge.cli.core.dag_sealer import verify_capsule_signature
from mini_concierge.cli.core.hvm_engine import execute_sandboxed
from mini_concierge.cli.core.event_log import EventLog

LEDGER_DIR = Path('.system_generated/ledgers')


def _replay_capsule(capsule: dict[str, Any], timeout_per_node: int = 10) -> tuple[list[dict[str, Any]], EventLog]:
    """Shared replay write path: verify the capsule signature, then re-execute
    each node in topological order into a single session ``EventLog``.

    Each node is RE-EMULATED as a synthetic script inside the simulated HVM
    sandbox (``execute_sandboxed``). This never reproduces the original node's
    side effects and never seals receipts or capsules -- it is a
    drift-verification tool, not a production execution path. No
    governance decision is involved because no governed actions are
    performed.

    Returns ``(results, event_log)`` where ``results`` is a list of
    execution summaries ``{nodeId, action, run_id}``.
    """
    # Verify signature first (no public key -> HMAC fallback)
    if not verify_capsule_signature(capsule):
        raise RuntimeError("Capsule signature verification failed")

    # Initialize Session EventLog (UM-2.36 §1.1)
    event_log = EventLog(name=f"dag-replay-{capsule.get('dagId', 'unknown')}")

    # Build ExecutionDag from capsule
    dag = ExecutionDag(
        dagId=capsule.get('dagId'),
        nodes=capsule.get('nodes', []),
        edges=capsule.get('edges', []),
        intentHash=capsule.get('intentHash', ''),
        createdAt=capsule.get('createdAt', '')
    )

    layers = topological_sort(dag)
    results: list[dict[str, Any]] = []

    for layer in layers:
        for node in layer:
            # Prepare a small Python script to emulate the node's action
            script_lines = [f"print('node:{node.nodeId} action:{node.action}')"]
            # For MemoryWrite, produce a write to simulate state drift
            if node.type == 'MemoryWrite' or 'memory:' in node.action:
                script_lines.append("with open('memory_out.txt','w',encoding='utf-8') as f:\n    f.write('memory')")

            script_text = "\n".join(script_lines)
            with tempfile.TemporaryDirectory() as td:
                script_path = Path(td) / f"node_{node.nodeId}.py"
                script_path.write_text(script_text, encoding='utf-8')
                run_id = execute_sandboxed(str(script_path), timeout=timeout_per_node, event_log=event_log)
                results.append({"nodeId": node.nodeId, "action": node.action, "run_id": run_id})

    return results, event_log


def execute_dag_replay(capsule: dict[str, Any], timeout_per_node: int = 10) -> list[dict[str, Any]]:
    """Execute a sealed DAG capsule by running each node in topological order.

    Returns a list of execution summaries: {nodeId, action, run_id}.

    S2-05 class C -- replay verification/re-execution. Trust boundary:
    the capsule signature is verified first; each node is then
    RE-EMULATED as a synthetic script inside the simulated HVM sandbox
    (``execute_sandboxed``). This never reproduces the original node's
    side effects and never seals receipts or capsules -- it is a
    drift-verification tool, not a production execution path. No
    governance decision is involved because no governed actions are
    performed.
    """
    results, _ = _replay_capsule(capsule, timeout_per_node=timeout_per_node)
    return results


def replay_capsule_event_hash(capsule: dict[str, Any], timeout_per_node: int = 10) -> str:
    """Replay a sealed capsule and return the authoritative replay hash.

    Same write path as :func:`execute_dag_replay` (node-by-node topological
    execution into one session ``EventLog``), but returns only a canonical
    hash instead of per-node summaries. Replaying the same capsule twice
    re-derives a byte-identical hash; used by the MC-090 replay-equality
    gate and ``TODO.md`` item 3 closeout.

    Hash construction (explicit): SHA-256 over the canonical JSON encoding
    of the ordered ``[{nodeId, action}]`` pairs produced by the replay.
    Random per-run values (``run_id`` UUIDs, ``EventLog`` event UUIDs and
    wall-clock timestamps, temporary script paths) are deliberately excluded:
    ``EventLog.compute_run_hash()`` chains over those nondeterministic
    fields and therefore cannot satisfy the byte-identical replay property.
    The returned hash binds the deterministic replay content -- the node
    set, their topological order, and their actions.
    """
    results, _ = _replay_capsule(capsule, timeout_per_node=timeout_per_node)
    canonical = [{"nodeId": r["nodeId"], "action": r["action"]} for r in results]
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()
