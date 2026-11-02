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

RECORD ENCODING (amendment MINISUITE-MVP-FP12-DELEGATION-AMENDMENT-001,
under the STOP-2 ruling (B), 2026-10-22; inputs extension ruled in
2026-10-23): the canonical lifecycle serializes what this module hands
it with plain canonical JSON (`canonical_json_bytes` —
`json.dumps`), so everything delegation-authored that enters the
canonical record must be JSON-representable. This module is the only
author of MVP node records and of the DAGs they run in, so it applies
`encode_node_result` at exactly the two surfaces where raw values cross
into the canonical record:

1. The handler RESULT placed in the node record (the executor in
   `execute_via_lifecycle`).
2. The payload COPY placed into the compiled DAG node's `inputs`
   (`compile_invocation_dag`) — the lifecycle hashes node inputs
   with the same canonical JSON for the canonical events and the
   artifact manifest's `inputHash`, so a bytes-carrying payload (e.g.
   forge.verify's `artifact_bytes`) dies at input hashing exactly as a
   bytes result died at result serialization.

And ONLY there: the caller of `execute_via_lifecycle` /
`invoke_admitted` still receives the raw adapter result, byte for
byte, and the adapter still receives the raw payload — the
executor closure captures the original payload object; the DAG carries
only the encoded copy.

NAMED CONSEQUENCE of surface 2: for a bytes-carrying payload, the
sealed `inputHash` binds the ENCODED request — the tagged,
self-describing form defined below — not the raw bytes. The exact
original payload is recoverable from the sealed inputs via
`decode_node_result`. For JSON-safe payloads the encoding is the
identity, so their inputs and `inputHash` are unchanged.

The encoding is a recursive leaf transform over dict/list/tuple
structures, and this docstring is its contract surface — a reader of a
sealed canonical capsule decodes node results and DAG inputs by these rules:

- A `bytes` / `bytearray` leaf becomes ONE tagged string:
  `NODE_RESULT_BYTES_TAG` (a NUL character followed by `bytes:b64:`)
  followed by standard base64 of the exact bytes. The tag is
  self-describing: any string leaf beginning with it IS encoded bytes,
  and stripping the tag + base64-decoding recovers the exact bytes
  (`decode_node_result` is the reference inverse). Distinct bytes yield
  distinct encodings. String leaves beginning with the tag are RESERVED
  by this contract — handlers must not emit them as data.
- JSON-native values — str/int/float/bool/None leaves, dict keys of
  those types, and containers composed of them — pass through
  UNCHANGED. The transform is the identity function on JSON-safe
  results, so records for JSON-safe adapters are byte-identical to
  records written before this amendment (FP12's sealed evidence stays
  true of the amended code).
- Tuples encode as JSON arrays — exactly how canonical JSON itself
  renders them; decoding yields lists.
- Any other leaf type raises `NodeResultEncodingError` — fail-closed.
  The lifecycle contains the failure and seals the run as a tombstone;
  the invocation is denied. Nothing is ever str()-coerced into a record.
"""

from __future__ import annotations

import base64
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


#: Tag prefix marking a base64-encoded bytes leaf inside a node record.
#: The leading NUL keeps the tag outside the space of strings a handler
#: would emit as data; canonical JSON escapes it deterministically.
#: See the module docstring for the full encoding contract.
NODE_RESULT_BYTES_TAG = "\x00bytes:b64:"


class NodeResultEncodingError(ValueError):
    """Raised when a handler result cannot be represented in the
    canonical node record (fail-closed: the delegation refuses the
    result rather than coercing it into the sealed record)."""


def encode_node_result(value: Any) -> Any:
    """Encode a handler result for the canonical node record.

    Recursive leaf transform (contract: module docstring). Identity on
    JSON-safe structures; `bytes`/`bytearray` leaves become tagged
    base64 strings; tuples become lists (canonical JSON's own
    rendering); any other leaf type raises NodeResultEncodingError.
    """
    if isinstance(value, (bytes, bytearray)):
        return NODE_RESULT_BYTES_TAG + base64.b64encode(bytes(value)).decode("ascii")
    if isinstance(value, dict):
        encoded: dict[Any, Any] = {}
        for key, item in value.items():
            if key is not None and not isinstance(key, (str, int, float, bool)):
                raise NodeResultEncodingError(
                    f"node result dict key of type {type(key).__name__} is not "
                    "representable in the canonical lifecycle record; refusing "
                    "to coerce (fail-closed)"
                )
            encoded[key] = encode_node_result(item)
        return encoded
    if isinstance(value, (list, tuple)):
        return [encode_node_result(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise NodeResultEncodingError(
        f"node result leaf of type {type(value).__name__} is not representable "
        "in the canonical lifecycle record; refusing to coerce (fail-closed)"
    )


def decode_node_result(value: Any) -> Any:
    """Inverse of `encode_node_result` for values read back from a
    sealed node record: tagged strings decode to the exact original
    `bytes`; all other values pass through structurally (tuples and
    bytearrays return in their JSON-normalized forms — list / bytes)."""
    if isinstance(value, str) and value.startswith(NODE_RESULT_BYTES_TAG):
        return base64.b64decode(
            value[len(NODE_RESULT_BYTES_TAG):].encode("ascii"), validate=True
        )
    if isinstance(value, dict):
        return {key: decode_node_result(item) for key, item in value.items()}
    if isinstance(value, list):
        return [decode_node_result(item) for item in value]
    return value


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

    The payload enters the inputs as an encoded copy
    (`encode_node_result` — module docstring): the adapter never
    sees this copy — it receives the raw payload via the executor
    closure in `execute_via_lifecycle` — and for bytes-carrying
    payloads the sealed `inputHash` therefore binds the encoded
    request, recoverable via `decode_node_result`. JSON-safe payloads
    encode to themselves, so their inputs are unchanged.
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
                    "payload": encode_node_result(dict(payload)),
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
        return [
            {
                "node_id": MVP_NODE_ID,
                "status": "COMPLETED",
                "result": encode_node_result(result),
            }
        ]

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
