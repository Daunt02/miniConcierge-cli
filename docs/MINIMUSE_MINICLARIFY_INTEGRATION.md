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