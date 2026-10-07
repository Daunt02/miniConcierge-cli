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

---

# Artifact Contract — Canonical Envelope (P3)

Mission: MC-GAME-PRODUCTION-001-P3-ARTIFACT-CONTRACT-001.
Extends FORGE-02 and the P0/P2 lifecycle with the single machine-enforced
contract every production adapter must satisfy.

## Contract shape: Describe / Execute / Verify

- **Describe** — `describe_adapter(adapter)` returns the machine-readable
  contract description (adapter id, version, schema hash, contract version,
  stages, inputs/outputs/formats/modes, determinism).
  `check_contract_conformance(adapter)` is the machine-checkable conformance
  gate: every Describe/Execute/Verify member present and callable, and
  `materialize()` concretely implemented (not the abstract placeholder).
- **Execute** — `ForgeAdapter.execute(spec, ctx)` is the single production
  pathway. It passes through `_contract_admission` (the choke point), then
  validate → prepare → materialize → verify → receipt → manifest → envelope.
  Any failure raises `ForgeError` with a machine-readable code; a partial
  artifact is never returned.
- **Verify** — `verify()` / `run_verification_checks()` produce the
  `ArtifactVerification`; the envelope links it to the sealed receipt
  (see linkage below).

## Canonical envelope (11 fields + 2 extensions)

Type: `ArtifactEnvelope` (`src/mini_concierge/forge/types.py`), contract
version `3.0.0` (`ARTIFACT_ENVELOPE_CONTRACT_VERSION`).

Canonical 11: `artifact_id`, `mission_id`, `node_id`, `adapter_id`,
`adapter_version`, `input_hashes` ({source, config, dependencies}),
`output_hash`, `schema` ({contract, contract_version, adapter_schema_hash}),
`provenance` (mandatory, complete — includes mission_id, node_id,
capability_state), `timestamp`, `verification_receipt`
({receipt_id, receipt_hash, verification_status}).

P3 extensions: `capability_state` (the adapter's real P0/P2 state at
execution time — honest marking, never inferred) and `production_pathway`
(True only for non-simulation execution with verification passed; this is
NOT P11 certification — certification is read from
`capability_state == "PRODUCTION"`).

`validate_envelope()` is the machine validator: missing/malformed field →
`{"valid": False, errors}`. `envelope_identity_hash()` is the canonical
identity: the timestamp is recorded but NEVER hashed into identity, so two
executions of the same spec hash identically regardless of wall-clock skew
(P3 §5.6; the same rule applies to `receipt_identity_hash()`).

## Verification ↔ receipt linkage (both directions)

`validate_envelope_linkage(envelope, receipt, verification)` proves:
envelope → receipt (`verification_receipt.receipt_id == receipt.receiptId`),
receipt → artifact (`receipt.artifactId == envelope.artifact_id`),
verification → artifact (`verification.artifactId/outputHash` match the
envelope). `execute()` raises `ENVELOPE_LINKAGE_BROKEN` on any mismatch.

## Contract-level admission (no bypass)

`_contract_admission` consults the P0/P2 `CapabilityRegistry` read-only and
enforces, in order: (1) mission_id/node_id present on the spec
(`ENVELOPE_INCOMPLETE`); (2) registry present in context
(`NO_CAPABILITY_REGISTRY` — contexts must be built with
`build_execution_context`; hand-built dicts are a bypass vector);
(3) adapter has a state record (`NO_CAPABILITY_RECORD`); (4) SIMULATION_TOKEN
adapters refused in production mode (`SIMULATION_TOKEN_BLOCKED`, carrying
the P0/P2 demotion reason) unless the call carries an explicit simulation
context (`ctx["simulation"] is True`).

This relocates the P0/P2 CLI-only gate into the contract: direct
`adapter.execute()` calls cannot sidestep it. The explicitly named simulation
pathway is preserved — simulation output is admitted but the envelope is
marked `production_pathway=False` with the true `capability_state`
(no silent promotion).

## Spec migration (P3)

`ArtifactSpec` gains `mission_id` / `node_id` (fail-closed defaults: None →
`execute()` raises). All in-repo callers migrated explicitly; see
`BREAKING-CHANGES-P3.md`.
