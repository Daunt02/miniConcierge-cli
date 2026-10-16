"""Mission store — canonical durable run registry (miniStore for missions).

The mission store RECORDS lifecycle outcomes; it never drives state
transitions.  It is not a second state machine and not a second history:
the S1 events/ledger files remain the execution-history authority, and the
WORM .tubz remains the publication boundary.  This module is the durable
*registry* that lets a completed run be located by stable identity
(run_id, mission_id, receipt_id, tubz_digest) without conversational
context.

Layout under ``<store_dir>/.miniconcierge/missions/``::

    registry.jsonl            append-only JSONL of lifecycle events
    missions/{mission_id}.json
    runs/{run_id}.json        RunRecord per successful sealed run
    receipts/{run_id}.json    mission receipt envelope per sealed run

Registry lines are append-only: entries are never rewritten or deleted.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class MissionStore:
    """Append-only durable registry for missions, authorizations and runs."""

    def __init__(self, store_dir: str | Path) -> None:
        self.store_dir = Path(store_dir)
        self.dir = self.store_dir / ".miniconcierge" / "missions"
        self.missions_dir = self.dir / "missions"
        self.runs_dir = self.dir / "runs"
        self.receipts_dir = self.dir / "receipts"
        # Additive revenue-corridor collection: opportunity records live
        # alongside missions/runs; the registry remains the event authority.
        self.opportunities_dir = self.dir / "opportunities"
        for d in (self.missions_dir, self.runs_dir, self.receipts_dir,
                  self.opportunities_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.registry_path = self.dir / "registry.jsonl"
        self.registry_path.touch(exist_ok=True)

    # -- missions ------------------------------------------------------

    def save_mission(self, mission: Dict[str, Any]) -> None:
        (self.missions_dir / f"{mission['mission_id']}.json").write_text(
            json.dumps(mission, indent=2), encoding="utf-8"
        )

    def get_mission(self, mission_id: str) -> Optional[Dict[str, Any]]:
        path = self.missions_dir / f"{mission_id}.json"
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    # -- registry (append-only) ----------------------------------------

    def append_registry(self, event: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        entry = {"event": event, "at": _utcnow(), **payload}
        with self.registry_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
        return entry

    def read_registry(self) -> List[Dict[str, Any]]:
        entries: List[Dict[str, Any]] = []
        for line in self.registry_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                entries.append(json.loads(line))
        return entries

    # -- runs ----------------------------------------------------------

    def save_run(self, record: Dict[str, Any]) -> None:
        (self.runs_dir / f"{record['run_id']}.json").write_text(
            json.dumps(record, indent=2), encoding="utf-8"
        )

    def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        path = self.runs_dir / f"{run_id}.json"
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def runs_for_mission(self, mission_id: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for path in sorted(self.runs_dir.glob("*.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("mission_id") == mission_id:
                out.append(record)
        return out

    def find_by_receipt(self, receipt_id: str) -> Optional[Dict[str, Any]]:
        for path in self.runs_dir.glob("*.json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("receipt_id") == receipt_id:
                return record
        return None

    def find_by_tubz_digest(self, tubz_digest: str) -> Optional[Dict[str, Any]]:
        for path in self.runs_dir.glob("*.json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("tubz_digest") == tubz_digest:
                return record
        return None

    def all_runs(self) -> List[Dict[str, Any]]:
        return [
            json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(self.runs_dir.glob("*.json"))
        ]

    # -- opportunities (revenue corridor; additive) ----------------------

    def save_opportunity(self, opportunity: Dict[str, Any]) -> None:
        (self.opportunities_dir / f"{opportunity['id']}.json").write_text(
            json.dumps(opportunity, indent=2), encoding="utf-8"
        )

    def get_opportunity(self, opp_id: str) -> Optional[Dict[str, Any]]:
        path = self.opportunities_dir / f"{opp_id}.json"
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def list_opportunities(self) -> List[Dict[str, Any]]:
        return [
            json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(self.opportunities_dir.glob("*.json"))
        ]

    # -- mission receipts ----------------------------------------------

    def save_mission_receipt(
        self, run_id: str, receipt: Dict[str, Any]
    ) -> Path:
        path = self.receipts_dir / f"{run_id}.json"
        path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        return path

    def get_mission_receipt(self, run_id: str) -> Optional[Dict[str, Any]]:
        path = self.receipts_dir / f"{run_id}.json"
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
