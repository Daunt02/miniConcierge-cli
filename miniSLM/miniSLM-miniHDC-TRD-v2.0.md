% miniSLM + miniHDC (Hyperdimensional Core) TRD — v2.0

# Table of Contents

- Executive Summary
- Design Goals and Version Delta
- Reference Architecture
- Capacity, Scaling, and Resource Targets
- Mathematical Foundations
- Error, Noise, and Drift Model
- Formal Proofs
- Operational Requirements
- Benchmark Program
- Migration from v1.0
- Appendix A: Recommended Profiles
- References

## Executive Summary

Version 2.0 elevates the baseline specification into a scale-ready engineering profile. It tightens dimension and reproducibility requirements, formalizes hybrid exact-plus-ANN retrieval, and introduces bundle-aware memory management. The principal objective is to scale from a proof-oriented local baseline to a repeatable architecture supporting large corpora, prompt-bundle workloads, and more explicit failure isolation.

## Design Goals and Version Delta

Relative to v1.0, this version introduces the following normative changes:

- minimum production dimension increases to $d \ge 1024$,
- deterministic seeding becomes mandatory for all evaluation runs,
- hybrid retrieval becomes a first-class architecture target,
- memory tiering, quantization, and bundle provenance are formal requirements,
- benchmark evidence must distinguish exact search quality from approximate search quality.

The design goals are:

- preserve separability under higher load and noise,
- make throughput and memory growth predictable,
- maintain explainable ranking decisions under hybrid retrieval,
- support prompt-bundle and ontology workloads without adapter breakage.

## Reference Architecture

The v2.0 architecture contains the following logical paths:

1. `online query path`: query validation, vectorization, candidate generation, scoring, reranking, response assembly;
2. `online ingest path`: canonicalization, encoding, HDC transform, persistence, index update, audit logging;
3. `maintenance path`: compaction, quantization refresh, shard rebalance, calibration, and drift analysis.

The memory layer is explicitly split into:

- a hot exact-search tier for recent or high-priority vectors,
- a warm ANN tier for large candidate pools,
- an optional cold archival tier for replay and audit.

## Capacity, Scaling, and Resource Targets

The system `MUST` support the following reference scale targets without changing the external adapter contract:

- $10^5$ vectors in a developer workstation profile,
- $10^6$ vectors in a service profile with ANN enabled,
- bundle collections where each logical document maps to multiple prompt and context vectors.

Resource requirements:

- query p50 latency `SHOULD` remain below $10\,\mathrm{ms}$ at $10^5$ vectors,
- query p99 latency `MUST` remain below $75\,\mathrm{ms}$ at $10^6$ vectors,
- recall degradation from approximate search `MUST NOT` exceed $2\%$ relative to the exact-search baseline for the approved benchmark corpus,
- memory amplification from indexing `SHOULD` remain below $3.5\times$ the raw vector payload in the service profile.

## Mathematical Foundations

Let $v_1, \dots, v_N \in \mathbb{R}^d$ be unit vectors. A bundle composed of vectors $u_1,\dots,u_m$ with weights $w_i$ is represented by

$$
b = \frac{\sum_{i=1}^{m} w_i u_i}{\left\|\sum_{i=1}^{m} w_i u_i\right\|}.
$$

The system relies on the empirical fact that for high-dimensional isotropic vectors, irrelevant items remain nearly orthogonal while relevant items remain positively aligned after bundling and normalization.

### Scoring Model

Hybrid retrieval score is defined as

$$
S(q, v_i) = \lambda_1 \operatorname{sim}(q, v_i) + \lambda_2 \pi(v_i) + \lambda_3 \rho(v_i),
$$

where $\operatorname{sim}$ is cosine similarity, $\pi$ is a metadata prior, $\rho$ is an optional reranking score, and $\lambda_1 + \lambda_2 + \lambda_3 = 1$ with $\lambda_j \ge 0$.

### Quantization Model

If a normalized vector $v$ is quantized component-wise to step size $\Delta$, the quantization error $e = \hat v - v$ satisfies $\|e\|_\infty \le \Delta/2$. This induces a bounded perturbation in similarity scores.

## Error, Noise, and Drift Model

Production operation must account for three error classes:

- `encoder noise`: output variation from model updates or nondeterminism,
- `quantization error`: score perturbation due to compressed storage,
- `index drift`: recall loss caused by stale partitions or cluster assignments.

The measured retrieval score is therefore modeled as

$$
\hat S(q, v_i) = S(q, v_i) + \varepsilon_{enc} + \varepsilon_{quant} + \varepsilon_{index}.
$$

Each component must be either bounded analytically or estimated empirically in the benchmark program.

## Formal Proofs

### Theorem 1 (Associative Capacity Under Collision Control)

Assume stored vectors are isotropic and independent up to weak correlations. If retrieval uses threshold $\tau > 0$ and the union bound over all irrelevant comparisons is required to remain below $\delta$, then it is sufficient that

$$
N \le \frac{\delta}{2}\exp\left(\frac{d\tau^2}{2}\right).
$$

#### Proof

For a fixed query and fixed irrelevant item $v_i$, the spherical concentration bound gives

$$
\Pr[q^\top v_i > \tau] \le 2\exp\left(-\frac{d\tau^2}{2}\right).
$$

Applying a union bound over $N$ irrelevant items yields

$$
\Pr[\exists i : q^\top v_i > \tau] \le 2N\exp\left(-\frac{d\tau^2}{2}\right).
$$

Requiring the right-hand side to be at most $\delta$ gives the stated inequality.

### Theorem 2 (Quantization-Induced Score Error Bound)

Let $q$ and $v$ be unit vectors and let $\hat v = v + e$ with $\|e\|_2 \le \epsilon$. Then the dot-product score perturbation satisfies

$$
|q^\top \hat v - q^\top v| \le \epsilon.
$$

#### Proof

By linearity,

$$
q^\top \hat v - q^\top v = q^\top e.
$$

Applying Cauchy-Schwarz and $\|q\|_2 = 1$ gives

$$
|q^\top e| \le \|q\|_2 \|e\|_2 \le \epsilon.
$$

### Proposition 1 (Convex Metadata Fusion Stability)

If the final ranking score is a convex combination of three bounded scorers, then the combined score remains bounded within the convex hull of the three components.

#### Proof

This follows directly from convexity: if each component lies in $[a,b]$ and the weights are nonnegative summing to one, the weighted sum also lies in $[a,b]$.

## Operational Requirements

- Bundle creation `MUST` record the originating source set and transform parameters.
- Hot-tier cache invalidation `MUST` not silently drop committed items.
- ANN index rebuild operations `MUST` be observable and resumable.
- Recalibration jobs `SHOULD` recompute threshold guidance after encoder or quantization changes.
- Every benchmark or production snapshot `MUST` identify encoder version, HDC transform version, index version, and schema version.

## Benchmark Program

The benchmark program must include:

- exact-search reference runs,
- ANN comparison runs at multiple recall/latency settings,
- ingestion stress tests,
- long-run drift tests after repeated update cycles,
- adversarial tests using semantically similar but non-matching queries,
- bundle retrieval tests with multiple prompts per logical source.

Required outputs include recall@k, latency percentiles, RAM usage, storage amplification, and calibration curves.

## Migration from v1.0

Migration to v2.0 requires:

- dimension upgrade or equivalently justified exception,
- deterministic encoder seeding in CI and benchmark harnesses,
- explicit distinction between hot exact tier and warm ANN tier,
- metadata support for bundle provenance and schema versioning.

## Appendix A: Recommended Profiles

Suggested deployment profiles:

- `local-dev`: $d=1024$, exact search, no quantization.
- `edge-balanced`: $d=1024$, int8 quantization, hybrid exact-plus-ANN.
- `service-scale`: $d=2048$, hybrid search, persistent replicated memory store.

## References

- Kanerva, P. Hyperdimensional Computing.
- Vershynin, R. High-Dimensional Probability.
- Indyk, P., Motwani, R. Approximate nearest neighbors.
