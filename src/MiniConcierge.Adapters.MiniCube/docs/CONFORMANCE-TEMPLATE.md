# Adapter Conformance Template (§44)

This document is the template every other adapter must satisfy. The miniCube
execution adapter is the first vertical to pass it; each requirement below is
either covered by a test in `tests/MiniConcierge.Adapters.MiniCube.Tests/`
or explicitly deferred with rationale. A future adapter passes conformance by
providing equivalent coverage — same requirement, same rigor, its own tests.

## Contract

| # | Requirement | Status in this vertical | Evidence |
|---|---|---|---|
| C1 | Manifest valid | Covered | `ConformanceSuiteTests.Manifest_Valid`; `MiniCubeAdapterManifest.Create()` |
| C2 | Capabilities correctly declared | Covered | `ConformanceSuiteTests.Capabilities_CorrectlyDeclared` |
| C3 | Schema compatibility | Covered | Translation output validated against cubed's real `workload.validate()` (see execution report, AC5); `TranslationTests.Envelope_HasNineContractFieldsWithValidShapes` |
| C4 | Deterministic translation | Covered | `TranslationTests.Translate_IsDeterministic`, `Inputs_AreSortedByName_ForDeterminism` |
| C5 | Cancellation | Covered | `IdempotencyTests.CancelledToken_AbortsBeforeTransport` |
| C6 | Timeout behavior | Covered | `TransportTests.Timeout_MapsToRefused` (transport timeout → fail-closed Refused) |
| C7 | Bounded resource use | Covered | Ceilings derived from the grant in `CubedWorkloadTranslator`; manifest `Resources` declared |
| C8 | Failure normalization | Covered | `ParserTests.MalformedOutput_NormalizesToRefused`; `CubedSubmissionRefusedException` |
| C9 | Provenance emission | Covered | Submission carries `cubed:<decision_id>`; manifest declares `EmitsReceipts` |
| C10 | Idempotency behavior | Covered | `IdempotencyTests` (AC4) |
| C11 | Scope preservation | Covered | `Section45PropertyTests.OutputScope_SubsetOf_InputAuthorizedScope` (AC3) |

## Security

| # | Requirement | Status in this vertical | Evidence |
|---|---|---|---|
| S1 | Cannot widen capability | Covered | Grant-mismatch rejection (`TranslationTests`); §45 property tests |
| S2 | Cannot manufacture authorization | Covered | `ReceiptVerificationTests.Adapter_HasNoReceiptIssuancePath`; type-level `AuthorizedExecutionRequest` |
| S3 | Cannot bypass policy | Covered | Deny-verifier rejection before transport contact |
| S4 | Cannot access unrelated mission state | Covered | Instance-scoped idempotency store; no static mutable state |
| S5 | Cannot mutate kernel state directly | Covered | Contracts consumed as immutable records/interfaces only |
| S6 | Cannot emit EXECUTING without authorized input | Covered | `IExecutionPort.SubmitAsync` accepts only `AuthorizedExecutionRequest` (type-level) |

## Operational

| # | Requirement | Status in this vertical | Evidence |
|---|---|---|---|
| O1 | Retry semantics | Covered (documented) | Single attempt per `SubmitAsync`; retries are DAG-owned (§17); `TransportTests.Transport_DoesNotRetry_FailingRunnerPropagatesOnce` |
| O2 | Circuit breaking | **Deferred** | Not implemented in this vertical. Production adapters MUST implement circuit breaking around the transport and document thresholds. Rationale: correctness template first; operational hardening is a later slice. |
| O3 | Rate limits | **Deferred** | Same as O2. |
| O4 | Backpressure | **Deferred** | Same as O2. |
| O5 | Graceful degradation | **Deferred** | Same as O2. |
| O6 | Telemetry | **Deferred** | Same as O2. The adapter exposes `SubmissionId`/`DecisionId` correlation for future telemetry. |

## Deferred live-submission test (explicit exclusion)

Per the execution authorization, NO test in this vertical invokes the real
cubed supervisor. The deferred test, requiring separate authorization:

> Invoke `LocalProcessCubedTransport.AdmitAsync` against the live cubed
> supervisor with a fixture envelope; assert `ALLOW` + admission receipt id
> parse; assert a `DENY` fixture maps to `CubedSubmissionRefusedException`.

Until then, AC5 rests on: (1) translation output validated by cubed's real
`workload.validate()` with no execution; (2) parser tests against the
observed `admit` output format; (3) the transport seam keeping the live path
exactly one implementation away.
