# miniConcierge Agent Context

This repository is the miniConcierge CLI + domain docs and supporting tooling.

## Operating Rules
- Default execution discipline: verify one change, then continue.
- Run: `python -m my_impl.main` from this repo root.
- Verify: `python -m pytest tests/`.
- Never run destructive bulk commands automatically.
- Keep security posture as first class citizen.