"""miniMuse decision-boundary adapters for the MiniClarify kernel.

Each function builds a ClarificationContext from one REAL, existing miniMuse
decision boundary's inputs and returns ``MiniClarify().inspect(ctx)``.

Integration model (deliberate, contract-preserving):
  * These helpers are called by the conversational layer BEFORE invoking the
    underlying boundary (pre-check) or AFTER catching its fail-closed denial
    (to present a structured clarification request). They are NOT called inside
    ``intake()`` / ``build_request()`` / ``submit()`` / ``replay_bridge()``:
    those functions already fail closed by raising or denying, and their
    signatures and error contracts are preserved byte-for-byte. Calling
    ``inspect()`` inside them would either be dead code (the function
    raises/denies on exactly the ambiguous condition) or a contract change --
    both rejected per the Slice 2 authorization.
  * An unresolved Resolution means: do not proceed. A Resolution with
    ``resolved=False`` and no request means: fail closed, nothing to clarify
    (e.g. a forged packet -- a security event, not ambiguity).

Nothing here authorizes, executes, or mutates. Clarification answers can never
become authorization (kernel invariant; Slice 1 verification receipt).
Every return path emits SENTINEL telemetry (``miniclarify.request_issued`` /
``miniclarify.fail_closed``) via ``mini_muse.telemetry`` -- observe-only,
never raises, never blocks the seam.
Options are never invented: every option offered comes from an admissible set
already declared by the boundary's own contract (bridge contract, operation
manifest, canonical selector sets).

Bounded findings -- no runtime code exists in src/ to wire into; documented,
not built:
  * F-B1 selector resolution: zero hits for selector-resolution runtime.
  * F-B2 SpeedMode: zero hits for SpeedMode runtime. Mode is still honored
    here: the gate fires on material ambiguity and explanations are suppressed
    in SPEED mode, per the kernel.
  * F-B3 miniQueue handoff: zero hits for miniQueue runtime.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Mapping, Tuple

from .clarify import (
    ClarificationContext,
    MiniClarify,
    MuseMode,
    Resolution,
)
from . import telemetry as _telemetry

_KERNEL = MiniClarify()

# Mirrored from mini_concierge.muse_bridge_receiver.FORGED_STATES. The receiver
# remains the authority; this copy exists only so the intake adapter never
# offers clarification options on a forgery. Drift is bound by test:
# tests/test_mini_clarify_wiring.py asserts set equality with the receiver.
_FORGED_STATES = frozenset({"AUTHORIZED", "EXECUTING", "VERIFIED", "RECORDED"})

# Fields intake() dereferences before schema validation (its own explicit
# branches: MALFORMED_REQUEST / INVALID_STATE / FORGED_STATE /
# INVALID_SUBMITTER). Schema violations stay with intake(): they are contract
# rejections with specific validator errors, not clarifiable ambiguity.
_INTAKE_REQUIRED = ("authorization_state", "submitter")


def _present(raw: Mapping[str, Any], fields: Tuple[str, ...]) -> Dict[str, str]:
    return {f: str(raw[f])[:120] for f in fields if f in raw}


def _str_or_none(value: Any) -> Any:
    return value if isinstance(value, str) else None


def clarify_intake(raw: Any, *,
                   mission_id: str,
                   stage: str = "intake",
                   mode: MuseMode = MuseMode.NORMAL) -> Resolution:
    """Pre-check / post-denial adapter for the concierge intake boundary.

    Mirrors the branches of ``muse_bridge_receiver.intake()`` that express
    material ambiguity:
      * missing authorization_state / submitter -> MISSING_REQUIRED_CONTEXT
      * authorization_state present but not SUBMITTED (and not a forged
        concierge-owned state) -> UNKNOWN_SELECTOR over the canonical
        admissible set {"SUBMITTED"} declared by the bridge contract
      * forged state -> fail closed with no request (security event, not
        ambiguity; the receiver quarantines the packet)
    """
    if not isinstance(raw, dict):
        ctx = ClarificationContext(
            mission_id=mission_id, stage=stage, mode=mode,
            required_fields=("request",), present_fields={})
        return _telemetry.emit_for_resolution(_KERNEL.inspect(ctx))
    state = raw.get("authorization_state")
    if state in _FORGED_STATES:
        ctx = ClarificationContext(mission_id=mission_id, stage=stage, mode=mode)
        return _telemetry.emit_for_resolution(Resolution(ctx, resolved=False))
    ctx = ClarificationContext(
        mission_id=mission_id, stage=stage, mode=mode,
        required_fields=_INTAKE_REQUIRED,
        present_fields=_present(raw, _INTAKE_REQUIRED),
        selected_values={
            k: v for k, v in (
                ("authorization_state", _str_or_none(state)),
                ("submitter", _str_or_none(raw.get("submitter"))),
            ) if v is not None
        },
        known_selector_values={
            "authorization_state": ("SUBMITTED",),
            "submitter": ("miniMuse",),
        },
    )
    return _telemetry.emit_for_resolution(_KERNEL.inspect(ctx))


def clarify_classification(raw: Mapping[str, Any], *,
                           mission_id: str,
                           stage: str = "classification",
                           mode: MuseMode = MuseMode.NORMAL) -> Resolution:
    """Adapter for the classification boundary (muse_adapter.build_request).

    build_request() raises on missing operation/parameters and on a
    governance_context missing decision_id/decision_hash: both map to
    MISSING_REQUIRED_CONTEXT. Verdict V-rule outcomes are governance
    decisions, not ambiguity -- a GOVERNANCE_DENIED is terminal and is never
    offered for clarification (bounded finding F-B4).
    """
    required = ("operation", "parameters")
    present = _present(raw, required)
    gov = raw.get("governance_context")
    if isinstance(gov, dict):
        required = required + ("governance_context.decision_id",
                               "governance_context.decision_hash")
        if "decision_id" in gov:
            present["governance_context.decision_id"] = str(gov["decision_id"])[:120]
        if "decision_hash" in gov:
            present["governance_context.decision_hash"] = str(gov["decision_hash"])[:120]
    ctx = ClarificationContext(
        mission_id=mission_id, stage=stage, mode=mode,
        required_fields=required, present_fields=present)
    return _telemetry.emit_for_resolution(_KERNEL.inspect(ctx))


def clarify_pre_execution(*, mission_id: str, operation: str,
                          is_exec_class: bool, governance_present: bool,
                          known_operations: Tuple[str, ...] = (),
                          stage: str = "pre-execution",
                          mode: MuseMode = MuseMode.NORMAL) -> Resolution:
    """Adapter for the pre-execution authority boundary (muse_adapter.submit).

    Mirrors submit()'s two fail-closed branches:
      * exec-class operation with no governance reference -> AUTHORITY_BOUNDARY
        ("Execution is blocked..."; answering cannot authorize -- the kernel
        never sets authorization_present)
      * operation not in the manifest -> UNKNOWN_SELECTOR over the manifest's
        own admissible set (only when known_operations is supplied; options
        are never invented)
    A read-class op with no governance reference is explicitly allowed by
    submit() (side-effect-free) and resolves without a request.
    """
    ctx = ClarificationContext(
        mission_id=mission_id, stage=stage, mode=mode,
        effect_requested=is_exec_class,
        authorization_present=governance_present,
        selected_values={"operation": operation} if operation else {},
        known_selector_values={"operation": known_operations} if known_operations else {},
    )
    return _telemetry.emit_for_resolution(_KERNEL.inspect(ctx))


def clarify_replay(receipt: Any, request_bytes: Any, *,
                   mission_id: str,
                   stage: str = "resume-replay",
                   mode: MuseMode = MuseMode.NORMAL) -> Resolution:
    """Adapter for the resume/replay boundary (replay_bridge).

    replay_bridge() is read-only and fails individual checks closed; it needs
    a receipt carrying seal/input_hash/bridge_binding and parseable request
    bytes. Absence of any of these is missing required context for the replay
    decision. Seal/content mismatches are integrity failures, not ambiguity,
    and stay with replay_bridge() (bounded finding F-B5).
    """
    if not isinstance(receipt, dict):
        ctx = ClarificationContext(
            mission_id=mission_id, stage=stage, mode=mode,
            required_fields=("receipt",), present_fields={})
        return _telemetry.emit_for_resolution(_KERNEL.inspect(ctx))
    required = ("seal", "input_hash", "bridge_binding")
    present = _present(receipt, required)
    try:
        request_obj = json.loads(bytes(request_bytes).decode("utf-8"))
        parseable = isinstance(request_obj, dict)
    except Exception:
        parseable = False
    if not parseable:
        required = required + ("request_bytes",)
    ctx = ClarificationContext(
        mission_id=mission_id, stage=stage, mode=mode,
        required_fields=required, present_fields=present)
    return _telemetry.emit_for_resolution(_KERNEL.inspect(ctx))
