"""Deterministic, non-authorizing clarification kernel for miniMuse.

Resolution rule: ``resolved`` means answered AND ambiguity cleared. An answer
whose option value is ``DEFER`` is recorded -- the request_id/option_id binding
is still enforced and the recorded answer is immutable -- but the returned
Resolution has ``resolved=False``. Deferral never clears material ambiguity: a
caller must not proceed on a deferred resolution.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Mapping, Optional, Tuple


class MuseMode(str, Enum):
    NORMAL = "NORMAL"
    SPEED = "SPEED"


class ClarificationReason(str, Enum):
    MISSING_REQUIRED_CONTEXT = "MISSING_REQUIRED_CONTEXT"
    SCOPE_AMBIGUITY = "SCOPE_AMBIGUITY"
    CONFLICTING_CONSTRAINTS = "CONFLICTING_CONSTRAINTS"
    UNKNOWN_SELECTOR = "UNKNOWN_SELECTOR"
    AUTHORITY_BOUNDARY = "AUTHORITY_BOUNDARY"


@dataclass(frozen=True)
class ClarificationOption:
    option_id: str
    label: str
    value: str

    def __post_init__(self) -> None:
        if not self.option_id or not self.label or not self.value:
            raise ValueError("option_id, label, and value are required")


@dataclass(frozen=True)
class ClarificationRequest:
    request_id: str
    mission_id: str
    reason: ClarificationReason
    question: str
    options: Tuple[ClarificationOption, ...]
    required: bool = True
    explanation: Optional[str] = None
    source: str = "miniMuse"

    def __post_init__(self) -> None:
        if not self.request_id or not self.mission_id or not self.question or not self.options:
            raise ValueError("request_id, mission_id, question, and options are required")
        ids = tuple(o.option_id for o in self.options)
        if len(ids) != len(set(ids)):
            raise ValueError("clarification option IDs must be unique")


@dataclass(frozen=True)
class ClarificationContext:
    mission_id: str
    stage: str
    mode: MuseMode = MuseMode.NORMAL
    scope: Optional[str] = None
    selected_values: Mapping[str, str] = field(default_factory=dict)
    known_selector_values: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)
    required_fields: Tuple[str, ...] = ()
    present_fields: Mapping[str, str] = field(default_factory=dict)
    candidate_count: int = 0
    conflicting_constraints: bool = False
    effect_requested: bool = False
    authorization_present: bool = False


@dataclass(frozen=True)
class ClarificationAnswer:
    request_id: str
    option_id: str
    provenance: str = "miniMuse"


@dataclass(frozen=True)
class Resolution:
    context: ClarificationContext
    request: Optional[ClarificationRequest] = None
    answer: Optional[ClarificationAnswer] = None
    changed_selector: Optional[str] = None
    resolved: bool = False


class MiniClarify:
    """Single clarification policy used by every miniMuse decision surface."""

    def inspect(self, context: ClarificationContext) -> Resolution:
        if not context.mission_id:
            raise ValueError("mission_id is required")

        if context.effect_requested and not context.authorization_present:
            return Resolution(context, self._request(
                context, ClarificationReason.AUTHORITY_BOUNDARY,
                "Execution is blocked. Choose how miniMuse should proceed.",
                (("blocked", "Keep execution blocked", "BLOCKED"),
                 ("defer", "Defer for an explicit authorization event", "DEFER")),
                "Authorization is a separate governed event; clarification cannot substitute for it.",
            ))

        missing = tuple(f for f in context.required_fields if f not in context.present_fields)
        if missing:
            return Resolution(context, self._request(
                context, ClarificationReason.MISSING_REQUIRED_CONTEXT,
                f"Choose the value for {missing[0]}.",
                (("defer", "Defer until supplied", "DEFER"),),
                "The mission is missing required context.",
            ))

        if context.conflicting_constraints:
            return Resolution(context, self._request(
                context, ClarificationReason.CONFLICTING_CONSTRAINTS,
                "Which constraint should miniMuse preserve?",
                (("first", "Preserve the first constraint", "FIRST"),
                 ("latest", "Preserve the latest constraint", "LATEST"),
                 ("defer", "Defer and request a human ruling", "DEFER")),
                "Conflicting constraints cannot be resolved by model preference.",
            ))

        if context.candidate_count > 1 and not context.scope:
            return Resolution(context, self._request(
                context, ClarificationReason.SCOPE_AMBIGUITY,
                "Which scope should this mission use?",
                (("narrow", "Use the narrowest applicable scope", "NARROW"),
                 ("defer", "Defer for a scope decision", "DEFER")),
                "Multiple applicable candidates exist without an explicit mission scope.",
            ))

        for selector, allowed in sorted(context.known_selector_values.items()):
            selected = context.selected_values.get(selector)
            if selected is not None and selected not in allowed:
                return Resolution(context, self._request(
                    context, ClarificationReason.UNKNOWN_SELECTOR,
                    f"Choose a valid value for {selector}.",
                    tuple((f"{selector}:{value}", value, value) for value in allowed),
                    "The selected value is not in the canonical selector set.",
                ))

        return Resolution(context, resolved=True)

    def answer(self, resolution: Resolution, answer: ClarificationAnswer) -> Resolution:
        """Record a bounded answer to a clarification request.

        Binding is enforced: the answer's request_id must match the request and
        its option_id must be canonical for that request. A DEFER answer is
        recorded but leaves ``resolved=False`` -- deferral never clears material
        ambiguity. Authorization state passes through unchanged: answering can
        never authorize, and a clarification response can never become an
        authorization event.
        """
        request = resolution.request
        if request is None:
            raise ValueError("resolution has no clarification request")
        if answer.request_id != request.request_id:
            raise ValueError("answer does not belong to clarification request")
        option = next((o for o in request.options if o.option_id == answer.option_id), None)
        if option is None:
            raise ValueError("unknown clarification option")

        updated = resolution.context
        changed_selector: Optional[str] = None
        if request.reason is ClarificationReason.UNKNOWN_SELECTOR:
            changed_selector, _ = option.option_id.split(":", 1)
            selected = dict(updated.selected_values)
            selected[changed_selector] = option.value
            updated = replace(updated, selected_values=selected)
        elif request.reason is ClarificationReason.SCOPE_AMBIGUITY:
            updated = replace(updated, scope=option.value)

        # Authorization state is deliberately preserved byte-for-byte.
        # resolved = answered AND ambiguity cleared: a DEFER answer is recorded
        # but never resolves the request.
        resolved = option.value != "DEFER"
        return Resolution(updated, request, answer, changed_selector, resolved)

    def _request(
        self,
        context: ClarificationContext,
        reason: ClarificationReason,
        question: str,
        options: Tuple[Tuple[str, str, str], ...],
        explanation: Optional[str],
    ) -> ClarificationRequest:
        return ClarificationRequest(
            request_id=f"{context.mission_id}:{context.stage}:{reason.value}",
            mission_id=context.mission_id,
            reason=reason,
            question=question,
            options=tuple(ClarificationOption(*item) for item in options),
            explanation=None if context.mode is MuseMode.SPEED else explanation,
        )
