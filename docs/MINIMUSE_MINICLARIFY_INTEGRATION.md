# miniMuse / miniClarify Deep Integration

miniClarify is the single clarification kernel for miniMuse. It is a control-plane boundary, not a conversational fallback.

Required insertion points: intake; classification; selector resolution; SpeedMode; miniQueue handoff; pre-execution; resume/replay.

Invariants:
- Cannot authorize or execute.
- Cannot broaden mission scope or infer consent.
- SpeedMode suppresses explanation but never suppresses required clarification.
- Selector taps are selection/provenance, not authorization.
- Unknown selector values fail closed.
- One request accepts one bounded answer.
- Authorization state passes through clarification unchanged.

Deterministic priority:
AUTHORITY_BOUNDARY -> MISSING_REQUIRED_CONTEXT -> CONFLICTING_CONSTRAINTS -> MULTIPLE_CANDIDATES -> UNKNOWN_SELECTOR -> RESOLVED

## Slice 2 (wiring)

- `src/mini_muse/boundaries.py`: thin, read-only adapters. Each builds a
  ClarificationContext from a real boundary's inputs and returns
  `MiniClarify().inspect(ctx)`: `clarify_intake` (bridge receiver intake),
  `clarify_classification` (adapter build_request), `clarify_pre_execution`
  (adapter submit authority boundary), `clarify_replay` (bridge replay).
- Integration model: called by the conversational layer as a pre-check or
  after catching a fail-closed denial. NOT called inside intake() /
  build_request() / submit() / replay_bridge(): those already fail closed by
  raising or denying, and their signatures and error contracts are unchanged.
- Resolution rule: `resolved` means answered AND ambiguity cleared. A DEFER
  answer is recorded (binding enforced) but returns `resolved=False`;
  deferral never clears material ambiguity -- do not proceed on it.
- Bounded findings (no runtime code in src/ to wire into): F-B1 selector
  resolution, F-B2 SpeedMode runtime, F-B3 miniQueue handoff, F-B4 verdict
  V-rule denials are governance decisions (never clarified), F-B5 replay
  seal/content mismatches are integrity failures (not ambiguity).

## MC-B1 — SpeedMode escalation seam (S1 §4)

`mini_muse.speedmode.escalate_clarification(decision, mission_id=..., session_mode=...)`
is the §4 escalation path: entry-guard the declaration (S1 §1, fail closed),
refuse `authorization_action: true` decisions as selectors (R3), then route the
decision's declared admissible set through `MiniClarify.inspect()` with the
caller's session mode. After resolution, SpeedMode resumes (§4.3).

Finding (not built): S1 §4.2 step 2 — the free-form fallback when a distinction
cannot be represented as a selector — is not implemented. The kernel is
selector-only by design; inventing a free-form path would exceed the slice.

## MC-B2 — Selectable + SENTINEL telemetry (all seams)

- `src/mini_muse/selectors.py`: `render_selector(request)` turns any
  ClarificationRequest into a JSON-serializable tappable selector payload
  (`request_id`, `question`, `options[{option_id, label}]`, `explanation`,
  `reason`) carrying exactly the request's declared options -- never invented.
  `answer_from_tap(request, option_id)` binds a tap to a ClarificationAnswer
  (non-canonical taps rejected); `resolve_tap(resolution, option_id)` answers
  through the kernel and returns the Resolution. Selector-only is canonical;
  the §4.2 free-form fallback stays unbuilt by decision.
- `src/mini_muse/telemetry.py`: thin SENTINEL emitter following the
  `chat_stream` pattern -- observe-only, non-blocking, never raises, strings
  truncated to 240 chars. Sink: `telemetry.log_event` (lazy import);
  `set_sink(fn)` injects an alternate sink for tests.
- Events (miniClarify namespace): `miniclarify.request_issued`,
  `miniclarify.answer_recorded`, `miniclarify.answer_rejected`,
  `miniclarify.fail_closed`, `miniclarify.deferred`. Emitted at every seam:
  the 4 boundary adapters + the MC-B1 escalation (via
  `telemetry.emit_for_resolution`), and tap answers (via `resolve_tap`).
  The sealed kernel emits nothing.
- Payload bounds (hard): `mission_id`, `stage`, `request_id`, `reason`,
  `option_count`, `mode`, `resolved`, `deferred` ONLY. Never option values,
  labels, questions, or full contexts. Anything else is dropped by the
  sanitizer; unserializable payloads never reach the sink.

## MC-B3 — miniClarify → miniQueue handoff (all seams)
- `src/mini_muse/queue_handoff.py`: pure adapter `handoff_to_queue(resolution)`.
  Eligible ⟺ request present AND not resolved (deferred answers, unanswered
  requests). Fail-closed-no-request resolutions (malformed, forged,
  authorization_action) are not eligible → None.
- Mapping: mission_id; title `"Clarification needed: <question ≤240 chars>"`;
  slice_id None; state DISCOVERED only (never propose(), never beyond);
  authorization_ref explicitly None — no code path sets it; scope_bounded and
  verification_named per the miniQueue v0.1 §3 model; history[0] carries
  intake_source, request_id, reason, stage, and the embedded
  `render_selector(request)` payload so the entry stays answerable.
- No miniQueue imports, no I/O, no queue writes — the caller owns the queue.
  Output proven JSON-serializable in code; validated against
  `QueueEntry.from_dict` in tests (spec-shaped, not code-coupled).
- Telemetry: `miniclarify.handoff_enqueued` per produced dict; payload bounds
  unchanged (ids/reasons/counts only — selector labels/questions never enter).
- Honesty limit: visibility, not resolution — nothing answers, assigns, or
  notifies. Staleness belongs to miniQueueWatch, out of scope.
