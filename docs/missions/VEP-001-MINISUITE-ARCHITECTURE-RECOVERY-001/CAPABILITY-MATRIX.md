# VEP-001 Capability Matrix

Tracking issue: https://github.com/Daunt02/miniConcierge-cli/issues/30
Baseline: NOT VERIFIED. The Phase 0 summary is a lead for reconciliation, not a substitute for repository-level evidence.

## Evidence states
- PRESENT: implementation exists and exact behavior is independently verified at a named commit.
- PARTIAL: bounded implementation exists, but required behavior or integration is missing.
- ABSENT: inspected scope confirms no implementation.
- UNVERIFIED: evidence is insufficient, stale, inaccessible or not tied to an exact commit.
- CONFLICT: authoritative sources disagree; track in the contradiction register until resolved.

| Capability | Required evidence | Initial classification | Owner | Promotion test |
|---|---|---|---|---|
| Cryptographic authority token | Signed contract, verifier, key lifecycle, negative tests | UNVERIFIED | miniGovern | Tamper, issuer/audience, expiry, scope and key-rotation tests |
| Intent canonicalization/digest | Versioned schema, canonical serializer, golden vectors | UNVERIFIED | VEP | Equivalent intents hash identically; semantic mutation changes digest |
| Per-action resolution | Resolver bound to original authorization | UNVERIFIED | VEP + miniGovern | In-scope action resolves without new approval; expansion denied |
| Causal lineage | Stable IDs and persisted causal edges | UNVERIFIED | VEP / ledger owner TBD | Reconstruct intent-to-receipt graph across retries and failures |
| Receipt authority/integrity | Named owner, schema, signing and verification | UNVERIFIED | Owner TBD at E1 | Forgery, tamper and replay rejected; independent verifier succeeds |
| Ledger anchoring | Append-only ledger and independently verifiable anchor | UNVERIFIED | Owner TBD at E1 | Detect deletion, reorder, fork and rollback |
| Revocation | B1 exact source/tests plus live-path integration | PARTIAL (reported B1 slice; not independently reproduced here) | miniGovern | Revoke-before-action denies; bounded in-flight race behavior |
| Independent monitoring | Separate trust boundary, event coverage, alert tests | ABSENT (reported; verify in E0) | Independent monitor | Detect missing, delayed, forged and contradictory events |
| Dispatch boundary | Queue dispatch without authority minting | UNVERIFIED | miniQueue | Queue cannot authorize; invalid resolution cannot dispatch |
| Execution substrate boundary | Executor consumes resolved action only | CONFLICT (reported cubed-path authority minting) | Adapters / miniCube | Executor cannot mint or expand authority |
| Independent assessment | QA/miniJudge evidence evaluation without authority | UNVERIFIED | miniJudge / miniQA | PASS with no authorization remains non-executable |
| Lifecycle state machine | Canonical definitions and transition model | CONFLICT (reported sealed-state contradictions) | VEP governance decision | Illegal transitions rejected; terms have one normative meaning |

## Repository evidence ledger
Add one row per repository and capability. Do not collapse repositories into a system-wide claim.

| Repository | Commit | Capability | State | Source paths | Test command/result | Evidence artifact |
|---|---|---|---|---|---|---|
| TBD | TBD | TBD | UNVERIFIED | TBD | NOT RUN | TBD |

The supplied Phase 0 summary reports 76 analyzed areas and system-wide absence of a unified protocol. This matrix does not claim every repository has been inspected. The B1 revocation slice is a reported bounded implementation, not yet certified by this matrix.
