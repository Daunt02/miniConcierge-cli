% miniSLM + miniHDC: Full Architecture & Prompt Bundle Pack — v2.0

# Table of Contents

- Overview
- Architectural Intent
- End-to-End Component Architecture
- Prompt Bundle Canonical Model
- Prompt Embedding and Fusion Formalism
- Routing, Retrieval, and Reranking
- Bundle Lifecycle and Governance
- Simulator Overview
- Theorems and Proofs
- Deployment and Release Checklist
- Appendix

## Overview

This document defines the complete architecture for prompt-bundle authoring, storage, retrieval, and evaluation in the miniSLM plus miniHDC platform. It is the integration document tying together the encoder, HDC memory store, adapter boundary, bundle metadata schema, and evaluation workflow.

## Architectural Intent

The prompt-bundle architecture is intended to provide:

- reusable prompt assets with stable identifiers,
- deterministic embedding and bundling,
- retrieval that blends semantic similarity with metadata-aware ranking,
- formalized simulation and benchmarking of bundle effectiveness,
- a safe operational path for updating bundle packs over time.

## Pack Extension Checklist

### Depends On

- The full prompt bundle pack chain represented in `docs/07_copilot-prompt-bundle-packs.md`, `docs/09_phase-0-prompt-bundle-pack.md`, `docs/10_phase-0.1-prompt-bundle-pack.md`, `docs/13_phase-0.125-prompt-bundle-pack.md`, `docs/14_phase-0.157-prompt-bundle-pack.md`, `docs/15_phase-0.2-prompt-bundle-pack.md`, `docs/16_phase-0.215-prompt-bundle-pack.md`, `docs/17_phase-0.235-prompt-bundle-pack.md`, `docs/18_phase-0.3-prompt-bundle-pack.md`, and `docs/20_ui-prompt-bundle-pack.md`.
- The maintained pack dependency reference in `docs/21_prompt-bundle-pack-index.md`.
- The miniSLM and miniHDC architecture narratives, retrieval model, and simulator framing used across the repo docs.

### Produces

- The umbrella architecture model for prompt bundle authoring, storage, retrieval, ranking, governance, and evaluation.
- The canonical formalism for bundle representation, embedding fusion, routing, and lifecycle.
- The synthesis layer that ties phase packs, simulator concepts, and release framing into one reference document.
- A stable architecture reference for future prompt-pack and implementation updates.

### Verifies

- The architecture model covers the full end-to-end lifecycle from authoring through release and evaluation.
- Formal definitions for bundle structure, fusion, routing, and lifecycle are explicit and reusable.
- The document is consistent with the downstream phase-pack flow and the broader extended prompt-bundle suite.
- The simulator and governance surfaces are integrated as first-class architecture concerns.

### End-to-End Role

This document is the umbrella synthesis pack for the entire extended prompt-bundle suite, turning the phase-specific delivery packs into a single coherent architecture and operating model.

### Next Pack Handoff

Hand off to `docs/21_prompt-bundle-pack-index.md` for maintained pack sequencing and dependency lookup, and to future implementation or revision packs that need the canonical architecture reference.

## End-to-End Component Architecture

The architecture contains:

- `authoring layer`: source prompt creation and review,
- `canonicalization layer`: stable formatting and hashing,
- `embedding layer`: prompt-to-vector projection,
- `bundle manager`: multi-prompt composition and metadata assembly,
- `memory layer`: bundle and component persistence,
- `retrieval layer`: candidate selection and reranking,
- `evaluation layer`: simulator and benchmark harness,
- `release layer`: artifact packaging and promotion.

## Prompt Bundle Canonical Model

A prompt bundle is represented as

$$
B = (id, P, C, M, V, \Pi),
$$

where:

- $id$ is the stable bundle identifier,
- $P$ is the set of prompt fragments,
- $C$ is the supporting context set,
- $M$ is metadata,
- $V$ is the bundle vector representation,
- $\Pi$ is the policy profile containing temperature, ranking hints, and release status.

Mandatory metadata fields should include namespace, domain, release stage, source hash, provenance, and bundle version.

## Prompt Embedding and Fusion Formalism

If prompt fragments map to vectors $p_1, \dots, p_m$ and optional context vectors are $c_1, \dots, c_n$, the fused bundle vector is

$$
v_B = \operatorname{norm}\left(\sum_{i=1}^{m} \alpha_i p_i + \sum_{j=1}^{n} \beta_j c_j\right),
$$

with nonnegative weights satisfying

$$
\sum_{i=1}^{m} \alpha_i + \sum_{j=1}^{n} \beta_j = 1.
$$

The weighting policy must be recorded to make bundle generation reproducible.

## Routing, Retrieval, and Reranking

Bundle retrieval is computed using a composite score:

$$
S(q, B) = \lambda_1 \operatorname{cos}(q, v_B) + \lambda_2 \operatorname{prior}(M) + \lambda_3 \operatorname{freshness}(M) + \lambda_4 \operatorname{rerank}(q, B).
$$

The system may omit terms that are not configured, but all active terms must be identified in the response metadata.

Routing rules should support:

- domain-aware narrowing,
- metadata filtering by release stage or environment,
- exact rerank of top candidates,
- fallback to component-level retrieval when bundle-level confidence is low.

## Bundle Lifecycle and Governance

Bundle lifecycle states are:

- `draft`
- `validated`
- `released`
- `deprecated`
- `archived`

The platform must preserve:

- bundle lineage,
- source references,
- prior bundle versions,
- evaluation evidence for promotion decisions.

## Simulator Overview

The extended prompt-bundle simulator models:

- embedding noise,
- candidate retrieval quality,
- reranker quality,
- downstream task reward,
- bundle drift under prompt edits.

Simulation outputs include retrieval metrics, task-level scores, and sensitivity curves across noise and load settings.

## Theorems and Proofs

### Theorem 1 (Prompt Stability Under Linear Fusion)

Let prompt vectors $p_1, \dots, p_m$ have zero-mean independent perturbations with covariance matrices $\Sigma_i$. For convex weights $w_i \ge 0$ with $\sum_i w_i = 1$, the fused pre-normalized vector

$$
p^* = \sum_{i=1}^{m} w_i p_i
$$

has covariance

$$
\operatorname{Cov}(p^*) = \sum_{i=1}^{m} w_i^2 \Sigma_i.
$$

In particular, for scalar variance summaries,

$$
\operatorname{Var}(p^*) \le \sum_{i=1}^{m} w_i^2 \operatorname{Var}(p_i).
$$

#### Proof

By independence,

$$
\operatorname{Cov}\left(\sum_i w_i p_i\right) = \sum_i w_i^2 \operatorname{Cov}(p_i) + \sum_{i \ne j} w_i w_j \operatorname{Cov}(p_i, p_j).
$$

The cross-covariance terms vanish under independence, giving the stated formula. Any scalar variance proxy derived from a positive semidefinite covariance matrix preserves the inequality.

### Proposition 1 (Shared-Context Retrieval Advantage)

If a query shares semantically aligned context with a bundle and unrelated bundles are approximately orthogonal in expectation, then the expected similarity to the aligned bundle exceeds that of an unrelated bundle.

#### Proof

The aligned bundle contains one or more positively correlated factors with the query, contributing positive expected dot product. Unrelated bundles contribute near-zero expectation due to isotropy. Therefore the aligned bundle has larger expected similarity.

## Deployment and Release Checklist

- validate bundle schema and metadata completeness,
- run deterministic embedding regression tests,
- run retrieval and simulator benchmark suites,
- produce artifact manifest with bundle identifiers and hashes,
- promote bundles through staged environments,
- retain rollback-ready prior versions.

## Appendix

Suggested artifact files:

- bundle manifest,
- bundle vectors,
- source prompt pack,
- evaluation report,
- release note.
