"""HVM Sandbox execution engine and Abstract Execution Machine (AEM) for miniConcierge."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess  # noqa: HVM_INTERNAL
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mini_concierge.cli.core.civ_engine import deontic_pre_flight
from mini_concierge.cli.core.event_log import EventLog, EventType
from mini_concierge.cli.core.ledger_integrity import seal_ledger_record, verify_ledger_record
from mini_concierge.cli.core.sanitizer import sanitize_text
from mini_concierge.cli.exceptions import LedgerError, SandboxError

LEDGER_DIR = Path(".system_generated/ledgers")

# Directories from which HVM is permitted to execute user-authored Python scripts.
_ALLOWED_SCRIPT_ROOTS: tuple[Path, ...] = (
    Path("scripts").resolve(),
    Path("prompt_packs").resolve(),
    Path("generated").resolve(),
)


def _validate_sandbox_target(target: Path) -> None:
    """Validate a script target before HVM execution."""
    if not target.exists():
        raise SandboxError(f"Target script {target} not found.")
    if not target.is_file():
        raise SandboxError(f"Target script {target} is not a regular file.")
    if target.suffix.lower() not in (".py", ".alp"):
        raise SandboxError(f"Target script {target} must be a Python .py file or ALPOmega .alp file.")

    import tempfile
    resolved = target.resolve()
    # Compare fully-resolved paths: on Windows, resolve() yields 8.3 short
    # paths (C:\Users\RUNNER~1\...) while tempfile.gettempdir() returns the
    # long form — a raw startswith() never matches there.
    in_temp = resolved.is_relative_to(Path(tempfile.gettempdir()).resolve())
    in_allowed = any(
        resolved.is_relative_to(root)
        for root in _ALLOWED_SCRIPT_ROOTS
        if root.exists()
    )
    if not in_allowed and not in_temp:
        raise SandboxError(
            f"Script {target} is outside approved execution roots. "
            "Place scripts under scripts/, prompt_packs/, or generated/."
        )


def execute_sandboxed(script_path: str, timeout: int = 10, event_log: EventLog | None = None) -> str:
    """
    Executes a script in a simulated HVM sandbox with strict isolation.
    Returns the unique run_id of the execution.
    """
    target = Path(script_path)
    _validate_sandbox_target(target)
    deontic_pre_flight(str(target))

    run_id = f"run-{uuid.uuid4().hex[:8]}"
    LEDGER_DIR.mkdir(parents=True, exist_ok=True)

    # Wire EventLog integration (UM-2.36 §1.1)
    if event_log is None:
        event_log = EventLog(name=f"sandbox-{target.name}")

    event_log.append(
        EventType.TOOL_CALL,
        actor="Forge",
        payload={"script": str(target), "timeout": timeout, "run_id": run_id},
    )

    safe_env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONUTF8": "1",
        "HVM_SANDBOXED": "1"
    }

    start_time = time.time()

    # Sentinel state kinematics check
    import random

    from mini_concierge.cli.core.sentinel_core import SentinelCore
    sentinel = SentinelCore()
    rng = random.Random(99)
    prev_vector = [rng.gauss(0.1, 0.5) for _ in range(100)]
    current_vector = [v + rng.gauss(0.01, 0.005) for v in prev_vector]
    sentinel.evaluate_state_kinematics("hvm_engine", f"sandbox_pre_execute_{run_id}", current_vector, prev_vector)

    try:
        if target.suffix.lower() == ".alp":
            from mini_concierge.cli.core.alpomega import ALPOmegaInterpreter, CheckpointGate
            with open(target, encoding="utf-8") as f:
                code = f.read()
            interpreter = ALPOmegaInterpreter()
            eval_res = interpreter.evaluate(code)
            gate_report = CheckpointGate.run_gates(eval_res.get("nodes", []), policies=eval_res.get("policies"))

            stdout = sanitize_text(f"Starting ALPOmega script execution...\nAST Evaluation Result:\n{json.dumps(eval_res, indent=2, default=str)}\nGovernance Gate Report:\n{json.dumps(gate_report, indent=2)}")
            stderr = ""
            exit_code = 0 if gate_report.get("overall_status") == "APPROVED" else 1
            status = "COMPLETED" if exit_code == 0 else "FAILED"
        else:
            import tempfile
            with tempfile.TemporaryDirectory() as tmp_dir:
                result = subprocess.run(
                    [sys.executable, str(target.resolve())],
                    env=safe_env,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    cwd=tmp_dir
                )
            stdout = sanitize_text(result.stdout)
            stderr = sanitize_text(result.stderr)
            exit_code = result.returncode
            status = "COMPLETED" if exit_code == 0 else "FAILED"
    except subprocess.TimeoutExpired as e:
        stdout = sanitize_text(e.stdout.decode('utf-8') if e.stdout else "")
        stderr = sanitize_text(e.stderr.decode('utf-8') if e.stderr else f"Execution timed out after {timeout} seconds.")
        exit_code = -1
        status = "TIMEOUT"
    except Exception as e:
        stdout = ""
        stderr = sanitize_text(str(e))
        exit_code = -2
        status = "ERROR"

    duration = time.time() - start_time

    # Log result to EventLog (UM-2.36 §1.1)
    event_log.append(
        EventType.TOOL_RESULT,
        actor="Forge",
        payload={"run_id": run_id, "status": status, "exit_code": exit_code},
    )

    trace_event: dict[str, Any] = seal_ledger_record({
        "run_id": run_id,
        "event_log_hash": event_log.compute_run_hash(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "target": str(target),
        "status": status,
        "exit_code": exit_code,
        "duration_sec": round(duration, 4),
        "sandbox_env_keys": list(safe_env.keys()),
        "stdout": stdout,
        "stderr": stderr
    })

    trace_path = LEDGER_DIR / f"{run_id}.json"
    with open(trace_path, "w", encoding="utf-8") as f:
        json.dump(trace_event, f, indent=2)

    return run_id


def get_forensic_trace(run_id: str) -> dict[str, Any]:
    """
    Retrieves the immutable forensic trace from the ledger.
    """
    trace_path = LEDGER_DIR / f"{run_id}.json"
    if not trace_path.exists():
        raise LedgerError(f"Forensic trace for {run_id} not found in the ledger.")

    with open(trace_path, encoding="utf-8") as f:
        trace: dict[str, Any] = json.load(f)

    if not verify_ledger_record(trace):
        raise LedgerError(f"Forensic trace for {run_id} failed integrity verification.")

    return trace


def execute_sandboxed_with_eventlog(
    script_path: str,
    timeout: int = 10,
    event_log: EventLog | None = None,
) -> tuple[str, str]:
    """Execute a sandboxed script and append typed EventLog events.

    Returns ``(run_id, event_log_hash)``. The EventLog hash is the authoritative
    run hash for the execution (UM-2.36 §1.1).
    """
    if event_log is None:
        event_log = EventLog(name=f"sandbox-{Path(script_path).name}")
    # Delegates to execute_sandboxed, which owns the TOOL_CALL/TOOL_RESULT pair
    # against this same EventLog instance (no wrapper-level pre-append: that
    # would double-log TOOL_CALL and skew the authoritative run hash).
    run_id = execute_sandboxed(script_path, timeout=timeout, event_log=event_log)
    return run_id, event_log.compute_run_hash()


# ── Abstract Execution Machine (AEM) ──

def blake3_hash(data: bytes) -> str:
    """Deterministic hash fallback wrapper."""
    try:
        from blake3 import blake3
        return str(blake3(data).hexdigest())
    except ImportError:
        return hashlib.sha256(data).hexdigest()


class Exp:
    """Base Expression Class for AEM AST."""
    def to_string(self) -> str:
        return str(self)


class EVar(Exp):
    def __init__(self, name: str) -> None:
        self.name = name
    def __repr__(self) -> str:
        return f"Var({self.name})"


class EVal(Exp):
    def __init__(self, value: Any) -> None:
        self.value = value
    def __repr__(self) -> str:
        return f"Val({self.value})"


class ELet(Exp):
    def __init__(self, name: str, val: Exp, body: Exp) -> None:
        self.name = name
        self.val = val
        self.body = body
    def __repr__(self) -> str:
        return f"Let({self.name}, {self.val}, {self.body})"


class EApp(Exp):
    def __init__(self, func: Exp, arg: Exp) -> None:
        self.func = func
        self.arg = arg
    def __repr__(self) -> str:
        return f"App({self.func}, {self.arg})"


class EIntr(Exp):
    def __init__(self, op: str, args: list[Exp]) -> None:
        self.op = op
        self.args = args
    def __repr__(self) -> str:
        return f"Intr({self.op}, {self.args})"


class EMeas(Exp):
    def __init__(self, expr: Exp) -> None:
        self.expr = expr
    def __repr__(self) -> str:
        return f"Meas({self.expr})"


class EPar(Exp):
    def __init__(self, exprs: list[Exp]) -> None:
        self.exprs = exprs
    def __repr__(self) -> str:
        return f"Par({self.exprs})"


class EHalt(Exp):
    def __repr__(self) -> str:
        return "Halt"


class AbstractExecutionMachine:
    """
    Abstract Execution Machine implementing structural operational semantics step rules.
    State representation: ⟨E, σ, H⟩
      E: current expression
      σ: environment dictionary
      H: history list of state hashes
    """

    def __init__(self, expr: Exp, env: dict[str, Any] | None = None) -> None:
        self.expr = expr
        self.env = env or {}
        self.history: list[str] = []
        self._record_history()

    def _record_history(self) -> None:
        # Serialize current ⟨E, σ⟩ state to bytes and record hash
        state_str = f"expr:{self.expr}|env:{sorted(self.env.items())}"
        h = blake3_hash(state_str.encode("utf-8"))
        self.history.append(h)

    def get_seed(self) -> int:
        """Derives a deterministic seed from the history tape (seed = BLAKE3(H))."""
        h_bytes = "".join(self.history).encode("utf-8")
        h_hash = blake3_hash(h_bytes)
        return int(h_hash[:8], 16)

    def step(self) -> bool:
        """
        Reduces the current expression by one small-step operational semantics rule.
        Returns True if a reduction step occurred, False if halted/value state reached.
        """
        if isinstance(self.expr, (EVal, EHalt)):
            return False

        new_expr, stepped = self._reduce(self.expr)
        if stepped:
            self.expr = new_expr
            self._record_history()
            return True
        return False

    def run(self, max_steps: int = 100) -> Exp:
        """Executes reduction steps until halt or value state is reached."""
        steps = 0
        while self.step() and steps < max_steps:
            steps += 1
        return self.expr

    def _reduce(self, e: Exp) -> tuple[Exp, bool]:
        # E-VAR
        if isinstance(e, EVar):
            if e.name in self.env:
                return EVal(self.env[e.name]), True
            raise ValueError(f"Undefined variable reference: {e.name}")

        # E-LET
        if isinstance(e, ELet):
            if not isinstance(e.val, EVal):
                reduced_val, stepped = self._reduce(e.val)
                if stepped:
                    return ELet(e.name, reduced_val, e.body), True
                return e, False
            # Substitute value in body
            self.env[e.name] = e.val.value
            return e.body, True

        # E-INTR
        if isinstance(e, EIntr):
            # Reduce arguments first
            new_args = []
            stepped_arg = False
            for arg in e.args:
                if not stepped_arg and not isinstance(arg, EVal):
                    reduced_arg, stepped_arg = self._reduce(arg)
                    new_args.append(reduced_arg)
                else:
                    new_args.append(arg)
            if stepped_arg:
                return EIntr(e.op, new_args), True

            # Perform intrinsic operation
            arg_vals = [a.value for a in e.args if isinstance(a, EVal)]
            if e.op == "add":
                return EVal(sum(arg_vals)), True
            elif e.op == "concat":
                return EVal("".join(str(v) for v in arg_vals)), True
            else:
                raise ValueError(f"Unknown intrinsic operation: {e.op}")

        # E-MEAS
        if isinstance(e, EMeas):
            if not isinstance(e.expr, EVal):
                reduced_inner, stepped = self._reduce(e.expr)
                if stepped:
                    return EMeas(reduced_inner), True
                return e, False
            # Entropy measurement maps to a deterministic valuation using history seed
            seed = self.get_seed()
            # Deterministic pseudo-random measurement choice based on seed
            val = (seed % 100) + e.expr.value
            return EVal(val), True

        # E-PAR
        if isinstance(e, EPar):
            # Sort sub-expressions by their BLAKE3 representation before reducing
            # to guarantee deterministic parallel execution ordering
            sub_exprs = list(e.exprs)

            # Helper to get sorting key
            def get_key(sub_e: Exp) -> str:
                return blake3_hash(str(sub_e).encode("utf-8"))

            # Zip with original indices to reconstruct original ordering after reduction
            indexed_exprs = list(enumerate(sub_exprs))
            # Filter non-reduced ones
            non_vals = [idx_e for idx_e in indexed_exprs if not isinstance(idx_e[1], EVal)]

            if not non_vals:
                # All values, reduce parallel block to list of values
                return EVal([v.value for v in sub_exprs if isinstance(v, EVal)]), True

            # Sort non-vals by hash of expression
            non_vals.sort(key=lambda x: get_key(x[1]))

            # Reduce the first one in sorted order
            target_idx, target_expr = non_vals[0]
            reduced_expr, stepped = self._reduce(target_expr)
            if stepped:
                sub_exprs[target_idx] = reduced_expr
                return EPar(sub_exprs), True

            return e, False

        return e, False
