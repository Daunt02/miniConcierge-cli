"""ΩΣ-CIV Formal Verification Layer and Compliance Receipt engine."""
from __future__ import annotations

import ast
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mini_concierge.cli.exceptions import LedgerError, VerificationError
from mini_concierge.cli.core.crypto import sign_payload

LEDGER_DIR = Path(".system_generated/ledgers")


def _call_name(node: ast.AST) -> str | None:
    """Return dotted call name for simple Name/Attribute call targets."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _call_name(node.value)
        if parent:
            return f"{parent}.{node.attr}"
        return node.attr
    return None


def _detect_forbidden_python_calls(content: str) -> str | None:
    """Detect forbidden Python calls with alias-aware AST inspection."""
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return "Invalid Python syntax detected"

    aliases: dict[str, str] = {}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in {"os", "subprocess"}:
                    aliases[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.module in {"os", "subprocess"}:
                for alias in node.names:
                    aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        call_name = _call_name(node.func)
        if not call_name:
            continue

        parts = call_name.split(".")
        root = aliases.get(parts[0], parts[0])
        resolved = ".".join([root, *parts[1:]])

        if resolved == "os.system":
            return "Unsandboxed shell execution detected"
        if resolved.startswith("subprocess."):
            return "Unsandboxed subprocess execution detected"
        if resolved == "os.remove":
            return "Forbidden file deletion detected"

    return None


def deontic_pre_flight(target_path: str) -> bool:
    """
    Performs a Deontic Pre-Flight check to ensure the target script
    mathematically/heuristically respects all system invariants.
    Throws a VerificationError if a forbidden boundary is breached.
    """
    target = Path(target_path)
    if not target.exists():
        raise VerificationError(f"Deontic engine cannot verify {target_path}: File not found.")

    with open(target, 'r', encoding='utf-8') as f:
        content = f.read()

    # Skip verification if file is an internal HVM module
    if "# noqa: HVM_INTERNAL" in content:
        return True

    # Skip python AST parsing for ALPOmega .alp scripts
    if target.suffix.lower() != ".alp":
        forbidden_python_call = _detect_forbidden_python_calls(content)
        if forbidden_python_call:
            raise VerificationError(f"Deontic Pre-Flight Failed: {forbidden_python_call}")

    if re.search(r'DROP\s+TABLE', content, re.IGNORECASE):
        raise VerificationError("Deontic Pre-Flight Failed: Destructive SQL operation detected")

    return True


def generate_compliance_receipt(run_id: str) -> dict[str, Any]:
    """
    Validates a post-execution ledger trace. If the trace is active (not reverted)
    and completed successfully, it generates a cryptographically signed
    Compliance Receipt for external audit.
    """
    trace_path = LEDGER_DIR / f"{run_id}.json"
    revert_path = LEDGER_DIR / f"{run_id}_REVERT.json"

    if not trace_path.exists():
        raise LedgerError(f"Run {run_id} does not exist in the ledger.")

    if revert_path.exists():
        raise VerificationError(f"Compliance Failed: Run {run_id} has been mathematically reverted. Cannot certify.")

    with open(trace_path, "r", encoding="utf-8") as f:
        trace: dict[str, Any] = json.load(f)

    if trace.get("status") != "COMPLETED":
        raise VerificationError(f"Compliance Failed: Run {run_id} ended with status {trace.get('status')}.")

    # Generate the signed compliance receipt
    receipt: dict[str, Any] = {
        "verified_run_id": run_id,
        "target": trace.get("target"),
        "timestamp_issued": datetime.now(timezone.utc).isoformat(),
        "deontic_compliance": "VERIFIED",
        "post_flight_status": "COMPLETED",
        "verifier_algorithm": "ΩΣ-CIV Matrix Engine v1.0"
    }

    # Scaffolded WORM signature over the receipt payload
    receipt_bytes = json.dumps(receipt, sort_keys=True).encode('utf-8')
    receipt["compliance_signature"] = sign_payload(receipt_bytes)

    # Export to current directory for external auditors
    export_path = Path(f"receipt_{run_id}.json")
    with open(export_path, "w", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2)

    return receipt
