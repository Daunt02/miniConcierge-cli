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
    SentinelViolation,
    transition,
    set_hold,
    clear_hold,
)
from .gate import AuthorizationRecord, validate_authorization
from .claim import claim_entry, expire_leases
from .ledger import Ledger
from .revalidate import revalidate_grant_for_claim
from .handoff import (
    check_not_intake_actor,
    heartbeat_handoff,
    issue_handoff as _issue_handoff,
    validate_handoff as _validate_handoff,
    verify_receipt_chain,
)

from ..grants import GrantLedger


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
        # X03: handoff registry keyed by (scope_envelope, authorization_ref).
        # Never deleted: completed handoffs stay as evidence; re-execution
        # of the same bounded slice needs a NEW grant (new key).
        self._handoffs: dict[str, dict] = {}
        if (self.directory / "queue.json").exists():
            self._load()

    # ---- persistence (atomic) ----
    def _save(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        payload = {
            "entries": [e.to_dict() for e in self._entries.values()],
            "ledger": self._ledger.to_jsonl(),
            "handoffs": self._handoffs,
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
        # Old queue.json files (pre-X03) have no "handoffs" key: default {}.
        self._handoffs = dict(raw.get("handoffs", {}))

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

    def _block_on_dead_grant(self, entry_id: str, actor: str, predicate: str,
                             grant_id: str, reason_detail: str) -> None:
        """R-2 failure landing: move the entry to BLOCKED with the reason
        recorded (mirrors authority.invalidate()'s AUTHORIZED -> BLOCKED on
        supersession). Best-effort: if the entry cannot move to BLOCKED from
        its current state, leave it as-is — the SentinelViolation is still
        raised to the caller. Recovery is the governed path:
        BLOCKED -> QUEUED -> READY -> AUTHORIZED with a NEW grant."""
        try:
            self._transition_locked(
                entry_id, "BLOCKED", actor,
                reason=f"R-2 claim-path revalidation: {predicate} for grant "
                       f"{grant_id} — {reason_detail}; re-authorization with "
                       f"a NEW grant required, never silent resume",
            )
        except Exception:
            pass

    def authorize_entry(
        self,
        entry_id: str,
        record: AuthorizationRecord,
        actor: str,
        *,
        now: Optional[datetime] = None,
        grant_ledger: Optional[GrantLedger] = None,
        grant_public_key_pem: Optional[str] = None,
        signer_key_pem: Optional[str] = None,
    ) -> QueueEntry:
        """READY -> AUTHORIZED with a validated AuthorizationRecord (built from
        a miniGovern grant + admission record by the caller).

        X03 / R-2: when `grant_ledger` is provided, the grant is re-validated
        against the LIVE ledger (fresh admit) before authorizing — a stale or
        forged record never authorizes. On revalidation failure the entry
        moves to BLOCKED and a SentinelViolation is raised. Omitted by
        default; existing callers are unaffected. miniMuse (intake-only)
        may never authorize (brief item 6)."""
        with self._lock:
            check_not_intake_actor(actor, "authorize_entry")
            entry = self.get(entry_id)
            if grant_ledger is not None:
                try:
                    revalidate_grant_for_claim(
                        record.record_id, entry.capability or "", record.scope,
                        grant_ledger, now=now,
                        grant_public_key_pem=grant_public_key_pem,
                        signer_key_pem=signer_key_pem,
                    )
                except SentinelViolation as exc:
                    self._block_on_dead_grant(
                        entry_id, actor, exc.predicate, record.record_id, str(exc))
                    raise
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
        grant_ledger: Optional[GrantLedger] = None,
        grant_public_key_pem: Optional[str] = None,
        signer_key_pem: Optional[str] = None,
    ) -> Optional[QueueEntry]:
        """Select the highest-priority eligible AUTHORIZED entry and claim it
        for exactly one holder. Returns None when nothing is eligible.

        X03 / R-2: when `grant_ledger` is provided, each candidate's grant
        is re-validated against the LIVE ledger (fresh admit) atomically
        with the AUTHORIZED -> CLAIMED transition — a grant revoked or
        expired after admission never claims. On revalidation failure the
        entry moves to BLOCKED and a SentinelViolation is raised (fail-fast:
        the same grant backs every candidate for this record). Omitted by
        default; existing callers are unaffected. miniMuse (intake-only)
        may never claim (brief item 6)."""
        now = now or _utcnow()
        with self._lock:
            check_not_intake_actor(holder, "claim_next")
            lookup = lambda eid: self._entries.get(eid)  # noqa: E731
            for entry in select_eligible(list(self._entries.values()), now=now, lookup=lookup):
                if entry.authorization_ref != record.record_id:
                    continue
                if grant_ledger is not None:
                    try:
                        revalidate_grant_for_claim(
                            record.record_id, entry.capability or "", record.scope,
                            grant_ledger, now=now,
                            grant_public_key_pem=grant_public_key_pem,
                            signer_key_pem=signer_key_pem,
                        )
                    except SentinelViolation as exc:
                        self._block_on_dead_grant(
                            entry.entry_id, holder, exc.predicate,
                            record.record_id, str(exc))
                        raise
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

    # ---- X03: ExecutionHandoff (slice-2 brief items 1, 2, 5, 6) ----
    def issue_handoff(
        self,
        entry_id: str,
        holder: str,
        record: AuthorizationRecord,
        *,
        now: Optional[datetime] = None,
        grant_ledger: Optional[GrantLedger] = None,
        grant_public_key_pem: Optional[str] = None,
        signer_key_pem: Optional[str] = None,
    ) -> dict[str, Any]:
        """Issue the bounded execution context for a CLAIMED entry (brief #1).

        The handoff is validated, never minted: the entry must be CLAIMED by
        this holder with this record, and the grant is re-validated against
        the live ledger when one is provided (R-2 discipline). A second
        handoff for the same (scope_envelope, authorization_ref) is refused
        as PRED_DUPLICATE_HANDOFF (brief #5). Stored on the entry and in
        the registry; persisted."""
        now = now or _utcnow()
        with self._lock:
            entry = self.get(entry_id)
            if grant_ledger is not None:
                revalidate_grant_for_claim(
                    record.record_id, entry.capability or "", record.scope,
                    grant_ledger, now=now,
                    grant_public_key_pem=grant_public_key_pem,
                    signer_key_pem=signer_key_pem,
                )
            handoff = _issue_handoff(entry, holder, record, now=now, registry=self._handoffs)
            key = f"{handoff['scope_envelope']}|{handoff['authorization_ref']}"
            entry.handoff = dict(handoff)
            self._handoffs[key] = dict(handoff)
            self._ledger.append(entry, "CLAIMED", "CLAIMED", holder,
                                reason=f"handoff {handoff['handoff_id']} issued "
                                       f"(bounded execution context)")
            self._save()
            return handoff

    def begin_execution(
        self,
        entry_id: str,
        handoff: dict[str, Any],
        actor: str,
        *,
        now: Optional[datetime] = None,
    ) -> QueueEntry:
        """CLAIMED -> EXECUTING, only with a valid handoff (brief #1).

        The governed execution entry point: the presented handoff is
        validated against the entry (stored handoff, holder, grant,
        scope envelope — PRED_SCOPE_DRIFT on drift — expiry). Direct
        `transition(..., "EXECUTING")` remains available as the low-level
        primitive; governed callers (reference mission, CLI) use this.
        miniMuse may never execute (brief item 6)."""
        now = now or _utcnow()
        with self._lock:
            check_not_intake_actor(actor, "begin_execution")
            entry = self.get(entry_id)
            _validate_handoff(handoff, entry, now=now, stored_handoff=entry.handoff)
            return self._transition_locked(
                entry_id, "EXECUTING", actor,
                reason=f"executing under handoff {handoff['handoff_id']}",
            )

    def heartbeat_handoff_entry(
        self,
        entry_id: str,
        holder: str,
        *,
        now: Optional[datetime] = None,
    ) -> dict[str, Any]:
        """Renew the handoff heartbeat for a CLAIMED/EXECUTING entry."""
        now = now or _utcnow()
        with self._lock:
            entry = self.get(entry_id)
            if entry.handoff is None:
                raise GateViolation(f"entry {entry_id} has no handoff to heartbeat")
            heartbeat_handoff(entry.handoff, holder, now=now)
            self._save()
            return dict(entry.handoff)

    def expire_handoffs_sweep(self, *, now: Optional[datetime] = None) -> list[str]:
        """Brief #4: EXECUTING entries whose handoff expired (grant dead,
        heartbeat past grace) -> BLOCKED with 'executor heartbeat lost;
        execution state unknown'. Deterministic; never silent re-queue,
        because partial side effects may exist. The handoff stays on the
        entry as evidence of what was executing."""
        now = now or _utcnow()
        blocked: list[str] = []
        with self._lock:
            for entry in list(self._entries.values()):
                if entry.state != "EXECUTING" or entry.handoff is None:
                    continue
                handoff = entry.handoff
                expired = handoff.get("expires_at") and _parse_ts(handoff["expires_at"]) <= now
                hb = handoff.get("heartbeat_at") or handoff.get("issued_at")
                heartbeat_stale = hb and (now - _parse_ts(hb)).total_seconds() > 15 * 60
                if expired and heartbeat_stale:
                    self._transition_locked(
                        entry.entry_id, "BLOCKED", "miniQueueHandoff",
                        reason="executor heartbeat lost; execution state unknown "
                               f"(handoff {handoff.get('handoff_id')} expired "
                               f"{handoff.get('expires_at')}); never silent re-queue",
                    )
                    blocked.append(entry.entry_id)
            return blocked

    def requeue_failed(
        self,
        entry_id: str,
        new_record: AuthorizationRecord,
        actor: str,
        *,
        now: Optional[datetime] = None,
        grant_ledger: Optional[GrantLedger] = None,
        grant_public_key_pem: Optional[str] = None,
        signer_key_pem: Optional[str] = None,
    ) -> QueueEntry:
        """Requeue a FAILED entry — fork, per the VERIFIED slice-1 lifecycle
        (core.py QI-5: 'FAILED is terminal: a fresh entry must be forked,
        never silently revived').

        The original stays FAILED as evidence. A fresh entry (forked_from
        link, same mission/slice/capability/payload) is enqueued, staged,
        and authorized with the NEW record (recovery via new authorization,
        never silent resume). The slice-2 brief's 'FAILED -> QUEUED'
        wording conflicts with the verified lifecycle; the conflict is
        filed as an open question (OPEN-QUESTIONS.md) — this method follows
        the verified artifact."""
        now = now or _utcnow()
        with self._lock:
            check_not_intake_actor(actor, "requeue_failed")
            original = self.get(entry_id)
            if original.state != "FAILED":
                raise GateViolation(
                    f"requeue_failed requires FAILED, got {original.state} "
                    f"for {entry_id}"
                )
            fork = QueueEntry(
                mission_id=original.mission_id,
                slice_id=original.slice_id,
                title=original.title,
                scope_bounded=original.scope_bounded,
                verification_named=original.verification_named,
                capability=original.capability,
                payload=dict(original.payload),
                expires_at=original.expires_at,
                priority=original.priority,
                dependencies=list(original.dependencies),
                forked_from=original.entry_id,
            )
            self._entries[fork.entry_id] = fork
            self._ledger.append(fork, "-", "DISCOVERED", actor,
                                reason=f"forked from FAILED entry {entry_id} "
                                       f"(requeue with new authorization)")
            self._save()
            for to_state in ("PROPOSED", "ELIGIBLE", "QUEUED", "READY"):
                self._transition_locked(fork.entry_id, to_state, actor,
                                        reason=f"staged to {to_state} (requeue fork)")
            # Authorize with the NEW record (R-2 revalidation when a ledger
            # is provided). authorize_entry takes the lock — release-and-
            # reacquire by calling the inner path directly is avoided by
            # delegating after this block; see below.
            self._save()
        # Outside the lock: authorize_entry re-acquires it (same pattern as
        # other callers; the fork is already persisted).
        return self.authorize_entry(
            fork.entry_id, new_record, actor, now=now,
            grant_ledger=grant_ledger, grant_public_key_pem=grant_public_key_pem,
            signer_key_pem=signer_key_pem,
        )

    # ---- X03: ledger transition replay (brief #7, transition-level) ----
    def replay_transitions(self) -> dict[str, dict[str, Any]]:
        """Rebuild per-entry {state, transitions} from the ledger alone
        (brief #7, transition-level).

        Returns {entry_id: {"state": final_to_state, "transitions":
        [(from, to, seq), ...]}}. This proves the ledger alone determines
        entry states (auditability). FULL-state byte-identical replay needs
        a ledger-format ruling (the current ledger records transitions, not
        entry snapshots) — filed as an open question; this method is
        honestly named transition replay, not full-state replay."""
        with self._lock:
            replay: dict[str, dict[str, Any]] = {}
            for rec in self._ledger.records():
                eid = rec["entry_id"]
                slot = replay.setdefault(eid, {"state": None, "transitions": []})
                slot["transitions"].append((rec["from"], rec["to"], rec["seq"]))
                slot["state"] = rec["to"]
            return replay

    def verify_replay_agreement(self) -> dict[str, Any]:
        """Compare ledger-replayed states to live entry states."""
        replay = self.replay_transitions()
        mismatches = []
        with self._lock:
            for eid, entry in self._entries.items():
                # Entries whose only ledger records are non-transitions
                # (e.g. handoff issuance CLAIMED -> CLAIMED) still agree:
                # the replayed state is the last `to`.
                replayed = replay.get(eid, {}).get("state")
                if replayed is not None and replayed != entry.state:
                    mismatches.append(
                        {"entry_id": eid, "live": entry.state, "replayed": replayed}
                    )
        return {"agreement": not mismatches, "mismatches": mismatches}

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

    def receipt_entry(self, entry_id: str, actor: str, receipt_ref: str,
                      *, receipt: Optional[dict[str, Any]] = None) -> QueueEntry:
        """VERIFIED -> RECEIPTED with a sealed receipt.

        X03 / brief #3: when the entry carries a handoff, the receipt
        document MUST be provided and must close the chain (handoff_id +
        authorization_ref + claim holder); otherwise the receipt is
        refused. Without a handoff, the legacy opaque-ref behavior holds."""
        with self._lock:
            entry = self.get(entry_id)
            if entry.handoff is not None:
                if receipt is None:
                    raise GateViolation(
                        f"VERIFIED -> RECEIPTED for {entry_id} carries a handoff "
                        f"but no receipt document was provided — the chain "
                        f"cannot be verified (brief #3)"
                    )
                verify_receipt_chain(receipt, entry)
            return self._transition_locked(
                entry_id, "RECEIPTED", actor,
                receipt_ref=receipt_ref,
                reason="sealed receipt recorded",
            )

    def fail_entry(self, entry_id: str, actor: str, reason: str,
                   *, failure_receipt: Optional[str] = None) -> QueueEntry:
        """-> FAILED with a reason record.

        X03 / brief #4: EXECUTING -> FAILED requires a failure receipt
        (extends slice-1 QI-5). The receipt ref is recorded in the ledger.
        Failures from other states keep the legacy reason-only path."""
        with self._lock:
            entry = self.get(entry_id)
            if entry.state == "EXECUTING" and not (failure_receipt and failure_receipt.strip()):
                raise GateViolation(
                    f"EXECUTING -> FAILED for {entry_id} requires a failure "
                    f"receipt (brief #4; slice-1 QI-5)"
                )
            return self._transition_locked(
                entry_id, "FAILED", actor, reason=reason,
                receipt_ref=failure_receipt,
            )

    # ---- sweeps ----
    def expire_leases_sweep(self, *, now: Optional[datetime] = None) -> list[str]:
        """QI-4: expired leases return to QUEUED with an expiry receipt.

        X03: the released claim voids its handoff (the handoff is bound to
        the claim; a released claim's handoff must never execute)."""
        now = now or _utcnow()
        with self._lock:
            expired = expire_leases(list(self._entries.values()), now=now, ledger=self._ledger)
            if expired:
                for eid in expired:
                    self.get(eid).handoff = None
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
