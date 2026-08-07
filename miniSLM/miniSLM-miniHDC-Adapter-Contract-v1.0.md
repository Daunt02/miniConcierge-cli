% miniSLM ↔ miniHDC Adapter Contract (API Boundary Spec) — v1.0

# Table of Contents

- Overview
- Contract Goals
- Versioning Rules
- API Surface
- Request and Response Schemas
- Semantics by Operation
- Consistency and Ordering Guarantees
- Error Model
- Rate Limiting and QoS
- Security and Authentication
- Formal Guarantees and Proofs
- Conformance Test Requirements
- Appendix

## Overview

This contract defines the application boundary between miniSLM and miniHDC. It standardizes how encoded vectors, bundle metadata, retrieval options, and lifecycle operations are exchanged between services. The contract is intentionally narrow: it must remain stable even when internal storage engines, HDC transforms, or ranking algorithms evolve.

## Contract Goals

The adapter contract is designed to guarantee:

- transport-independent semantics,
- deterministic request interpretation,
- explicit idempotency and failure signaling,
- enough metadata to reproduce ranking decisions,
- forward-compatible schema evolution.

## Versioning Rules

- Every request `MUST` carry or inherit a contract version.
- Backward-compatible field additions `MAY` occur within a minor version.
- Breaking changes `MUST` require a new major version.
- Deprecated fields `SHOULD` remain readable for at least one migration window.

## API Surface

The contract defines the following logical operations:

- `Encode(prompt, options) -> {vector, seed, meta}`
- `Insert(id, vector, metadata) -> {status, version}`
- `Query(vector, k, options) -> {items, meta}`
- `Delete(id, options) -> {status, deletedAt}`
- `GetRecord(id) -> {record}`
- `GetHealth() -> {status, stats}`

Transport bindings may be REST, gRPC, or message-driven, but the semantic fields must remain equivalent.

## Request and Response Schemas

### Encode Request

```json
{
  "prompt": "Explain HDC bundling",
  "seed": 42,
  "modelVersion": "miniSLM-1.0",
  "options": {
    "normalize": true,
    "returnDebug": false
  }
}
```

### Insert Request

```json
{
  "id": "prompt:bundle:001",
  "vector": [0.01, -0.02, 0.18],
  "metadata": {
    "namespace": "default",
    "category": "reasoning",
    "sourceHash": "sha256:..."
  }
}
```

### Query Response

```json
{
  "items": [
    {
      "id": "prompt:bundle:001",
      "score": 0.81,
      "metadata": {
        "namespace": "default"
      }
    }
  ],
  "meta": {
    "threshold": 0.32,
    "durationMs": 7,
    "indexVersion": "ann-2026-05-01"
  }
}
```

Vectors are logically float arrays of length $d$. Encoded transfer formats may use binary, base64, or quantized payloads if they are lossless with respect to the declared transport profile.

## Semantics by Operation

### Encode

- `Encode` transforms source text or structured content into a vector representation.
- Given the same canonicalized input, seed, and model version, `Encode` `MUST` be deterministic.

### Insert

- `Insert` persists or updates a record keyed by `id`.
- `Insert` `MUST` be idempotent.
- If an existing record is overwritten, the response `MUST` surface a version transition or update indicator.

### Query

- `Query` returns ranked results based on similarity and optional metadata filtering.
- The adapter `MUST` expose the threshold and index version used for the decision.
- Query semantics `MUST` be stable across transport bindings.

### Delete

- `Delete` may be hard delete or tombstone depending on configuration.
- Standard query operations `MUST NOT` return tombstoned or deleted items unless explicitly requested by an administrative mode.

## Consistency and Ordering Guarantees

- For single-node storage profiles, successful `Insert` followed by `GetRecord` on the same node `MUST` be read-after-write consistent.
- Distributed profiles `MAY` be eventually consistent, but the response `MUST` expose enough metadata to identify possible staleness.
- Updates to the same `id` `MUST` be serialized by version or timestamp.

## Error Model

Standard logical error classes are:

- `400` invalid request,
- `401` unauthorized,
- `403` forbidden,
- `404` record not found,
- `409` version conflict,
- `422` semantic validation failed,
- `429` rate limited,
- `503` temporarily degraded or unavailable.

Error payloads `MUST` include a machine-readable code, a human-readable message, and retry guidance when applicable.

## Rate Limiting and QoS

The adapter `SHOULD` implement token-bucket or equivalent rate control with explicit burst and sustained rates. When the adapter applies backpressure it `MUST` report whether the request is safe to retry and whether the retry must preserve idempotency keys.

## Security and Authentication

- Service-to-service calls `SHOULD` use mutual TLS.
- User-facing calls `MAY` use JWT or equivalent bearer authentication.
- Sensitive metadata fields `MUST` be redactable or omitted from non-privileged responses.
- Audit metadata `MUST` record the authenticated principal or service identity for write operations.

## Formal Guarantees and Proofs

### Theorem 1 (Idempotent Insert Safety)

If `Insert` requests are keyed by the same identifier and resolved by a deterministic upsert rule, duplicate retries do not change the final stored value beyond the deterministic rule outcome.

#### Proof

Let $F(id, payload)$ denote the storage transition rule. If the implementation applies either `insert-if-absent` or deterministic `upsert(id, payload)`, then repeated applications of the same transition yield the same state:

$$
F(id, payload, F(id, payload, s)) = F(id, payload, s).
$$

This is idempotence by definition. Therefore network retries under the same identifier do not create additional logical records.

### Proposition 1 (Read-after-Write Safety in Single-Node Mode)

If all successful inserts are committed before acknowledgment and all reads are served from the same committed state, then read-after-write consistency holds.

#### Proof

This follows from the definition of commit visibility in a single serialized state machine.

## Conformance Test Requirements

Conformance requires:

- schema validation tests for every operation,
- duplicate-insert idempotency tests,
- request replay tests,
- permission tests for protected operations,
- query/result parity tests across at least two transport bindings if more than one binding is implemented,
- performance tests demonstrating the advertised QoS envelope.

## Appendix

Recommended mandatory response metadata:

- `contractVersion`
- `modelVersion`
- `indexVersion`
- `durationMs`
- `seed` when deterministic encoding is requested
- `traceId` for observability correlation
