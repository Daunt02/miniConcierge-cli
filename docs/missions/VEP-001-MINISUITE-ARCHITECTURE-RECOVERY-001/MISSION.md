# VEP-001 / EFP-001 — MiniSuite Architecture Recovery

Tracking issue: https://github.com/Daunt02/miniConcierge-cli/issues/30
Initial state: E0 NOT VERIFIED · E1 BLOCKED · E2 NOT AUTHORIZED · E3 NOT AUTHORIZED · E4 NOT AUTHORIZED

## Objective
Establish an evidence-backed, coherent execution architecture across miniSuite and remove the contradictions preventing VEP-001 Phase 1 specification. This is a recovery and decision program, not a blanket implementation grant.

## Governing rule
Governance issues authority once for a bounded mission. VEP resolves each proposed action against that original authorization. A resolution is not a new authorization request. An action outside the original subject, scope, constraints, validity window, policy version or revocation state is denied and returned to governance for new authorization.

Execution substrates may execute a resolved action and return evidence. They may not mint, widen, renew or self-assert authority. QA PASS is evidence, never authorization.

## Ownership boundaries
- miniGovern / Authority Runtime: sole authority issuer and revocation authority. Preserve the reported B1 revocation slice pending independent reproduction and integration evidence.
- VEP / intent contract: canonical intent representation, digest, action-resolution semantics, causal identifiers and conformance.
- miniQueue: ordering and dispatch only.
- Execution adapters, including miniCube: execute resolved actions and return evidence; no authority minting or expansion.
- Receipt authority: one canonical producer/owner, to be decided at E1.
- miniJudge / miniQA: independent assessment; no authorization, execution or canonical receipt sealing.
- Independent monitor: observe authorization through receipt/revocation across a separate trust boundary.
- miniMuse: intake, discovery and planning; never a governance authority.

## E0 — Evidence and repository baseline (blocking)
1. Inventory the 102 reported uncommitted files without resetting, cleaning, overwriting or stashing them.
2. Snapshot remote heads, branches, tags, open PRs, workflow runs and artifacts for every in-scope repository.
3. Reconcile all 14 reported contradictions in CONTRADICTION-REGISTER.md.
4. Verify every cited test path against the actual tree; classify missing, renamed, stale and unverified references.
5. Normalize the glossary and state-transition vocabulary.
6. Reclassify all 49 September-wave items; retain the 28 vendor claims/announcements as claims, not implementation evidence.

Exit: attributable immutable baseline; all 14 contradictions dispositioned; test references reconciled; no destructive local changes. Unresolved facts remain blockers.

## E1 — Nine architecture rulings (blocking)
Complete DECISION-REGISTER.md with approved decisions, rejected alternatives, rationale, owner, compatibility impact and conformance tests:
1. Cryptographic authority token contract.
2. Canonical intent schema, serialization and digest.
3. Per-action resolution semantics against original authority.
4. Canonical receipt owner, schema and signing responsibility.
5. Append-only ledger and independent anchoring strategy.
6. Causal lineage IDs and graph semantics.
7. Revocation semantics and B1 integration contract.
8. Canonical lifecycle vocabulary and state machine.
9. Independent monitoring trust boundary and EFP adoption semantics.

Exit: all nine decisions approved by the designated human authority with no unresolved semantic conflict.

## E2 — VEP Phase 1 specification
Not authorized until E1 passes. Produce normative contracts, threat model, schemas, algorithms, test vectors, receipt/ledger model, lineage, revocation, monitor semantics, error taxonomy, migration plan and conformance suite. Specification only; no runtime code changes in this phase.

## E3 — Bounded implementation slices
Each slice requires separate authorization, isolated branch, explicit diff boundary and independent review:
1. Pure contracts and deterministic intent canonicalization.
2. Authority token verification and negative-authority tests.
3. VEP resolver bound to original authorization.
4. Receipt integrity and causal lineage.
5. B1 revocation integration and race tests.
6. Independent monitoring.
7. One adapter integration, then expand only after conformance.

## E4 — End-to-end conformance
Prove unauthorized denial, substrate non-authority, intent mutation detection, replay/idempotency, expiry/revocation, race bounds, receipt tamper detection, lineage reconstruction, monitor coverage and executor non-self-certification. Include fault injection, concurrency, key rotation, clock skew and recovery.

## Mandatory invariants
- Specified ≠ authorized; registered ≠ implemented; authorized ≠ resolved; resolved ≠ executed; executed ≠ verified; verified ≠ accepted; accepted ≠ paid.
- QA PASS never grants authority.
- Receipt existence is not proof of truth until independently validated.
- Executor success is not a verified receipt.
- Unknown, missing, stale, conflicting or unverifiable evidence fails closed.
- No silent fallback, inferred success or automatic promotion.
- Every state-changing operation is attributable to authorization and causal lineage.
- A local slice must never be represented as system-wide implementation.

## Stop conditions
HOLD if the baseline is not attributable, destructive local changes would be required, an authority boundary is ambiguous, an E1 decision lacks approval, B1 cannot be reproduced, or tests cannot be tied to the exact commit.

Every implementation claim must identify repository, commit, exact test command, result and artifact. Documentation and vendor announcements do not establish implementation. This mission does not authorize runtime execution, deployment, merge, external spend, credential use or production policy changes.
