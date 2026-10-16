"""
SENTINEL lightweight chat telemetry stream.

Emits the five-stage stream ``Observe -> Explain -> Govern -> Verify -> Trust``
for an active chat task (``civ chat``). This module is deliberately thin: it
observes and reports. It never governs, never mutates execution state, and
never duplicates the SENTINEL superstructure in
:mod:`mini_concierge.sentinel.engine`.

Reuse (no parallel architecture):
- Telemetry sink: the existing ``telemetry.log_event`` JSONL event log.
- Receipt: the DIGESTCAPSULE sealed by the chat command itself; the TRUST
  stage references its ``capsule_hash`` instead of minting a new receipt.

Safety contract:
- Bounded: details are truncated, payloads are small fixed-shape dicts.
- Non-blocking: sink and display failures are swallowed; ``transition()``
  never raises. Telemetry must never break the chat path.
- Honest: token usage is recorded only when the provider exposes it;
  otherwise it is reported as ``"unknown"``. Nothing is estimated.
"""

from __future__ import annotations

import uuid
from typing import Any, Callable, Dict, List, Optional

STAGES = ("OBSERVE", "EXPLAIN", "GOVERN", "VERIFY", "TRUST")

EVENT_TYPE = "sentinel.chat.transition"

UNKNOWN = "unknown"

MAX_DETAIL_CHARS = 240

# Provider usage shapes we accept verbatim. Anything else -> "unknown".
_USAGE_ALIASES = {
    "prompt_tokens": ("prompt_tokens", "input_tokens"),
    "completion_tokens": ("completion_tokens", "output_tokens"),
    "total_tokens": ("total_tokens",),
}


def _truncate(text: Any, limit: int = MAX_DETAIL_CHARS) -> str:
    s = str(text)
    if len(s) > limit:
        return s[: limit - 3] + "..."
    return s


def _default_sink(event_type: str, payload: Dict[str, Any]) -> None:
    """Emit through the existing telemetry event log (best effort)."""
    from telemetry import log_event  # repo-root package; on pythonpath for pytest/dev

    log_event(event_type, payload)


def extract_usage(provider_response: Any) -> Dict[str, Any]:
    """Normalize a provider response into a token-usage dict.

    Returns ``{"prompt_tokens": int|"unknown", ...}``. Only values the
    provider actually exposed are recorded; anything missing stays
    ``"unknown"``. This function never estimates.
    """
    usage: Dict[str, Any] = {
        "prompt_tokens": UNKNOWN,
        "completion_tokens": UNKNOWN,
        "total_tokens": UNKNOWN,
    }
    if not isinstance(provider_response, dict):
        return usage
    raw = provider_response.get("usage")
    if not isinstance(raw, dict):
        meta = provider_response.get("meta")
        if isinstance(meta, dict):
            raw = meta.get("usage")
    if not isinstance(raw, dict):
        return usage
    for canonical, aliases in _USAGE_ALIASES.items():
        for alias in aliases:
            value = raw.get(alias)
            if isinstance(value, int) and value >= 0 and not isinstance(value, bool):
                usage[canonical] = value
                break
    return usage


class SentinelChatStream:
    """Five-stage SENTINEL telemetry stream for one active chat task."""

    def __init__(
        self,
        run_id: Optional[str] = None,
        token_budget: Optional[int] = None,
        sink: Optional[Callable[[str, Dict[str, Any]], None]] = None,
        display: bool = True,
    ) -> None:
        self.run_id = run_id or f"chat-{uuid.uuid4().hex[:8]}"
        self.token_budget = token_budget
        self._sink = sink if sink is not None else _default_sink
        self._display = display
        self._stage_index = -1
        self._transitions: List[Dict[str, Any]] = []
        self._usage = extract_usage(None)

    # ------------------------------------------------------------------ #
    # public API                                                          #
    # ------------------------------------------------------------------ #
    def record_usage(self, provider_response: Any) -> Dict[str, Any]:
        """Record token usage from a provider response (or "unknown")."""
        self._usage = extract_usage(provider_response)
        return self._usage

    def transition(
        self,
        stage: str,
        detail: Optional[str] = None,
        receipt: Optional[str] = None,
    ) -> bool:
        """Advance the stream to ``stage``.

        Forward-only: only a stage later than the current one is emitted.
        Backward or duplicate transitions are ignored (returns False).
        Never raises: sink/display failures are swallowed so telemetry can
        never break the chat path.
        """
        try:
            name = str(stage).upper()
            if name not in STAGES:
                return False
            idx = STAGES.index(name)
            if idx <= self._stage_index:
                return False
            prev = STAGES[self._stage_index] if self._stage_index >= 0 else None
            event = {
                "run_id": self.run_id,
                "stage": name,
                "prev_stage": prev,
                "detail": _truncate(detail) if detail is not None else "",
                "usage": dict(self._usage),
                "token_budget": self.token_budget if self.token_budget is not None else UNKNOWN,
                "receipt": receipt or "",
            }
            self._emit(event)
            self._stage_index = idx
            self._transitions.append(event)
            self._show(event)
            return True
        except Exception:
            # Non-blocking: telemetry must never break the caller.
            return False

    def usage_line(self) -> str:
        """Human-readable per-message token usage/budget line."""
        total = self._usage.get("total_tokens", UNKNOWN)
        budget = self.token_budget if self.token_budget is not None else UNKNOWN
        if total == UNKNOWN:
            return f"tokens: {UNKNOWN} (provider did not expose usage) · budget: {budget}"
        return f"tokens: {total} · budget: {budget}"

    def summary(self) -> Dict[str, Any]:
        """Machine-readable summary of this stream (for tests/receipts)."""
        return {
            "run_id": self.run_id,
            "stages": [t["stage"] for t in self._transitions],
            "transition_count": len(self._transitions),
            "usage": dict(self._usage),
            "token_budget": self.token_budget if self.token_budget is not None else UNKNOWN,
        }

    # ------------------------------------------------------------------ #
    # internals                                                           #
    # ------------------------------------------------------------------ #
    def _emit(self, event: Dict[str, Any]) -> None:
        try:
            self._sink(EVENT_TYPE, event)
        except Exception:
            pass

    def _show(self, event: Dict[str, Any]) -> None:
        if not self._display:
            return
        try:
            prev = event["prev_stage"]
            arrow = f"{prev} → {event['stage']}" if prev else event["stage"]
            line = f"[SENTINEL] {self.run_id} · {arrow}"
            if event["detail"]:
                line += f" · {event['detail']}"
            try:
                from rich.console import Console

                Console().print(f"[dim]{line}[/dim]")
            except Exception:
                print(line)
        except Exception:
            pass
