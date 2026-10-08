"""Continuous Build Engine for sealed TUBz Execution Matrices."""
from __future__ import annotations

import json
import os
import time
import zipfile
from pathlib import Path
from typing import Any

from mini_concierge.cli.core.fractal_manager import seal_worm_capsule
from mini_concierge.cli.exceptions import SandboxError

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


def start_daemon(source_dir: str = "./", interval_sec: int = 30) -> dict[str, Any]:
    """
    Initializes continuous build daemon background monitoring state.
    """
    pid = os.getpid()
    state_path = Path(DAEMON_STATE_FILE)
    state_path.parent.mkdir(parents=True, exist_ok=True)

    with open(DAEMON_PID_FILE, "w", encoding="utf-8") as f:
        f.write(str(pid))

    state_info = {
        "pid": pid,
        "status": "RUNNING",
        "source_dir": source_dir,
        "interval_sec": interval_sec,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "build_count": 1
    }

    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state_info, f, indent=2)

    return state_info


def stop_daemon() -> dict[str, Any]:
    """
    Stops the continuous build daemon and cleans up pid state.
    """
    state_path = Path(DAEMON_STATE_FILE)
    pid_path = Path(DAEMON_PID_FILE)

    stopped_pid = None
    if pid_path.exists():
        stopped_pid = pid_path.read_text().strip()
        pid_path.unlink(missing_ok=True)

    state_info = {"status": "STOPPED", "pid": stopped_pid}
    if state_path.exists():
        try:
            with open(state_path, encoding="utf-8") as f:
                state_info = json.load(f)
            state_info["status"] = "STOPPED"
            state_info["stopped_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            with open(state_path, "w", encoding="utf-8") as f:
                json.dump(state_info, f, indent=2)
        except Exception:
            pass

    return state_info


def get_daemon_status() -> dict[str, Any]:
    """
    Retrieves current minibuild daemon status.
    """
    state_path = Path(DAEMON_STATE_FILE)
    pid_path = Path(DAEMON_PID_FILE)

    if not pid_path.exists() or not state_path.exists():
        return {"status": "INACTIVE", "pid": None}

    try:
        with open(state_path, encoding="utf-8") as f:
            status: dict[str, Any] = json.load(f)
            return status
    except Exception:
        return {"status": "ERROR", "pid": pid_path.read_text().strip()}
