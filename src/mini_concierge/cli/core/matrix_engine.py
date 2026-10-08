"""Omni-Dimensional Matrix Deployment Diagnostics engine."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import mini_concierge.cli.logging_cfg as logging_cfg
from mini_concierge.cli.exceptions import DiagnosticError, LedgerError  # noqa: F401

logger = logging_cfg.get_logger(__name__)

LEDGER_DIR = Path(".system_generated/ledgers")
CONFIG_PATH = Path("miniconcierge.toml")


def run_global_diagnostics() -> dict[str, Any]:
    """
    Executes a comprehensive global health sweep across all miniConcierge subsystems.
    Returns a list of diagnostic check results.
    """
    checks: list[dict[str, Any]] = []

    # ── Check 1: Ledger Directory ──────────────────────────────────────
    ledger_ok = LEDGER_DIR.exists()
    trace_count = len(list(LEDGER_DIR.glob("run-*.json"))) if ledger_ok else 0
    revert_count = len(list(LEDGER_DIR.glob("run-*_REVERT.json"))) if ledger_ok else 0

    checks.append({
        "subsystem": "Cryptographic Ledger",
        "status": "ONLINE" if ledger_ok else "OFFLINE",
        "detail": f"{trace_count} trace(s) / {revert_count} reversion(s)" if ledger_ok else "Ledger directory not found"
    })

    # ── Check 2: Worker Configuration ─────────────────────────────────
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, encoding="utf-8") as f:
            content = f.read()
        match = re.search(r'max_workers\s*=\s*(\d+)', content)
        worker_limit: int | str = int(match.group(1)) if match else "UNSET"
        checks.append({
            "subsystem": "Worker Pool Config",
            "status": "ONLINE",
            "detail": f"max_workers = {worker_limit}"
        })
    else:
        checks.append({
            "subsystem": "Worker Pool Config",
            "status": "WARNING",
            "detail": "miniconcierge.toml not found — defaults apply"
        })

    # ── Check 3: Spectral Gap Detection ────────────────────────────────
    valid_statuses = {"COMPLETED", "FAILED", "ERROR", "TIMEOUT", "REVERTED"}
    gaps: list[str] = []
    if ledger_ok:
        for filepath in LEDGER_DIR.glob("run-*.json"):
            if "_REVERT" in filepath.name:
                continue
            try:
                with open(filepath, encoding="utf-8") as f:
                    data = json.load(f)
                status = data.get("status", "UNKNOWN")
                revert_path = LEDGER_DIR / f"{filepath.stem}_REVERT.json"
                if revert_path.exists():
                    status = "REVERTED"
                if status not in valid_statuses:
                    gaps.append(filepath.stem)
            except (OSError, json.JSONDecodeError):
                gaps.append(filepath.stem)

    checks.append({
        "subsystem": "Spectral Introspection",
        "status": "CRITICAL" if gaps else "NOMINAL",
        "detail": f"{len(gaps)} gap(s) detected: {', '.join(gaps)}" if gaps else "Zero spectral gaps detected"
    })

    # ── Check 4: HVM Sandbox Capability ────────────────────────────────
    try:
        import subprocess
        probe = subprocess.run(
            ["python", "--version"],
            capture_output=True, timeout=3
        )
        py_ver = probe.stdout.decode().strip() or probe.stderr.decode().strip()
        checks.append({
            "subsystem": "HVM Sandbox Runtime",
            "status": "ONLINE",
            "detail": py_ver
        })
    except (OSError, Exception) as e:
        checks.append({
            "subsystem": "HVM Sandbox Runtime",
            "status": "OFFLINE",
            "detail": str(e)
        })

    # ── Check 5: CIV Engine Availability ───────────────────────────────
    try:
        from mini_concierge.cli.core.civ_engine import deontic_pre_flight  # noqa: F401
        checks.append({
            "subsystem": "ΩΣ-CIV Verification Engine",
            "status": "ONLINE",
            "detail": "Deontic Pre-Flight Matrix loaded"
        })
    except (OSError, Exception) as e:
        checks.append({
            "subsystem": "ΩΣ-CIV Verification Engine",
            "status": "OFFLINE",
            "detail": str(e)
        })

    # ── Check 6: miniHDC Vector Engine ────────────────────────────────
    try:
        from miniHDC.engine import HDCMemory
        mem = HDCMemory(dimension=1024)
        checks.append({
            "subsystem": "miniHDC Hyperdimensional Core",
            "status": "ONLINE",
            "detail": f"R^1024 vector space ready — P_collision(t=0.3) <= {mem.collision_probability(0.3):.2e}"
        })
    except Exception as e:
        checks.append({
            "subsystem": "miniHDC Hyperdimensional Core",
            "status": "OFFLINE",
            "detail": str(e)
        })

    # ── Check 7: miniSLM Semantic Adapter ──────────────────────────────
    try:
        from mini_concierge.cli.core.slm_adapter import get_slm_adapter
        adapter = get_slm_adapter()
        health = adapter.get_health()
        checks.append({
            "subsystem": "miniSLM Semantic Adapter",
            "status": "ONLINE",
            "detail": f"Corpus={health['stats']['corpusSize']} records (Contract v{health['stats']['contractVersion']})"
        })
    except Exception as e:
        checks.append({
            "subsystem": "miniSLM Semantic Adapter",
            "status": "OFFLINE",
            "detail": str(e)
        })

    # ── Check 8: miniBuild Daemon Engine ───────────────────────────────
    try:
        from mini_concierge.cli.core.build_engine import get_daemon_status
        d_status = get_daemon_status()
        checks.append({
            "subsystem": "miniBuild Continuous Engine",
            "status": "ONLINE" if d_status.get("status") in {"RUNNING", "INACTIVE", "STOPPED"} else "WARNING",
            "detail": f"Daemon Status: {d_status.get('status')} (PID: {d_status.get('pid')})"
        })
    except Exception as e:
        checks.append({
            "subsystem": "miniBuild Continuous Engine",
            "status": "WARNING",
            "detail": str(e)
        })

    # ── Overall Matrix State ────────────────────────────────────────────
    statuses = [c["status"] for c in checks]
    if "OFFLINE" in statuses or "CRITICAL" in statuses:
        matrix_state = "DEGRADED"
    elif "WARNING" in statuses:
        matrix_state = "NOMINAL WITH WARNINGS"
    else:
        matrix_state = "FULLY OPERATIONAL"

    result: dict[str, Any] = {
        "matrix_state": matrix_state,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "checks": checks
    }

    try:
        logger.info(f"diagnostics_complete: matrix_state={matrix_state}")
    except (ValueError, OSError, Exception):
        pass

    return result


def execute_strike_simulation() -> dict[str, Any]:
    """
    Executes the Strike Protocol stress-test matrix simulating anomalous state-change spikes.
    Returns the simulation report.
    """
    from mini_concierge.cli.core.sentinel_core import SentinelCore
    sentinel = SentinelCore()
    sentinel.config["kairos"]["threshold"] = 0.5

    # Test Case 1: Benign step
    prev_benign = [1.0] + [0.0]*99
    curr_benign = [1.0] + [0.02]*99 # very small deviation
    event_benign = sentinel.evaluate_state_kinematics("strike_matrix", "benign_step", curr_benign, prev_benign)

    # Test Case 2: Threat spike (escalation)
    prev_threat = [1.0] + [0.0]*99
    curr_threat = [0.0] + [2.0]*99 # large deviation
    event_threat = sentinel.evaluate_state_kinematics("strike_matrix", "escalation_spike", curr_threat, prev_threat)

    trigger_fired = event_threat is not None and event_threat.get("payload_type") == "kairos_trigger"

    return {
        "status": "SUCCESS",
        "simulation": "Strike Protocol red-teaming simulation",
        "trigger_fired_on_threat": trigger_fired,
        "trigger_fired_on_benign": event_benign is not None,
        "detail": {
            "threat_potential": event_threat["payload"]["potential"] if event_threat is not None and trigger_fired else 0.0,
            "threshold": 0.5,
            "critical_threshold": 1.5
        }
    }

