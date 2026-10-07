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

## MC-B1 — SpeedMode escalation seam (S1 §4)

`mini_muse.speedmode.escalate_clarification(decision, mission_id=..., session_mode=...)`
is the §4 escalation path: entry-guard the declaration (S1 §1, fail closed),
refuse `authorization_action: true` decisions as selectors (R3), then route the
decision's declared admissible set through `MiniClarify.inspect()` with the
caller's session mode. After resolution, SpeedMode resumes (§4.3).

Finding (not built): S1 §4.2 step 2 — the free-form fallback when a distinction
cannot be represented as a selector — is not implemented. The kernel is
selector-only by design; inventing a free-form path would exceed the slice.