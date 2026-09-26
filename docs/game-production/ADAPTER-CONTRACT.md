# Adapter Contract — Capability Lifecycle (P0/P2)

Extends the Forge adapter contract (FORGE-02) with a machine-enforced
capability lifecycle. State lives in `CapabilityRecord`
(`src/mini_concierge/forge/types.py`), stored in `CapabilityRegistry` and
enforced at resolution time by `CapabilityResolver`
(`src/mini_concierge/forge/capability.py`).

## Lifecycle

```
DECLARED → SCAFFOLDED → IMPLEMENTED → ARTIFACT_PRODUCING → VERIFIED → REPRODUCIBLE → PRODUCTION
```

Plus the demotion state:

```
any ──(reason + evidence)──> SIMULATION_TOKEN
```

## State semantics

- **DECLARED** — specified or registered; no verified implementation.
- **SCAFFOLDED** — implementation surface exists; production behavior incomplete.
- **IMPLEMENTED** — executable implementation exists; artifact production not independently established.
- **ARTIFACT_PRODUCING** — produces the claimed artifact type (parser-verified); full verification not established.
- **VERIFIED** — artifact production and independent verification succeeded.
- **REPRODUCIBLE** — verification repeated under the defined reproducibility policy.
- **PRODUCTION** — passed all required promotion gates (P11 certification receipt required).
- **SIMULATION_TOKEN** — deliberately returns placeholder / portable token / skeleton / mock / non-production representation. MUST NOT satisfy a production requirement.

## Transition rules (machine-enforced in `CapabilityRegistry.transition`)

1. The target state must be a known `CapabilityState`; unknown states fail closed.
2. `reason` and `evidence` are mandatory — no implicit transitions, no no-op re-recording.
3. Upward moves walk the ladder **one rung at a time**; rung-skipping raises `CapabilityStateError`.
4. Demotion to SIMULATION_TOKEN is always allowed with reason + evidence.
5. Promotion to PRODUCTION additionally requires `promotion_receipt` to be set (P11).
6. Every transition appends a `StateTransition{previous, current, reason, evidence, timestamp}` to `state_history`.

## Resolution contract (`CapabilityResolver.resolve`)

Input: `CapabilityRequirement(adapter_id?, artifact_type?, format?, production=True, allow_simulation=False)`.
Output: `ResolutionResult(status ∈ {ADMISSIBLE, BLOCKED}, adapter_id, state, reason, evidence)`.

Fail-closed cases (all → BLOCKED): unknown capability id; no adapter handles
type→format; adapter has no state record; malformed state; state ≠ PRODUCTION
under a production requirement; ambiguous multi-adapter match (caller must
name `adapter_id` explicitly — no substitution); non-production requirement
without explicit `allow_simulation` for SIMULATION_TOKEN.

The resolver is deterministic: a pure function of registry state +
requirement, with candidates evaluated in sorted adapter-id order.
