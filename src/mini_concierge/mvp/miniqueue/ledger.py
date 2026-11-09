"""miniQueueLedger — the queue's append-only transition record.

Implements MINIQUEUE-v0.1-SPEC.md §10 (ledger portion):
every transition appends to the durable, append-only ledger. The ledger
records WHICH authorization permitted WHICH claim and WHICH verification
closed WHICH slice. Append-only: no update / delete API exists.

R2 NOTE (ruled 2026-10-21; FP12 STOP-2): this record is an audit log,
NOT provenance in the R2 sense — its records carry no hash/signature
binding to an authority-issued receipt, and `verify_chain()` checks
sequence contiguity only. It must not be cited as execution provenance
until a future slice binds it (or the remaining claims are relabeled);
see FP12 DELEGATION-DESIGN-NOTE.md, STOP-2.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Optional

from .core import QueueEntry


class Ledger:
    def __init__(self):
        self._records: list[dict] = []
        self._seq = 0

    def append(self, entry: QueueEntry, from_state: str, to_state: str, actor: str,
               *, reason: Optional[str] = None, auth_record_id: Optional[str] = None,
               receipt_ref: Optional[str] = None) -> dict:
        self._seq += 1
        rec = {
            "seq": self._seq,
            "ts": datetime.now(timezone.utc).isoformat(),
            "entry_id": entry.entry_id,
            "mission_id": entry.mission_id,
            "slice_id": entry.slice_id,
            "from": from_state,
            "to": to_state,
            "actor": actor,
            "reason": reason,
            "auth_record_id": auth_record_id or entry.authorization_ref,
            "receipt_ref": receipt_ref,
        }
        self._records.append(rec)
        return rec

    def records(self) -> list[dict]:
        return list(self._records)

    def for_entry(self, entry_id: str) -> list[dict]:
        return [r for r in self._records if r["entry_id"] == entry_id]

    def to_jsonl(self) -> str:
        return "\n".join(json.dumps(r) for r in self._records) + ("\n" if self._records else "")

    @classmethod
    def from_jsonl(cls, text: str) -> "Ledger":
        ledger = cls()
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            ledger._records.append(rec)
            ledger._seq = max(ledger._seq, int(rec.get("seq", 0)))
        return ledger

    def verify_chain(self) -> bool:
        """Append-only integrity: seq strictly increasing by 1 from 1."""
        return all(r["seq"] == i + 1 for i, r in enumerate(self._records))
