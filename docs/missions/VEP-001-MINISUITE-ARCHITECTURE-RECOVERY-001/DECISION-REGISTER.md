# VEP-001 Architecture Decision Register

Tracking issue: https://github.com/Daunt02/miniConcierge-cli/issues/30
Gate: E1 — BLOCKING. Phase 1 specification is prohibited until all nine decisions are approved.

Naming: track decisions are identified GH-D01..GH-D09 (renamed from D-01..D-09 on 2026-11-11 per RULING-NUMBERING-RENAME-2026-11-11.md). The VEP-001 Phase 0 register's D-01..D-09 are a separate numbering scheme and are unchanged.

Each decision requires: exact question, options, selected option, rejected alternatives, rationale, threat-model impact, owner, compatibility/migration impact, conformance tests, approver and approval evidence. A proposal is not an approved decision.

| ID | Decision | Required ruling | Initial state | Approval evidence |
|---|---|---|---|---|
| GH-D-01 | Cryptographic authority token | Issuer, subject, audience, scope, constraints, expiry, unique ID, policy binding, signing, verification and key rotation | OPEN | TBD |
| GH-D-02 | Canonical intent digest | Versioned schema, canonical serialization, semantic fields, normalization, privacy and mutation detection | OPEN | TBD |
| GH-D-03 | Action-resolution semantics | Deterministic per-action resolution against original authorization; deny expansion and ambiguity | OPEN | TBD |
| GH-D-04 | Receipt ownership and format | One canonical producer, schema/versioning, evidence binding, signatures and verifier responsibilities | OPEN | TBD |
| GH-D-05 | Ledger and anchoring | Append-only model, hash/Merkle strategy, anchor location/cadence, fork/replay/recovery semantics | OPEN | TBD |
| GH-D-06 | Causal lineage | IDs and edges across intent, authorization, resolution, dispatch, execution, receipt and assessment | OPEN | TBD |
| GH-D-07 | Revocation semantics | Effective time, propagation bound, in-flight behavior, cache invalidation, B1 integration contract | OPEN | TBD |
| GH-D-08 | Lifecycle state machine | Normative vocabulary and legal transitions, including sealed/verified/accepted distinctions | OPEN | TBD |
| GH-D-09 | Independent monitor and EFP alignment | Monitor trust boundary, coverage, failure semantics; autonomous action resolution without repeated approval | OPEN | TBD |

## Decision constraints
- Do not choose blockchain merely because the system needs anchoring. Compare cost, trust assumptions, recovery and independent verification.
- A signed token alone does not establish correct authorization; issuer authority, scope, policy version, revocation and verifier behavior remain mandatory.
- A hash alone does not establish authenticity or truth. Bind provenance and signatures where required.
- The executor must not be the sole source of its own receipt or monitoring evidence.
- Do not claim stronger revocation guarantees than the actual consistency/propagation bounds.
- Do not require human approval for every action that resolves within the authorized mission scope.
- Any scope expansion requires a new governance authorization.
