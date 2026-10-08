"""S1 §4 miniClarify escalation path for SpeedMode (MC-B1).

Implements the bounded ambiguity escalation: given one declared decision (S1
decision-schema contract) plus the caller's session mode, route the decision
through the MiniClarify kernel and return the Resolution. Routing through the
kernel IS the §4.1 escalation; the caller accepts the selection only when the
Resolution is resolved, and SpeedMode resumes after resolution (§4.3).

Bounds (S1 rulings, load-bearing):
  R1 — options are never invented. Every option offered comes from the
    decision's declared admissible set (miniMission owns the schema).
  R2 — mode comes from the caller's session; default is NormalMode. No
    standing preference is read or written here.
  R3 — a selector tap is DECISION_SELECTED, never authorization. A decision
    declared ``authorization_action: true`` is NOT routed as a selector:
    fail closed with no request. The explicit authorization gate (S1 §5) is
    out of scope; this module can never produce anything that could be
    mistaken for an authorization event.

Documented limitation (finding, not built): S1 §4.2 step 2 — "only if the
distinction cannot be represented cleanly as a selector may miniClarify ask
one short free-form question" — is NOT implemented. The kernel is
selector-only by design; inventing a free-form path would exceed the
authorized scope.
"""
from __future__ import annotations

from typing import Any, Mapping, Optional

from .clarify import (
    ClarificationContext,
    MiniClarify,
    MuseMode,
    Resolution,
)
from . import telemetry as _telemetry

_KERNEL = MiniClarify()


def _fail_closed(mission_id: str, stage: str, mode: MuseMode) -> Resolution:
    """Fail-closed signal: unresolved, nothing to clarify, do not proceed."""
    ctx = ClarificationContext(mission_id=mission_id, stage=stage, mode=mode)
    return Resolution(ctx, resolved=False)


def _declaration_error(decision: Any) -> Optional[str]:
    """Minimal inline conformance per S1 §1. Returns None when acceptable.

    This is an entry guard, not the S2 validator: it rejects structurally
    malformed declarations fail-closed. DAG/depends_on conformance belongs
    to the S2 validator slice.
    """
    if not isinstance(decision, Mapping):
        return "decision is not a mapping"
    decision_id = decision.get("decision_id")
    if not isinstance(decision_id, str) or not decision_id:
        return "decision_id must be a non-empty string"
    options = decision.get("options")
    if not isinstance(options, (list, tuple)) or not 2 <= len(options) <= 5:
        return "options must be 2-5 entries"
    ids = []
    for opt in options:
        if not isinstance(opt, Mapping):
            return "option is not a mapping"
        oid = opt.get("option_id")
        if not isinstance(oid, str) or not oid:
            return "option_id must be a non-empty string"
        ids.append(oid)
    if len(set(ids)) != len(ids):
        return "option_ids must be unique"
    default = decision.get("default_option")
    if default is not None and default not in ids:
        return "default_option must be a declared option_id"
    for flag in ("clarification_required", "authorization_action"):
        if flag not in decision or not isinstance(decision[flag], bool):
            return f"{flag} must be a boolean"
    return None


def escalate_clarification(
    decision: Mapping[str, Any],
    *,
    mission_id: str,
    session_mode: MuseMode = MuseMode.NORMAL,
    current_selection: Optional[str] = None,
    stage: str = "speedmode",
) -> Resolution:
    """Route one declared SpeedMode decision through the MiniClarify kernel.

    Entry guard first: a malformed declaration fails closed (unresolved, no
    request). A decision declared ``authorization_action: true`` fails closed
    (R3 — the explicit gate is out of scope; never a selector).

    Otherwise builds a ClarificationContext from the decision's declared
    admissible set — ``known_selector_values={decision_id: option_ids}``,
    ``selected_values={decision_id: current_selection}`` when a selection is
    present — and returns ``MiniClarify().inspect(ctx)``:

      * valid selection (or none yet) → resolved; the caller may accept and
        SpeedMode resumes (§4.3);
      * selection outside the declared set → UNKNOWN_SELECTOR offering ONLY
        the declared option_ids (R1);
      * mode=SPEED → the gate still fires on material ambiguity while the
        explanation is suppressed (S1 distinction: SpeedMode suppresses
        explanation; miniClarify suppresses ambiguity).

    Authorization state passes through the kernel unchanged: answering can
    never authorize, and nothing returned here is an authorization event.
    """
    if _declaration_error(decision) is not None:
        return _telemetry.emit_for_resolution(_fail_closed(mission_id, stage, session_mode))
    if decision["authorization_action"] is True:
        # R3: authorization_action decisions are never routed as selectors.
        return _telemetry.emit_for_resolution(_fail_closed(mission_id, stage, session_mode))

    decision_id = decision["decision_id"]
    option_ids = tuple(opt["option_id"] for opt in decision["options"])
    ctx = ClarificationContext(
        mission_id=mission_id,
        stage=stage,
        mode=session_mode,
        selected_values={decision_id: current_selection}
        if current_selection is not None
        else {},
        known_selector_values={decision_id: option_ids},
    )
    return _telemetry.emit_for_resolution(_KERNEL.inspect(ctx))
