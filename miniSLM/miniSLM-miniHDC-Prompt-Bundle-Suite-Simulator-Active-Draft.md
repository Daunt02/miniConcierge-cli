% miniSLM + miniHDC Prompt-Bundle Suite with Extended Prompt-Bundle Simulator — Active Draft

# Table of Contents

- Purpose
- Draft Status and Intended Use
- Bundle Suite Overview
- Simulator Objectives
- Simulator Architecture
- Mathematical Models
- Experimental Protocols
- Validation, Statistical Tests, and Proofs
- Example Simulation Profiles
- Draft Roadmap
- Appendix

## Purpose

This document is the active working draft for the prompt-bundle suite and the simulator used to evaluate it. The simulator estimates how bundle design, retrieval policy, embedding noise, metadata priors, and downstream scoring interact under controlled workloads.

## Draft Status and Intended Use

This draft is intended for:

- internal design review,
- benchmark implementation,
- simulator feature planning,
- prompt-pack calibration,
- release gating for new bundle versions.

It is not yet a frozen interoperability standard. Fields, metrics, and procedures may evolve as long as changes remain explicitly versioned.

## Bundle Suite Overview

The prompt-bundle suite is a catalog of reusable prompt assets and evaluation labels. Each suite entry should include:

- bundle identifier,
- canonical prompt text,
- optional supporting context,
- vector representation,
- ontology or domain tags,
- evaluation labels,
- release state.

The suite should support both single-task and multi-stage workflows.

## Simulator Objectives

The simulator has five objectives:

1. estimate retrieval quality under controlled perturbations,
2. compare exact and approximate search policies,
3. measure downstream task impact from retrieval quality changes,
4. detect fragile bundles whose effectiveness collapses under small perturbations,
5. generate evidence for bundle promotion or rollback.

## Simulator Architecture

The simulator consists of:

- `workload generator`: produces representative query streams,
- `embedding perturbation module`: injects noise or drift,
- `memory store emulator`: exact, ANN, or hybrid candidate generation,
- `bundle scorer`: evaluates retrieved bundle quality,
- `downstream task scorer`: estimates user-visible task reward,
- `reporter`: emits metrics, confidence intervals, and comparison tables.

Each module should be swappable to support deterministic replay.

## Mathematical Models

### Embedding Noise Model

The baseline noise model is additive isotropic Gaussian perturbation:

$$
	ilde v = v + \eta, \qquad \eta \sim \mathcal{N}(0, \sigma^2 I_d).
$$

After perturbation, vectors may be renormalized before retrieval.

### Retrieval Score Model

For query vector $q$ and bundle vector $b$, the simulated retrieval score is

$$
S(q,b) = \lambda_1 \cos(q,b) + \lambda_2 m(b) + \lambda_3 r(q,b),
$$

where $m(b)$ is a metadata prior and $r(q,b)$ is an optional reranker term.

### Task Reward Model

Downstream reward is modeled as

$$
R = f(\text{retrieval quality}, \text{bundle suitability}, \text{task difficulty}) + \xi,
$$

where $\xi$ captures residual noise from the evaluation harness.

## Experimental Protocols

Experiments should vary:

- embedding noise scale $\sigma$,
- corpus size $N$,
- bundle size distribution,
- similarity threshold,
- top-$k$ cutoffs,
- exact, ANN, and hybrid retrieval modes,
- reranker quality assumptions.

Each experiment should report at minimum:

- recall@k,
- MRR,
- latency percentiles,
- task reward,
- confidence intervals,
- degradation relative to baseline.

## Validation, Statistical Tests, and Proofs

### Theorem 1 (Retrieval Degradation Under Gaussian Noise)

For cosine-similarity retrieval with unit vector $v$ and perturbed vector $\tilde v = v + \eta$, the expected cosine similarity after renormalization satisfies the small-noise expansion

$$
\mathbb{E}[\cos(v, \tilde v)] \approx 1 - \frac{\sigma^2(d-1)}{2d} + O(\sigma^4).
$$

#### Proof Sketch

Expand

$$
\cos(v, \tilde v) = \frac{v^\top(v + \eta)}{\|v\|\,\|v + \eta\|}
$$

around $\eta = 0$. Since $\|v\| = 1$ and $\mathbb{E}[v^\top \eta] = 0$, the linear term vanishes in expectation. The second-order denominator expansion contributes the dominant negative term proportional to $\sigma^2(d-1)/(2d)$.

### Theorem 2 (Sample Complexity for Mean Reward Estimation)

If task reward $R$ is bounded in $[0,1]$, then to estimate $\mathbb{E}[R]$ within additive error $\epsilon$ with confidence at least $1-\delta$, it suffices by Hoeffding's inequality to use

$$
n \ge \frac{1}{2\epsilon^2}\ln\frac{2}{\delta}
$$

simulation runs.

#### Proof

Hoeffding's inequality gives

$$
\Pr\left[\left|\frac{1}{n}\sum_{i=1}^{n} R_i - \mathbb{E}[R]\right| > \epsilon\right] \le 2e^{-2n\epsilon^2}.
$$

Setting the right-hand side to be at most $\delta$ and solving for $n$ yields the result.

### Validation Program

The simulator should include:

- deterministic replay mode,
- known-answer regression cases,
- exact-vs-hybrid comparison tests,
- statistical significance tests across bundle revisions,
- calibration checks against real benchmark traces when available.

## Example Simulation Profiles

### Profile A: Low-Noise Local Retrieval

- $d = 1024$
- $N = 10^4$
- exact search
- $\sigma = 0.01$

### Profile B: Service-Scale Hybrid Retrieval

- $d = 1024$
- $N = 10^6$
- ANN plus exact rerank
- $\sigma = 0.03$

### Profile C: Drift Sensitivity Sweep

- repeated bundle revisions,
- incremental metadata prior changes,
- evaluate reward and recall delta over time.

## Draft Roadmap

- add adversarial perturbation models,
- add cross-encoder reranker simulation,
- add bundle-aging and freshness decay models,
- add RL-style feedback simulation,
- align simulator traces with production observability output.

## Appendix

Suggested simulator config fields:

- `dimension`
- `datasetSize`
- `noiseSigma`
- `retrievalMode`
- `topK`
- `threshold`
- `rerankPolicy`
- `rewardMetric`
