"""miniGit activity ledger (L1, MINIGIT-SENTINEL-ACTIVITY-LEDGER-001).

Append-only JSONL writer for miniGit receipts. One JSON object per line,
canonical key order. Each ``append()`` is: open(O_APPEND | O_CREAT) ->
single logical write of one line -> os.fsync -> close.

Durability model (honest):
- Survives process restart: every event is fsync'd to the file before
  ``append()`` returns, so anything acknowledged is on stable storage.
- NOT crash-atomic for a single line: a crash mid-write can leave a
  torn final line. Readers MUST skip lines that fail JSON decode --
  see ``read_all()`` for the documented read discipline. A torn line is
  detectable (decode failure), never silently half-parsed.
- Concurrent writers in one process are serialized by an instance lock;
  O_APPEND positioning keeps separate file descriptions from
  overwriting each other.

Tamper-evidence: NOT provided by this file. A filesystem append is not
tamper evidence, and this module does not claim otherwise. Tamper
evidence comes from the SENTINEL chain copy: the miniGit authority
bridges each invocation to ``governance_telemetry.append_event()``,
whose hash chain (prev_hash -> integrity_hash) is the integrity
verifier. This file provides ordering + durability; integrity
verification is via the SENTINEL store (``verify_chain()``).

No-silent-dup semantic: retries are visible. A retried logical
operation produces a second ledger entry sharing the authority's
``correlation_id`` with a DISTINCT content-derived ``event_id``
(sequence differs, so the ID differs). The ledger never silently
deduplicates; duplicate *detection* is by ID comparison at read time.

L2 active-log query/filter view (read-only): ``MiniGitLedger.query()``
filters decoded events in append order (mission_id / operation /
status / since / until / correlation_id / trace_id / event_id /
limit); ``summarize()`` renders compact auditor rows;
``join_sentinel()`` pairs ledger ``invocation_completed`` events with
the SENTINEL events whose ``receipt_id`` matches the ledger
``event_id``. None of these write to the ledger -- the L1 write path
(append) is frozen; queries cannot alter ledger bytes.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class MiniGitLedgerError(RuntimeError):
    """Raised when a ledger append cannot be completed.

    The authority converts this to ``ledger_persistence="FAILED"`` on
    the receipt and -- only when the ledger was constructed with
    ``mandatory=True`` -- raises ``MiniGitError`` (fail-closed).
    """


def _canonical_line(receipt: Dict[str, Any]) -> bytes:
    return (json.dumps(receipt, sort_keys=True, separators=(",", ":"))
            + "\n").encode("utf-8")


# ----------------------------------------------------------------------
# L2 query-view constants and helpers (read-only).
# ----------------------------------------------------------------------

#: Default result cap for ``MiniGitLedger.query()``.
QUERY_DEFAULT_LIMIT = 100
#: Hard ceiling for ``query()`` -- a query can never become a
#: memory-exhaustion vector (directive §4: bound telemetry payloads).
QUERY_MAX_LIMIT = 10000


def _parse_ts(value: str) -> datetime:
    """Parse an ISO-8601 timestamp as UTC.

    Raises ``ValueError`` on anything unparseable -- fail-closed, never
    silent. Naive datetimes are assumed UTC. A trailing ``Z`` is
    accepted.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"malformed timestamp: {value!r}")
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"malformed timestamp: {value!r}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class MiniGitLedger:
    """Append-only JSONL activity ledger for miniGit receipts."""

    def __init__(self, ledger_path: str | Path, mandatory: bool = False):
        # Explicit path only: the authority never picks a ledger location
        # on its own (mirrors save_receipt's caller-chooses-destination).
        self.path = Path(ledger_path).expanduser()
        self.mandatory = bool(mandatory)
        self._lock = threading.Lock()

    def append(self, receipt: Dict[str, Any]) -> str:
        """Append one receipt. Returns "OK".

        Raises MiniGitLedgerError on any open/write/fsync failure.
        """
        line = _canonical_line(receipt)
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise MiniGitLedgerError(
                    f"ledger parent dir failed: {self.path.parent}: {exc}"
                ) from exc
            try:
                fd = os.open(str(self.path),
                             os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            except OSError as exc:
                raise MiniGitLedgerError(
                    f"ledger open failed: {self.path}: {exc}") from exc
            try:
                view = memoryview(line)
                while view:
                    n = os.write(fd, view)
                    if n == 0:
                        raise MiniGitLedgerError("ledger write returned 0")
                    view = view[n:]
                os.fsync(fd)
            except OSError as exc:
                raise MiniGitLedgerError(
                    f"ledger write/fsync failed: {self.path}: {exc}") from exc
            finally:
                try:
                    os.close(fd)
                except OSError:
                    pass
        return "OK"

    @staticmethod
    def read_all(ledger_path: str | Path
                 ) -> Tuple[List[Dict[str, Any]], int]:
        """Read discipline: return (events, torn_lines).

        Lines that fail JSON decode (torn final line after a crash) are
        counted and skipped, never half-parsed.
        """
        events: List[Dict[str, Any]] = []
        torn = 0
        p = Path(ledger_path).expanduser()
        if not p.exists():
            return events, torn
        with p.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    torn += 1
        return events, torn

    def iter_events(self) -> Iterator[Dict[str, Any]]:
        """Yield decoded events in append order (skips torn lines)."""
        events, _ = self.read_all(self.path)
        yield from events

    # ------------------------------------------------------------------
    # L2 active-log query/filter view (read-only).
    # ------------------------------------------------------------------
    def query(self, mission_id: Optional[str] = None,
              operation: Optional[str] = None,
              status: Optional[str] = None,
              since: Optional[str] = None,
              until: Optional[str] = None,
              correlation_id: Optional[str] = None,
              trace_id: Optional[str] = None,
              event_id: Optional[str] = None,
              limit: Optional[int] = QUERY_DEFAULT_LIMIT
              ) -> List[Dict[str, Any]]:
        """Filter decoded events in append order (torn lines excluded).

        Filters combine with AND. ``since``/``until`` are ISO-8601
        timestamps compared against the event ``timestamp`` field,
        inclusive on both ends; malformed values raise ``ValueError``
        (fail-closed, never silent). ``status`` matches the receipt
        ``state`` vocabulary (OBSERVED/REQUESTED/EXECUTED/VERIFIED/
        BLOCKED/FAILED). ``limit`` defaults to ``QUERY_DEFAULT_LIMIT``
        and is hard-capped at ``QUERY_MAX_LIMIT`` so a query can never
        become a memory-exhaustion vector.
        """
        since_dt = _parse_ts(since) if since is not None else None
        until_dt = _parse_ts(until) if until is not None else None
        try:
            n = int(limit) if limit is not None else QUERY_DEFAULT_LIMIT
        except (TypeError, ValueError) as exc:
            raise ValueError(f"malformed limit: {limit!r}") from exc
        if n < 0:
            raise ValueError(f"negative limit: {limit!r}")
        n = min(n, QUERY_MAX_LIMIT)
        out: List[Dict[str, Any]] = []
        for ev in self.iter_events():
            if mission_id is not None and ev.get("mission_id") != mission_id:
                continue
            if operation is not None and ev.get("operation") != operation:
                continue
            if status is not None and ev.get("state") != status:
                continue
            if (correlation_id is not None
                    and ev.get("correlation_id") != correlation_id):
                continue
            if trace_id is not None and ev.get("trace_id") != trace_id:
                continue
            if event_id is not None and ev.get("event_id") != event_id:
                continue
            if since_dt is not None or until_dt is not None:
                ts = _parse_ts(ev.get("timestamp", ""))
                if since_dt is not None and ts < since_dt:
                    continue
                if until_dt is not None and ts > until_dt:
                    continue
            if len(out) >= n:
                break
            out.append(ev)
        return out

    @staticmethod
    def summarize(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Render compact auditor rows for decoded events.

        Keys: timestamp, sequence, operation, state, mission_id,
        correlation_id, event_id, duration_ms (None when absent),
        ledger_persistence.
        """
        rows: List[Dict[str, Any]] = []
        for ev in events:
            result = ev.get("result") or {}
            rows.append({
                "timestamp": ev.get("timestamp"),
                "sequence": ev.get("sequence"),
                "operation": ev.get("operation"),
                "state": ev.get("state"),
                "mission_id": ev.get("mission_id"),
                "correlation_id": ev.get("correlation_id"),
                "event_id": ev.get("event_id"),
                "duration_ms": result.get("duration_ms",
                                          ev.get("duration_ms")),
                "ledger_persistence": ev.get("ledger_persistence"),
            })
        return rows


def join_sentinel(ledger_events: List[Dict[str, Any]],
                  sentinel_store: str | Path
                  ) -> Tuple[List[Tuple[Dict[str, Any], Dict[str, Any]]],
                             List[Dict[str, Any]],
                             List[Dict[str, Any]]]:
    """Pair ledger invocations with their SENTINEL telemetry.

    For each ledger event with ``operation == "invocation_completed"``,
    find the SENTINEL events (via ``governance_telemetry.read_events``)
    whose ``receipt_id`` equals the ledger event's ``event_id``.

    Returns ``(pairs, ledger_orphans, sentinel_orphans)``: pairs are
    ``(ledger_event, sentinel_event)`` tuples; records on either side
    with no counterpart are listed as orphans -- never dropped. An
    unpaired record is itself evidence (a ledgered invocation with no
    telemetry, or telemetry with no ledger entry).
    """
    from mini_concierge.cli.core import governance_telemetry as gt
    sevts = gt.read_events(sentinel_store)
    by_receipt: Dict[str, List[Dict[str, Any]]] = {}
    for s in sevts:
        by_receipt.setdefault(s.get("receipt_id"), []).append(s)
    pairs: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    ledger_orphans: List[Dict[str, Any]] = []
    paired: set = set()
    for le in ledger_events:
        if le.get("operation") != "invocation_completed":
            continue
        matches = by_receipt.get(le.get("event_id")) or []
        if matches:
            for m in matches:
                pairs.append((le, m))
                paired.add(id(m))
        else:
            ledger_orphans.append(le)
    sentinel_orphans = [s for s in sevts if id(s) not in paired]
    return pairs, ledger_orphans, sentinel_orphans
