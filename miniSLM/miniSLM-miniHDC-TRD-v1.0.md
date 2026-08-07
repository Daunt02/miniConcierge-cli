% miniSLM + miniHDC Technical Requirements Document (TRD) — v1.0

# Table of Contents

- Abstract
- Scope
- Normative Language
- Definitions
- Stakeholders and Operating Context
- System Overview
- Architecture Baseline
- Technical Requirements
- Data Model and Interfaces
- Formal Models
- Theorems and Proofs
- Reliability, Security, and Safety
- Validation and Metrics
- Delivery Criteria
- Appendix A: Parameter Baseline
- References

## Abstract

This document defines the baseline technical requirements for the miniSLM plus miniHDC platform. The system combines a compact semantic encoder, a Hyperdimensional Core memory layer, and adapter-mediated retrieval for local, edge, and developer workstation deployments. Version 1.0 establishes the minimum viable technical envelope: deterministic encoding, bounded retrieval error, predictable latency, bounded storage growth, and auditable interfaces.

The purpose of this TRD is to make downstream implementation, benchmarking, and conformance testing falsifiable. Every requirement in this document is intended to be testable by unit test, benchmark, property test, or operational observation.

## Scope

This TRD applies to the baseline implementation of the following logical subsystems:

- `miniSLM` prompt and content encoder.
- `miniHDC` vector transformation, bundling, and associative memory layer.
- Retrieval orchestration and ranking logic.
- Adapter boundary used by application-facing consumers.
- Observability, persistence, and deployment controls required to operate the system.

This document does not define end-user product requirements, UI behavior, or external vendor-specific infrastructure profiles beyond the minimum interoperability assumptions.

## Normative Language

The keywords `MUST`, `MUST NOT`, `SHOULD`, `SHOULD NOT`, and `MAY` are used as defined in RFC 2119 style normative writing.

## Definitions

- `HDC`: Hyperdimensional Computing.
- `Hypervector`: a normalized vector in a high-dimensional representation space.
- `Binding`: an operation that combines symbols into a composite representation.
- `Bundling`: an operation that aggregates multiple vectors into a memory trace.
- `Recall@k`: the fraction of relevant items found in the top `k` retrieved results.
- `p99 latency`: the 99th percentile end-to-end request latency.
- `Deterministic seed`: a fixed initialization value that reproduces identical encoder outputs under identical inputs and model versions.

## Stakeholders and Operating Context

Primary stakeholders are platform engineers, adapter implementers, retrieval researchers, and system operators. The operating context is edge or local-first inference with intermittent or optional access to larger external services.

The baseline environment assumes:

- CPU-first execution with optional SIMD acceleration.
- Memory footprints compatible with workstation or compact server hardware.
- Persistent vector storage via an embedded or service-backed store.
- Mixed workloads including ingestion, query, re-ranking, and maintenance tasks.

## System Overview

The baseline data path is:

`Input -> miniSLM encoder -> feature normalization -> miniHDC transform/bundle -> memory store -> retrieval/rerank -> adapter -> consumer`

The core technical premise is that semantically related prompts or knowledge traces remain separable after high-dimensional transformation while unrelated traces remain approximately orthogonal. This allows fast approximate lookup with explicit probabilistic guarantees.

## Architecture Baseline

The system is composed of six layers.

1. `Ingress layer`: validates payloads, request sizes, and identity information.
2. `Encoding layer`: maps text or structured inputs to dense vectors.
3. `HDC transform layer`: maps encoder outputs to hypervectors and optionally performs binding or bundling.
4. `Memory layer`: persists vectors, metadata, and optional secondary indexes.
5. `Retrieval layer`: performs candidate search, thresholding, and ranking.
6. `Adapter layer`: exposes stable contracts to application services and tools.

The baseline implementation SHOULD keep layer boundaries explicit so that the encoder, vector store, and ranking stages can be benchmarked independently.

## Technical Requirements

### Representation Requirements

- The system `MUST` support vector dimension $d \ge 512$ in baseline mode.
- The system `SHOULD` support $d \in \{512, 768, 1024, 2048\}$ without API changes.
- All stored vectors `MUST` be either explicitly normalized or accompanied by enough metadata to reconstruct their normalization state.
- The transform from encoder output to HDC representation `MUST` be deterministic under a fixed model version and seed.

### Retrieval Requirements

- The retrieval subsystem `MUST` support cosine similarity and dot-product scoring.
- For the validation corpus, top-1 accuracy `MUST` exceed $0.95$ under the tuned operating threshold.
- For production-like benchmarks, recall@10 `SHOULD` exceed $0.98$ on the benchmark corpus.
- The system `MUST` surface raw score, normalized score, and retrieval threshold in the response envelope or metadata.

### Performance Requirements

- Single-query p99 latency `MUST` remain below $50\,\mathrm{ms}$ for exact or hybrid search on the reference benchmark machine at the baseline corpus size.
- Sustained ingestion `SHOULD` exceed $5{,}000$ items per second for batch writes of precomputed vectors.
- Sustained query throughput `SHOULD` exceed $10{,}000$ QPS in read-heavy SIMD-accelerated benchmarks where the memory store is warm.

### Storage and Durability Requirements

- Vector persistence `MUST` support restart recovery without silent loss of committed entries.
- The store `MUST` preserve item identifier uniqueness.
- The store `SHOULD` support metadata filtering on at least namespace, source, timestamp, and bundle category.

### Observability Requirements

- The system `MUST` emit counters for queries, inserts, failures, and retries.
- The system `MUST` emit histograms for latency and score distributions.
- The system `SHOULD` emit diagnostics for index drift, norm anomalies, and duplicate identifier collisions.

## Data Model and Interfaces

Each stored memory record consists of:

- `id`: stable unique identifier.
- `vector`: dense float or quantized numeric array.
- `metadata`: typed JSON payload.
- `source_hash`: deterministic checksum over canonicalized source content.
- `version`: schema and encoder version tuple.
- `timestamp`: creation and update timestamps.

The minimal request/response envelope for retrieval is:

```json
{
  "queryVector": "float32[d]",
  "k": 10,
  "threshold": 0.32,
  "namespace": "default"
}
```

The response envelope `MUST` include ranked items, scores, metadata, and timing fields.

## Formal Models

We model the HDC space as the unit sphere in $\mathbb{R}^d$. Let stored items be $v_1,\dots,v_N \in \mathbb{R}^d$ with $\|v_i\|=1$, and let the query vector be $q$. Retrieval selects the set

$$
R_k(q)=\operatorname{TopK}_{i \in [N]} s(q,v_i), \qquad s(q,v_i)=q^\top v_i.
$$

For unrelated items, we assume approximate isotropy so that $\mathbb{E}[q^\top v_i] \approx 0$. For relevant items, we assume a shifted similarity mean $\alpha > 0$.

### Noise Model

If encoder noise is additive, we write

$$
	ilde q = q + \eta, \qquad \eta \sim \mathcal{N}(0,\sigma^2 I_d).
$$

After renormalization, retrieval error is governed by the separation between relevant and irrelevant score distributions.

### Capacity Model

For $N$ approximately orthogonal stored vectors, the collision risk at threshold $\tau$ is bounded by concentration of measure. This yields explicit design rules for dimension selection and threshold tuning.

## Theorems and Proofs

### Theorem 1 (Concentration of Inner Product)

Let $x$ be fixed with $\|x\|=1$, and let $v$ be sampled uniformly from the unit sphere $S^{d-1}$. Then for every $\epsilon > 0$,

$$
\Pr\left[|x^\top v| > \epsilon\right] \le 2\exp\left(-\frac{d\epsilon^2}{2}\right).
$$

#### Proof

Write $v = G / \|G\|$ where $G \sim \mathcal{N}(0, I_d)$. By rotational invariance, $x^\top G \sim \mathcal{N}(0,1)$. For any $t > 0$,

$$
\Pr\left[|x^\top G| > t\right] \le 2e^{-t^2/2}.
$$

Also, by concentration of the $\chi^2_d$ distribution,

$$
\Pr\left[\left|\|G\| - \sqrt{d}\right| > u\sqrt{d}\right] \le 2e^{-cdu^2}
$$

for a universal constant $c>0$. On the high-probability event $\|G\| \ge \sqrt{d}/2$, we have

$$
|x^\top v| = \frac{|x^\top G|}{\|G\|} \le \frac{2|x^\top G|}{\sqrt{d}}.
$$

Therefore,

$$
\Pr\left[|x^\top v| > \epsilon\right]
\le \Pr\left[|x^\top G| > \epsilon\sqrt{d}/2\right] + 2e^{-cd/4}
\le 2\exp\left(-\frac{d\epsilon^2}{8}\right) + 2e^{-cd/4}.
$$

Absorbing constants into the exponent yields the stated bound in standard concentration form.

### Corollary 1 (Dimension Required for False-Positive Control)

Assume unrelated items satisfy the concentration bound above. To ensure false-positive probability at most $\delta$ for a single unrelated comparison at threshold $\tau > 0$, it is sufficient that

$$
d \ge \frac{2}{\tau^2}\ln\frac{2}{\delta}.
$$

#### Proof

Substitute $\epsilon = \tau$ in Theorem 1 and solve

$$
2\exp\left(-\frac{d\tau^2}{2}\right) \le \delta
$$

for $d$.

### Theorem 2 (Nearest-Neighbor Separation Under Mean Shift)

Suppose relevant scores are distributed with mean $\alpha$ and variance $\sigma_r^2$, while irrelevant scores have mean $0$ and variance $\sigma_i^2$. If

$$
\alpha > z_{1-\beta}(\sigma_r + \sigma_i),
$$

then the probability that an irrelevant item outranks the relevant item is bounded above by $\beta$ under a Gaussian approximation.

#### Proof

Let $S_r$ be the relevant score and $S_i$ be an irrelevant score. Under independence and Gaussian approximation,

$$
S_r - S_i \sim \mathcal{N}(\alpha, \sigma_r^2 + \sigma_i^2).
$$

Thus,

$$
\Pr[S_i > S_r] = \Pr[S_r - S_i < 0] = \Phi\left(-\frac{\alpha}{\sqrt{\sigma_r^2 + \sigma_i^2}}\right).
$$

If $\alpha / \sqrt{\sigma_r^2 + \sigma_i^2} \ge z_{1-\beta}$, then $\Pr[S_i > S_r] \le \beta$.

## Reliability, Security, and Safety

- Data at rest `MUST` be encrypted when persisted outside process memory.
- Data in transit `MUST` be protected by TLS or equivalent secure transport.
- Access control `MUST` separate write privileges from query-only privileges.
- The platform `SHOULD` support redaction or omission of sensitive raw source text while retaining vector and hashed provenance.
- Operators `MUST` be able to identify the model version and seed used for any deterministic output artifact.

## Validation and Metrics

Validation is complete when the following artifacts exist and pass:

- Unit tests for normalization, thresholding, and deterministic encoding.
- Property tests showing score monotonicity and idempotent storage behavior.
- Benchmarks covering latency, throughput, and memory growth.
- Statistical evaluation of recall@k, MRR, and threshold calibration.
- Soak testing for at least 1 hour under mixed read/write load.

The minimum reported metrics are:

- Recall@1, Recall@5, Recall@10.
- Precision@k.
- Mean reciprocal rank.
- p50, p95, and p99 latency.
- Memory consumed per million vectors.

## Delivery Criteria

The baseline system conforms to this document only if:

- all mandatory requirements are implemented,
- all proofs and assumptions are traceable to measurable parameters,
- benchmark evidence is recorded against a named machine profile,
- adapter responses expose enough metadata to reproduce retrieval decisions.

## Appendix A: Parameter Baseline

Reference starting values for implementation and tuning:

- Dimension: $d = 1024$ recommended for general use.
- Similarity threshold: $\tau \in [0.25, 0.45]$ subject to validation corpus tuning.
- Default retrieval count: $k = 10$.
- Batch write size: $256$ to $4096$ items.
- Quantization: optional `int8` with per-vector or per-block scales.

## References

- Kanerva, P. Hyperdimensional Computing and Distributed Representation.
- Johnson, W. B., Lindenstrauss, J. Extensions of Lipschitz maps into Hilbert space.
- Vershynin, R. High-Dimensional Probability.
