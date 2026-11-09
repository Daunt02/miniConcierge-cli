"""Mission layer — durable mission runs over the S1 governed lifecycle.

miniMuse-side coordination substrate: missions group governed runs under a
stable mission identity, record the authorization each run executed under,
classify replayability from captured evidence, seal a ``run_manifest.json``
into the WORM capsule payload (via ``seal_run``'s additive ``stage_hook``),
issue a signed mission receipt envelope that *references* (never alters)
the S1 8-field canonical receipt, and provide governed replay.

What this module does NOT create: a second governance authority (every run
and every replay goes through ``lifecycle.decide()``), a second execution
history (S1 events/ledger remain canonical), a second persistent state
machine (the MissionStore only *records* outcomes), or a new signing
protocol (``sha256+ed25519-v1`` throughout).

Replay = load durable run -> validate integrity -> resolve durable inputs
-> re-enter the FULL canonical Intake/Govern/Execute/Verify/Receipt path
with a NEW run id -> new evidence, new receipt, explicit lineage.  Replay
never prints the old transcript and never mutates the original run.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import tomllib

from mini_concierge.cli.core import lifecycle as L
from mini_concierge.cli.core.crypto import sign_payload, verify_payload
from mini_concierge.cli.core.dag_ir import ExecutionDag
from mini_concierge.cli.core.fractal_manager import extract_tubz
from mini_concierge.cli.core.lifecycle import _key_fingerprint
from mini_concierge.cli.core.mission_store import MissionStore
from mini_concierge.cli.exceptions import IntegrityError

# ---------------------------------------------------------------------------
# Identity + versioning
# ---------------------------------------------------------------------------

#: Version of the run-capsule manifest format defined in this module.
TUBZ_RUN_VERSION = "tubz-run-1.0"

#: Replayability classification vocabulary (closed).
REPLAYABILITY = frozenset({"DETERMINISTIC", "CONTROLLED", "NON_REPLAYABLE"})

#: Field order of the mission receipt envelope (signed, declaration order).
MISSION_RECEIPT_FIELDS = (
    "mission_receipt_id",
    "mission_id",
    "run_id",
    "parent_run_id",
    "replay_of",
    "s1_receipt_id",
    "authorization_reference",
    "execution_result",
    "verification_result",
    "artifact_digests",
    "evidence_refs",
    "integrity_digest",
    "tubz_ref",
    "tubz_digest",
    "miniconcierge_version",
    "repository_commit",
    "issued_at",
    "key_fingerprint",
    "signature",
)


def mint_mission_id() -> str:
    """Stable mission identity: MISSION-<ULID>, distinct from any run id."""
    return f"MISSION-{L.mint_ulid()}"


def mint_authorization_reference() -> str:
    """Stable authorization identity: AUTH-<ULID>."""
    return f"AUTH-{L.mint_ulid()}"


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _repo_root() -> Optional[Path]:
    """Repository root derived from this file's location (honest fallback)."""
    root = Path(__file__).resolve().parents[4]
    return root if (root / ".git").exists() else None


def miniconcierge_version() -> str:
    """miniConcierge version from pyproject.toml; 'unknown' if unreadable."""
    root = _repo_root()
    if root is not None:
        try:
            with open(root / "pyproject.toml", "rb") as f:
                data = tomllib.load(f)
            version = data.get("project", {}).get("version")
            if isinstance(version, str) and version:
                return version
        except Exception:
            pass
    return "unknown"


def repository_commit() -> str:
    """Current git HEAD; 'unknown' labeled honestly when unavailable."""
    root = _repo_root()
    if root is None:
        return "unknown"
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except Exception:
        pass
    return "unknown"


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class MissionError(Exception):
    """Base error for the mission layer."""


class AuthorizationError(MissionError):
    """Unknown, forged, or cross-mission authorization reference."""


class ReplayError(MissionError):
    """Replay refused or failed (fail-closed)."""


# ---------------------------------------------------------------------------
# Domain records
# ---------------------------------------------------------------------------


@dataclass
class Authorization:
    authorization_reference: str
    mission_id: str
    authorized_by: str
    scope: str
    decided_at: str


@dataclass
class Mission:
    mission_id: str
    name: str
    intent: str
    created_at: str
    authorizations: List[Dict[str, Any]] = field(default_factory=list)


def create_mission(
    *,
    name: str,
    intent: str,
    store_dir: str | Path,
) -> Dict[str, Any]:
    """Create a mission with a stable identity and persist it."""
    store = MissionStore(store_dir)
    mission = asdict(
        Mission(
            mission_id=mint_mission_id(),
            name=name,
            intent=intent,
            created_at=_utcnow(),
        )
    )
    store.save_mission(mission)
    store.append_registry("mission_created", {"mission_id": mission["mission_id"]})
    return mission


def authorize_mission(
    *,
    mission_id: str,
    authorized_by: str,
    scope: str,
    store_dir: str | Path,
) -> Dict[str, Any]:
    """Record an operator authorization against a mission.

    This is mission-layer authorization (who approved the run, under what
    scope).  It does NOT replace S1 governance: every run still passes
    through ``lifecycle.decide()``.
    """
    store = MissionStore(store_dir)
    mission = store.get_mission(mission_id)
    if mission is None:
        raise MissionError(f"unknown mission_id {mission_id!r}")
    authorization = asdict(
        Authorization(
            authorization_reference=mint_authorization_reference(),
            mission_id=mission_id,
            authorized_by=authorized_by,
            scope=scope,
            decided_at=_utcnow(),
        )
    )
    mission.setdefault("authorizations", []).append(authorization)
    store.save_mission(mission)
    store.append_registry(
        "mission_authorized",
        {
            "mission_id": mission_id,
            "authorization_reference": authorization["authorization_reference"],
            "authorized_by": authorized_by,
        },
    )
    return authorization


def _require_authorization(
    mission: Dict[str, Any], authorization_reference: str
) -> Dict[str, Any]:
    """Validate an authorization reference against the mission's record.

    Fail closed: unknown references, forged references, and references
    issued for a different mission are all rejected with AuthorizationError.
    """
    for authz in mission.get("authorizations", []):
        if authz.get("authorization_reference") == authorization_reference:
            if authz.get("mission_id") != mission["mission_id"]:
                break
            return authz
    raise AuthorizationError(
        "unknown or forged authorization_reference "
        f"{authorization_reference!r} for mission {mission['mission_id']!r}"
    )


# ---------------------------------------------------------------------------
# Replayability classification (computed from evidence, never assumed)
# ---------------------------------------------------------------------------

#: Substrings that mark a node action as touching the outside world.
_EXTERNAL_ACTION_HINTS = (
    "http://", "https://", "web", "fetch", "network", "email", "smtp",
    "webhook", "download", "upload", "curl", "api_call", "browser",
)


def classify_replayability(
    dag: ExecutionDag, execution_log: List[Dict[str, Any]]
) -> tuple[str, str]:
    """Classify a run's replayability from captured evidence.

    DETERMINISTIC — every node completed, every action in the deterministic
      set, all inputs captured in the DAG snapshot: replay from durable
      inputs reproduces the execution.
    CONTROLLED — external/nondeterministic actions present: replay proceeds
      only with the captured inputs/fixtures stored in the DAG snapshot.
    NON_REPLAYABLE — evidence insufficient to reconstruct the execution
      (nodes missing from the log or not COMPLETED): replay is refused.
    """
    log_by_node = {e.get("node_id"): e for e in (execution_log or [])}
    incomplete = [
        n.nodeId
        for n in dag.nodes
        if (log_by_node.get(n.nodeId) or {}).get("status") != "COMPLETED"
    ]
    if incomplete:
        return (
            "NON_REPLAYABLE",
            f"evidence insufficient: nodes not COMPLETED: {incomplete}",
        )
    external = [
        n.nodeId
        for n in dag.nodes
        if n.type != "SystemAction"
        or any(h in (n.action or "").lower() for h in _EXTERNAL_ACTION_HINTS)
    ]
    if external:
        return (
            "CONTROLLED",
            f"external/nondeterministic actions present at nodes {external}; "
            "replay uses captured inputs from the DAG snapshot",
        )
    return (
        "DETERMINISTIC",
        "all node actions in the deterministic set; "
        "all inputs captured in the DAG snapshot",
    )


# ---------------------------------------------------------------------------
# Run manifest (rides as WORM capsule payload via seal_run's stage_hook)
# ---------------------------------------------------------------------------


def build_run_manifest(
    *,
    mission_id: str,
    authorization_reference: str,
    parent_run_id: Optional[str],
    replay_of: Optional[str],
    intent: str,
    requested_ceiling: str,
    dag: ExecutionDag,
    seal_context: Dict[str, Any],
) -> Dict[str, Any]:
    """Build the §5 run-capsule manifest from seal-time evidence.

    Called from ``seal_run``'s ``stage_hook`` — i.e. after the S1 receipt is
    issued and verified, before the WORM seal — so the manifest carries the
    receipt, trace hash and verification results.  Serialized with
    ``canonical_json_bytes`` (declaration order, deterministic); its sha256
    is the stable capsule identity (``tubz_digest``), recorded OUTSIDE the
    capsule in the RunRecord.
    """
    receipt = seal_context["receipt"]
    governance = seal_context["governance"]
    verification = seal_context["verification"]
    events = seal_context["events"]
    artifacts = seal_context["artifacts"]
    trace_hash = seal_context["trace_hash"]
    replayability, replay_reason = classify_replayability(
        dag, seal_context.get("execution_log") or []
    )
    return {
        "tubz_version": TUBZ_RUN_VERSION,
        "mission_id": mission_id,
        "run_id": seal_context["run_id"],
        "parent_run_id": parent_run_id,
        "authorization_reference": authorization_reference,
        "created_at": _utcnow(),
        "miniconcierge_version": miniconcierge_version(),
        "repository_commit": repository_commit(),
        "input": {"intent": intent, "requested_ceiling": requested_ceiling},
        "resolved_policy": {
            "policy_id": governance["policy_id"],
            "granted_effect_ceiling": governance["granted_effect_ceiling"],
            "gates": [
                {"gate": g["gate"], "result": g["result"],
                 "detail": g.get("detail", "")}
                for g in governance["gates"]
            ],
        },
        "execution_plan": dag.model_dump(mode="json"),
        "execution_events": {
            "count": len(events),
            "trace_hash": trace_hash,
            "ref": "payload/events.json",
        },
        "artifacts": [
            {
                "artifact_id": a.artifactId,
                "output_hash": a.outputHash,
                "input_hash": a.inputHash,
            }
            for a in artifacts
        ],
        "evidence_refs": {
            "run": "payload/run.json",
            "events": "payload/events.json",
            "payloads": "payload/payloads.json",
            "artifacts": "payload/artifacts.json",
            "governance": "payload/governance.json",
            "verification": "payload/verification.json",
            "receipt": "payload/receipt.json",
        },
        "verification_results": {
            "status": verification["status"],
            "checks": [
                {"name": c["name"], "status": c["status"]}
                for c in verification.get("checks", [])
            ],
        },
        "receipt": receipt,
        "integrity_metadata": {
            "trace_hash": trace_hash,
            "receipt_id": receipt["receipt_id"],
            "artifact_hashes": receipt["artifact_hashes"],
            "capsule": "WORM Ed25519 via fractal_manager.seal_worm_capsule",
        },
        "replay_metadata": {
            "replayability": replayability,
            "replayability_reason": replay_reason,
            "replay_of": replay_of,
        },
    }


def tubz_digest_of_manifest(manifest: Dict[str, Any]) -> str:
    """Stable capsule identity: sha256 of the canonical manifest bytes."""
    return hashlib.sha256(L.canonical_json_bytes(manifest)).hexdigest()


def extract_verified_capsule(
    tubz_path: str | Path, dest_dir: str | Path
) -> Path:
    """Extract a .tubz capsule, normalizing corruption into IntegrityError.

    ``extract_tubz`` raises ``IntegrityError("INTEGRITY_DRIFT: ...")`` for
    seal/geometry violations, but a byte-level corruption of the ZIP
    container itself surfaces as ``zipfile.BadZipFile``/``zlib.error``.
    The mission surface speaks one integrity language: any extraction
    failure becomes ``IntegrityError`` with the ``INTEGRITY_DRIFT``
    vocabulary.  The sealer itself is untouched — this is a mission-layer
    normalization.  Fail closed: never returns on a corrupt capsule.
    """
    try:
        extract_tubz(str(tubz_path), str(dest_dir))
    except IntegrityError:
        raise
    except Exception as exc:  # noqa: BLE001 -- normalize to INTEGRITY_DRIFT
        raise IntegrityError(
            f"INTEGRITY_DRIFT: capsule unreadable "
            f"({type(exc).__name__}: {exc})"
        ) from exc
    return Path(dest_dir)


# ---------------------------------------------------------------------------
# Mission receipt envelope (references the S1 receipt; never alters it)
# ---------------------------------------------------------------------------


def issue_mission_receipt(
    *,
    record: Dict[str, Any],
    key_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Issue the signed mission receipt envelope for a sealed run.

    The S1 8-field receipt is embedded by reference (its id) and its digest
    is bound via ``integrity_digest``; the envelope never re-signs over
    altered S1 fields.  Same ``sha256+ed25519-v1`` protocol; the signature
    is verified immediately before the receipt is returned.
    """
    receipt: Dict[str, Any] = {
        "mission_receipt_id": f"mrcpt-{record['run_id']}",
        "mission_id": record["mission_id"],
        "run_id": record["run_id"],
        "parent_run_id": record.get("parent_run_id"),
        "replay_of": record.get("replay_of"),
        "s1_receipt_id": record["receipt_id"],
        "authorization_reference": record["authorization_reference"],
        "execution_result": "success",
        "verification_result": record["verification_status"],
        "artifact_digests": record["artifact_hashes"],
        "evidence_refs": record["evidence_refs"],
        "integrity_digest": record["trace_hash"],
        "tubz_ref": record["tubz_ref"],
        "tubz_digest": record["tubz_digest"],
        "miniconcierge_version": record["miniconcierge_version"],
        "repository_commit": record["repository_commit"],
        "issued_at": _utcnow(),
        "key_fingerprint": _key_fingerprint(key_path),
        "signature": None,
    }
    assert list(receipt.keys()) == list(MISSION_RECEIPT_FIELDS)
    sign_input = L.canonical_json_bytes(
        {k: v for k, v in receipt.items() if k != "signature"}
    )
    signature = sign_payload(sign_input, key_path=key_path)
    if not verify_payload(sign_input, signature):
        raise MissionError("mission receipt signature failed immediate verification")
    receipt["signature"] = signature
    return receipt


# ---------------------------------------------------------------------------
# run_mission — mission run through the canonical S1 lifecycle
# ---------------------------------------------------------------------------


def _default_executor(
    dag: ExecutionDag, guard: Any
) -> List[Dict[str, Any]]:
    from mini_concierge.cli.core.orchestrator import ExecutorAgent

    return ExecutorAgent(dry_run=False).execute_dag(dag, guard)


def run_mission(
    *,
    mission_id: str,
    authorization_reference: str,
    dag: ExecutionDag,
    intent: Optional[str] = None,
    requested_ceiling: str = "READ",
    store_dir: str | Path,
    policy_path: str | Path = "policy.toml",
    key_path: Optional[str] = None,
    executor_fn: Optional[Callable[..., List[Dict[str, Any]]]] = None,
    parent_run_id: Optional[str] = None,
    replay_of: Optional[str] = None,
    run_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute a mission run through the FULL canonical S1 lifecycle.

    Mission-layer authorization is validated first (forged references fail
    closed); governance is then decided fresh by ``lifecycle.decide()``
    inside ``run_s1_lifecycle`` — the mission layer never inherits or
    fabricates a governance decision.  On success the run manifest is
    sealed into the .tubz payload, a RunRecord is persisted, and a signed
    mission receipt envelope is issued.  On denied/failed runs only the S1
    tombstone exists; no RunRecord and no mission receipt are created.
    """
    store = MissionStore(store_dir)
    mission = store.get_mission(mission_id)
    if mission is None:
        raise MissionError(f"unknown mission_id {mission_id!r}")
    _require_authorization(mission, authorization_reference)
    intent_final = intent if intent is not None else mission["intent"]

    captured: Dict[str, Any] = {}

    def _capturing_executor(d, guard):
        log = (executor_fn or _default_executor)(d, guard)
        captured["execution_log"] = log
        return log

    manifest_cell: Dict[str, Any] = {}

    def _stage_hook(stage: Path, seal_context: Dict[str, Any]) -> None:
        manifest = build_run_manifest(
            mission_id=mission_id,
            authorization_reference=authorization_reference,
            parent_run_id=parent_run_id,
            replay_of=replay_of,
            intent=intent_final,
            requested_ceiling=requested_ceiling,
            dag=dag,
            seal_context=seal_context,
        )
        (stage / "run_manifest.json").write_text(
            L.canonical_json_bytes(manifest).decode("utf-8"), encoding="utf-8"
        )
        manifest_cell["manifest"] = manifest

    result = L.run_s1_lifecycle(
        intent=intent_final,
        dag=dag,
        requested_ceiling=requested_ceiling,
        key_path=key_path,
        store_dir=store_dir,
        policy_path=policy_path,
        run_id=run_id,
        executor_fn=_capturing_executor,
        stage_hook=_stage_hook,
    )
    run_id = result["run_id"]

    if result["outcome"] != "success":
        store.append_registry(
            "run_not_sealed",
            {
                "mission_id": mission_id,
                "run_id": run_id,
                "outcome": result["outcome"],
                "authorization_reference": authorization_reference,
            },
        )
        return {
            "outcome": result["outcome"],
            "mission_id": mission_id,
            "run_id": run_id,
            "reason": result.get("sealed", {}).get("reason")
            or result.get("trust_failure"),
            "governance": result.get("governance"),
        }

    sealed = result["sealed"]
    manifest_path = Path(store_dir) / f"{run_id}.stage" / "run_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    tubz_digest = tubz_digest_of_manifest(manifest)

    record: Dict[str, Any] = {
        "run_id": run_id,
        "mission_id": mission_id,
        "parent_run_id": parent_run_id,
        "replay_of": replay_of,
        "authorization_reference": authorization_reference,
        "miniconcierge_version": manifest["miniconcierge_version"],
        "repository_commit": manifest["repository_commit"],
        "created_at": manifest["created_at"],
        "intent": intent_final,
        "requested_ceiling": requested_ceiling,
        "dag_snapshot": dag.model_dump(mode="json"),
        "governance": {
            "decision": sealed_governance_decision(result),
            "policy_id": result["governance"]["policy_id"],
            "granted_effect_ceiling": result["governance"][
                "granted_effect_ceiling"
            ],
            "decided_at": result["governance"]["decided_at"],
        },
        "trace_hash": sealed["trace_hash"],
        "verification_status": result["verification"]["status"],
        "receipt_id": sealed["receipt"]["receipt_id"],
        "artifact_hashes": sealed["receipt"]["artifact_hashes"],
        "tubz_ref": sealed["tubz_path"],
        "tubz_digest": tubz_digest,
        "replayability": manifest["replay_metadata"]["replayability"],
        "replayability_reason": manifest["replay_metadata"][
            "replayability_reason"
        ],
        "evidence_refs": {
            "ledger": sealed["ledger_path"],
            "tubz": sealed["tubz_path"],
            "run_manifest": str(manifest_path),
            "s1_receipt": "payload/receipt.json",
        },
    }
    store.save_run(record)
    mission_receipt = issue_mission_receipt(record=record, key_path=key_path)
    receipt_path = store.save_mission_receipt(run_id, mission_receipt)
    store.append_registry(
        "run_sealed",
        {
            "mission_id": mission_id,
            "run_id": run_id,
            "parent_run_id": parent_run_id,
            "replay_of": replay_of,
            "receipt_id": record["receipt_id"],
            "mission_receipt_id": mission_receipt["mission_receipt_id"],
            "tubz_digest": tubz_digest,
            "authorization_reference": authorization_reference,
        },
    )
    return {
        "outcome": "success",
        "mission_id": mission_id,
        "run_id": run_id,
        "parent_run_id": parent_run_id,
        "replay_of": replay_of,
        "run_record": record,
        "mission_receipt": mission_receipt,
        "mission_receipt_path": str(receipt_path),
        "tubz_digest": tubz_digest,
        "sealed": sealed,
        "governance": result["governance"],
        "verification": result["verification"],
    }


def sealed_governance_decision(result: Dict[str, Any]) -> str:
    """Decision recorded for the sealed run (ALLOW by construction here)."""
    return result["governance"]["decision"]


# ---------------------------------------------------------------------------
# Integrity verification of a persisted run
# ---------------------------------------------------------------------------


def verify_run_integrity(
    *, store_dir: str | Path, run_id: str
) -> Dict[str, Any]:
    """Independently verify a persisted run's integrity.

    Checks: .tubz extracts without INTEGRITY_DRIFT; the run-manifest digest
    recomputes to the recorded tubz_digest; the manifest names this run;
    the S1 receipt signature verifies; the trace hash recomputes from the
    extracted events; the receipt's artifact hashes match the manifest.
    """
    store = MissionStore(store_dir)
    record = store.get_run(run_id)
    if record is None:
        return {"run_id": run_id, "ok": False, "checks": [],
                "error": "unknown run_id"}
    checks: List[Dict[str, Any]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"name": name, "passed": ok, "detail": detail})

    tubz_path = Path(record["tubz_ref"])
    check("tubz_exists", tubz_path.is_file(), str(tubz_path))
    if not tubz_path.is_file():
        return {"run_id": run_id, "ok": False, "checks": checks}

    tmp = Path(tempfile.mkdtemp(prefix="tubz-verify-"))
    try:
        extract_verified_capsule(str(tubz_path), str(tmp))
    except IntegrityError as exc:
        check("tubz_extracts_clean", False, str(exc))
        return {"run_id": run_id, "ok": False, "checks": checks}
    except Exception as exc:  # noqa: BLE001 -- fail closed on any error
        check("tubz_extracts_clean", False, f"{type(exc).__name__}: {exc}")
        return {"run_id": run_id, "ok": False, "checks": checks}
    check("tubz_extracts_clean", True, "WORM seal signature + geometry valid")

    manifest_file = tmp / "run_manifest.json"
    if not manifest_file.is_file():
        check("manifest_present", False, "run_manifest.json missing from capsule")
        return {"run_id": run_id, "ok": False, "checks": checks}
    check("manifest_present", True, "")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))

    recomputed = tubz_digest_of_manifest(manifest)
    check(
        "manifest_digest_matches",
        recomputed == record["tubz_digest"],
        f"recomputed={recomputed[:16]}… recorded={record['tubz_digest'][:16]}…",
    )
    check(
        "manifest_names_run",
        manifest.get("run_id") == run_id
        and manifest.get("mission_id") == record["mission_id"],
        f"manifest run_id={manifest.get('run_id')}",
    )

    s1_receipt = manifest.get("receipt") or {}
    unsigned = {k: s1_receipt[k] for k in L.RECEIPT_FIELDS if k != "signature"}
    sig_ok = verify_payload(
        L.canonical_json_bytes(unsigned), s1_receipt.get("signature") or ""
    )
    check("s1_receipt_signature", sig_ok,
          f"receipt_id={s1_receipt.get('receipt_id')}")

    events_file = tmp / "events.json"
    if events_file.is_file():
        events = json.loads(events_file.read_text(encoding="utf-8"))
        replayed = L.canonical_trace_hash(events)
        check(
            "trace_hash_recomputes",
            replayed == s1_receipt.get("trace_hash"),
            f"replayed={replayed[:16]}…",
        )
    else:
        check("trace_hash_recomputes", False, "events.json missing from capsule")

    manifest_hashes = [a.get("output_hash") for a in manifest.get("artifacts", [])]
    check(
        "artifact_hashes_match",
        manifest_hashes == list(s1_receipt.get("artifact_hashes", [])),
        f"{len(manifest_hashes)} artifacts",
    )

    # Defense in depth: the payload's artifacts.json must agree with the
    # manifest's artifact claims (with a valid WORM seal this is implied by
    # the geometry hash, but the check is explicit and independently
    # reported).
    artifacts_file = tmp / "artifacts.json"
    if artifacts_file.is_file():
        payload_artifacts = json.loads(
            artifacts_file.read_text(encoding="utf-8"))
        payload_hashes = [a.get("outputHash") for a in payload_artifacts]
        check(
            "artifacts_payload_consistent",
            payload_hashes == manifest_hashes
            and len(payload_artifacts) == len(manifest.get("artifacts", [])),
            f"{len(payload_artifacts)} payload artifacts",
        )
    else:
        check("artifacts_payload_consistent", False,
              "artifacts.json missing from capsule payload")

    ok = all(c["passed"] for c in checks)
    return {"run_id": run_id, "ok": ok, "checks": checks}


# ---------------------------------------------------------------------------
# Replay — governed re-execution with explicit lineage
# ---------------------------------------------------------------------------


def _record_from_tubz(
    tubz_path: str | Path, store: MissionStore
) -> Dict[str, Any]:
    """Resolve a RunRecord from a bare .tubz capsule.

    Integrity is established first (extract_tubz raises on tamper); the
    manifest digest is recomputed.  If the store already holds the record
    (matched by digest) it is preferred; otherwise a provisional record is
    derived from the manifest so a portable capsule can still be replayed
    against a registered mission.
    """
    tubz_path = str(tubz_path)
    tmp = Path(tempfile.mkdtemp(prefix="tubz-replay-"))
    # IntegrityError propagates: fail closed, no new run is started.
    extract_verified_capsule(tubz_path, str(tmp))
    manifest_file = tmp / "run_manifest.json"
    if not manifest_file.is_file():
        raise ReplayError("capsule has no run_manifest.json: not a mission run")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    digest = tubz_digest_of_manifest(manifest)
    stored = store.find_by_tubz_digest(digest)
    if stored is not None:
        return stored
    return {
        "run_id": manifest["run_id"],
        "mission_id": manifest["mission_id"],
        "parent_run_id": manifest.get("parent_run_id"),
        "replay_of": (manifest.get("replay_metadata") or {}).get("replay_of"),
        "authorization_reference": manifest["authorization_reference"],
        "miniconcierge_version": manifest.get("miniconcierge_version"),
        "repository_commit": manifest.get("repository_commit"),
        "created_at": manifest.get("created_at"),
        "intent": (manifest.get("input") or {}).get("intent", ""),
        "requested_ceiling": (manifest.get("input") or {}).get(
            "requested_ceiling", "READ"),
        "dag_snapshot": manifest.get("execution_plan"),
        "trace_hash": (manifest.get("integrity_metadata") or {}).get("trace_hash"),
        "verification_status": (manifest.get("verification_results") or {}).get(
            "status"),
        "receipt_id": (manifest.get("integrity_metadata") or {}).get("receipt_id"),
        "artifact_hashes": (manifest.get("integrity_metadata") or {}).get(
            "artifact_hashes", []),
        "tubz_ref": tubz_path,
        "tubz_digest": digest,
        "replayability": (manifest.get("replay_metadata") or {}).get(
            "replayability"),
        "replayability_reason": (manifest.get("replay_metadata") or {}).get(
            "replayability_reason"),
        "evidence_refs": {"tubz": tubz_path},
        "_provisional": True,
    }


def replay_run(
    *,
    run_id: Optional[str] = None,
    tubz_path: Optional[str | Path] = None,
    authorization_reference: str,
    store_dir: str | Path,
    policy_path: str | Path = "policy.toml",
    key_path: Optional[str] = None,
    executor_fn: Optional[Callable[..., List[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    """Replay a durable run through the canonical governed path.

    Exactly one of ``run_id`` / ``tubz_path`` identifies the original run.
    The original capsule's integrity is validated, replayability is checked
    (NON_REPLAYABLE refuses, fail-closed), and the mission authorization is
    validated — then a NEW run id is minted and ``run_mission`` re-enters
    the full Intake→Govern→Execute→Verify→Receipt path.  Governance is
    re-decided for the replay; the original ALLOW is never inherited.

    The original run record, receipt and .tubz are never modified.
    """
    if (run_id is None) == (tubz_path is None):
        raise ReplayError("exactly one of run_id / tubz_path is required")
    store = MissionStore(store_dir)

    if run_id is not None:
        record = store.get_run(run_id)
        if record is None:
            raise ReplayError(f"unknown run_id {run_id!r}")
        tubz = record["tubz_ref"]
    else:
        assert tubz_path is not None
        tubz = str(tubz_path)
        record = None  # resolved below from the capsule

    # Integrity gate 1: the WORM seal itself (raises IntegrityError on
    # tamper — propagates, fail closed, no new run is started).
    tmp = Path(tempfile.mkdtemp(prefix="tubz-replay-"))
    extract_verified_capsule(tubz, str(tmp))
    manifest = json.loads((tmp / "run_manifest.json").read_text(encoding="utf-8"))

    # Integrity gate 2: the manifest digest must match the recorded digest.
    recomputed = tubz_digest_of_manifest(manifest)
    recorded_digest = (record or {}).get("tubz_digest") or recomputed
    if record is not None:
        if recomputed != record["tubz_digest"]:
            raise ReplayError(
                "manifest digest mismatch: capsule or run record tampered "
                f"(recomputed={recomputed[:16]}… "
                f"recorded={record['tubz_digest'][:16]}…)"
            )
        if manifest.get("run_id") != record["run_id"]:
            raise ReplayError("capsule manifest names a different run_id")
    else:
        record = _record_from_tubz(tubz, store)
        if recomputed != record["tubz_digest"]:
            raise ReplayError("manifest digest mismatch on bare capsule")

    # Replayability gate: NON_REPLAYABLE refuses, fail-closed, no execution.
    replayability = record.get("replayability")
    if replayability == "NON_REPLAYABLE":
        raise ReplayError(
            "replay refused: run classified NON_REPLAYABLE — "
            f"{record.get('replayability_reason')}"
        )
    if replayability not in REPLAYABILITY:
        raise ReplayError(
            f"replay refused: unknown replayability {replayability!r}"
        )

    # Authorization gate: the mission must be registered in this store and
    # the reference must be one of its recorded authorizations (forged
    # references rejected; cross-mission references rejected).
    mission = store.get_mission(record["mission_id"])
    if mission is None:
        raise ReplayError(
            f"mission {record['mission_id']!r} not registered in this store"
        )
    _require_authorization(mission, authorization_reference)

    dag_snapshot = record.get("dag_snapshot") or manifest.get("execution_plan")
    if not dag_snapshot:
        raise ReplayError("no durable execution plan available for replay")
    dag = ExecutionDag.model_validate(dag_snapshot)
    intent = record.get("intent") or (manifest.get("input") or {}).get("intent", "")

    new_run_id = L.mint_run_id()
    result = run_mission(
        mission_id=record["mission_id"],
        authorization_reference=authorization_reference,
        dag=dag,
        intent=intent,
        requested_ceiling=record.get("requested_ceiling", "READ"),
        store_dir=store_dir,
        policy_path=policy_path,
        key_path=key_path,
        run_id=new_run_id,
        executor_fn=executor_fn,
        parent_run_id=record["run_id"],
        replay_of=record["run_id"],
    )
    if result["outcome"] == "success":
        store.append_registry(
            "replay",
            {
                "original_run_id": record["run_id"],
                "replay_run_id": new_run_id,
                "mission_id": record["mission_id"],
                "authorization_reference": authorization_reference,
            },
        )
    result["replay_of"] = record["run_id"]
    result["original_trace_hash"] = record.get("trace_hash")
    return result
