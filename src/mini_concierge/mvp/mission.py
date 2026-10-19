"""miniMission backend — mission record, lifecycle, durable store (Mission 02 / C1).

Additive MVP slice: no existing component is modified. Provides the §6
"Create mission" step as backend functions (CLI exposure is a separate
follow-on authorization).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import tomllib
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator

MISSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class MissionState(str, Enum):
    """Bounded mission lifecycle (miniMission owns mission semantics)."""

    CREATED = "CREATED"
    PLANNED = "PLANNED"
    AUTHORIZED = "AUTHORIZED"
    EXECUTING = "EXECUTING"
    VERIFIED = "VERIFIED"
    CLOSED = "CLOSED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


# Guarded transitions. FAILED is reachable from any non-terminal state;
# CANCELLED only before execution begins. VERIFIED -> CLOSED is operator-signed
# (see mvp.review.close_mission).
TRANSITIONS: dict[MissionState, frozenset[MissionState]] = {
    MissionState.CREATED: frozenset({MissionState.PLANNED, MissionState.FAILED, MissionState.CANCELLED}),
    MissionState.PLANNED: frozenset({MissionState.AUTHORIZED, MissionState.FAILED, MissionState.CANCELLED}),
    MissionState.AUTHORIZED: frozenset({MissionState.EXECUTING, MissionState.FAILED, MissionState.CANCELLED}),
    MissionState.EXECUTING: frozenset({MissionState.VERIFIED, MissionState.FAILED}),
    MissionState.VERIFIED: frozenset({MissionState.CLOSED, MissionState.FAILED}),
    MissionState.CLOSED: frozenset(),
    MissionState.FAILED: frozenset(),
    MissionState.CANCELLED: frozenset(),
}

TERMINAL_STATES = frozenset({MissionState.CLOSED, MissionState.FAILED, MissionState.CANCELLED})


class InvalidMissionTransition(ValueError):
    """Raised when a lifecycle transition is not in the guarded graph."""


class MissionRecord(BaseModel):
    """One bounded mission with explicit success criteria (C1)."""

    mission_id: str = Field(..., description="Unique mission identifier")
    title: str = Field(..., min_length=1, max_length=256)
    scope: str = Field(..., min_length=1, description="Bounded scope statement")
    success_criteria: list[str] = Field(..., min_length=1, description="Explicit success criteria")
    state: MissionState = MissionState.CREATED
    operator: str = Field(..., min_length=1, description="Operator identity that created the mission")
    created_at: str = Field(default_factory=_utcnow)
    updated_at: str = Field(default_factory=_utcnow)
    history: list[dict[str, Any]] = Field(default_factory=list)
    refs: dict[str, Any] = Field(
        default_factory=dict,
        description="Provenance refs: plan_ref, grant_refs, admission_refs, receipt_refs, verification_ref",
    )

    @field_validator("mission_id")
    @classmethod
    def _validate_mission_id(cls, v: str) -> str:
        if not MISSION_ID_RE.match(v):
            raise ValueError(f"mission_id {v!r} is not a safe identifier")
        return v

    def model_json_schema_export(self) -> dict[str, Any]:
        return self.model_json_schema()


def mission_json_schema() -> dict[str, Any]:
    """JSON schema for MissionRecord (§5 evidence type for miniMission)."""
    return MissionRecord.model_json_schema()


def new_mission_id(prefix: str = "MC-M02") -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


def transition_mission(
    record: MissionRecord,
    to_state: MissionState,
    actor: str,
    reason: Optional[str] = None,
) -> MissionRecord:
    """Guarded lifecycle transition with history append."""
    if to_state not in TRANSITIONS[record.state]:
        raise InvalidMissionTransition(
            f"{record.state.value} -> {to_state.value} is not a lifecycle transition"
        )
    if to_state in (MissionState.FAILED, MissionState.CANCELLED) and not (reason and reason.strip()):
        raise InvalidMissionTransition(f"transition to {to_state.value} requires a reason")
    record.history.append(
        {
            "ts": _utcnow(),
            "from": record.state.value,
            "to": to_state.value,
            "actor": actor,
            "reason": reason,
        }
    )
    record.state = to_state
    record.updated_at = _utcnow()
    return record


class MissionStore:
    """Durable, append-only mission store (JSONL). One record per line keyed by
    mission_id; latest line wins. Atomic writes via temp file + os.replace."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._records: dict[str, MissionRecord] = {}
        if self.path.exists():
            self._load()

    def _load(self) -> None:
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            rec = MissionRecord.model_validate(json.loads(line))
            self._records[rec.mission_id] = rec

    def _persist(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), prefix=".missions-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                for rec in self._records.values():
                    f.write(rec.model_dump_json() + "\n")
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def create(self, record: MissionRecord) -> MissionRecord:
        if record.mission_id in self._records:
            raise ValueError(f"mission_id {record.mission_id!r} already exists")
        self._records[record.mission_id] = record
        self._persist()
        return record

    def get(self, mission_id: str) -> MissionRecord:
        try:
            return self._records[mission_id]
        except KeyError as exc:
            raise KeyError(f"mission {mission_id!r} not found") from exc

    def transition(self, mission_id: str, to_state: MissionState, actor: str,
                   reason: Optional[str] = None) -> MissionRecord:
        rec = self.get(mission_id)
        transition_mission(rec, to_state, actor, reason)
        self._persist()
        return rec

    def list(self) -> list[MissionRecord]:
        return list(self._records.values())

    def put(self, record: MissionRecord) -> MissionRecord:
        """Persist an already-created record after out-of-band mutation
        (e.g. operator-signed close). The record must already exist."""
        if record.mission_id not in self._records:
            raise KeyError(f"mission {record.mission_id!r} not found")
        self._records[record.mission_id] = record
        self._persist()
        return record


def create_mission(
    store: MissionStore,
    *,
    title: str,
    scope: str,
    success_criteria: list[str],
    operator: str,
    mission_id: Optional[str] = None,
) -> MissionRecord:
    """Backend intake (§6 'Create mission'). Returns the CREATED record."""
    record = MissionRecord(
        mission_id=mission_id or new_mission_id(),
        title=title,
        scope=scope,
        success_criteria=success_criteria,
        state=MissionState.CREATED,
        operator=operator,
        history=[{"ts": _utcnow(), "event": "created", "actor": operator}],
    )
    return store.create(record)


# ---------------------------------------------------------------------------
# Provenance (X02: adopted from dev-lineage cli/core/mission.py)
# ---------------------------------------------------------------------------


def _find_repo_root(start: Path) -> Optional[Path]:
    """Walk up from *start* to the enclosing git checkout; None if none.

    Works for regular clones (.git dir) and linked worktrees (.git file).
    """
    for parent in (start, *start.parents):
        if (parent / ".git").exists():
            return parent
    return None


def mission_provenance(package_file: str | Path | None = None) -> dict[str, str]:
    """Provenance for mission records and receipts.

    Returns {"miniconcierge_version", "repository_commit"} with honest
    'unknown' fallbacks when the version or commit cannot be determined.
    Adapted (X02 reconciliation) from the dev-lineage cli/core/mission.py
    provenance helpers (miniconcierge_version / repository_commit); the
    dev-lineage mission lifecycle itself is superseded by this module's
    MissionRecord.
    """
    root = _find_repo_root(Path(package_file or __file__).resolve().parent)
    version = "unknown"
    commit = "unknown"
    if root is not None:
        try:
            with open(root / "pyproject.toml", "rb") as f:
                data = tomllib.load(f)
            v = data.get("project", {}).get("version")
            if isinstance(v, str) and v:
                version = v
        except Exception:
            pass
        try:
            out = subprocess.run(
                ["git", "-C", str(root), "rev-parse", "HEAD"],
                capture_output=True, text=True, timeout=10,
            )
            if out.returncode == 0 and out.stdout.strip():
                commit = out.stdout.strip()
        except Exception:
            pass
    return {"miniconcierge_version": version, "repository_commit": commit}
