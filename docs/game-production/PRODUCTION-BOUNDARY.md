# Production Boundary — MC-GAME-PRODUCTION-001 P0

## The boundary

A **production capability** is a capability whose claimed artifact the system
can actually produce **and** independently verify, with auditable lineage.
Everything else is on the far side of the boundary.

```
INTERFACE EXISTS  ──✕──>  PRODUCTION CLAIM
ARTIFACT PRODUCED ──✕──>  PRODUCTION CLAIM   (without independent verification)
ARTIFACT + INDEPENDENT VERIFICATION + RECEIPTS + REPLAY + PROVENANCE
                  ──✓──>  PRODUCTION (certified, P11)
```

## What the boundary forbids

1. A registry entry is not evidence of capability.
2. A passing adapter invocation is not evidence of production capability.
3. A token, placeholder, skeleton, mock, or simulated output cannot satisfy a
   production requirement — no matter what the adapter's verification checks
   report. (Several demoted adapters self-report `verification: passed` on
   fake output; the freeze treats adapter self-verification as untrusted for
   promotion purposes.)
4. `SIMULATION_TOKEN` output must never be interpreted as the production
   artifact it resembles: `UNITY-PORTABLE:...` is not a Unity project,
   signature-only bytes are not a PNG, `PK\x03\x04:XLSX:`-prefixed text is
   not an XLSX package.
5. No silent fallback: a missing production adapter must not invoke a stub,
   a token adapter, a portable skeleton, or a similarly named adapter.
6. No silent promotion: states advance only through machine-recorded
   transitions with reason + evidence. Skipping rungs is rejected.
   PRODUCTION additionally requires a promotion receipt (P11).

## What crosses the boundary, and when

| Phase | Boundary event |
|---|---|
| P0 (this freeze) | States become data; 16 adapters demoted to SIMULATION_TOKEN; resolution fails closed |
| P2 | `CapabilityResolver` is the single choke point for production requirements |
| P3 | Artifact contract binds adapter outputs to verifiable identity |
| P4–P8 | Real adapters are built; each enters at DECLARED and walks the ladder |
| P10 | Reproducibility policy executed → REPRODUCIBLE attainable |
| P11 | Certification receipts issued → PRODUCTION attainable |
| P12 | Golden mission proves the whole chain |

Until P11, **no adapter in this repository is production-eligible**, including
the 13 at ARTIFACT_PRODUCING. That is the honest initial condition, not a
defect: the ladder exists so promotion becomes possible, not so it is assumed.

## Simulation pathway

Non-production use of SIMULATION_TOKEN adapters remains available but never
implicit:

- `CapabilityRequirement(production=False, allow_simulation=True)` →
  ADMISSIBLE with the simulation reason recorded.
- `forge build --allow-simulation` → CLI escape hatch; output panel is
  stamped `simulationWarning`.
- Without the explicit opt-in, resolution and the `forge build` CLI fail
  closed with the demotion reason surfaced.
