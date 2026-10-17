"""Native session tracking — tool-call telemetry emitter.

NATIVE-SESSION-TRACKING-001. Implements spec §3:

- §3.1: additive ``EVENT_TYPES`` (``execution.tool_call``,
  ``execution.file_observation``, ``mission.decision`` — governance ruling
  2026-10-17; the vocabulary change itself lives in
  ``governance_telemetry.py``).
- §3.2: single emitter at the ``AdapterBase.execute()`` choke point,
  installed via ``AdapterBase.__init_subclass__`` — one instrumentation
  site, no per-adapter code.
- §3.3: session-event projection for the P1b corpus
  (``source_category="session"``, indexed-at honesty, mission-scoped
  bounded buffer for the G4 volume concern).

Discipline (spec §4 / §6):

- Telemetry is observational: an emitter failure never breaks the tool
  call (fail-open for the call). Stream failures are recorded as FAILED
  receipts, never silently dropped (fail-closed with a receipt).
- Hashes, never blobs: payloads over the P0 §5 MaxBytesPerItem ceiling
  (32 KiB) are hashed, never embedded.
- Mission-scoped from birth: every event carries the canonical envelope;
  projection buffers are per-mission and bounded — never global.
- No upstream hooks, schemas, or imports. No network code. No new store:
  events append to the existing governance JSONL stream.
"""

from __future__ import annotations

import contextvars
import functools
import hashlib
import inspect
import json
import time
import uuid
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Union

from mini_concierge.cli.core import governance_telemetry as gt
from mini_concierge.cli.core import token_ledger as T

# P0 §5 MaxBytesPerItem (32 KiB single-evidence-item ceiling): payloads at
# or under this bound may be inlined; anything larger is hashed only.
PAYLOAD_INLINE_LIMIT_BYTES = 32 * 1024

# G4: per-mission bound on the in-memory projection staging area. The
# durable JSONL stream is the complete record and never drops; only the
# staging buffer is bounded, and every eviction produces a receipt.
DEFAULT_MAX_EVENTS_PER_MISSION = 1000


# ---------------------------------------------------------------------------
# Session context (ambient, mission-scoped)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SessionContext:
    """Ambient correlation context for session telemetry.

    ``mission_id`` is required. ``execution_id``/``trace_id`` are generated
    (labeled as generated in the emitter) when not supplied — the envelope
    requires non-empty values and inventing opaque correlation IDs is the
    documented telemetry convention, not a claim about the mission.
    ``lease_id``/``receipt_id`` default to ``"none"`` following the
    established ``minigit.py`` convention for absent values.
    """

    mission_id: str
    execution_id: Optional[str] = None
    lease_id: str = "none"
    receipt_id: str = "none"
    trace_id: Optional[str] = None
    store_dir: Union[str, Path] = "."
    source: str = T.RUNTIME_REPORTED


_session_context: contextvars.ContextVar[Optional[SessionContext]] = (
    contextvars.ContextVar("miniconcierge_session_context", default=None)
)


def get_session_context() -> Optional[SessionContext]:
    """Return the ambient session context, or None if unbound."""
    return _session_context.get()


class session_context:
    """Bind a :class:`SessionContext` for the enclosed block.

    Usage::

        with session_context(SessionContext(mission_id="M-1", store_dir=tmp)):
            adapter.execute("capability.id", {...})
    """

    def __init__(self, context: SessionContext):
        if not isinstance(context, SessionContext):
            raise ValueError("context must be a SessionContext")
        self._context = context
        self._token = None

    def __enter__(self) -> SessionContext:
        self._token = _session_context.set(self._context)
        return self._context

    def __exit__(self, exc_type, exc, tb) -> bool:
        _session_context.reset(self._token)
        return False


# ---------------------------------------------------------------------------
# Payload handling — hashes, never blobs over threshold
# ---------------------------------------------------------------------------


def _canonical_bytes(payload: Any) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def payload_parts(payload: Any) -> Dict[str, Any]:
    """Split a payload into its hash and (optionally) inline form.

    Always returns the SHA-256 over canonical bytes. The raw payload is
    inlined only at or under ``PAYLOAD_INLINE_LIMIT_BYTES``; anything
    larger is hash-only — never silently truncated, never embedded.
    """
    raw = _canonical_bytes(payload)
    parts: Dict[str, Any] = {
        "payload_sha256": hashlib.sha256(raw).hexdigest(),
        "payload_bytes": len(raw),
    }
    if len(raw) <= PAYLOAD_INLINE_LIMIT_BYTES:
        parts["payload_inline"] = raw.decode("utf-8")
    return parts


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


# ---------------------------------------------------------------------------
# Emission core — fail-open for the call, receipted for the stream
# ---------------------------------------------------------------------------


def _build_event(
    event_type: str,
    metrics: Dict[str, Any],
    ctx: SessionContext,
) -> Dict[str, Any]:
    return gt.new_event(
        mission_id=ctx.mission_id,
        execution_id=ctx.execution_id or _new_id("exec"),
        lease_id=ctx.lease_id,
        receipt_id=ctx.receipt_id,
        trace_id=ctx.trace_id or _new_id("trace"),
        event_type=event_type,
        source=ctx.source,
        metrics=metrics,
    )


def _append_receipted(
    event_type: str,
    metrics: Dict[str, Any],
    ctx: Optional[SessionContext],
) -> Dict[str, Any]:
    """Append one event; always return a receipt, never raise.

    Receipt shapes:
    - RECORDED: ``{"status": "RECORDED", "event_id": ...}``
    - SKIPPED:  ``{"status": "SKIPPED", "reason": "no_session_context"}``
    - FAILED:   ``{"status": "FAILED", "error": ...}``
    """
    if ctx is None or not ctx.mission_id:
        return {"status": "SKIPPED", "reason": "no_session_context"}
    try:
        event = _build_event(event_type, metrics, ctx)
        stored = gt.append_event(ctx.store_dir, event)
        return {"status": "RECORDED", "event_id": stored["event_id"]}
    except Exception as exc:  # fail-closed with a receipt, never silent
        return {"status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}


def _adapter_name(adapter: Any) -> str:
    meta = getattr(adapter, "metadata", None)
    if meta is not None:
        adapter_id = getattr(meta, "adapter_id", None)
        if isinstance(adapter_id, str) and adapter_id:
            return adapter_id
    return type(adapter).__name__


def record_tool_call(
    adapter: Any,
    capability_id: str,
    payload: Any,
    duration_ms: float,
    outcome: str,
    error_type: Optional[str] = None,
    session: Optional[SessionContext] = None,
) -> Dict[str, Any]:
    """Record one ``execution.tool_call`` event. Never raises."""
    parts = payload_parts(payload)
    metrics: Dict[str, Any] = {
        "capability_id": capability_id,
        "adapter": _adapter_name(adapter),
        "duration_ms": duration_ms,
        "outcome": outcome,
        "payload_sha256": parts["payload_sha256"],
        "payload_bytes": parts["payload_bytes"],
    }
    if error_type is not None:
        metrics["error_type"] = error_type
    if "payload_inline" in parts:
        metrics["payload_inline"] = parts["payload_inline"]
    ctx = session if session is not None else _session_context.get()
    return _append_receipted("execution.tool_call", metrics, ctx)


def emit_file_observation(
    path: str,
    *,
    content: Optional[bytes] = None,
    content_sha256: Optional[str] = None,
    byte_range: Optional[tuple] = None,
    session: Optional[SessionContext] = None,
) -> Dict[str, Any]:
    """Record one ``execution.file_observation`` event.

    The content itself is never stored — only its SHA-256. Raises
    ``ValueError`` on malformed input (fail-closed); stream failures
    return a FAILED receipt.
    """
    if not isinstance(path, str) or not path:
        raise ValueError("path must be a non-empty string")
    if content_sha256 is None:
        if content is None:
            raise ValueError("content or content_sha256 is required")
        if not isinstance(content, (bytes, bytearray)):
            raise ValueError("content must be bytes")
        content_sha256 = hashlib.sha256(bytes(content)).hexdigest()
    metrics: Dict[str, Any] = {"path": path, "content_sha256": content_sha256}
    if byte_range is not None:
        start, end = byte_range  # malformed range -> ValueError/TypeError
        metrics["byte_start"] = start
        metrics["byte_end"] = end
    ctx = session if session is not None else _session_context.get()
    return _append_receipted("execution.file_observation", metrics, ctx)


def emit_decision(
    *,
    decision_text: Optional[str] = None,
    decision_sha256: Optional[str] = None,
    authority_event_id: str,
    session: Optional[SessionContext] = None,
) -> Dict[str, Any]:
    """Record one ``mission.decision`` event.

    The decision text itself is never stored — only its SHA-256 plus a
    pointer to the deciding authority event. Raises ``ValueError`` on
    malformed input (fail-closed); stream failures return a FAILED receipt.
    """
    if not isinstance(authority_event_id, str) or not authority_event_id:
        raise ValueError("authority_event_id must be a non-empty string")
    if decision_sha256 is None:
        if decision_text is None:
            raise ValueError("decision_text or decision_sha256 is required")
        if not isinstance(decision_text, str):
            raise ValueError("decision_text must be a string")
        decision_sha256 = hashlib.sha256(decision_text.encode("utf-8")).hexdigest()
    metrics = {
        "decision_sha256": decision_sha256,
        "authority_event_id": authority_event_id,
    }
    ctx = session if session is not None else _session_context.get()
    return _append_receipted("mission.decision", metrics, ctx)


# ---------------------------------------------------------------------------
# The single choke-point wrapper (installed via AdapterBase.__init_subclass__)
# ---------------------------------------------------------------------------


def _emit_wrapped_call(adapter: Any, fn: Any, capability_id: str, payload: Any) -> Any:
    """Run one adapter call with exactly one telemetry emission attempt.

    The adapter's result (or exception) is never altered by telemetry:
    emission failure cannot break the tool call.
    """
    start = time.monotonic()
    outcome = "ok"
    error_type: Optional[str] = None
    try:
        return fn(adapter, capability_id, payload)
    except Exception as exc:
        outcome = "error"
        error_type = type(exc).__name__
        raise
    finally:
        duration_ms = (time.monotonic() - start) * 1000.0
        try:
            receipt = record_tool_call(
                adapter, capability_id, payload, duration_ms, outcome, error_type
            )
        except Exception as exc:  # last-resort guard: telemetry never breaks calls
            receipt = {"status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}
        adapter._last_session_receipt = receipt


def wrap_adapter_execute(fn: Any) -> Any:
    """Wrap a subclass-defined ``execute`` with the session emitter.

    Exactly one wrapper per function (guarded by ``_session_tracked``).
    Only plain functions are wrapped; exotic descriptors are left alone.
    """

    @functools.wraps(fn)
    def execute(self: Any, capability_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return _emit_wrapped_call(self, fn, capability_id, payload)

    execute._session_tracked = True  # type: ignore[attr-defined]
    return execute


def install_execute_wrapper(cls: type) -> None:
    """Install the emitter on a subclass-defined ``execute``, if present.

    Called from ``AdapterBase.__init_subclass__`` — the single
    instrumentation site. No per-adapter code.
    """
    original = cls.__dict__.get("execute")
    if (
        original is not None
        and inspect.isfunction(original)
        and not getattr(original, "_session_tracked", False)
    ):
        cls.execute = wrap_adapter_execute(original)  # type: ignore[method-assign]


# ---------------------------------------------------------------------------
# §3.3 — P1b session-event projection
# ---------------------------------------------------------------------------


def project_session_event(event: Dict[str, Any]) -> Dict[str, Any]:
    """Map a session telemetry event to P1b ``index_document`` kwargs.

    - ``source_category="session"``; ``revision=None`` — session sources
      carry no revision concept (indexed-at honesty; P0 §3 evaluates
      freshness at query time, UNVERIFIED when no window is set).
    - ``repository_id`` is the event's ``mission_id`` — the mission scope
      the projection is bounded by (never global).
    """
    metrics = event.get("metrics", {}) or {}
    mission_id = event["mission_id"]
    event_id = event["event_id"]
    event_type = event["event_type"]
    content = json.dumps(
        {
            "event_id": event_id,
            "event_type": event_type,
            "mission_id": mission_id,
            "timestamp": event.get("timestamp"),
            "metrics": metrics,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return {
        "label": f"session:{event_type}:{mission_id}",
        "repository_id": mission_id,
        "path": f"session/{mission_id}/{event_id}",
        "content": content,
        "revision": None,
        "content_type": "application/json",
        "source_category": "session",
        "facets": ("session", event_type),
    }


class SessionProjectionBuffer:
    """Per-mission bounded staging for the P1b projection (spike G4).

    The durable JSONL stream is the complete record and is never
    truncated by this buffer. When the per-mission bound is reached, the
    oldest staged event is evicted and an overflow receipt is returned —
    no dropped event goes without a receipt (AC-NT-04).
    """

    def __init__(self, max_events_per_mission: int = DEFAULT_MAX_EVENTS_PER_MISSION):
        if not isinstance(max_events_per_mission, int) or max_events_per_mission < 1:
            raise ValueError("max_events_per_mission must be a positive int")
        self._max = max_events_per_mission
        self._queues: Dict[str, Deque[Dict[str, Any]]] = {}

    def append(self, event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Stage one event. Returns an overflow receipt if one was evicted."""
        mission_id = event["mission_id"]
        queue = self._queues.setdefault(mission_id, deque())
        receipt = None
        if len(queue) >= self._max:
            evicted = queue.popleft()
            receipt = {
                "status": "OVERFLOW",
                "mission_id": mission_id,
                "evicted_event_id": evicted["event_id"],
                "max_events_per_mission": self._max,
            }
        queue.append(event)
        return receipt

    def drain(self, mission_id: str) -> List[Dict[str, Any]]:
        """Return projected P1b index kwargs for a mission and clear it."""
        queue = self._queues.pop(mission_id, None)
        return [project_session_event(e) for e in queue] if queue else []

    def pending(self, mission_id: str) -> int:
        """Number of staged (undrained) events for a mission."""
        return len(self._queues.get(mission_id, ()))
