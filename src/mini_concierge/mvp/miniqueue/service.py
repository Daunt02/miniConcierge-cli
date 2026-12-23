"""MiniQueue service facade (Mission 02 / C5a).

Wraps the vendored engine (core/gate/claim/ledger/intake) with the MVP slice's
needs: work-item envelope handling, expiry-aware eligible selection (spec §14
EXPIRY_AWARE_PRIORITY, ratified but previously unimplemented), a generic
startup recovery scan, atomic durable persistence, and a lock for the
concurrency story.

The queue never mints authority: entries reach AUTHORIZED only with an
AuthorizationRecord built from a miniGovern grant + admission record.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from .core import (
    QueueEntry,
    GateViolation,
    transition,
    set_hold,
    clear_hold,
)
from .gate import AuthorizationRecord, validate_authorization
from .claim import claim_entry, expire_leases
from .ledger import Ledger


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_ts(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _entry_expired(entry: QueueEntry, now: datetime) -> bool:
    return entry.expires_at is not None and _parse_ts(entry.expires_at) <= now


def select_eligible(
    entries: list[QueueEntry],
    *,
    now: Optional[datetime] = None,
    lookup: Optional[Callable[[str], Optional[QueueEntry]]] = None,
) -> list[QueueEntry]:
    """Expiry-aware eligible selection (spec §14).

    Eligible: state == AUTHORIZED, not work-item-expired, all dependencies
    RECEIPTED. Order: earliest deadline first (no deadline sorts last), then
    highest advisory priority. Priority never overrides authorization (QI-2):
    selection only ever sees AUTHORIZED entries.
    """
    now = now or _utcnow()
    by_id = {e.entry_id: e for e in entries}
    resolve = lookup or (lambda eid: by_id.get(eid))

    eligible: list[QueueEntry] = []
    for e in entries:
        if e.state != "AUTHORIZED":
            continue
        if _entry_expired(e, now):
            continue
        deps_ok = True
        for dep_id in e.dependencies:
            dep = resolve(dep_id)
            if dep is None or dep.state != "RECEIPTED":
                deps_ok = False
                break
        if deps_ok:
            eligible.append(e)

    def sort_key(e: QueueEntry) -> tuple:
        deadline = _parse_ts(e.expires_at) if e.expires_at else datetime.max.replace(tzinfo=timezone.utc)
        return (deadline, -e.priority)

    return sorted(eligible, key=sort_key)


class MiniQueue:
    """Durable, thread-safe work queue for the MVP slice."""

    def __init__(self, directory: str | Path):
        self.directory = Path(directory)
        self._lock = threading.Lock()
        self._entries: dict[str, QueueEntry] = {}
        self._ledger = Ledger()
        if (self.directory / "queue.json").exists():
            self._load()

    # ---- persistence (atomic) ----
    def _save(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        payload = {
            "entries": [e.to_dict() for e in self._entries.values()],
            "ledger": self._ledger.to_jsonl(),
        }
        fd, tmp = tempfile.mkstemp(dir=str(self.directory), prefix=".queue-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, sort_keys=True)
            os.replace(tmp, self.directory / "queue.json")
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def _load(self) -> None:
        raw = json.loads((self.directory / "queue.json").read_text(encoding="utf-8"))
        for d in raw.get("entries", []):
            e = QueueEntry.from_dict(d)
            self._entries[e.entry_id] = e
        self._ledger = Ledger.from_jsonl(raw.get("ledger", ""))

    def save(self) -> None:
        with self._lock:
            self._save()

    # ---- intake ----
    def enqueue(self, entry: QueueEntry, actor: str = "miniQueue") -> QueueEntry:
        """Add a DISCOVERED work item to the queue."""
        with self._lock:
            if entry.entry_id in self._entries:
                raise ValueError(f"entry {entry.entry_id!r} already queued")
            if entry.state != "DISCOVERED":
                raise GateViolation(f"enqueue requires DISCOVERED, got {entry.state}")
            self._entries[entry.entry_id] = entry
            self._ledger.append(entry, "-", "DISCOVERED", actor, reason="enqueued")
            self._save()
            return entry

    def get(self, entry_id: str) -> QueueEntry:
        try:
            return self._entries[entry_id]
        except KeyError as exc:
            raise KeyError(f"queue entry {entry_id!r} not found") from exc

    def _transition_locked(self, entry_id: str, to_state: str, actor: str, **kwargs: Any) -> QueueEntry:
        entry = self.get(entry_id)
        from_state = entry.state
        transition(entry, to_state, actor, **kwargs)
        self._ledger.append(entry, from_state, to_state, actor,
                            reason=kwargs.get("reason"),
                            receipt_ref=kwargs.get("receipt_ref"))
        self._save()
        return entry

    def transition(self, entry_id: str, to_state: str, actor: str, **kwargs: Any) -> QueueEntry:
        with self._lock:
            return self._transition_locked(entry_id, to_state, actor, **kwargs)

    def stage_for_authorization(self, entry_id: str, actor: str) -> QueueEntry:
        """Walk DISCOVERED -> PROPOSED -> ELIGIBLE -> QUEUED -> READY (the
        non-authorizing staging path; authorization itself comes from a grant)."""
        with self._lock:
            entry = self.get(entry_id)
            for to_state in ("PROPOSED", "ELIGIBLE", "QUEUED", "READY"):
                if entry.state == to_state:
                    continue
                self._transition_locked(entry_id, to_state, actor,
                                        reason=f"staged to {to_state} (no authority conferred)")
                entry = self.get(entry_id)
            return entry

    def authorize_entry(
        self,
        entry_id: str,
        record: AuthorizationRecord,
        actor: str,
        *,
        now: Optional[datetime] = None,
    ) -> QueueEntry:
        """READY -> AUTHORIZED with a validated AuthorizationRecord (built from
        a miniGovern grant + admission record by the caller)."""
        with self._lock:
            validate_authorization(record, self.get(entry_id), now=now)
            return self._transition_locked(
                entry_id, "AUTHORIZED", actor,
                authorization_record=record,
                reason=f"authorized via {record.record_id}",
                now=now,
            )

    def claim_next(
        self,
        holder: str,
        record: AuthorizationRecord,
        *,
        now: Optional[datetime] = None,
        lease_seconds: Optional[int] = None,
    ) -> Optional[QueueEntry]:
        """Select the highest-priority eligible AUTHORIZED entry and claim it
        for exactly one holder. Returns None when nothing is eligible."""
        now = now or _utcnow()
        with self._lock:
            lookup = lambda eid: self._entries.get(eid)  # noqa: E731
            for entry in select_eligible(list(self._entries.values()), now=now, lookup=lookup):
                if entry.authorization_ref != record.record_id:
                    continue
                kwargs: dict[str, Any] = {
                    "authorization_record": record,
                    "lookup": lookup,
                    "now": now,
                }
                if lease_seconds is not None:
                    kwargs["lease_seconds"] = lease_seconds
                claim_entry(entry, holder, **kwargs)
                self._ledger.append(entry, "AUTHORIZED", "CLAIMED", holder,
                                    reason=f"claimed by {holder}")
                self._save()
                return entry
            return None

    def complete_entry(self, entry_id: str, actor: str, attestation: str) -> QueueEntry:
        with self._lock:
            return self._transition_locked(
                entry_id, "COMPLETED", actor,
                evidence={"completion_attestation": attestation},
                reason="executor completion attestation",
            )

    def verify_entry(self, entry_id: str, actor: str, verification: str) -> QueueEntry:
        with self._lock:
            return self._transition_locked(
                entry_id, "VERIFIED", actor,
                evidence={"independent_verification": verification},
                reason="independent verification recorded",
            )

    def receipt_entry(self, entry_id: str, actor: str, receipt_ref: str) -> QueueEntry:
        with self._lock:
            return self._transition_locked(
                entry_id, "RECEIPTED", actor,
                receipt_ref=receipt_ref,
                reason="sealed receipt recorded",
            )

    def fail_entry(self, entry_id: str, actor: str, reason: str) -> QueueEntry:
        with self._lock:
            return self._transition_locked(entry_id, "FAILED", actor, reason=reason)

    # ---- sweeps ----
    def expire_leases_sweep(self, *, now: Optional[datetime] = None) -> list[str]:
        """QI-4: expired leases return to QUEUED with an expiry receipt."""
        now = now or _utcnow()
        with self._lock:
            expired = expire_leases(list(self._entries.values()), now=now, ledger=self._ledger)
            if expired:
                self._save()
            return expired

    def expire_work_items(self, *, now: Optional[datetime] = None) -> list[str]:
        """Work-item deadlines: expired unclaimed items -> FAILED (terminal)."""
        now = now or _utcnow()
        expired: list[str] = []
        with self._lock:
            for entry in list(self._entries.values()):
                if entry.state in ("QUEUED", "READY", "AUTHORIZED") and _entry_expired(entry, now):
                    self._transition_locked(
                        entry.entry_id, "FAILED", "miniQueue",
                        reason=f"work-item deadline {entry.expires_at} passed before execution",
                    )
                    expired.append(entry.entry_id)
            return expired

    def recovery_scan(self, *, now: Optional[datetime] = None) -> dict[str, Any]:
        """Generic startup recovery scan (C6b queue half): expire leases,
        fail work items past deadline, and fail-safe any EXECUTING entry
        (interrupted work is never silently resumed)."""
        now = now or _utcnow()
        report: dict[str, Any] = {"leases_expired": [], "work_items_expired": [],
                                  "interrupted_failed": [], "ledger_chain_ok": True}
        with self._lock:
            report["leases_expired"] = expire_leases(
                list(self._entries.values()), now=now, ledger=self._ledger)
            for entry in list(self._entries.values()):
                if entry.state in ("QUEUED", "READY", "AUTHORIZED") and _entry_expired(entry, now):
                    self._transition_locked(
                        entry.entry_id, "FAILED", "miniQueue-recovery",
                        reason=f"deadline {entry.expires_at} passed while queued",
                    )
                    report["work_items_expired"].append(entry.entry_id)
                elif entry.state == "EXECUTING":
                    self._transition_locked(
                        entry.entry_id, "FAILED", "miniQueue-recovery",
                        reason="interrupted: process boundary crossed without a completion "
                               "receipt; re-queue required, never silent resume",
                    )
                    report["interrupted_failed"].append(entry.entry_id)
            report["ledger_chain_ok"] = self._ledger.verify_chain()
            self._save()
        return report

    def entries(self) -> list[QueueEntry]:
        with self._lock:
            return list(self._entries.values())

    def ledger_records(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._ledger.records()

    def verify_ledger_chain(self) -> bool:
        """Public: append-only ledger integrity check."""
        with self._lock:
            return self._ledger.verify_chain()
