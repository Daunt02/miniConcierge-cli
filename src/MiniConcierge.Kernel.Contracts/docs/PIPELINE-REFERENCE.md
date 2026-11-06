# §12 pipeline — stage-name reference

Source: `adapter-architecture-PROPOSAL-2026-10-08.md` §12 ("The execution adapter is special").

This document references the stage names; it does not redefine them. The kernel
owns the semantics.

```text
MissionSlice
      ↓
ExecutionPlan
      ↓
AuthorizationRequest
      ↓
miniGovern
      ↓
AuthorizationReceipt
      ↓
AuthorizedExecutionRequest
      ↓
MiniCubeExecutionAdapter   (slice (i) vertical)
      ↓
miniCube
```

Contract binding in this assembly:

| Stage | Contract artifact |
|---|---|
| `AuthorizationReceipt` | `AuthorizationReceipt` record + `IAuthorizationReceiptVerifier` seam |
| `AuthorizedExecutionRequest` | `AuthorizedExecutionRequest` (single construction path via `FromVerifiedReceipt`) |
| adapter submission | `IExecutionPort.SubmitAsync` → `ExecutionSubmission` |
| idempotency | `IdempotencyKey`, `InvocationEnvelope`, `EffectClass` |
| capability bounding | `CapabilityGrant` (scope-narrowing only) |
| adapter declaration | `AdapterManifest` (+ `AdapterManifest.schema.json`) |

Invariants (cited, not redefined): §45 (adapter may translate/transport/observe/realize;
never change authority, scope, lifecycle, or semantic identity), §8 (adapter selection
is not execution — the adapter must not manufacture AUTHORIZED/EXECUTABLE states),
§11 (miniQueue route/prioritize/claim/track/expire — never authorize).
