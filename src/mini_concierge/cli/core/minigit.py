"""miniGit -- deterministic Git mutation authority for miniConcierge-cli.

miniMuse
   |
   v
miniGit authority   <-- THIS MODULE (explicit op boundary, pre/postconditions)
   |
   v
Git mutation substrate (git CLI as implementation detail, like a syscall layer)
   |
   v
receipt  -->  verification

This is NOT a raw-Git alias renamed as miniGit.  The distinction:

* Explicit operation allowlist: only status / branch / stage / commit /
  tag / integrate / push / inspect / diff / fetch / revert exist.
  Arbitrary git commands cannot pass through.
* Protected branches (``main``): every mutating op refuses when the current
  branch -- or the target ref -- is protected.  No override flag exists.
* No force path: push refuses non-fast-forward instead of forcing.
* Precondition checks before, postcondition checks after every mutation.
* Structured receipts generated from OBSERVED execution state, never from
  the request alone.  Receipt states: OBSERVED / REQUESTED / EXECUTED /
  VERIFIED / BLOCKED / FAILED.
* EXECUTED is emitted per mutating op between substrate success and the
  postcondition check (D7): OBSERVED -> REQUESTED -> EXECUTED -> VERIFIED.
  Every receipt is appended to ``authority.emitted`` and to the optional
  ``on_receipt`` sink, so miniEval can localize substrate failure versus
  postcondition failure.
* ``slice_id`` is carried on every receipt (a constructor label, like
  ``mission_id``).  A ``linkage`` object carries the §22 association
  tuple: fields miniGit can observe are populated; ``queue_entry`` /
  ``authorization`` / ``execution`` / ``artifacts`` are reserved for the
  S5 miniCube wrapper and stay None here -- miniGit never mints
  authority (§1.1).
* ``expected_head``: optional concurrency guard (§53) on every mutating
  op.  A mismatch BLOCKEDs as ``stale_head`` before any substrate call.
* §36 pre-stage secret scan (MS-2): the ``stage`` op scans worktree
  content against a small documented pattern set before ``git add``.
  Detection BLOCKEDs as ``secret_detected``; any scanner failure
  BLOCKEDs as ``scanner_error`` (fail-closed).  Rollback: set
  ``authority.secret_scan_enabled = False``.
* Destructive-op policy registry (D6, MS-2): ``DESTRUCTIVE_OP_POLICY``
  plus ``query_destructive_op_policy()`` record that reset / clean /
  branch-delete / ref-delete / force-push have NO implementations, and
  the §6 rule 6 gate any future addition must pass.  Data only.
* Failure propagation: precondition/execution/postcondition failures raise
  MiniGitError carrying the receipt -- never silent, never simulated.

L1 activity ledger + SENTINEL bridge (MINIGIT-SENTINEL-ACTIVITY-LEDGER-001):
* Every receipt carries ``event_id`` (content-derived sha256 over
  authority+sequence+operation+state+timestamp+result, "MGEVT-" prefixed),
  ``schema_version="minigit-ledger/1"``, ``sequence`` (per-authority
  monotonic, assigned in _emit), ``correlation_id`` / ``trace_id``
  (authority-scoped; retries share the correlation_id with DISTINCT
  event_ids -- retries are visible, never silently deduplicated), and
  ``ledger_persistence`` (OK / FAILED / DISABLED / SKIPPED / PENDING).
* Invocation envelope: every public op emits ``invocation_started``
  (OBSERVED) at entry and ``invocation_completed`` at exit carrying the
  outcome + ``duration_ms``. The op's own receipts are unchanged and
  unwrapped in meaning; a BLOCKED op never shows REQUESTED/EXECUTED.
* Durable ledger: ``MiniGitLedger`` (minigit_ledger.py) -- append-only
  JSONL, O_APPEND + fsync per event, explicit path only. Write failure
  records ``ledger_persistence="FAILED"``; raises MiniGitError only when
  constructed with ``ledger_mandatory=True`` (fail-closed). Tamper
  evidence comes from the SENTINEL chain copy, not the file append.
* SENTINEL bridge: one ``governance_telemetry`` ``mission.execution_finished``
  event per invocation (best-effort; failure recorded, never propagated).
  Reuses ``append_event`` -- no parallel telemetry subsystem.
* Redaction: receipt-bound strings matching SECRET_SCAN_PATTERNS are
  replaced with "<redacted:secret_pattern>"; strings >200 chars are
  truncated. The git substrate still receives the raw arguments --
  redaction is an audit-surface property, not a behavior change.
* Rollback: construct without ``ledger_path``/``sentinel_store`` and the
  authority behaves as before L1 (in-memory + on_receipt only), plus the
  additive receipt fields and the envelope.

The git CLI underneath is an implementation detail, the same way CPython's
``subprocess`` use does not make a program "a shell alias".  What makes
this a genuine authority is the governance boundary above the substrate.
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from mini_concierge.cli.core.minigit_ledger import (
    MiniGitLedger,
    MiniGitLedgerError,
)

AUTHORITY = "miniGit/0.1.0"
PROTECTED_BRANCHES = frozenset({"main"})

# L1 activity-ledger schema version (MINIGIT-SENTINEL-ACTIVITY-LEDGER-001).
LEDGER_SCHEMA_VERSION = "minigit-ledger/1"

# Receipt states -- the only vocabulary a receipt may use.
OBSERVED = "OBSERVED"
REQUESTED = "REQUESTED"
EXECUTED = "EXECUTED"
VERIFIED = "VERIFIED"
BLOCKED = "BLOCKED"
FAILED = "FAILED"


# ----------------------------------------------------------------------
# §36 pre-stage secret scan patterns (MS-2).
# Deterministic, stdlib-only (re), no network, no external services.
# Deliberately small: private-key headers, common token shapes, and a
# generic high-entropy secret assignment. Compiled per scan call (not
# at import) so a corrupted pattern list fails loudly inside the
# scanner -- fail-closed -- instead of at import time.
# ----------------------------------------------------------------------
SECRET_SCAN_PATTERNS: Tuple[Tuple[str, str], ...] = (
    ("private_key_header",
     r"-----BEGIN (?:RSA |DSA |EC |OPENSSH )?PRIVATE KEY-----"),
    ("github_token",
     r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    ("aws_access_key",
     r"\bAKIA[0-9A-Z]{16}\b"),
    ("aws_secret_assignment",
     r"\baws_secret_access_key\s*=\s*['\"][^'\"]{16,}['\"]"),
    ("generic_secret_assignment",
     r"\bsecret\s*=\s*['\"][^'\"]{16,}['\"]"),
)


# ----------------------------------------------------------------------
# Destructive-op policy registry (D6, MS-2).
# DATA ONLY -- these ops have NO implementations anywhere in this
# module, by design (ruled D6, 2026-10-07). The registry records their
# absence plus the gate any future addition must pass.
# Gate text (contract §6 rule 6): a destructive op may only ever be
# added by the Architect's explicit per-op authorization plus S6
# SENTINEL policy -- never a flag on an existing op.
# ----------------------------------------------------------------------
DESTRUCTIVE_OP_GATE = (
    "ABSENT BY DESIGN (D6, ruled 2026-10-07). Any future destructive-op "
    "addition requires the Architect's explicit per-op authorization plus "
    "S6 SENTINEL policy (contract §6 rule 6) -- never a flag on an "
    "existing op."
)

DESTRUCTIVE_OP_POLICY: Dict[str, Dict[str, Any]] = {}
for _op_name, _op_note in (
    ("reset", "No git reset implementation exists in MiniGitAuthority."),
    ("clean", "No git clean implementation exists in MiniGitAuthority."),
    ("branch_delete",
     "No branch-deletion implementation exists in MiniGitAuthority."),
    ("ref_delete",
     "No ref-deletion implementation exists in MiniGitAuthority."),
    ("force_push",
     "No force-push path exists; push refuses non-fast-forward (D6)."),
):
    DESTRUCTIVE_OP_POLICY[_op_name] = {
        "implemented": False,
        "status": "absent_by_design",
        "ruling": "D6 (2026-10-07)",
        "note": _op_note,
        "gate": DESTRUCTIVE_OP_GATE,
    }
del _op_name, _op_note


def query_destructive_op_policy(op: Optional[str] = None) -> Dict[str, Any]:
    """Queryable destructive-op policy registry (D6, MS-2).

    Returns the full registry (``{"ops": {...}, "gate": ...}``), or the
    single-op entry for ``op``. Unknown op -> ``{"op": ..., "known":
    False}``. Data only -- this function cannot perform any mutation.
    """
    if op is None:
        return {"ops": dict(DESTRUCTIVE_OP_POLICY), "gate": DESTRUCTIVE_OP_GATE}
    entry = DESTRUCTIVE_OP_POLICY.get(op)
    if entry is None:
        return {"op": op, "known": False, "gate": DESTRUCTIVE_OP_GATE}
    return {"op": op, "known": True, **entry}


class MiniGitError(RuntimeError):
    """Raised when a miniGit operation is blocked or fails.

    Always carries the receipt describing what was observed, requested,
    and (not) executed -- failure is evidence, never silence.
    """

    def __init__(self, message: str, receipt: Dict[str, Any]):
        super().__init__(message)
        self.receipt = receipt


class _ScannerError(RuntimeError):
    """Internal: the §36 secret scanner itself failed.

    Never surfaces to callers -- ``stage`` converts it to a BLOCKED
    receipt (reason ``scanner_error``). The gate fails closed: a broken
    scanner blocks staging, it never passes content through."""


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ----------------------------------------------------------------------
# L1 redaction (MINIGIT-SENTINEL-ACTIVITY-LEDGER-001).
# Single source of truth stays SECRET_SCAN_PATTERNS; the compiled forms
# below are derived at import (import failure is loud, i.e. fail-closed).
# Any string matching a pattern is replaced wholesale -- the ledger and
# the SENTINEL payload never carry secret material, only the verdict
# that a pattern matched (recorded by the §36 gate itself).
# ----------------------------------------------------------------------
_SANITIZE_RES: Tuple[Tuple[str, "re.Pattern[str]"], ...] = tuple(
    (name, re.compile(pattern)) for name, pattern in SECRET_SCAN_PATTERNS
)

_REDACTED = "<redacted:secret_pattern>"
_TRUNCATED = "<truncated>"
_SANITIZE_MAX_LEN = 200


def _sanitize_value(value: Any) -> Any:
    """Deep-sanitize a receipt-bound value for the audit surface.

    - str matching any SECRET_SCAN_PATTERNS -> "<redacted:secret_pattern>"
    - str longer than 200 chars -> first 200 chars + "<truncated>"
    - containers recursed; everything else passed through unchanged.
    Idempotent: re-sanitizing an already-sanitized value is a no-op.
    Never inspects file content -- it only transforms values the caller
    already placed on the receipt.
    """
    if isinstance(value, str):
        for _name, rx in _SANITIZE_RES:
            if rx.search(value):
                return _REDACTED
        if len(value) > _SANITIZE_MAX_LEN:
            return value[:_SANITIZE_MAX_LEN] + _TRUNCATED
        return value
    if isinstance(value, dict):
        return {k: _sanitize_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(v) for v in value]
    return value


def _canonical_json(obj: Any) -> bytes:
    """Canonical JSON bytes for content-derived IDs (mirrors
    governance_telemetry._canonical semantics)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _traced(op_name: str, arg_names: Tuple[str, ...]):
    """Decorate a public op with the L1 invocation envelope.

    ``arg_names`` names the positional parameters (in order) so the
    envelope can record a sanitized argument summary. The wrapped op's
    return value, exceptions, and own receipts are unchanged; the
    envelope only adds ``invocation_started`` / ``invocation_completed``
    receipts around them.
    """
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(self, *args, **kwargs):
            bound = {name: value for name, value in zip(arg_names, args)}
            bound.update(kwargs)
            with self._invocation(op_name, bound):
                return fn(self, *args, **kwargs)
        return wrapper
    return decorator


class MiniGitAuthority:
    """The miniGit mutation authority, bound to one repository path."""

    def __init__(self, repo_path: str | Path, mission_id: str = "unspecified",
                 slice_id: str = "unspecified",
                 on_receipt: Optional[Callable[[Dict[str, Any]], None]] = None,
                 correlation_id: Optional[str] = None,
                 trace_id: Optional[str] = None,
                 ledger_path: Optional[str | Path] = None,
                 ledger_mandatory: bool = False,
                 sentinel_store: Optional[str | Path] = None):
        self.repo = Path(repo_path).expanduser().resolve()
        self.mission_id = mission_id
        self.slice_id = slice_id
        self.on_receipt = on_receipt
        # L1 activity-ledger identity (MINIGIT-SENTINEL-ACTIVITY-LEDGER-001).
        # correlation_id is authority-scoped: every invocation of this
        # authority shares it; retries are visible as distinct event_ids
        # under the same correlation_id (no silent dedup).
        self.correlation_id = correlation_id or uuid.uuid4().hex
        self.trace_id = trace_id or uuid.uuid4().hex
        # Emission lock: sequence assignment + ledger append + emitted
        # append happen atomically so concurrent invocations never share
        # or skip a sequence number. on_receipt sinks run OUTSIDE the
        # lock (a sink must not call back into the authority).
        self._emit_lock = threading.Lock()
        # Durable activity ledger. Explicit path only -- None means
        # in-memory + on_receipt, exactly as before L1. The authority
        # never picks a ledger location on its own.
        self._ledger = (MiniGitLedger(ledger_path, mandatory=ledger_mandatory)
                        if ledger_path is not None else None)
        # SENTINEL bridge store dir (governance_telemetry layout:
        # <store>/.miniconcierge/governance/events.jsonl). None disables
        # the bridge; telemetry failure never alters an op outcome.
        self._sentinel_store = (Path(sentinel_store).expanduser()
                                if sentinel_store is not None else None)
        # Emission log: every receipt this authority produces, in order.
        # Read-only introspection for miniEval; never consulted for control.
        self.emitted: List[Dict[str, Any]] = []
        # §36 pre-stage secret scan gate (MS-2). Rollback: set False to
        # disable the gate; the stage op then behaves as before MS-2.
        self.secret_scan_enabled: bool = True
        # C0-equivalent binding precondition: the path must be a git repo.
        probe = self._run("rev-parse", "--show-toplevel", _raise=False)
        if probe.returncode != 0:
            bind_receipt = self._receipt(
                "bind", {}, {"path": str(self.repo)}, BLOCKED,
                {"reason": "not_a_git_repository"})
            # The bind receipt is never emitted (no authority exists to
            # emit it) and never ledgered; it still carries identity so
            # the exception carrier is a complete receipt.
            self._ensure_identity(bind_receipt)
            bind_receipt["ledger_persistence"] = "SKIPPED"
            raise MiniGitError(
                f"miniGit bind refused: not a git repository: {self.repo}",
                bind_receipt,
            )
        toplevel = Path(probe.stdout.strip()).resolve()
        if toplevel != self.repo:
            # Normalize to the true toplevel rather than failing: the
            # authority binds to the repository, not to a subdirectory.
            self.repo = toplevel

    # ------------------------------------------------------------------
    # substrate
    # ------------------------------------------------------------------
    def _run(self, *args: str, _raise: bool = True) -> subprocess.CompletedProcess:
        """Invoke the git substrate.  Private: no caller outside this
        class may reach the substrate directly."""
        proc = subprocess.run(
            ["git", "-C", str(self.repo), *args],
            capture_output=True,
            text=True,
            timeout=120,
            env={"PATH": "/usr/bin:/bin:/usr/local/bin",
                 "GIT_TERMINAL_PROMPT": "0"},
        )
        if _raise and proc.returncode != 0:
            receipt = self._receipt("substrate", {}, {"argv": list(args)},
                                    FAILED, {"stderr": proc.stderr.strip()[:400]})
            self._emit(receipt)
            raise MiniGitError(
                f"git substrate failed: git {' '.join(args)}: "
                f"{proc.stderr.strip()[:400]}",
                receipt,
            )
        return proc

    # ------------------------------------------------------------------
    # receipts
    # ------------------------------------------------------------------
    def _derive_event_id(self, receipt: Dict[str, Any]) -> str:
        """Content-derived receipt ID (L1).

        sha256 over canonical JSON of authority + sequence + operation +
        state + timestamp + result -- computed AFTER all those fields are
        assigned, mirroring governance_telemetry.derive_event_id
        semantics. Sequence differs per receipt, so every receipt --
        including retries of the same logical op -- gets a DISTINCT id.
        """
        core = {
            "authority": receipt["authority"],
            "sequence": receipt["sequence"],
            "operation": receipt["operation"],
            "state": receipt["state"],
            "timestamp": receipt["timestamp"],
            "result": receipt["result"],
        }
        digest = hashlib.sha256(_canonical_json(core)).hexdigest()
        return "MGEVT-" + digest[:32]

    def _ensure_identity(self, receipt: Dict[str, Any]) -> Dict[str, Any]:
        """Assign sequence + content-derived event_id if not yet present.

        Idempotent: a receipt that already carries an event_id is left
        untouched (lets the invocation envelope pre-reserve identity for
        the SENTINEL receipt_id reference).
        """
        if receipt.get("event_id") is not None:
            return receipt
        receipt["sequence"] = len(self.emitted) + 1
        receipt["event_id"] = self._derive_event_id(receipt)
        return receipt

    def _emit(self, receipt: Dict[str, Any]) -> Dict[str, Any]:
        """Append a receipt to the emission log and the optional sink.

        L1: assigns sequence + content-derived event_id, then persists
        to the activity ledger (if configured) BEFORE the receipt is
        visible in ``emitted`` or to the sink, so a ledger failure can
        never be misrepresented as a successful audit record.

        Returns the receipt, so ``raise MiniGitError(msg,
        self._emit(receipt))`` stays a one-liner.  A raising ``on_receipt``
        sink propagates -- sinks must not raise.
        """
        with self._emit_lock:
            self._emit_locked(receipt)
        if self.on_receipt is not None:
            self.on_receipt(receipt)
        return receipt

    def _emit_locked(self, receipt: Dict[str, Any]) -> Dict[str, Any]:
        """_emit body; assumes ``self._emit_lock`` is held."""
        self._ensure_identity(receipt)
        if self._ledger is not None:
            try:
                # The persisted copy truthfully reports its own
                # persistence: a complete line in the file always says
                # OK (a torn line is skipped by the read discipline).
                # The in-memory receipt is updated only after success.
                persisted = dict(receipt)
                persisted["ledger_persistence"] = "OK"
                self._ledger.append(persisted)
                receipt["ledger_persistence"] = "OK"
            except Exception:
                # Fail-closed ONLY when the ledger was declared
                # mandatory; otherwise the op proceeds and the receipt
                # honestly records the persistence failure.
                receipt["ledger_persistence"] = "FAILED"
                if self._ledger.mandatory:
                    raise MiniGitError(
                        "miniGit ledger write failed "
                        "(fail-closed: ledger_mandatory)",
                        receipt,
                    )
        else:
            receipt["ledger_persistence"] = "DISABLED"
        self.emitted.append(receipt)
        return receipt

    def _linkage(self, state: str, result: Dict[str, Any]) -> Dict[str, Any]:
        """§22 association tuple.  Fields miniGit can observe are
        populated; ``queue_entry`` / ``authorization`` / ``execution`` /
        ``artifacts`` are reserved for the S5 miniCube wrapper (contract
        §4) and stay None/empty here -- miniGit never mints authority
        (§1.1), so their absence is by design, not by omission."""
        commits: List[str] = []
        for key in ("commit_sha", "new_head"):
            sha = result.get(key)
            if sha and sha not in commits:
                commits.append(sha)
        return {
            "mission": self.mission_id,
            "slice": self.slice_id,
            "queue_entry": None,
            "authorization": None,
            "execution": None,
            "workspace": {"repository": str(self.repo)},
            "repository": str(self.repo),
            "commits": commits,
            "artifacts": [],
            "verification": {
                "self_attested": True,
                "disposition": state,
                "note": "postcondition check only; independent verification "
                        "is miniEval's job",
            },
            "receipt": "self",
        }

    def _receipt(self, operation: str, pre_state: Dict[str, Any],
                 requested: Dict[str, Any], state: str,
                 result: Dict[str, Any],
                 post_state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        # L1: linkage is computed from the RAW result (commit SHAs are
        # unaffected by sanitization, but the ordering makes the intent
        # explicit); the stored copies are sanitized for the audit
        # surface. sequence/event_id are assigned in _emit (shared
        # ordering for envelope + stage receipts); ledger_persistence is
        # resolved there too.
        return {
            "mission_id": self.mission_id,
            "slice_id": self.slice_id,
            "correlation_id": self.correlation_id,
            "trace_id": self.trace_id,
            "operation": operation,
            "repository": str(self.repo),
            "authority": AUTHORITY,
            "schema_version": LEDGER_SCHEMA_VERSION,
            "timestamp": _utcnow(),
            "sequence": None,
            "event_id": None,
            "state": state,
            "pre_state": _sanitize_value(pre_state),
            "requested_mutation": _sanitize_value(requested),
            "post_state": _sanitize_value(post_state or {}),
            "result": _sanitize_value(result),
            "ledger_persistence": "PENDING",
            "linkage": self._linkage(state, result),
        }

    def _fail(self, operation: str, pre_state: Dict[str, Any],
              requested: Dict[str, Any], reason: str,
              detail: Optional[Dict[str, Any]] = None) -> MiniGitError:
        receipt = self._receipt(
            operation, pre_state, requested, BLOCKED,
            {"reason": reason, **(detail or {})})
        self._emit(receipt)
        return MiniGitError(f"miniGit {operation} BLOCKED: {reason}", receipt)

    # ------------------------------------------------------------------
    # L1 invocation envelope + SENTINEL bridge
    # (MINIGIT-SENTINEL-ACTIVITY-LEDGER-001)
    # ------------------------------------------------------------------
    @contextmanager
    def _invocation(self, op: str,
                    args: Dict[str, Any]) -> Iterator[None]:
        """Wrap one public op invocation.

        Emits ``invocation_started`` (OBSERVED) at entry and
        ``invocation_completed`` at exit carrying the outcome +
        ``duration_ms``. The op's own receipts (REQUESTED -> EXECUTED ->
        VERIFIED, or BLOCKED / FAILED) are emitted unchanged in between;
        no lifecycle stage is fabricated -- a BLOCKED op never shows
        REQUESTED/EXECUTED. On exit the SENTINEL bridge fires once per
        invocation (best-effort; its failure is recorded, never
        propagated).
        """
        start = time.perf_counter()
        sargs = _sanitize_value(dict(args))
        started = self._receipt(
            "invocation_started", {}, {"op": op, "args": sargs}, OBSERVED,
            {"invocation": "started", "correlation_id": self.correlation_id})
        self._emit(started)
        mark = len(self.emitted)
        failed_unexpectedly = False
        try:
            yield
        except MiniGitError:
            # The op already emitted its terminal BLOCKED/FAILED receipt
            # before raising; the outcome is read from it below.
            raise
        except Exception:
            failed_unexpectedly = True
            raise
        finally:
            duration_ms = int((time.perf_counter() - start) * 1000)
            inner = self.emitted[mark:]
            if failed_unexpectedly:
                terminal = FAILED
            elif inner:
                terminal = inner[-1]["state"]
            else:
                terminal = VERIFIED  # unreachable: every op emits
            completed = self._receipt(
                "invocation_completed", {}, {"op": op}, terminal,
                {"invocation": "completed",
                 "outcome": terminal,
                 "duration_ms": duration_ms,
                 "correlation_id": self.correlation_id})
            # The whole completion sequence -- identity reservation (so
            # the SENTINEL event can reference this receipt's event_id),
            # SENTINEL emission, ledger persistence, emission -- happens
            # atomically under the emit lock.
            with self._emit_lock:
                self._ensure_identity(completed)
                completed["result"]["sentinel_persistence"] = (
                    self._sentinel_emit(op, completed, terminal,
                                        duration_ms, started, sargs))
                self._emit_locked(completed)
            if self.on_receipt is not None:
                self.on_receipt(completed)

    def _sentinel_emit(self, op: str, completed_receipt: Dict[str, Any],
                       terminal_state: str, duration_ms: int,
                       started_receipt: Dict[str, Any],
                       sanitized_args: Dict[str, Any]) -> str:
        """Bridge one invocation to SENTINEL governance telemetry.

        One ``mission.execution_finished`` event per invocation, reusing
        ``governance_telemetry.append_event`` -- no parallel subsystem.
        All six required correlation fields are supplied:
        mission_id (authority), execution_id (authority correlation_id),
        lease_id ("none" -- miniGit has no lease concept; §1.1 never
        mints authority), receipt_id (invocation_completed event_id),
        trace_id (authority), event_id (content-derived by new_event).

        Best-effort by mission invariant: a telemetry failure is
        recorded as "FAILED" and NEVER alters the operation outcome.
        Returns "OK" / "FAILED" / "DISABLED".
        """
        if self._sentinel_store is None:
            return "DISABLED"
        try:
            from mini_concierge.cli.core import governance_telemetry as gt
            from mini_concierge.cli.core.token_ledger import (
                RUNTIME_REPORTED,
            )
            terminal_map = {
                VERIFIED: "SUCCEEDED",
                OBSERVED: "SUCCEEDED",
                BLOCKED: "DENIED",
                FAILED: "FAILED",
            }
            event = gt.new_event(
                mission_id=self.mission_id,
                execution_id=self.correlation_id,
                lease_id="none",
                receipt_id=completed_receipt["event_id"],
                trace_id=self.trace_id,
                event_type="mission.execution_finished",
                source=RUNTIME_REPORTED,
                metrics={
                    "operation": op,
                    "terminal_state": terminal_map.get(
                        terminal_state, "FAILED"),
                    "duration_ms": duration_ms,
                    "ledger_persistence": completed_receipt.get(
                        "ledger_persistence", "UNKNOWN"),
                    "invocation_event_id": started_receipt["event_id"],
                    "authority": AUTHORITY,
                    "args_summary": sanitized_args,
                },
            )
            gt.append_event(self._sentinel_store, event)
            return "OK"
        except Exception:
            return "FAILED"

    def _check_expected_head(self, pre_state: Dict[str, Any], operation: str,
                             requested: Dict[str, Any],
                             expected_head: Optional[str]) -> None:
        """Concurrency guard (§53): refuse before any substrate call when
        the observed HEAD no longer matches the caller's expectation."""
        if expected_head is not None and expected_head != pre_state["HEAD"]:
            raise self._fail(operation, pre_state, requested, "stale_head",
                             {"expected": expected_head,
                              "observed": pre_state["HEAD"]})

    # ------------------------------------------------------------------
    # secret scanning (§36 pre-stage gate, MS-2)
    # ------------------------------------------------------------------
    def _scan_text(self, text: str) -> List[Dict[str, Any]]:
        """Scan one text blob against SECRET_SCAN_PATTERNS.

        Returns [{pattern, lines, truncated}]. Patterns compile per call
        so a corrupted pattern list raises re.error HERE -- fail-closed
        at the scanner, never silently skipped.
        """
        hits: List[Dict[str, Any]] = []
        for name, pattern in SECRET_SCAN_PATTERNS:
            rx = re.compile(pattern)
            lines = [i + 1 for i, line in enumerate(text.splitlines())
                     if rx.search(line)]
            if lines:
                hits.append({"pattern": name,
                             "lines": lines[:5],
                             "truncated": len(lines) > 5})
        return hits

    def _scan_file(self, full: Path) -> List[Dict[str, Any]]:
        """Scan one worktree file. Binary files (NUL in first 8 KiB) are
        a deterministic skip, not an error. Strict UTF-8 decode: undecodable
        bytes are a scanner failure (fail-closed), not a pass."""
        data = full.read_bytes()
        if b"\x00" in data[:8192]:
            return []
        text = data.decode("utf-8", errors="strict")
        return self._scan_text(text)

    def secret_scan(self, paths: List[str]) -> Dict[str, List[Dict[str, Any]]]:
        """Gate helper: scan worktree content of ``paths``.

        Returns {relpath: [hits]}. Directories are walked (files only,
        symlinks never followed). Paths with no on-disk content (e.g.
        staged deletions) contribute nothing. Raises _ScannerError on
        ANY scanner failure -- the caller must convert that to a
        BLOCKED receipt, never a pass-through.
        """
        findings: Dict[str, List[Dict[str, Any]]] = {}
        try:
            for p in paths:
                full = self.repo / p
                if full.is_symlink():
                    continue
                targets: List[Path] = []
                if full.is_dir():
                    targets = sorted(
                        f for f in full.rglob("*")
                        if f.is_file() and not f.is_symlink())
                elif full.is_file():
                    targets = [full]
                else:
                    continue
                for target in targets:
                    try:
                        hits = self._scan_file(target)
                    except Exception as exc:
                        raise _ScannerError(
                            f"scan failed for "
                            f"{target.relative_to(self.repo)}: {exc}") from exc
                    if hits:
                        findings[str(target.relative_to(self.repo))] = hits
        except _ScannerError:
            raise
        except Exception as exc:  # never let the gate itself pass through
            raise _ScannerError(f"scan failed: {exc}") from exc
        return findings

    # ------------------------------------------------------------------
    # observed state helpers (read-only)
    # ------------------------------------------------------------------
    def _head(self) -> str:
        return self._run("rev-parse", "HEAD").stdout.strip()

    def _branch(self) -> str:
        out = self._run("branch", "--show-current").stdout.strip()
        return out or "(detached)"

    def _porcelain(self) -> List[str]:
        out = self._run("status", "--porcelain").stdout.strip()
        return out.splitlines() if out else []

    def _index_locked(self) -> bool:
        return (self.repo / ".git" / "index.lock").exists()

    def _snapshot(self) -> Dict[str, Any]:
        return {
            "HEAD": self._head(),
            "branch": self._branch(),
            "worktree": self._porcelain(),
            "index_locked": self._index_locked(),
        }

    # ------------------------------------------------------------------
    # op: status (read-only)
    # ------------------------------------------------------------------
    @_traced("status", ())
    def status(self) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        snap = self._snapshot()
        result = {"clean": not snap["worktree"], **snap}
        receipt = self._receipt("status", snap, {}, OBSERVED, result, snap)
        self._emit(receipt)
        return result, receipt

    # ------------------------------------------------------------------
    # op: branch (list | create)
    # ------------------------------------------------------------------
    @_traced("branch", ("name", "create", "expected_head"))
    def branch(self, name: Optional[str] = None,
               create: bool = False,
               expected_head: Optional[str] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        pre = self._snapshot()
        if not create:
            proc = self._run("branch", "--format=%(refname:short)|%(objectname:short)")
            branches = [l for l in proc.stdout.strip().splitlines() if l]
            result = {"branches": branches, "current": pre["branch"]}
            receipt = self._receipt("branch", pre, {"list": True},
                                    OBSERVED, result, pre)
            self._emit(receipt)
            return result, receipt
        # create path -- mutating
        requested = {"create": name or True, "expected_head": expected_head}
        self._check_expected_head(pre, "branch", requested, expected_head)
        if not name:
            raise self._fail("branch", pre, {"create": True},
                             "branch name required for create")
        if name in PROTECTED_BRANCHES:
            raise self._fail("branch", pre, {"create": name},
                             f"refusing to create protected branch '{name}'")
        exists = self._run("show-ref", "--verify", f"refs/heads/{name}",
                           _raise=False)
        if exists.returncode == 0:
            raise self._fail("branch", pre, {"create": name},
                             f"branch '{name}' already exists")
        self._emit(self._receipt("branch", pre, requested, REQUESTED,
                                 {"preconditions": "passed"}))
        self._run("branch", name)
        self._emit(self._receipt("branch", pre, requested, EXECUTED,
                                 {"substrate": "branch created"},
                                 self._snapshot()))
        post = self._snapshot()
        if post["HEAD"] != pre["HEAD"]:
            raise MiniGitError(
                "branch create moved HEAD unexpectedly",
                self._emit(self._receipt("branch", pre, {"create": name},
                                         FAILED, {"post": post}, post)))
        result = {"created": name, "at": post["HEAD"]}
        receipt = self._receipt("branch", pre, {"create": name},
                                VERIFIED, result, post)
        self._emit(receipt)
        return result, receipt

    # ------------------------------------------------------------------
    # op: stage
    # ------------------------------------------------------------------
    @_traced("stage", ("paths", "expected_head"))
    def stage(self, paths: List[str],
              expected_head: Optional[str] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        pre = self._snapshot()
        requested = {"paths": paths, "expected_head": expected_head}
        if not paths:
            raise self._fail("stage", pre, requested, "no paths given")
        if pre["index_locked"]:
            raise self._fail("stage", pre, requested, "index.lock present")
        self._check_expected_head(pre, "stage", requested, expected_head)
        missing = [p for p in paths
                   if not (self.repo / p).exists() and not self._tracked(p)]
        if missing:
            raise self._fail("stage", pre, requested,
                             f"paths do not exist and are not tracked: {missing}")
        if self.secret_scan_enabled:
            # §36 pre-stage gate (MS-2): last precondition before any
            # substrate call. Detection -> BLOCKED "secret_detected";
            # scanner failure -> BLOCKED "scanner_error" (fail-closed).
            try:
                findings = self.secret_scan(paths)
            except _ScannerError as exc:
                raise self._fail("stage", pre, requested, "scanner_error",
                                 {"error": str(exc)[:200]})
            if findings:
                raise self._fail("stage", pre, requested, "secret_detected",
                                 {"findings": findings})
        self._emit(self._receipt("stage", pre, requested, REQUESTED,
                                 {"preconditions": "passed"}))
        self._run("add", "--", *paths)
        self._emit(self._receipt("stage", pre, requested, EXECUTED,
                                 {"substrate": "paths added to index"},
                                 self._snapshot()))
        staged = self._run("diff", "--cached", "--name-only").stdout.strip().splitlines()
        post = self._snapshot()
        absent = [p for p in paths if p not in staged and not p.endswith("/")]
        if absent:
            raise MiniGitError(
                f"stage postcondition failed for: {absent}",
                self._emit(self._receipt("stage", pre, requested, FAILED,
                                         {"staged": staged}, post)))
        result = {"staged": staged}
        receipt = self._receipt("stage", pre, requested, VERIFIED, result, post)
        self._emit(receipt)
        return result, receipt

    def _tracked(self, path: str) -> bool:
        proc = self._run("ls-files", "--", path, _raise=False)
        return bool(proc.stdout.strip())

    # ------------------------------------------------------------------
    # op: commit
    # ------------------------------------------------------------------
    @_traced("commit", ("message", "expected_head"))
    def commit(self, message: str,
               expected_head: Optional[str] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        pre = self._snapshot()
        requested = {"message": message, "expected_head": expected_head}
        if pre["branch"] in PROTECTED_BRANCHES:
            raise self._fail("commit", pre, requested,
                             f"refusing to commit on protected branch "
                             f"'{pre['branch']}'")
        if pre["index_locked"]:
            raise self._fail("commit", pre, requested, "index.lock present")
        if not message or not message.strip():
            raise self._fail("commit", pre, requested, "empty commit message")
        staged = self._run("diff", "--cached", "--name-only").stdout.strip()
        if not staged:
            raise self._fail("commit", pre, requested,
                             "nothing staged -- refusing empty commit")
        self._check_expected_head(pre, "commit", requested, expected_head)
        old_head = pre["HEAD"]
        self._emit(self._receipt("commit", pre, requested, REQUESTED,
                                 {"preconditions": "passed"}))
        self._run("commit", "-m", message.strip())
        self._emit(self._receipt("commit", pre, requested, EXECUTED,
                                 {"substrate": "commit created"},
                                 self._snapshot()))
        new_head = self._head()
        post = self._snapshot()
        if new_head == old_head:
            raise MiniGitError(
                "commit postcondition failed: HEAD unchanged",
                self._emit(self._receipt("commit", pre, requested, FAILED,
                                         {"head": new_head}, post)))
        result = {"commit_sha": new_head, "parent_sha": old_head,
                  "message": message.strip()}
        receipt = self._receipt("commit", pre, requested, VERIFIED, result, post)
        self._emit(receipt)
        return result, receipt

    # ------------------------------------------------------------------
    # op: tag (version/tag)
    # ------------------------------------------------------------------
    @_traced("tag", ("name", "message", "target", "expected_head"))
    def tag(self, name: str, message: Optional[str] = None,
            target: str = "HEAD",
            expected_head: Optional[str] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        pre = self._snapshot()
        requested = {"name": name, "message": message, "target": target,
                     "expected_head": expected_head}
        if not name or not name.strip():
            raise self._fail("tag", pre, requested, "empty tag name")
        self._check_expected_head(pre, "tag", requested, expected_head)
        exists = self._run("show-ref", "--verify", f"refs/tags/{name}",
                           _raise=False)
        if exists.returncode == 0:
            raise self._fail("tag", pre, requested,
                             f"tag '{name}' already exists -- refusing to move it")
        target_sha = self._run("rev-parse", target).stdout.strip()
        self._emit(self._receipt("tag", pre, requested, REQUESTED,
                                 {"preconditions": "passed"}))
        if message:
            self._run("tag", "-a", name, "-m", message, target)
        else:
            self._run("tag", name, target)
        self._emit(self._receipt("tag", pre, requested, EXECUTED,
                                 {"substrate": "tag created"},
                                 self._snapshot()))
        post = self._snapshot()
        got = self._run("rev-list", "-n", "1", name).stdout.strip()
        if got != target_sha:
            raise MiniGitError(
                "tag postcondition failed",
                self._emit(self._receipt("tag", pre, requested, FAILED,
                                         {"got": got}, post)))
        result = {"tag": name, "target_sha": target_sha}
        receipt = self._receipt("tag", pre, requested, VERIFIED, result, post)
        self._emit(receipt)
        return result, receipt

    # ------------------------------------------------------------------
    # op: integrate (merge source branch into current)
    # ------------------------------------------------------------------
    @_traced("integrate", ("source", "strategy", "expected_head"))
    def integrate(self, source: str,
                  strategy: str = "no-ff",
                  expected_head: Optional[str] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        pre = self._snapshot()
        requested = {"source": source, "strategy": strategy,
                     "expected_head": expected_head}
        if pre["branch"] in PROTECTED_BRANCHES:
            raise self._fail("integrate", pre, requested,
                             f"refusing to integrate into protected branch "
                             f"'{pre['branch']}'")
        if pre["worktree"]:
            raise self._fail("integrate", pre, requested,
                             "worktree not clean -- refusing merge")
        if strategy not in ("no-ff", "ff-only"):
            raise self._fail("integrate", pre, requested,
                             f"unknown strategy '{strategy}'")
        src = self._run("show-ref", "--verify", f"refs/heads/{source}",
                        _raise=False)
        if src.returncode != 0:
            raise self._fail("integrate", pre, requested,
                             f"source branch '{source}' does not exist")
        self._check_expected_head(pre, "integrate", requested, expected_head)
        source_sha = self._run("rev-parse", source).stdout.strip()
        old_head = pre["HEAD"]
        if strategy == "ff-only":
            ff_check = self._run("merge-base", "--is-ancestor", "HEAD",
                                 source, _raise=False)
            if ff_check.returncode != 0:
                raise self._fail("integrate", pre, requested,
                                 "not fast-forwardable under ff-only strategy")
        self._emit(self._receipt("integrate", pre, requested, REQUESTED,
                                 {"preconditions": "passed"}))
        if strategy == "ff-only":
            self._run("merge", "--ff-only", source)
        else:
            self._run("merge", "--no-ff", "-m",
                      f"integrate: merge {source} into {pre['branch']}", source)
        self._emit(self._receipt("integrate", pre, requested, EXECUTED,
                                 {"substrate": "merge completed"},
                                 self._snapshot()))
        post = self._snapshot()
        is_ancestor = self._run("merge-base", "--is-ancestor", source_sha,
                                "HEAD", _raise=False).returncode == 0
        if not is_ancestor:
            raise MiniGitError(
                "integrate postcondition failed: source not ancestor of HEAD",
                self._emit(self._receipt("integrate", pre, requested, FAILED,
                                         {"head": post["HEAD"]}, post)))
        result = {"merged": source, "source_sha": source_sha,
                  "old_head": old_head, "new_head": post["HEAD"],
                  "fast_forward": old_head != post["HEAD"] and strategy == "ff-only"}
        receipt = self._receipt("integrate", pre, requested, VERIFIED,
                                result, post)
        self._emit(receipt)
        return result, receipt

    # ------------------------------------------------------------------
    # op: push
    # ------------------------------------------------------------------
    @_traced("push", ("remote", "ref", "expected_head"))
    def push(self, remote: str = "origin",
             ref: Optional[str] = None,
             expected_head: Optional[str] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        pre = self._snapshot()
        branch = pre["branch"]
        ref = ref or branch
        requested = {"remote": remote, "ref": ref,
                     "expected_head": expected_head}
        if ref in PROTECTED_BRANCHES or branch in PROTECTED_BRANCHES:
            raise self._fail("push", pre, requested,
                             f"refusing to push protected ref '{ref}'")
        if ref == "(detached)":
            raise self._fail("push", pre, requested, "detached HEAD")
        self._check_expected_head(pre, "push", requested, expected_head)
        local_sha = self._run("rev-parse", ref).stdout.strip()
        # Non-fast-forward guard: the remote ref must be an ancestor of
        # (or equal to) the local sha, or not exist yet.  There is no
        # --force path in this authority, ever.
        ls = self._run("ls-remote", remote, f"refs/heads/{ref}", _raise=False)
        remote_sha = ls.stdout.strip().split()[0] if ls.stdout.strip() else None
        if remote_sha:
            ff = self._run("merge-base", "--is-ancestor", remote_sha,
                           local_sha, _raise=False).returncode == 0
            if not ff and remote_sha != local_sha:
                raise self._fail("push", pre, requested,
                                 "remote has diverged -- refusing non-fast-forward "
                                 "push (no force path exists)")
        self._emit(self._receipt("push", pre, requested, REQUESTED,
                                 {"preconditions": "passed"}))
        self._run("push", remote, f"{ref}:refs/heads/{ref}")
        self._emit(self._receipt("push", pre, requested, EXECUTED,
                                 {"substrate": "push completed"},
                                 self._snapshot()))
        post_remote = self._run("ls-remote", remote,
                                f"refs/heads/{ref}").stdout.strip().split()[0]
        post = self._snapshot()
        if post_remote != local_sha:
            raise MiniGitError(
                "push postcondition failed: remote ref != local sha",
                self._emit(self._receipt("push", pre, requested, FAILED,
                                         {"remote_sha": post_remote}, post)))
        result = {"remote": remote, "ref": ref, "sha": local_sha,
                  "remote_was": remote_sha}
        receipt = self._receipt("push", pre, requested, VERIFIED, result, post)
        self._emit(receipt)
        return result, receipt

    # ------------------------------------------------------------------
    # op: inspect (read-only)
    # ------------------------------------------------------------------
    @_traced("inspect", ())
    def inspect(self) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Read-only repository discovery: remotes, upstream tracking,
        active (non-sample) hooks (§38 -- surfaced, never executed),
        merge/rebase state.  Never mutates."""
        pre = self._snapshot()
        remotes: Dict[str, List[str]] = {}
        for line in self._run("remote", "-v").stdout.strip().splitlines():
            parts = line.split()
            if len(parts) >= 2:
                remotes.setdefault(parts[0], [])
                if parts[1] not in remotes[parts[0]]:
                    remotes[parts[0]].append(parts[1])
        up = self._run("rev-parse", "--abbrev-ref", "--symbolic-full-name",
                       "@{u}", _raise=False)
        upstream = up.stdout.strip() if up.returncode == 0 else None
        hooks_dir = self.repo / ".git" / "hooks"
        hooks = sorted(
            p.name for p in hooks_dir.iterdir()
            if p.is_file() and not p.name.endswith(".sample")
        ) if hooks_dir.is_dir() else []
        gitdir = self.repo / ".git"
        result = {
            **pre,
            "remotes": remotes,
            "upstream": upstream,
            "hooks_present": hooks,
            "merge_in_progress": (gitdir / "MERGE_HEAD").exists(),
            "rebase_in_progress": (gitdir / "rebase-merge").is_dir()
                                  or (gitdir / "rebase-apply").is_dir(),
        }
        receipt = self._receipt("inspect", pre, {}, OBSERVED, result, pre)
        self._emit(receipt)
        return result, receipt

    # ------------------------------------------------------------------
    # op: diff (read-only)
    # ------------------------------------------------------------------
    @_traced("diff", ("rev_range", "staged", "stat"))
    def diff(self, rev_range: Optional[str] = None,
             staged: bool = False,
             stat: bool = False) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Read-only diff: worktree (default), staged (``staged=True``),
        or a revision range (``rev_range="A..B"``).  Never mutates."""
        pre = self._snapshot()
        requested = {"rev_range": rev_range, "staged": staged, "stat": stat}
        if staged and rev_range:
            raise self._fail("diff", pre, requested,
                             "staged and rev_range are mutually exclusive")
        if rev_range:
            for side in rev_range.replace("...", "..").split(".."):
                if not side:
                    continue
                chk = self._run("rev-parse", "--verify", side, _raise=False)
                if chk.returncode != 0:
                    raise self._fail("diff", pre, requested,
                                     f"rev '{side}' does not resolve")
        args = ["diff"]
        if stat:
            args.append("--stat")
        if staged:
            args.append("--cached")
        elif rev_range:
            args.append(rev_range)
        out = self._run(*args).stdout
        result = {"diff": out}
        receipt = self._receipt("diff", pre, requested, OBSERVED, result, pre)
        self._emit(receipt)
        return result, receipt

    # ------------------------------------------------------------------
    # op: fetch (network read)
    # ------------------------------------------------------------------
    @_traced("fetch", ("remote", "refspecs"))
    def fetch(self, remote: str = "origin",
              refspecs: Optional[List[str]] = None,
              ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Fetch from a known remote.  NETWORK_READ: both the remote
        resolution and the fetch itself touch the network and must be
        visible to SENTINEL policy (S6).  Updates remote-tracking refs
        only -- never mutates local branches or the worktree."""
        pre = self._snapshot()
        requested = {"remote": remote, "refspecs": refspecs or []}
        known = self._run("remote").stdout.strip().splitlines()
        if remote not in known:
            raise self._fail("fetch", pre, requested,
                             f"unknown remote '{remote}'")
        self._emit(self._receipt("fetch", pre, requested, REQUESTED,
                                 {"preconditions": "passed"}))
        self._run("fetch", remote, *(refspecs or []))
        self._emit(self._receipt("fetch", pre, requested, EXECUTED,
                                 {"substrate": "fetch completed"},
                                 self._snapshot()))
        post = self._snapshot()
        result = {"remote": remote, "refspecs": refspecs or []}
        receipt = self._receipt("fetch", pre, requested, VERIFIED, result, post)
        self._emit(receipt)
        return result, receipt

    # ------------------------------------------------------------------
    # op: revert (forward-only safe mutation)
    # ------------------------------------------------------------------
    @_traced("revert", ("target", "message", "expected_head"))
    def revert(self, target: str, message: Optional[str] = None,
               expected_head: Optional[str] = None,
               ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Revert a commit by applying its inverse as a NEW commit.
        Forward-only: history is never rewritten (no amend, no reset).
        Merge commits are refused (``revert -m`` is out of scope)."""
        pre = self._snapshot()
        requested = {"target": target, "message": message,
                     "expected_head": expected_head}
        if pre["branch"] in PROTECTED_BRANCHES:
            raise self._fail("revert", pre, requested,
                             f"refusing to revert on protected branch "
                             f"'{pre['branch']}'")
        if pre["worktree"]:
            raise self._fail("revert", pre, requested,
                             "worktree not clean -- refusing revert")
        self._check_expected_head(pre, "revert", requested, expected_head)
        tgt = self._run("rev-parse", "--verify", f"{target}^{{commit}}",
                        _raise=False)
        if tgt.returncode != 0:
            raise self._fail("revert", pre, requested,
                             f"target '{target}' does not resolve to a commit")
        target_sha = tgt.stdout.strip()
        anc = self._run("merge-base", "--is-ancestor", target_sha, "HEAD",
                        _raise=False)
        if anc.returncode != 0:
            raise self._fail("revert", pre, requested,
                             "target is not an ancestor of HEAD")
        parents = self._run("rev-list", "--parents", "-n", "1",
                            target_sha).stdout.strip().split()
        if len(parents) > 2:
            raise self._fail("revert", pre, requested,
                             "merge-commit revert not supported")
        if not message or not message.strip():
            message = f"revert: revert {target_sha[:12]}"
        else:
            message = message.strip()
        old_head = pre["HEAD"]
        self._emit(self._receipt("revert", pre, requested, REQUESTED,
                                 {"preconditions": "passed"}))
        self._run("revert", "--no-commit", target_sha)
        self._run("commit", "-m", message)
        self._emit(self._receipt("revert", pre, requested, EXECUTED,
                                 {"substrate": "revert applied and committed"},
                                 self._snapshot()))
        post = self._snapshot()
        new_head = post["HEAD"]
        if new_head == old_head:
            raise MiniGitError(
                "revert postcondition failed: HEAD unchanged",
                self._emit(self._receipt("revert", pre, requested, FAILED,
                                         {"head": new_head}, post)))
        parent = self._run("rev-parse", f"{new_head}^").stdout.strip()
        if parent != old_head:
            raise MiniGitError(
                "revert postcondition failed: new commit is not a child "
                "of old HEAD",
                self._emit(self._receipt("revert", pre, requested, FAILED,
                                         {"parent": parent}, post)))
        result = {"reverted": target_sha, "commit_sha": new_head,
                  "parent_sha": old_head, "message": message}
        receipt = self._receipt("revert", pre, requested, VERIFIED, result, post)
        self._emit(receipt)
        return result, receipt


def save_receipt(receipt: Dict[str, Any], path: str | Path) -> Path:
    """Persist a receipt as JSON.  The caller chooses the destination;
    the authority never picks a receipt location on its own."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(receipt, indent=2) + "\n")
    return p
