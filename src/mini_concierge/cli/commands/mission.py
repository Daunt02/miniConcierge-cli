"""
mission.py — durable mission runs over the S1 governed lifecycle.

Every command is backed by a real capability in
``mini_concierge.cli.core.mission``; nothing here is naming symmetry.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from mini_concierge.cli.core import mission as M
from mini_concierge.cli.core import revenue as R
from mini_concierge.cli.core.dag_ir import ExecutionDag
from mini_concierge.cli.core.mission_store import MissionStore
from mini_concierge.cli.core.run_index import RunIndex

app = typer.Typer(
    help="Durable mission runs: create/inspect/run/replay/verify (S1 governed)",
    rich_markup_mode="rich",
)
console = Console()

DEFAULT_STORE = ".miniconcierge-store"


def _emit(payload: dict, json_output: bool) -> None:
    if json_output:
        print(json.dumps(payload, indent=2))
    else:
        console.print_json(json.dumps(payload, indent=2))


def _fail(message: str) -> None:
    console.print(f"[bold red]error:[/bold red] {message}")
    raise typer.Exit(code=1)


# ---------------------------------------------------------------------------
# mission create / authorize / inspect
# ---------------------------------------------------------------------------


@app.command("create")
def create(
    name: str = typer.Option(..., "--name", help="Mission name"),
    intent: str = typer.Option(..., "--intent", help="Mission intent text"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Create a mission with a stable MISSION-<ULID> identity."""
    mission = M.create_mission(name=name, intent=intent, store_dir=store)
    _emit({"mission_id": mission["mission_id"], "name": name}, json_output)


@app.command("authorize")
def authorize(
    mission_id: str = typer.Argument(..., help="Mission id"),
    by: str = typer.Option(..., "--by", help="Authorizing invoker"),
    scope: str = typer.Option("mission:execute", "--scope",
                              help="Authorization scope"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Record an operator authorization (AUTH-<ULID>) against a mission."""
    try:
        authz = M.authorize_mission(
            mission_id=mission_id, authorized_by=by, scope=scope,
            store_dir=store)
    except M.MissionError as exc:
        _fail(str(exc))
    _emit({"authorization_reference": authz["authorization_reference"],
           "mission_id": mission_id}, json_output)


@app.command("inspect")
def inspect_mission(
    mission_id: str = typer.Argument(..., help="Mission id"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Show a mission, its authorizations, and its sealed runs."""
    ms = MissionStore(store)
    mission = ms.get_mission(mission_id)
    if mission is None:
        _fail(f"unknown mission_id {mission_id!r}")
    runs = ms.runs_for_mission(mission_id)
    _emit({
        "mission_id": mission_id,
        "name": mission.get("name"),
        "intent": mission.get("intent"),
        "authorizations": [
            {"authorization_reference": a["authorization_reference"],
             "authorized_by": a["authorized_by"], "scope": a["scope"]}
            for a in mission.get("authorizations", [])
        ],
        "runs": [{"run_id": r["run_id"],
                  "parent_run_id": r.get("parent_run_id"),
                  "verification_status": r.get("verification_status"),
                  "tubz_digest": r.get("tubz_digest")}
                 for r in runs],
    }, json_output)


# ---------------------------------------------------------------------------
# mission run
# ---------------------------------------------------------------------------


@app.command("run")
def run_mission_cmd(
    mission_id: str = typer.Argument(..., help="Mission id"),
    dag_file: str = typer.Option(..., "--dag",
                                 help="Path to ExecutionDag JSON file"),
    by: str = typer.Option(..., "--by", help="Authorizing invoker"),
    intent: Optional[str] = typer.Option(None, "--intent",
                                        help="Override the mission intent"),
    scope: str = typer.Option("mission:execute", "--scope",
                              help="Authorization scope"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    policy: str = typer.Option("policy.toml", "--policy",
                               help="Path to policy.toml"),
    dry_run: bool = typer.Option(False, "--dry-run",
                                 help="Execute with the dry-run executor "
                                 "(no side effects)"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Authorize (as the invoker) and execute a governed mission run."""
    try:
        dag = ExecutionDag.model_validate(
            json.loads(Path(dag_file).read_text(encoding="utf-8")))
    except Exception as exc:
        _fail(f"cannot load DAG: {exc}")
    try:
        authz = M.authorize_mission(
            mission_id=mission_id, authorized_by=by, scope=scope,
            store_dir=store)
        result = M.run_mission(
            mission_id=mission_id,
            authorization_reference=authz["authorization_reference"],
            dag=dag, intent=intent, store_dir=store, policy_path=policy,
            executor_fn=R.dry_run_executor if dry_run else None)
    except (M.MissionError, M.AuthorizationError) as exc:
        _fail(str(exc))
    _emit({
        "outcome": result["outcome"],
        "mission_id": mission_id,
        "run_id": result["run_id"],
        "authorization_reference": authz["authorization_reference"],
        "tubz_digest": result.get("tubz_digest"),
        "mission_receipt_id": (result.get("mission_receipt") or {}).get(
            "mission_receipt_id"),
    }, json_output)
    if result["outcome"] != "success":
        raise typer.Exit(code=2)


# ---------------------------------------------------------------------------
# run show / receipt / export / replay / verify
# ---------------------------------------------------------------------------


@app.command("run-show")
def run_show(
    run_id: str = typer.Argument(..., help="Run id"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Show a persisted run record."""
    record = MissionStore(store).get_run(run_id)
    if record is None:
        _fail(f"unknown run_id {run_id!r}")
    _emit(record, json_output)


@app.command("run-receipt")
def run_receipt(
    run_id: str = typer.Argument(..., help="Run id"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Show the signed mission receipt envelope for a run."""
    receipt = MissionStore(store).get_mission_receipt(run_id)
    if receipt is None:
        _fail(f"no mission receipt for run_id {run_id!r}")
    _emit(receipt, json_output)


@app.command("run-export")
def run_export(
    run_id: str = typer.Argument(..., help="Run id"),
    out: str = typer.Option(..., "--out", help="Destination .tubz path"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Export a run's .tubz capsule to a destination path."""
    record = MissionStore(store).get_run(run_id)
    if record is None:
        _fail(f"unknown run_id {run_id!r}")
    shutil.copy2(record["tubz_ref"], out)
    _emit({"run_id": run_id, "exported_to": out,
           "tubz_digest": record["tubz_digest"]}, json_output)


@app.command("run-replay")
def run_replay(
    run_id: str = typer.Argument(..., help="Original run id"),
    by: str = typer.Option(..., "--by", help="Authorizing invoker"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    policy: str = typer.Option("policy.toml", "--policy",
                               help="Path to policy.toml"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Replay a run: integrity-checked, re-governed, new run id + lineage."""
    try:
        ms = MissionStore(store)
        record = ms.get_run(run_id)
        if record is None:
            _fail(f"unknown run_id {run_id!r}")
        authz = M.authorize_mission(
            mission_id=record["mission_id"], authorized_by=by,
            scope="mission:replay", store_dir=store)
        result = M.replay_run(
            run_id=run_id,
            authorization_reference=authz["authorization_reference"],
            store_dir=store, policy_path=policy)
    except (M.MissionError, M.AuthorizationError) as exc:
        _fail(str(exc))
    _emit({
        "outcome": result["outcome"],
        "replay_of": result.get("replay_of"),
        "replay_run_id": result["run_id"],
        "parent_run_id": result.get("parent_run_id"),
        "tubz_digest": result.get("tubz_digest"),
    }, json_output)
    if result["outcome"] != "success":
        raise typer.Exit(code=2)


@app.command("run-verify")
def run_verify(
    run_id: str = typer.Argument(..., help="Run id"),
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Independently verify a persisted run's integrity."""
    result = M.verify_run_integrity(store_dir=store, run_id=run_id)
    _emit(result, json_output)
    if not result["ok"]:
        raise typer.Exit(code=2)


# ---------------------------------------------------------------------------
# tubz verify (standalone capsule, no store record required)
# ---------------------------------------------------------------------------


@app.command("tubz-verify")
def tubz_verify(
    tubz_path: str = typer.Argument(..., help="Path to .tubz capsule"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Verify a standalone .tubz run capsule (WORM seal + manifest)."""
    checks = []
    try:
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="tubz-verify-"))
        M.extract_verified_capsule(tubz_path, str(tmp))
        checks.append({"name": "worm_seal", "passed": True,
                       "detail": "signature + geometry valid"})
        manifest_file = tmp / "run_manifest.json"
        if manifest_file.is_file():
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            digest = M.tubz_digest_of_manifest(manifest)
            checks.append({"name": "manifest_digest", "passed": True,
                           "detail": f"tubz_digest={digest[:16]}…"})
            checks.append({"name": "manifest_fields", "passed": True,
                           "detail": f"run_id={manifest.get('run_id')} "
                           f"mission_id={manifest.get('mission_id')}"})
        else:
            checks.append({"name": "manifest_present", "passed": False,
                           "detail": "run_manifest.json missing: not a mission run"})
    except Exception as exc:  # noqa: BLE001 -- fail closed, report
        checks.append({"name": "worm_seal", "passed": False,
                       "detail": f"{type(exc).__name__}: {exc}"})
    ok = all(c["passed"] for c in checks)
    _emit({"tubz_path": tubz_path, "ok": ok, "checks": checks}, json_output)
    if not ok:
        raise typer.Exit(code=2)


# ---------------------------------------------------------------------------
# index (discovery; rebuildable; never canonical)
# ---------------------------------------------------------------------------


@app.command("index-rebuild")
def index_rebuild(
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Deterministically rebuild the run discovery index from records."""
    idx = RunIndex(MissionStore(store))
    result = idx.rebuild()
    _emit({**result, **idx.status()}, json_output)


@app.command("index-status")
def index_status(
    store: str = typer.Option(DEFAULT_STORE, "--store",
                              help="Mission store directory"),
    json_output: bool = typer.Option(False, "--json",
                                     help="Emit raw JSON output"),
) -> None:
    """Report honest index/Qdrant backend status."""
    _emit(RunIndex(MissionStore(store)).status(), json_output)
