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