"""
S1 lifecycle wiring — "one governed run, sealed".

Canonical Run reconciliation gate (2026-09-23), decision D4 (REVISE):
the three thin lifecycle modules are *wiring boundaries*, not new
architectural centers.  Repository mapping — no existing miniGovern /
miniVerify / miniHistory module exists to extend, and creating three new
top-level packages would be new architecture, so all three live here:

    miniGovern   ->  lifecycle.decide()
    miniVerify   ->  lifecycle.verify_run()
    miniHistory  ->  lifecycle.seal_run()

Each function is a thin boundary over EXISTING repository mechanisms:

- decide()      reuses IntakeV2.check_prompt_injection (C0),
                DagValidator.validate_dag (structural limits),
                policy.toml gates, and crypto.sign_payload (Ed25519,
                protocol "sha256+ed25519-v1").
- verify_run()  reuses the reconciled canonical trace-hash derivation
                (gate D1) and the forge.types artifact dataclasses
                (the existing artifact schema — nothing new).
- seal_run()    reuses fractal_manager.seal_worm_capsule / extract_tubz
                (the existing .tubz WORM sealer) and the civ_engine
                per-run ledger file convention
                (.system_generated/ledgers/{run_id}.json).

What this module does NOT create: a second Run model, a second
ExecutionEnvelope, a new DAG vocabulary, a new receipt schema, a new
artifact schema, a new signing protocol, a new history store, or new
governance / verification / persistence architectures.

Execution itself always goes through the existing
ExecutorAgent.execute_dag — this module only translates its output into
canonical events.  NO RECORDED ALLOW -> NO EXECUTION is enforced by
run_s1_lifecycle(): a DENY decision returns before the executor is
entered, and seal_run() refuses to seal anything whose governance
decision is not ALLOW or whose verification did not pass.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import tomllib

from mini_concierge.cli.core.crypto import (
    get_key_paths,
    sign_payload,
    verify_payload,
)
from mini_concierge.cli.core.dag_ir import (
    DagValidator,
    ExecutionDag,
    topological_sort,
)
from mini_concierge.cli.core.fractal_manager import seal_worm_capsule
from mini_concierge.cli.core.memory_guard import ExecutionState, ExecutionStateGuard
from mini_concierge.cli.core.orchestrator import ExecutorAgent
from mini_concierge.forge.types import (
    ArtifactDependency,
    ArtifactManifest,
)

# ---------------------------------------------------------------------------
# Canonical JSON / trace hash (reconciliation gate D1, ACCEPTED)
# ---------------------------------------------------------------------------

#: Canonical event record fields, in declaration order.  Serializers MUST
#: NOT sort keys; records are declaration-ordered dicts.
EVENT_FIELDS = (
    "run_id",
    "seq",
    "node_id",
    "event_type",
    "input_ref",
    "output_ref",
    "payload_hash",
    "deterministic",
)

#: Canonical receipt fields, in declaration order.
RECEIPT_FIELDS = (
    "receipt_id",
    "run_id",
    "trace_hash",
    "artifact_hashes",
    "verification_status",
    "issued_at",
    "signature",
    "key_fingerprint",
)

#: Closed event-type vocabulary for S1.
EVENT_TYPES = frozenset(
    {
        "governance_recorded",
        "node_started",
        "node_completed",
        "node_failed",
        "artifact_emitted",
        "verification_recorded",
    }
)

#: Effect-ceiling lattice (READ < WRITE < TRANSACT).  S1 grants at most READ.
CEILING_ORDER = {"READ": 0, "WRITE": 1, "TRANSACT": 2}
S1_MAX_CEILING = "READ"

#: Canonical signing protocol for S1 (reconciliation gate D2, ACCEPTED).
SIGNING_PROTOCOL = "sha256+ed25519-v1"


def canonical_json_bytes(obj: Any) -> bytes:
    """Canonical JSON bytes: compact separators, declaration-ordered keys,
    UTF-8, non-ASCII unescaped, no trailing newline."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def make_event(
    run_id: str,
    seq: int,
    node_id: str,
    event_type: str,
    input_ref: Optional[str],
    output_ref: Optional[str],
    payload: Any,
    deterministic: bool = True,
) -> Dict[str, Any]:
    """Build one canonical 8-field event record (payload pre-image NOT stored)."""
    if event_type not in EVENT_TYPES:
        raise ValueError(f"unknown event_type {event_type!r}")
    return {
        "run_id": run_id,
        "seq": seq,
        "node_id": node_id,
        "event_type": event_type,
        "input_ref": input_ref,
        "output_ref": output_ref,
        "payload_hash": hashlib.sha256(canonical_json_bytes(payload)).hexdigest(),
        "deterministic": deterministic,
    }


def canonical_trace_hash(events: List[Dict[str, Any]]) -> str:
    """Reconciled D1 derivation::

        hex(sha256(UTF-8(canonical JSON array of 8-field event records,
                         ordered by seq)))

    Timestamps, event ids and diagnostic fields are excluded by construction:
    the 8-field record carries none of them.
    """
    ordered = sorted(events, key=lambda e: e["seq"])
    records = [{k: e[k] for k in EVENT_FIELDS} for e in ordered]
    return hashlib.sha256(canonical_json_bytes(records)).hexdigest()


# ---------------------------------------------------------------------------
# Identity (reconciliation gate D3, ACCEPTED): ULID is a representation
# choice, not a dependency.  Minimal stdlib-only boundary.
# ---------------------------------------------------------------------------

_CROCKFORD32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def mint_ulid() -> str:
    """26-char Crockford Base32 ULID: 48-bit ms time + 80-bit randomness."""
    ms = int(time.time() * 1000) & 0xFFFFFFFFFFFF
    rand = int.from_bytes(secrets.token_bytes(10), "big")
    value = (ms << 80) | rand
    return "".join(_CROCKFORD32[(value >> (5 * (25 - i))) & 31] for i in range(26))


def mint_run_id() -> str:
    """Exactly one lifecycle identity: RunId = INTAKE-<ULID>."""
    return f"INTAKE-{mint_ulid()}"


def artifact_id_for(run_id: str, node_id: str) -> str:
    """Artifact ids are namespaced children of the run id (no parallel identity)."""
    return f"{run_id}:art:{node_id}"


# ---------------------------------------------------------------------------
# miniGovern -> decide()
# ---------------------------------------------------------------------------

#: Gates that must each explicitly grant ALLOW for a decision of ALLOW.
#: S2-04 default-deny: the decision starts DENY, and only unanimous
#: explicit passes flip it to ALLOW.  A missing gate, a silently skipped
#: gate, a duplicated gate, an unknown gate result, or any other unexpected
#: gate state can never produce ALLOW.
REQUIRED_GATES = ("C0", "structural", "C3")

#: Closed gate-result vocabulary.  Any record outside it fails closed.
GATE_RESULTS = frozenset({"pass", "fail"})


def _eval_gate_c0(intent: str) -> Dict[str, Any]:
    """C0 — prompt-injection screen (existing IntakeV2 mechanism)."""
    from mini_concierge.mini_concierge.core.intake import IntakeV2

    try:
        IntakeV2("miniConcierge S1", intent).check_prompt_injection()
    except ValueError as exc:
        return {"gate": "C0", "result": "fail", "detail": str(exc)}
    except Exception as exc:  # unexpected gate state -> fail closed, never pass
        return {
            "gate": "C0",
            "result": "fail",
            "detail": f"gate evaluation error: {type(exc).__name__}: {exc}",
        }
    return {"gate": "C0", "result": "pass",
            "detail": "prompt-injection screen clear"}


def _eval_gate_structural(dag: ExecutionDag) -> Dict[str, Any]:
    """Structural — existing DAG validator limits (<=25 nodes, acyclic, ...)."""
    try:
        DagValidator.validate_dag(dag)
    except Exception as exc:  # validator raises ValueError on violation
        return {"gate": "structural", "result": "fail", "detail": str(exc)}
    return {
        "gate": "structural",
        "result": "pass",
        "detail": (
            f"{len(dag.nodes)} nodes / {len(dag.edges)} edges "
            "within validator limits"
        ),
    }


def _eval_gate_c3(
    requested_ceiling: str, policy_path: str | Path
) -> Dict[str, Any]:
    """C3 — effect ceiling.  S1 grants at most READ and never escalates."""
    try:
        thresholds = _read_policy_thresholds(policy_path)
    except Exception as exc:
        return {
            "gate": "C3",
            "result": "fail",
            "detail": f"policy unreadable: {type(exc).__name__}: {exc}",
        }
    if requested_ceiling not in CEILING_ORDER:
        return {
            "gate": "C3",
            "result": "fail",
            "detail": f"unknown effect ceiling {requested_ceiling!r}",
        }
    if CEILING_ORDER[requested_ceiling] > CEILING_ORDER[S1_MAX_CEILING]:
        return {
            "gate": "C3",
            "result": "fail",
            "detail": (
                f"requested {requested_ceiling} exceeds "
                f"S1 maximum {S1_MAX_CEILING}"
            ),
        }
    return {
        "gate": "C3",
        "result": "pass",
        "detail": (
            f"ceiling {requested_ceiling} within S1 maximum {S1_MAX_CEILING}"
        ),
        "threshold": thresholds.get("c3_threshold"),
    }


def _run_gate(name: str, evaluate: Callable[[], Any]) -> Dict[str, Any]:
    """Evaluate one required gate exactly once.

    A gate that raises, returns nothing, or returns a malformed record is
    recorded as an explicit fail: silently skipped gates can never grant
    ALLOW.
    """
    try:
        record = evaluate()
    except Exception as exc:
        record = None
        error = f"{type(exc).__name__}: {exc}"
    else:
        error = ""
    if (
        not isinstance(record, dict)
        or record.get("gate") != name
        or record.get("result") not in GATE_RESULTS
    ):
        return {
            "gate": name,
            "result": "fail",
            "detail": "gate produced no valid pass record (skipped)"
            + (f": {error}" if error else ""),
        }
    return record


def _all_gates_grant_allow(gates: List[Dict[str, Any]]) -> bool:
    """Default-deny determination.

    ALLOW iff every required gate has exactly one record and that record
    explicitly carries result "pass".  The closed result vocabulary fails
    closed first; then unanimity of explicit passes is required.  Missing,
    skipped, duplicated, unknown-result, or unexpected-state gates return
    False.
    """
    if any(g.get("result") not in GATE_RESULTS for g in gates):
        return False
    by_gate: Dict[Any, List[Any]] = {}
    for g in gates:
        by_gate.setdefault(g.get("gate"), []).append(g.get("result"))
    return all(
        len(by_gate.get(name, [])) == 1 and by_gate[name][0] == "pass"
        for name in REQUIRED_GATES
    )


def _read_policy_thresholds(policy_path: str | Path) -> Dict[str, float]:
    with open(policy_path, "rb") as f:
        data = tomllib.load(f)
    gates = data.get("gates", {})
    return {k: float(v) for k, v in gates.items() if isinstance(v, (int, float))}


def _policy_id(policy_path: str | Path) -> str:
    digest = hashlib.sha256(Path(policy_path).read_bytes()).hexdigest()[:8]
    return f"pol-{digest}"


def decide(
    *,
    run_id: str,
    intent: str,
    dag: ExecutionDag,
    requested_ceiling: str = "READ",
    policy_path: str | Path = "policy.toml",
    key_path: Optional[str] = None,
    decider: str = "lifecycle.decide",
) -> Dict[str, Any]:
    """Establish an explicit governance result for one pre-execution Run.

    Consumes the intent + DAG; produces a signed GovernanceDecision with
    exactly the contract fields (run_id, decision, requested_effect_ceiling,
    granted_effect_ceiling, policy_id, gates, civ_preflight_ref, decided_at,
    decider, signature) in declaration order.

    Gates evaluated (existing mechanisms only):
      C0           IntakeV2.check_prompt_injection (prompt-injection screen)
      structural   DagValidator.validate_dag (existing validator limits)
      C3           effect ceiling: S1 grants at most READ, never escalates
    Policy thresholds are read from the existing policy.toml; civ_preflight_ref
    is null (deontic_pre_flight is per-file; there is no target file at govern
    time).  The decision is signed with Ed25519 whether it is ALLOW or DENY —
    a DENY is evidence too.

    S2-04 default-deny: the decision starts DENY.  Each required gate is
    evaluated exactly once and must explicitly record result "pass"; a
    missing, skipped, duplicated, unknown-result, or otherwise unexpected
    gate state leaves the decision at DENY.  Only unanimous explicit
    passes produce ALLOW.
    """
    # S2-04 default-deny: start DENY; only unanimous explicit gate passes
    # grant ALLOW.  _run_gate records skipped/malformed gates as explicit
    # fails, and _all_gates_grant_allow requires exactly one "pass" record
    # per required gate over the closed result vocabulary.
    gates = [
        _run_gate("C0", lambda: _eval_gate_c0(intent)),
        _run_gate("structural", lambda: _eval_gate_structural(dag)),
        _run_gate("C3", lambda: _eval_gate_c3(requested_ceiling, policy_path)),
    ]
    c3_result = next(g["result"] for g in gates if g["gate"] == "C3")
    granted_ceiling = requested_ceiling if c3_result == "pass" else "NONE"
    decision = "ALLOW" if _all_gates_grant_allow(gates) else "DENY"

    record: Dict[str, Any] = {
        "run_id": run_id,
        "decision": decision,
        "requested_effect_ceiling": requested_ceiling,
        "granted_effect_ceiling": granted_ceiling,
        "policy_id": _policy_id(policy_path),
        "gates": gates,
        "civ_preflight_ref": None,
        "decided_at": datetime.now(timezone.utc).isoformat(),
        "decider": decider,
    }
    sign_input = canonical_json_bytes(record)  # declaration order, no signature yet
    record["signature"] = sign_payload(sign_input, key_path=key_path)
    return record


#: The exact field order ``decide()`` signs.  Mirrors
#: ``governance_verify.DECISION_FIELD_ORDER`` (the membrane-side verifier for
#: decisions that cross a process boundary); the two must stay identical --
#: ``tests/test_gated_contract_closure.py`` asserts it.
_GOVERNANCE_DECISION_FIELDS: Tuple[str, ...] = (
    "run_id",
    "decision",
    "requested_effect_ceiling",
    "granted_effect_ceiling",
    "policy_id",
    "gates",
    "civ_preflight_ref",
    "decided_at",
    "decider",
)


def verify_governance_decision(
    decision: Dict[str, Any],
    key_path: Optional[str] = None,
) -> bool:
    """Verify the Ed25519 signature on a GovernanceDecision record.

    GATE D (Gap 3): a governance decision gains no authority from its
    content (``decision == "ALLOW"``) or from arriving via the expected
    call path.  Before the decision is trusted -- i.e. before
    ``run_s1_lifecycle`` may execute on it or ``seal_run`` may seal on it --
    its signature is verified against the local key resolution (the same
    resolution ``decide()`` signs with).

    This does NOT establish independent authority: signer and verifier are
    the same kernel instance.  It establishes *integrity and provenance*:
    the decision actually passed through ``decide()`` (the gates were
    really evaluated) and was not fabricated, substituted, or mutated
    afterwards.  Cross-boundary authority -- a signed decision arriving
    from outside this process -- is verified by the membrane's V8
    (``governance_verify.verify_decision`` against pinned authority keys),
    not here.

    Returns False for any malformed, unsigned, or unverifiable decision
    (fail closed); never raises on untrusted input.
    """
    if not isinstance(decision, dict):
        return False
    signature = decision.get("signature")
    if not isinstance(signature, str) or not signature:
        return False
    try:
        record = {f: decision[f] for f in _GOVERNANCE_DECISION_FIELDS}
    except KeyError:
        return False
    if any(k != "signature" and k not in _GOVERNANCE_DECISION_FIELDS
           for k in decision):
        # Unknown fields: not a decide() record -- fail closed.  Extra
        # fields would also change the canonical bytes decide() signed.
        return False
    try:
        return verify_payload(
            canonical_json_bytes(record), signature,
            public_key_path=key_path,
        )
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Execution -> canonical events + artifacts (translation layer; the executor
# itself is the existing ExecutorAgent.execute_dag, untouched).
# ---------------------------------------------------------------------------


def build_canonical_events(
    run_id: str,
    dag: ExecutionDag,
    execution_log: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    payloads: Dict[int, Any],
) -> Tuple[List[Dict[str, Any]], Dict[int, Any], List[ArtifactManifest]]:
    """Translate executor output into canonical events + Forge artifacts.

    Node order is the deterministic topological order with lexicographic
    tie-break, taken from the existing topological_sort (dag_ir) — the same
    rule the Rust executor uses.  Appends to ``events``/``payloads`` (which
    already hold the governance_recorded event at seq 1) and returns
    (events, payloads, artifacts).
    """
    log_by_node = {entry.get("node_id"): entry for entry in execution_log}
    node_by_id = {n.nodeId: n for n in dag.nodes}
    deps: Dict[str, List[str]] = {n.nodeId: [] for n in dag.nodes}
    for e in dag.edges:
        deps[e.targetNodeId].append(e.sourceNodeId)

    artifacts: List[ArtifactManifest] = []

    def emit(
        node_id: str,
        event_type: str,
        input_ref: Optional[str],
        output_ref: Optional[str],
        payload: Any,
    ) -> None:
        seq = len(events) + 1
        events.append(
            make_event(run_id, seq, node_id, event_type, input_ref, output_ref, payload)
        )
        payloads[seq] = payload

    ordered_nodes = [n for layer in topological_sort(dag) for n in layer]
    for node in ordered_nodes:
        entry = log_by_node.get(node.nodeId, {})
        status = entry.get("status", "FAILED")
        result = entry.get("result", {})
        node_deps = sorted(deps[node.nodeId])
        input_ref = artifact_id_for(run_id, node_deps[0]) if node_deps else None
        output_ref = artifact_id_for(run_id, node.nodeId)

        # node_completed carries the raw handler result as its payload, so the
        # payload_hash binds the exact bytes the artifact hashes are built from.
        emit(
            node.nodeId,
            "node_completed" if status == "COMPLETED" else "node_failed",
            input_ref,
            output_ref,
            {"action": node.action, "status": status, "result": result},
        )

        if status == "COMPLETED":
            artifact = ArtifactManifest(
                manifestId=f"{output_ref}:manifest",
                artifactId=output_ref,
                type="s1.node-output",
                format="json",
                version="1.0.0",
                inputHash=hashlib.sha256(
                    canonical_json_bytes(node_by_id[node.nodeId].inputs)
                ).hexdigest(),
                outputHash=hashlib.sha256(canonical_json_bytes(result)).hexdigest(),
                configHash=hashlib.sha256(
                    canonical_json_bytes({"action": node.action, "type": node.type})
                ).hexdigest(),
                adapterId="s1.executor-agent",
                adapterVersion="1.0.0",
                schemaHash=hashlib.sha256(b"s1-artifact-schema-v1").hexdigest(),
                dependencies=[
                    ArtifactDependency(
                        artifactId=artifact_id_for(run_id, d), type="s1.node-output"
                    )
                    for d in node_deps
                ],
                provenance={
                    "run_id": run_id,
                    "node_id": node.nodeId,
                    "executor": "ExecutorAgent.execute_dag",
                },
                createdAt=int(time.time()),
                # P3 — envelope linkage (required fields; no defaults).
                # R-1 design choice (b): construct with EXPLICITLY-PROVISIONAL
                # linkage rather than deferring to seal-time. Deferring would
                # change build_canonical_events' return contract and the
                # verify_run/seal_run signatures — a lifecycle-semantics change,
                # out of scope for this slice. The bindings here are truthful
                # about what exists at emission time:
                #  - mission_id: not carried by the S1 lifecycle path
                #    (run_id is INTAKE-<ULID>); empty, as in the forge binding
                #    pattern (spec.mission_id or ""), never invented.
                #  - node_id: the executing node — truthful.
                #  - verification_receipt_id/_hash: the receipt does not exist
                #    until HISTORY (see verify_run docstring). Sentinel
                #    "PENDING:seal" (and its sha256) marks this explicitly;
                #    it cannot be mistaken for a real receipt. Reconciliation
                #    at seal: seal_run binds the Ed25519-verified receipt to
                #    this run's artifacts via run_id in the sealed capsule.
                #  - capability_state: no admission record exists in the S1
                #    lifecycle path (admission is the forge-adapter path, which
                #    carries its own bindings); unclaimed.
                #  - production_pathway: False — verification has not run at
                #    emission. Fail-closed: an artifact is not on the
                #    production pathway until verify+seal. Never silently
                #    promoted.
                mission_id="",
                node_id=node.nodeId,
                verification_receipt_id="PENDING:seal",
                verification_receipt_hash=hashlib.sha256(
                    b"PENDING:seal"
                ).hexdigest(),
                capability_state="",
                production_pathway=False,
            )
            artifacts.append(artifact)
            emit(
                node.nodeId,
                "artifact_emitted",
                None,
                output_ref,
                {
                    "artifact_id": output_ref,
                    "input_hash": artifact.inputHash,
                    "output_hash": artifact.outputHash,
                },
            )

    return events, payloads, artifacts


# ---------------------------------------------------------------------------
# miniVerify -> verify_run()
# ---------------------------------------------------------------------------


def verify_run(
    *,
    run_id: str,
    dag: ExecutionDag,
    events: List[Dict[str, Any]],
    payloads: Dict[int, Any],
    artifacts: List[ArtifactManifest],
    execution_log: List[Dict[str, Any]],
    trace_hash: str,
) -> Dict[str, Any]:
    """Establish the minimum condition for a successful Run.

    outcome == success IFF every check passes:
      1. artifact verification succeeds (output/input hashes recompute from
         the executor's results and the DAG inputs; refs resolve against
         artifacts emitted earlier in the sequence),
      2. validation succeeds (event shape, payload-hash binding, every DAG
         node completed, none failed),
      3. trace-hash replay verification succeeds (canonical_trace_hash over
         the event sequence equals the presented trace hash).

    Note on the contract's "canonical receipt verification" condition: the
    receipt does not exist until HISTORY, so its signature is verified inside
    seal_run() immediately after issuance — the last gate before the run is
    declared successful.  verify_run() covers everything verifiable at VERIFY
    time; seal_run() refuses to seal unless this result is "passed" AND the
    fresh receipt signature verifies.
    """
    checks: List[Dict[str, Any]] = []

    def check(name: str, ok: bool, message: str = "") -> None:
        checks.append({"name": name, "status": "passed" if ok else "failed",
                       "message": message})

    # 2a. Event shape: contiguous seqs, exact 8 fields in order, known types.
    check(
        "events_well_formed",
        [e.get("seq") for e in events] == list(range(1, len(events) + 1))
        and all(list(e.keys()) == list(EVENT_FIELDS) for e in events)
        and all(e.get("event_type") in EVENT_TYPES for e in events),
        f"{len(events)} events",
    )

    # 2b. Payload-hash binding: every event's payload_hash recomputes from
    # the stored pre-image.
    bad_payloads = [
        e["seq"]
        for e in events
        if e["seq"] not in payloads
        or hashlib.sha256(canonical_json_bytes(payloads[e["seq"]])).hexdigest()
        != e["payload_hash"]
    ]
    check("payload_hashes_bind", not bad_payloads,
          f"mismatched seqs: {bad_payloads}" if bad_payloads else "all bind")

    # 2c. Every DAG node completed; none failed.
    seen: Dict[str, set] = {}
    for e in events:
        seen.setdefault(e["node_id"], set()).add(e["event_type"])
    missing = [n.nodeId for n in dag.nodes
               if "node_completed" not in seen.get(n.nodeId, set())]
    failed = [n.nodeId for n in dag.nodes
              if "node_failed" in seen.get(n.nodeId, set())]
    check("all_nodes_completed", not missing and not failed,
          f"missing={missing} failed={failed}" if (missing or failed)
          else f"{len(dag.nodes)} nodes completed")

    # 1. Artifact verification: hashes recompute from executor results / DAG
    # inputs; every ref resolves to an artifact emitted earlier in the seq.
    log_by_node = {entry.get("node_id"): entry for entry in execution_log}
    node_by_id = {n.nodeId: n for n in dag.nodes}
    art_by_id = {a.artifactId: a for a in artifacts}
    emitted_at_seq: Dict[str, int] = {}
    for e in events:
        if e["event_type"] == "artifact_emitted" and e["output_ref"]:
            emitted_at_seq[e["output_ref"]] = e["seq"]
    hash_problems: List[str] = []
    for a in artifacts:
        node_id = a.provenance.get("node_id")
        result = (log_by_node.get(node_id) or {}).get("result", {})
        if a.outputHash != hashlib.sha256(canonical_json_bytes(result)).hexdigest():
            hash_problems.append(f"{a.artifactId}: outputHash mismatch")
        node = node_by_id.get(node_id)
        if node is not None and a.inputHash != hashlib.sha256(
            canonical_json_bytes(node.inputs)
        ).hexdigest():
            hash_problems.append(f"{a.artifactId}: inputHash mismatch")
    ref_problems: List[str] = []
    for e in events:
        for ref_key in ("input_ref", "output_ref"):
            ref = e[ref_key]
            if ref is None:
                continue
            if ref not in art_by_id:
                ref_problems.append(f"seq {e['seq']}: {ref_key}={ref} unknown")
                continue
            emitted = emitted_at_seq.get(ref)
            if e["event_type"] == "artifact_emitted" and ref_key == "output_ref":
                # The emission event carries the ref it emits.
                if emitted != e["seq"]:
                    ref_problems.append(
                        f"seq {e['seq']}: {ref_key}={ref} not emitted here")
            elif ref_key == "input_ref":
                # Inputs must reference artifacts emitted earlier in the seq.
                if emitted is None or emitted >= e["seq"]:
                    ref_problems.append(
                        f"seq {e['seq']}: {ref_key}={ref} not emitted earlier")
            elif e["event_type"] == "node_completed" and ref_key == "output_ref":
                # A node completion forward-declares the artifact its own
                # artifact_emitted event emits at a later seq.
                if emitted is None or emitted <= e["seq"]:
                    ref_problems.append(
                        f"seq {e['seq']}: {ref_key}={ref} never emitted later")
    check("artifact_hashes_recompute", not hash_problems,
          "; ".join(hash_problems) if hash_problems else f"{len(artifacts)} artifacts")
    check("refs_resolve", not ref_problems,
          "; ".join(ref_problems) if ref_problems else "all refs resolve")

    # 3. Trace-hash replay verification.
    recomputed = canonical_trace_hash(events)
    check("trace_hash_matches", recomputed == trace_hash,
          f"recomputed={recomputed[:16]}…")

    status = "passed" if all(c["status"] == "passed" for c in checks) else "failed"
    return {
        "run_id": run_id,
        "status": status,
        "checks": checks,
        "trace_hash": trace_hash,
        "verified_at": datetime.now(timezone.utc).isoformat(),
    }


# ---------------------------------------------------------------------------
# miniHistory -> seal_run()
# ---------------------------------------------------------------------------


def _key_fingerprint(key_path: Optional[str] = None) -> str:
    """Fingerprint of the Ed25519 verification key (sha256 of the public PEM).

    Mirrors verify_payload()'s key resolution: env override first, then the
    registered keystore.
    """
    env_pub = os.environ.get("MINICONCIERGE_PUBLIC_KEY_PEM") or os.environ.get(
        "MINICONCIERGE_PUBLIC_KEY"
    )
    if env_pub:
        pub_pem = (
            env_pub.encode("utf-8")
            if env_pub.strip().startswith("-----BEGIN")
            else Path(env_pub).read_bytes()
        )
    else:
        _priv, pub = get_key_paths(key_path)
        if pub is None or not Path(str(pub)).exists():
            raise FileNotFoundError(
                "No public key available for key_fingerprint."
            )
        pub_pem = Path(str(pub)).read_bytes()
    return hashlib.sha256(pub_pem).hexdigest()


def _write_tombstone(store_dir: Path, run_id: str, reason: str,
                     failed_checks: List[str], trace_hash: str) -> Path:
    """Append-only failure record.  Never deletes or rewrites prior evidence."""
    tombstone = {
        "run_id": run_id,
        "reverted_at": datetime.now(timezone.utc).isoformat(),
        "reason": reason,
        "failed_checks": failed_checks,
        "trace_hash": trace_hash,
    }
    path = store_dir / f"{run_id}_REVERT.json"
    path.write_text(json.dumps(tombstone, indent=2), encoding="utf-8")
    return path


def seal_run(
    *,
    run_id: str,
    intent: str,
    dag: ExecutionDag,
    events: List[Dict[str, Any]],
    payloads: Dict[int, Any],
    artifacts: List[ArtifactManifest],
    execution_log: List[Dict[str, Any]],
    verification: Dict[str, Any],
    governance: Dict[str, Any],
    key_path: Optional[str] = None,
    store_dir: str | Path,
    stage_hook: Optional[Callable[[Path, Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Seal a verified run: receipt + per-run ledger + .tubz WORM capsule.

    Refuses to seal unless governance is an explicit ALLOW *carrying a valid
    decide() signature* (GATE D Gap 3: an unsigned/unverified decision is
    never trusted) and verification passed; on refusal (or verification
    failure) writes only the ``{run_id}_REVERT.json`` tombstone and returns
    outcome "failed" — never a valid successful capsule, never rewriting
    prior history.

    The canonical receipt uses exactly the contract's 8 fields.  Its Ed25519
    signature is verified immediately after issuance (the contract's receipt-
    verification condition, evaluated at the only point the receipt exists);
    the run is "success" IFF that verification succeeds.

    ``stage_hook`` (optional, additive extension for the mission layer): a
    callable ``(stage_dir, seal_context)`` invoked after all canonical stage
    files are written and before the WORM seal, so the caller can add
    payload files (e.g. ``run_manifest.json``) into the capsule.  It is not
    invoked on refusal paths.  The seal context carries run_id, receipt,
    trace_hash, governance, verification, events, artifacts, execution_log.
    """
    store = Path(store_dir)
    store.mkdir(parents=True, exist_ok=True)

    if governance.get("decision") != "ALLOW":
        failed = [c["name"] for c in verification.get("checks", [])]
        tombstone = _write_tombstone(
            store, run_id, "governance_not_allow", failed,
            verification.get("trace_hash", ""))
        return {"outcome": "failed", "run_id": run_id,
                "reason": "governance_not_allow", "tombstone": str(tombstone)}

    # GATE D (Gap 3): "ALLOW" as a string is not authority.  The decision
    # must carry a valid decide() signature or seal_run refuses -- a caller
    # that fabricates {"decision": "ALLOW"} without the kernel key cannot
    # seal a run.
    if not verify_governance_decision(governance):
        tombstone = _write_tombstone(
            store, run_id, "governance_untrusted", [],
            verification.get("trace_hash", ""))
        return {"outcome": "failed", "run_id": run_id,
                "reason": "governance_untrusted", "tombstone": str(tombstone)}

    if verification.get("status") != "passed":
        failed = [c["name"] for c in verification.get("checks", [])
                  if c.get("status") != "passed"]
        tombstone = _write_tombstone(
            store, run_id, "verification_failed", failed,
            verification.get("trace_hash", ""))
        return {"outcome": "failed", "run_id": run_id,
                "reason": "verification_failed",
                "failed_checks": failed, "tombstone": str(tombstone)}

    # Append the verification event, then hash the FULL canonical sequence.
    final_events = list(events)
    final_payloads = dict(payloads)
    seq = len(final_events) + 1
    verification_payload = {
        "status": verification["status"],
        "trace_hash": verification["trace_hash"],
    }
    final_events.append(
        make_event(run_id, seq, "verification", "verification_recorded",
                   None, None, verification_payload)
    )
    final_payloads[seq] = verification_payload
    trace_hash = canonical_trace_hash(final_events)

    # Receipt artifact hashes: order by seq of first artifact_emitted event,
    # tie-break by artifact id (contract §8).
    emitted_seq = {}
    for e in final_events:
        if e["event_type"] == "artifact_emitted" and e["output_ref"]:
            emitted_seq.setdefault(e["output_ref"], e["seq"])
    ordered_artifacts = sorted(artifacts,
                               key=lambda a: (emitted_seq.get(a.artifactId, 0),
                                              a.artifactId))

    # The signature covers the 7 non-signature fields in contract order —
    # the repo's existing precedent (dag_sealer.verify_capsule_signature pops
    # "signature" and verifies the rest).  The slot is reserved first so the
    # receipt dict keeps the exact RECEIPT_FIELDS order.
    receipt: Dict[str, Any] = {
        "receipt_id": f"rcpt-{run_id}",
        "run_id": run_id,
        "trace_hash": trace_hash,
        "artifact_hashes": [a.outputHash for a in ordered_artifacts],
        "verification_status": verification["status"],
        "issued_at": datetime.now(timezone.utc).isoformat(),
        "signature": None,
        "key_fingerprint": _key_fingerprint(key_path),
    }
    assert list(receipt.keys()) == list(RECEIPT_FIELDS)
    sign_input = canonical_json_bytes(
        {k: v for k, v in receipt.items() if k != "signature"}
    )
    signature = sign_payload(sign_input, key_path=key_path)
    # Receipt-verification condition: verify immediately, before success.
    if not verify_payload(sign_input, signature):
        failed = ["receipt_signature_invalid"]
        tombstone = _write_tombstone(store, run_id, "receipt_signature_invalid",
                                     failed, trace_hash)
        return {"outcome": "failed", "run_id": run_id,
                "reason": "receipt_signature_invalid",
                "failed_checks": failed, "tombstone": str(tombstone)}
    receipt["signature"] = signature

    # Per-run ledger (existing civ_engine convention), then .tubz WORM seal
    # (existing fractal_manager mechanism) over the full evidence bundle.
    ledger_dir = store / ".system_generated" / "ledgers"
    ledger_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = ledger_dir / f"{run_id}.json"
    ledger_path.write_text(
        json.dumps(
            {
                "run_id": run_id,
                "intent": intent,
                "phases": ["INTENT", "GOVERN", "EXECUTE", "VERIFY", "HISTORY"],
                "governance_decision": governance["decision"],
                "policy_id": governance["policy_id"],
                "trace_hash": trace_hash,
                "receipt_id": receipt["receipt_id"],
                "artifact_ids": [a.artifactId for a in ordered_artifacts],
                "tubz_path": f"{run_id}.tubz",
                "outcome": "success",
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    stage = store / f"{run_id}.stage"
    stage.mkdir(parents=True, exist_ok=True)
    (stage / "run.json").write_text(
        json.dumps({"run_id": run_id, "intent": intent,
                    "dag": dag.model_dump(mode="json"),
                    "execution_log": execution_log}, indent=2),
        encoding="utf-8")
    (stage / "receipt.json").write_text(json.dumps(receipt, indent=2),
                                        encoding="utf-8")
    (stage / "events.json").write_text(
        json.dumps(final_events, indent=2), encoding="utf-8")
    (stage / "payloads.json").write_text(
        json.dumps({str(k): v for k, v in final_payloads.items()}, indent=2),
        encoding="utf-8")
    (stage / "artifacts.json").write_text(
        json.dumps([asdict(a) for a in ordered_artifacts], indent=2),
        encoding="utf-8")
    (stage / "governance.json").write_text(json.dumps(governance, indent=2),
                                           encoding="utf-8")
    (stage / "verification.json").write_text(
        json.dumps(verification, indent=2), encoding="utf-8")

    # Mission-layer extension point (additive): extra payload files ride
    # inside the WORM capsule without altering the manifest/signing format.
    if stage_hook is not None:
        stage_hook(
            stage,
            {
                "run_id": run_id,
                "receipt": receipt,
                "trace_hash": trace_hash,
                "governance": governance,
                "verification": verification,
                "events": final_events,
                "artifacts": ordered_artifacts,
                "execution_log": execution_log,
            },
        )

    tubz_path = store / f"{run_id}.tubz"
    seal_worm_capsule(str(stage), str(tubz_path), "1.0.0")

    return {
        "outcome": "success",
        "run_id": run_id,
        "receipt": receipt,
        "trace_hash": trace_hash,
        "events": final_events,
        "tubz_path": str(tubz_path),
        "ledger_path": str(ledger_path),
        # historical_state_ref: pointer to the historical state produced by
        # sealing — the existing per-run ledger file (append-only history).
        "historical_state_ref": str(ledger_path),
    }


# ---------------------------------------------------------------------------
# S1 driver: Intake -> Govern -> Execute -> Verify -> History
# ---------------------------------------------------------------------------


def run_s1_lifecycle(
    *,
    intent: str,
    dag: ExecutionDag,
    requested_ceiling: str = "READ",
    key_path: Optional[str] = None,
    store_dir: str | Path,
    policy_path: str | Path = "policy.toml",
    run_id: Optional[str] = None,
    executor_fn: Optional[Callable[[ExecutionDag, ExecutionStateGuard],
                                   List[Dict[str, Any]]]] = None,
    stage_hook: Optional[Callable[[Path, Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Run one governed run through the complete lifecycle.

    NO RECORDED ALLOW -> NO EXECUTION: when decide() returns DENY the
    executor is never entered and the run ends as "denied".  Pass ``run_id``
    to replay an identical run (replay must reuse the run id or the trace
    hash cannot reproduce).

    ``stage_hook`` is passed through to ``seal_run`` (mission-layer payload
    extension point); it is only invoked on the success path.

    S2-05 class A -- governed production execution. This is the CANONICAL
    governed lifecycle: the only surface through which Muse-originated
    execution may reach ExecutorAgent (via the sanctioned executor from
    ``execution_surfaces.make_governed_muse_executor``).

    S2-04 executor containment: if the executor raises, the exception does
    NOT escape uncaught.  It is translated into a canonical node_failed
    event (the error becomes hash-bound evidence) and the run flows through
    the normal VERIFY -> HISTORY path, which records the failure and writes
    only the REVERT tombstone — no receipt, no .tubz, no success.
    """
    run_id = run_id or mint_run_id()

    # GOVERN — explicit result, signed.
    governance = decide(
        run_id=run_id,
        intent=intent,
        dag=dag,
        requested_ceiling=requested_ceiling,
        policy_path=policy_path,
        key_path=key_path,
    )
    # GATE D (Gap 3): the decision gains no authority from its content or
    # from arriving via the expected call path.  Verify the signature
    # decide() just produced before trusting the "decision" field.  An
    # unverifiable decision is never trusted: the run cannot be ALLOW, so
    # it ends "denied" with the executor never entered (fail closed).  This
    # is not a governance DENY -- no decision was established -- but the
    # safe outcome vocabulary member is "denied", matching the membrane's
    # precedent that V8 verification failure -> GOVERNANCE_DENIED.
    # verify_governance_decision resolves the key exactly the way decide()
    # signs (env/keystore when key_path is None); a caller that signed with
    # an explicit key_path the verifier cannot resolve fails closed here.
    if not verify_governance_decision(governance):
        return {
            "outcome": "denied",
            "run_id": run_id,
            "governance": governance,
            "executed": False,
            "trust_failure": "governance_signature_unverified",
        }
    if governance["decision"] != "ALLOW":
        return {
            "outcome": "denied",
            "run_id": run_id,
            "governance": governance,
            "executed": False,
        }

    # Canonical event 1: the governance decision itself.
    events: List[Dict[str, Any]] = []
    payloads: Dict[int, Any] = {}
    gov_payload = {
        "decision": governance["decision"],
        "granted_effect_ceiling": governance["granted_effect_ceiling"],
        "policy_id": governance["policy_id"],
    }
    events.append(make_event(run_id, 1, "governance", "governance_recorded",
                             None, None, gov_payload))
    payloads[1] = gov_payload

    # EXECUTE — the existing DAG executor, nothing else.  The guard follows
    # the same IntentReceived -> CompilingDAG -> DAGCompiled path the
    # existing BoundedAgentOrchestrator.run_workflow drives before execute_dag.
    guard = ExecutionStateGuard()
    guard.transition_to(ExecutionState.CompilingDAG)
    guard.transition_to(ExecutionState.DAGCompiled)
    run_executor = executor_fn or (
        lambda d, g: ExecutorAgent(dry_run=False).execute_dag(d, g)
    )
    execution_error: Optional[str] = None
    try:
        execution_log = run_executor(dag, guard)
    except Exception as exc:  # noqa: BLE001 -- containment boundary
        # S2-04 Task B: a node execution exception enters the governed
        # failure path instead of escaping as an uncaught exception.  The
        # crash becomes a canonical node_failed event (hash-bound evidence);
        # with no node recorded completed, the normal VERIFY -> HISTORY path
        # below fails verification and writes only the REVERT tombstone.
        execution_error = f"{type(exc).__name__}: {exc}"
        seq = len(events) + 1
        crash_payload = {"phase": "EXECUTE", "error": execution_error}
        events.append(
            make_event(run_id, seq, "executor", "node_failed",
                       None, None, crash_payload)
        )
        payloads[seq] = crash_payload
        execution_log = []

    # Translate execution output -> canonical events + artifacts.
    events, payloads, artifacts = build_canonical_events(
        run_id, dag, execution_log, events, payloads
    )

    # VERIFY.
    pre_hash = canonical_trace_hash(events)
    verification = verify_run(
        run_id=run_id,
        dag=dag,
        events=events,
        payloads=payloads,
        artifacts=artifacts,
        execution_log=execution_log,
        trace_hash=pre_hash,
    )

    # HISTORY — seal (or tombstone on failure).
    sealed = seal_run(
        run_id=run_id,
        intent=intent,
        dag=dag,
        events=events,
        payloads=payloads,
        artifacts=artifacts,
        execution_log=execution_log,
        verification=verification,
        governance=governance,
        key_path=key_path,
        store_dir=store_dir,
        stage_hook=stage_hook,
    )

    result = {
        "outcome": sealed["outcome"],
        "run_id": run_id,
        "governance": governance,
        "verification": verification,
        "sealed": sealed,
        "executed": True,
    }
    if execution_error is not None:
        # Post-execution failure: the executor was entered and raised; the
        # governed path above recorded it as a failed run (tombstone only).
        result["execution_error"] = execution_error
    return result
