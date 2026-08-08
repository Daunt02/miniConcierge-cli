"""Acceptance Check DSL — structured, executable acceptance criteria.

Acceptance checks become structured and executable (UM-2.36 §2.4). A Checkpoint
must evaluate the acceptance DSL before declaring PASS.
"""
from __future__ import annotations

import re
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class AcceptanceCheckType(str, Enum):
    """Supported acceptance check predicate types."""
    REGEX = "regex"
    CONTAINS = "contains"
    EXISTS = "exists"
    NUMERIC = "numeric"


class AcceptanceCheck(BaseModel):
    """A single structured acceptance check.

    Attributes:
        type: Predicate type.
        target: Artifact path / report file to evaluate against.
        pattern: Pattern / needle / field name.
        exists_path: For ``exists`` checks, the path to assert presence of.
        min_value / max_value: For ``numeric`` checks.
    """

    type: AcceptanceCheckType
    target: str = ""
    pattern: str = ""
    exists_path: str = ""
    min_value: float | None = None
    max_value: float | None = None

    def evaluate(self, content: str | None = None) -> bool:
        """Evaluate the check against provided content (or read from target)."""
        if content is None:
            content = _read_target(self.target)

        if self.type == AcceptanceCheckType.EXISTS:
            p = Path(self.exists_path or self.target)
            return p.exists()

        if self.type == AcceptanceCheckType.REGEX:
            return re.search(self.pattern, content) is not None

        if self.type == AcceptanceCheckType.CONTAINS:
            return self.pattern in content

        if self.type == AcceptanceCheckType.NUMERIC:
            matches = re.findall(r"[-+]?\d*\.?\d+", content)
            if not matches:
                return False
            value = float(matches[0])
            if self.min_value is not None and value < self.min_value:
                return False
            if self.max_value is not None and value > self.max_value:
                return False
            return True

        return False


def _read_target(target: str) -> str:
    if not target:
        return ""
    p = Path(target)
    if p.exists():
        return p.read_text(encoding="utf-8", errors="replace")
    raise FileNotFoundError(f"Acceptance target '{target}' not found.")


def evaluate_all(checks: list[AcceptanceCheck], content: str | None = None) -> dict[str, Any]:
    """Evaluate a list of checks; returns {passed, results}."""
    results = []
    for check in checks:
        ok = check.evaluate(content)
        results.append({"check": check, "passed": ok})
    return {"passed": all(r["passed"] for r in results), "results": results}
