% miniSLM + miniHDC Functional Requirements Document (FRD) — v1.0

# Table of Contents

- Purpose
- Product Context
- Actors and Personas
- Functional Scope
- Core User Flows
- Functional Requirements
- Data Lifecycle Requirements
- Operational and Administrative Requirements
- Non-functional Requirements
- Acceptance Criteria
- Traceability Matrix
- Appendix

## Purpose

This FRD defines the externally observable behavior of the integrated miniSLM plus miniHDC system. It describes what the system must do, what inputs it accepts, what outputs it returns, and how success is measured from the perspective of users, calling services, and operators.

## Product Context

The system supports application scenarios where prompts, semantic fragments, tool plans, or structured knowledge must be encoded, stored, retrieved, and reused quickly. The primary product behavior is not generic vector search alone; it is semantically informed memory lookup with deterministic provenance and a stable adapter boundary.

## Actors and Personas

- `Application client`: submits prompt or retrieval requests.
- `Bundle author`: creates reusable prompt bundles and metadata.
- `Operator`: manages performance, calibration, and health.
- `Integrator`: connects external tools to the adapter boundary.
- `Auditor`: verifies provenance, reproducibility, and policy conformance.

## Functional Scope

The functional scope includes:

- prompt and content encoding,
- vector persistence,
- ranked retrieval,
- bundle-aware storage and lookup,
- metadata filtering,
- lifecycle management for stored items,
- observability and administrative inspection.

The scope excludes direct UI interaction, generalized training workflows, and arbitrary multi-tenant policy engines beyond the adapter surface described elsewhere.

## Core User Flows

### Flow 1: Encode and Store

1. Client submits content and optional metadata.
2. System canonicalizes the input.
3. miniSLM generates an embedding.
4. miniHDC transforms or bundles the vector.
5. The memory layer persists the record.
6. The adapter returns identifier, version, and timing metadata.

### Flow 2: Query and Retrieve

1. Client submits a prompt or query vector.
2. System generates or validates the query representation.
3. Retrieval produces ranked candidates.
4. Adapter applies thresholding and metadata filtering.
5. Response returns the selected results and decision metadata.

### Flow 3: Update and Recalibrate

1. Operator updates encoder, threshold policy, or index configuration.
2. System reruns calibration benchmarks.
3. Updated metadata versions become active.
4. Audit records preserve prior versions.

## Functional Requirements

### FR-1 Encoding

- The system `MUST` expose an `Encode` capability that accepts plain text and structured content.
- The system `MUST` allow deterministic encoding when a seed and model version are fixed.
- The system `SHOULD` return both the vector and explanatory metadata including dimension, model version, and normalization state.

### FR-2 Storage

- The system `MUST` expose a `Store` capability that persists vectors and metadata under a stable identifier.
- The system `MUST` enforce identifier uniqueness.
- The system `MUST` support idempotent replay of store requests when the identifier already exists.
- The system `SHOULD` support namespaces and bundle categories.

### FR-3 Retrieval

- The system `MUST` expose a `Retrieve` capability that accepts a query vector or source prompt.
- The system `MUST` support configurable `k`, threshold, and metadata filters.
- The system `MUST` return ranked results with scores and provenance fields.
- The system `SHOULD` allow exact-only, ANN-only, and hybrid candidate generation policies.

### FR-4 Bundle Management

- The system `MUST` support a logical bundle composed of multiple prompts, contexts, or source fragments.
- The system `MUST` persist the relationship between a bundle and its component records.
- The system `SHOULD` allow retrieval of both bundle-level and component-level results.

### FR-5 Administrative Inspection

- The system `MUST` expose health and statistics for operators.
- The system `MUST` surface index version, corpus size, and calibration metadata.
- The system `SHOULD` expose duplicate-source and norm-anomaly diagnostics.

### FR-6 Delete and Retention

- The system `MUST` support record deletion or logical tombstoning.
- The system `MUST` preserve auditable deletion metadata.
- The system `SHOULD` support retention policies by namespace, age, or source type.

## Data Lifecycle Requirements

Every stored record passes through the states `created`, `indexed`, `queryable`, `updated` or `superseded`, and `deleted` or `archived`. The system `MUST` prevent partially indexed records from being reported as fully queryable unless the response explicitly marks them as transitional.

Canonicalized source inputs `MUST` be hashable to support duplicate detection and reproducibility. Version transitions `MUST` preserve either backward compatibility or explicit migration metadata.

## Operational and Administrative Requirements

- Operators `MUST` be able to trigger recalibration runs.
- Operators `MUST` be able to inspect failed ingestions.
- Administrators `SHOULD` be able to export benchmark and threshold settings.
- The system `SHOULD` provide dry-run validation for schema or index changes.

## Non-functional Requirements

- Availability target: $99.9\%$ for local service mode.
- p99 query latency target: below $50\,\mathrm{ms}$ at the baseline corpus size.
- Observability target: counters, latency histograms, and recall benchmark outputs must be available.
- Reproducibility target: repeated benchmark runs under fixed seeds must remain within agreed tolerance bands.

## Acceptance Criteria

The system is accepted against this FRD if all of the following pass:

- end-to-end encode, store, and retrieve flow succeeds for the reference corpus,
- top-1 retrieval exceeds the target on the validation set,
- metadata filters correctly include and exclude records,
- idempotent store replay does not create duplicates,
- deleted records are not returned in standard retrieval mode,
- operator inspection endpoints report corpus size and index version accurately.

## Traceability Matrix

Representative traceability examples:

- `FR-1` maps to encoder unit tests and deterministic-seed regression tests.
- `FR-2` maps to persistence tests and duplicate-id tests.
- `FR-3` maps to retrieval quality benchmarks.
- `FR-4` maps to bundle lineage and retrieval tests.
- `FR-6` maps to delete, tombstone, and audit-log verification.

## Appendix

Example record schema:

```json
{
  "id": "bundle:prompt:001",
  "namespace": "default",
  "vectorDimension": 1024,
  "metadata": {
    "source": "prompt-pack-a",
    "category": "reasoning",
    "version": "1.0"
  }
}
```
