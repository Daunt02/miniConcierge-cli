"""Continuous Build Engine for sealed TUBz Execution Matrices."""
from __future__ import annotations

import os
import json
import time
import zipfile
from pathlib import Path
from typing import Any

from mini_concierge.cli.exceptions import SandboxError
from mini_concierge.cli.core.fractal_manager import seal_worm_capsule

DAEMON_PID_FILE = "minibuild_daemon.pid"
DAEMON_STATE_FILE = ".miniconcierge/minibuild_daemon.json"


def compile_tubz_artifact(source_dir: str, version: str) -> dict[str, Any]:
    """
    Acts as the Continuous Build Engine wrapper around WORM sealing.
    Validates directories, enforces build constraints, logs duration,
    and packages the final .tubz executable capsule.
    """
    src_path = Path(source_dir)
    if not src_path.exists():
        raise SandboxError(f"Compiler Error: Source path {source_dir} not found.")

    output_path = Path(f"{src_path.name}_v{version}.tubz")

    start_time = time.time()

    # Delegate to the WORM sealing logic natively built in Phase 0
    manifest = seal_worm_capsule(str(src_path), str(output_path), version)

    duration = time.time() - start_time

    return {
        "output_path": str(output_path),
        "manifest": manifest,
        "build_duration_sec": round(duration, 4)
    }


def inspect_tubz_geometry(tubz_path: str) -> dict[str, Any]:
    """
    Introspects a sealed .tubz artifact, extracting its manifest,
    unpacked hypervector, and geometric tree structure without breaking the WORM seal.
    """
    target = Path(tubz_path)
    if not target.exists():
        raise SandboxError(f"Artifact {tubz_path} not found.")

    inspection: dict[str, Any] = {
        "manifest": {},
        "geometry": [],
        "hypervector": None
    }

    with zipfile.ZipFile(target, 'r') as zipf:
        if "TUB_MANIFEST.json" not in zipf.namelist():
            raise SandboxError("Invalid artifact: Missing TUB_MANIFEST.json")

        inspection["manifest"] = json.loads(zipf.read("TUB_MANIFEST.json"))

        if "TUB_GEOMETRY.bin" in zipf.namelist():
            v_bytes = zipf.read("TUB_GEOMETRY.bin")
            unpacked_v = []
            for b in v_bytes:
                for bit_idx in range(8):
                    bit = (b >> bit_idx) & 1
                    val = 1 if bit == 1 else -1
                    unpacked_v.append(val)
            inspection["hypervector"] = unpacked_v

        # Build the geometry paths
        for member in zipf.namelist():
            if member not in ("TUB_MANIFEST.json", "TUB_GEOMETRY.bin"):
                inspection["geometry"].append(member)

    return inspection


def _daemon_monitor_loop(source_dir: str, interval_sec: int, state_path: str) -> None:
    """Body of the detached minibuild monitor process.

    Polls ``source_dir`` for Python source changes every ``interval_sec``
    seconds and records heartbeats plus change events into the daemon
    state file. Runs until terminated.
    """
    import time as _time

    watched = Path(source_dir)
    last_seen: dict[str, float] = {}

    def snapshot() -> dict[str, float]:
        snap: dict[str, float] = {}
        if watched.is_dir():
            for f in watched.rglob("*.py"):
                try:
                    snap[str(f)] = f.stat().st_mtime
                except OSError:
                    pass
        return snap

    last_seen = snapshot()
    while True:
        _time.sleep(max(1, interval_sec))
        current = snapshot()
        changed = [
            p for p, mt in current.items()
            if p not in last_seen or last_seen[p] != mt
        ]
        last_seen = current
        try:
            state = {}
            sp = Path(state_path)
            if sp.exists():
                state = json.loads(sp.read_text(encoding="utf-8"))
            state["last_heartbeat"] = _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime())
            state["status"] = "RUNNING"
            if changed:
                events = state.get("change_events", [])
                events.append({
                    "at": state["last_heartbeat"],
                    "changed_files": changed[:20],
                })
                state["change_events"] = events[-50:]
                state["change_count"] = int(state.get("change_count", 0)) + 1
            sp.write_text(json.dumps(state, indent=2), encoding="utf-8")
        except Exception:
            pass


def _pid_alive(pid: int) -> bool:
    """True only if the process exists and is not a zombie."""
    if pid <= 0:
        return False
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
            state = f.read().split()[2]
        return state != "Z"
    except FileNotFoundError:
        return False
    except Exception:
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def start_daemon(source_dir: str = "./", interval_sec: int = 30) -> dict[str, Any]:
    """
    Starts a real detached background monitor process for continuous change
    monitoring.

    Spawns a fully detached Python subprocess running
    ``_daemon_monitor_loop``; the recorded PID is the actual monitor
    process, not the invoking CLI. The daemon records file-change events
    and heartbeats -- it does NOT execute builds.
    """
    import subprocess
    import sys

    src_root = str(Path(__file__).resolve().parents[3])
    child_code = (
        "import sys; sys.path.insert(0, %r); "
        "from mini_concierge.cli.core.build_engine import _daemon_monitor_loop; "
        "_daemon_monitor_loop(%r, %r, %r)"
        % (src_root, source_dir, int(interval_sec), str(Path(DAEMON_STATE_FILE).resolve()))
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", child_code],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
    )
    pid = proc.pid

    state_path = Path(DAEMON_STATE_FILE)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    with open(DAEMON_PID_FILE, "w", encoding="utf-8") as f:
        f.write(str(pid))

    state_info = {
        "pid": pid,
        "status": "RUNNING",
        "source_dir": source_dir,
        "interval_sec": int(interval_sec),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "change_count": 0,
    }
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state_info, f, indent=2)
    return state_info


def stop_daemon() -> dict[str, Any]:
    """
    Stops the change-monitoring daemon: terminates the real monitor
    process if it is still alive, then marks the state STOPPED.
    """
    import signal

    state_path = Path(DAEMON_STATE_FILE)
    pid_path = Path(DAEMON_PID_FILE)

    stopped_pid = None
    if pid_path.exists():
        stopped_pid = pid_path.read_text().strip()
        pid_path.unlink(missing_ok=True)

    was_alive = False
    if stopped_pid:
        try:
            pid = int(stopped_pid)
        except ValueError:
            pid = -1
        if pid > 0 and _pid_alive(pid):
            was_alive = True
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
            # Reap the child if it is ours (avoids a zombie that would
            # make liveness checks report it as still alive).
            try:
                os.waitpid(pid, os.WNOHANG)
            except (ChildProcessError, OSError):
                pass

    state_info: dict[str, Any] = {"status": "STOPPED", "pid": stopped_pid, "was_alive": was_alive}
    if state_path.exists():
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                state_info = json.load(f)
            state_info["status"] = "STOPPED"
            state_info["was_alive"] = was_alive
            state_info["stopped_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            with open(state_path, "w", encoding="utf-8") as f:
                json.dump(state_info, f, indent=2)
        except Exception:
            pass

    return state_info


def get_daemon_status() -> dict[str, Any]:
    """
    Retrieves current change-monitor daemon status.

    Verifies the recorded PID is actually alive: a state file claiming
    RUNNING for a dead process is reported as STALE, never as RUNNING.
    """
    state_path = Path(DAEMON_STATE_FILE)
    pid_path = Path(DAEMON_PID_FILE)

    if not pid_path.exists() or not state_path.exists():
        return {"status": "INACTIVE", "pid": None}

    try:
        with open(state_path, "r", encoding="utf-8") as f:
            state = json.load(f)
    except Exception:
        return {"status": "ERROR", "pid": pid_path.read_text().strip()}

    raw_pid = state.get("pid")
    try:
        pid = int(raw_pid) if raw_pid is not None else -1
    except (TypeError, ValueError):
        pid = -1
    if state.get("status") == "RUNNING" and not _pid_alive(pid):
        state = dict(state)
        state["status"] = "STALE"
        state["detail"] = f"recorded pid {pid} is not alive"
    return state
