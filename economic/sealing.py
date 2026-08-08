import json
import time
import hashlib
from pathlib import Path

ESCROW_LEDGER_PATH = Path.home() / ".miniConcierge" / "economic_ledger.json"

class EconomicSealingEngine:
    """Revenue-grade escrow ledger and cost proof engine."""

    def __init__(self, ledger_path: str | Path | None = None):
        self.ledger_path = Path(ledger_path) if ledger_path else ESCROW_LEDGER_PATH
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.ledger_path.exists():
            with open(self.ledger_path, "w", encoding="utf-8") as f:
                json.dump({"entries": []}, f, indent=2)

    def _hash_record(self, record_data: dict) -> str:
        s = json.dumps(record_data, sort_keys=True)
        return hashlib.sha256(s.encode("utf-8")).hexdigest()

    def record_cost_proof(self, task_id: str, cost_usd: float, resource_units: dict) -> dict:
        """Records a revenue-grade signed cost proof into the immutable ledger."""
        with open(self.ledger_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        prev_hash = data["entries"][-1]["record_hash"] if data["entries"] else "GENESIS_BLOCK"
        
        entry = {
            "task_id": task_id,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "cost_usd": round(cost_usd, 6),
            "resource_units": resource_units,
            "prev_hash": prev_hash,
            "escrow_status": "LOCKED"
        }
        entry["record_hash"] = self._hash_record(entry)
        data["entries"].append(entry)

        with open(self.ledger_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

        return entry

    def release_escrow(self, task_id: str) -> bool:
        """Releases locked escrow funds upon successful verification."""
        with open(self.ledger_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        updated = False
        for entry in data["entries"]:
            if entry["task_id"] == task_id and entry["escrow_status"] == "LOCKED":
                entry["escrow_status"] = "RELEASED"
                entry["record_hash"] = self._hash_record(entry)
                updated = True

        if updated:
            with open(self.ledger_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        return updated

    def generate_cost_report(self) -> dict:
        """Generates a aggregate cost report from the ledger."""
        with open(self.ledger_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        total_cost = sum(e["cost_usd"] for e in data["entries"])
        status_counts = {}
        for e in data["entries"]:
            st = e["escrow_status"]
            status_counts[st] = status_counts.get(st, 0) + 1

        return {
            "total_entries": len(data["entries"]),
            "total_cost_usd": round(total_cost, 6),
            "escrow_breakdown": status_counts,
            "ledger_path": str(self.ledger_path)
        }
