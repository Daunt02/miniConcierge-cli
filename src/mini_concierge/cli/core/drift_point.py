"""MC-050 Drift Taxonomy Completion — DriftPoint & ReplayReport.

Transforms generic PASS/DRIFT outcomes into forensic, typed classification.
Every drift must resolve to a typed category and map to an EventLog `seq`.
Drift must never be generic.
"""
from __future__ import annotations

import hashlib
import json
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class DriftCategory(str, Enum):
    """Forensic drift categories defined by UM-2.36."""
    SCHEMA = "SCHEMA"
    CONTENT = "CONTENT"
    ORDER = "ORDER"
    DOM = "DOM"
    TOOL = "TOOL"
    BUDGET = "BUDGET"
    POLICY = "POLICY"
    MEMORY = "MEMORY"


class DriftPoint(BaseModel):
    """A single typed, forensic drift observation.

    Attributes:
        category: One of the DriftCategory values.
        artifact_path: Path of the artifact that drifted.
        expected_hash: SHA-256 of the expected artifact.
        actual_hash: SHA-256 of the actual artifact.
        nondeterminism_source: Source of nondeterminism, e.g. ``live_web``.
        event_seq: The EventLog ``seq`` this drift maps to.
    """

    category: DriftCategory
    artifact_path: str = ""
    expected_hash: str = ""
    actual_hash: str = ""
    nondeterminism_source: str = "unknown"
    event_seq: int | None = Field(default=None, description="Maps drift to EventLog seq")

    def is_drift(self) -> bool:
        """Whether this point represents an actual (non-empty) mismatch."""
        return bool(self.expected_hash) and (self.expected_hash != self.actual_hash)


def sha256_of_bytes(data: bytes) -> str:
    """Canonical SHA-256 helper for drift classification."""
    return hashlib.sha256(data).hexdigest()


def classify_drift(
    expected: Any,
    actual: Any,
    artifact_path: str,
    event_seq: int | None = None,
    expected_hash: str | None = None,
    actual_hash: str | None = None,
) -> DriftPoint:
    """Classify a generic drift into a typed DriftPoint.

    Heuristics:
        - If hashes are provided and equal -> no drift (empty hashes).
        - If the artifact_path or payload looks like HTML -> DOM.
        - If the payload compares as ordered sequences differing in order -> ORDER.
        - If MEMORY/TOOL/etc are inferred from artifact path.
        - Default to CONTENT for an opaque content mismatch.
    """
    if expected is None and actual is None and not expected_hash and not actual_hash:
        return DriftPoint(
            category=DriftCategory.CONTENT,
            artifact_path=artifact_path,
            nondeterminism_source="unknown",
            event_seq=event_seq,
        )

    eh = expected_hash or (
        sha256_of_bytes(str(expected).encode("utf-8")) if expected is not None else ""
    )
    ah = actual_hash or (
        sha256_of_bytes(str(actual).encode("utf-8")) if actual is not None else ""
    )

    if eh and eh == ah:
        return DriftPoint(
            category=DriftCategory.CONTENT,
            artifact_path=artifact_path,
            expected_hash=eh,
            actual_hash=ah,
            nondeterminism_source="none",
            event_seq=event_seq,
        )

    path_l = artifact_path.lower()
    # DOM drift for HTML/DOM artifacts
    if any(t in path_l for t in (".html", ".htm", "/dom/", "/html/")) or (
        isinstance(expected, str) and isinstance(actual, str)
        and ("<html" in expected.lower() or "<html" in actual.lower())
    ):
        category = DriftCategory.DOM
    elif any(t in path_l for t in ("memory", "/mem_", "/tub_")):
        category = DriftCategory.MEMORY
    elif any(t in path_l for t in ("tool", "hvm_", "sandbox")):
        category = DriftCategory.TOOL
    elif isinstance(expected, (list, tuple)) and isinstance(actual, (list, tuple)):
        # ORDER vs CONTENT: same elements different order -> ORDER
        if sorted(map(str, expected)) == sorted(map(str, actual)):
            category = DriftCategory.ORDER
        else:
            category = DriftCategory.CONTENT
    elif isinstance(expected, dict) and isinstance(actual, dict):
        if set(expected.keys()) == set(actual.keys()):
            category = DriftCategory.CONTENT
        else:
            category = DriftCategory.SCHEMA
    else:
        category = DriftCategory.CONTENT

    return DriftPoint(
        category=category,
        artifact_path=artifact_path,
        expected_hash=eh,
        actual_hash=ah,
        nondeterminism_source="live_web" if category == DriftCategory.DOM else "unknown",
        event_seq=event_seq,
    )


class ReplayReport(BaseModel):
    """Forensic output of a deterministic replay.

    Always carries the authoritative ``event_log_hash`` and a typed list of
    DriftPoints. ``status`` is ``PASS`` when there are zero real drifts,
    otherwise ``DRIFT``.
    """

    event_log_hash: str = ""
    status: str = "PASS"  # PASS | DRIFT
    drift_points: list[DriftPoint] = Field(default_factory=list)
    determinism_level: str = "full"  # full | legacy-v2.35
    nodes_replayed: int = 0

    def evaluate(self) -> ReplayReport:
        """Recompute status from drift points (drift must never be generic)."""
        real = [dp for dp in self.drift_points if dp.is_drift() or (dp.expected_hash == "" and dp.actual_hash != "")]
        self.status = "DRIFT" if real else "PASS"
        return self

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(self.model_dump_json())
        return data


def empty_replay_report() -> ReplayReport:
    """Produce an empty (PASS) replay report placeholder."""
    return ReplayReport(
        event_log_hash="",
        status="PASS",
        drift_points=[],
        determinism_level="full",
        nodes_replayed=0,
    )

