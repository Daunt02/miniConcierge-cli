# MINIHDC-MINISLM-MVP-READINESS-001

**Status:** PROPOSED — NOT AUTHORIZED FOR IMPLEMENTATION OR RUNTIME EXECUTION  
**Mission class:** Architecture discovery, capability inventory, evidence audit, readiness assessment  
**Scope:** miniHDC, miniSLM, their integration, and contracts with miniSuite  
**Repository baseline inspected:** main@343b7341b47bc9baefe9b9b514bb665653e233b0 (2026-10-17)  
**Companion artifact:** CAPABILITY-MATRIX.md in this mission directory

## 1. Objective

Determine whether miniHDC and miniSLM are ready to support the miniSuite MVP, individually and together, by reconciling implementation, contracts, tests, benchmarks, historical design documents, integration call sites, and end-to-end evidence. Unearth and classify latent or emergent capabilities without promoting architectural claims, prototypes, names, or synthetic demonstrations into verified product behavior.

The output is an evidence-backed readiness decision and a staged path to MVP inclusion—not a broad implementation mandate. Identify the smallest credible vertical slice that demonstrates utility while preserving the full capability map for later activation.

## 2. Governing principles and hard boundaries

1. **Evidence outranks narrative.** A specification is a requirement, not proof of implementation. A module or test file is not proof of production behavior. A benchmark claim is not accepted until harness, corpus, configuration, raw output, and repeatability are inspectable.
2. **No implied authority.** miniHDC may retain, retrieve, associate, summarize, and expose provenance; miniSLM may encode, classify, rank, route, render, and propose. Neither subsystem grants authority, approves policy, authorizes a mission, or executes work.
3. **Separate evidence states.** Each capability must be classified as DOCUMENTED, CODE_PRESENT, UNIT_VERIFIED, INTEGRATION_VERIFIED, BENCHMARK_VERIFIED, MVP_ACCEPTED, DEFERRED, BLOCKED, UNKNOWN, or CONTRADICTED. Do not collapse these into a generic “done.”
4. **Preserve miniSuite boundaries.** miniConcierge remains the deterministic lifecycle/orchestration surface; miniGovern/SENTINEL own authority and policy decisions; miniMission/miniQueue represent governed work and scheduling; miniBuild/miniForge compile/build artifacts where applicable; miniGit and sealed receipts preserve provenance. miniMuse is an optional intake/observation surface, not a prerequisite to proving the core path.
5. **MVP excludes miniCube.** Do not make miniCube a required dependency or execution component of this mission. Prove contracts and governed integration without reopening the miniCube project. Any future executor is a separately gated integration.
6. **No live side effects.** Use offline fixtures, clearly labelled synthetic corpora, scratch directories, and deterministic replay. No external model/API spend, provider calls, deployments, user-data ingestion, repository-wide writes, or autonomous execution without separate explicit authorization.
7. **Inspect before edit.** Start read-only. Do not refactor unrelated modules. Keep eventual implementation slices bounded and independently reviewable.
8. **Emergence is a hypothesis, not a status.** Unexpected behavior is a discovery candidate until independently reproduced, characterized, and shown to generalize beyond one fixture or prompt.

## 3. Questions to answer

### 3.1 miniHDC independently

- Which representations and operations are actually implemented: binary/bipolar/dense hypervectors, binding, bundling, permutation, similarity, quantization, associative lookup, temporal/sequence operations, sparse or structured encodings?
- Which operations are mathematically specified, implemented, tested, and independently benchmarked?
- Does it provide persistent memory, stable identifiers, canonical source hashes, provenance/lineage, versioning, tombstones, retention, replay, compaction, and integrity checks—or are some only proposed?
- Which retrieval modes exist in code: exact, ANN, hybrid, metadata-filtered, bundle/component, temporal, namespace-scoped, or graph-like traversal?
- What are actual memory costs, indexing amplification, latency, recall, collision/false-positive rates, and behavior under noise, capacity saturation, quantization, and repeated updates?
- Which capabilities run on constrained/edge devices versus workstation/service profiles? Distinguish RAM-resident data, disk persistence, mmap, optional NumPy acceleration, and unverified SIMD/GPU claims.
- Can each result explain why it was retrieved, its source/version, and whether it is stale, superseded, tombstoned, or uncertain?

### 3.2 miniSLM independently

- Which encoders, local models, tokenizers, classifiers, structured decoders, model profiles, routing rules, and fallbacks exist and run without network access?
- Is miniSLM a compact learned model, embedding/classification runtime, controlled-language renderer, model router, or several components sharing a name? Decompose rather than assume a single implementation.
- What is learned versus deterministic rules, seeded projection, templates, lookup tables, heuristic ranking, or remote-provider delegation?
- Are output, seed, model/tokenizer version, prompt template, normalization, runtime/provider, quantization, and configuration captured for reproducibility?
- How are timeouts, OOM, unsupported models, invalid structured output, confidence calibration, abstention, prompt injection, untrusted input, and model drift handled?
- Can miniSLM produce machine-valid proposals with explicit uncertainty and provenance while being unable to authorize or execute them?

### 3.3 Combined miniHDC + miniSLM

- Is the actual data path implemented end-to-end: canonicalize → encode → HDC transform/bundle → persist → retrieve → rank/filter → return provenance-rich result?
- Does the adapter contract work across real implementations, or only exist as a written interface?
- Are dimensions, model/encoder versions, seeds, normalization, namespaces, metadata schema, bundle lineage, and index versions validated across the boundary?
- Does HDC improve retrieval utility, memory footprint, robustness, latency, or sequence/association behavior against miniSLM-only and exact-search baselines? Test each claim; do not assume synergy.
- Does the combined path degrade safely if model, store, index metadata, or bundle is unavailable/corrupt, or confidence is below threshold?
- Can a sealed receipt reproduce source records, transform/model versions, candidates, scores, thresholds, and final result?

### 3.4 miniSuite as a whole

- Which miniSuite contracts consume or publish HDC/SLM capabilities today, and which are only mentioned in architecture documents?
- What is the minimal path through miniConcierge, miniMission/miniQueue, miniGovern/SENTINEL, miniBuild/miniForge if needed, miniGit/receipt ledger, and HDC/SLM that proves value without miniCube?
- Can consumers use one canonical interface instead of duplicating encoders, stores, registries, ranking logic, provenance formats?
- Are capability discovery, version negotiation, namespace scope, budget enforcement, observability, and degraded-mode behavior consistent?
- Which latent capabilities are suite primitives, subsystem internals, adapters, or product-level applications?

## 4. Work plan and gates

### Gate 0 — Corpus and implementation inventory (read-only)

Enumerate relevant source files, tests, fixtures, benchmarks, schemas, configuration, contracts, historical specs, roadmap items, and integration call sites. Build a source-of-truth map with canonical path, revision/hash, status, precedence/supersession, ownership boundary, and evidence quality. Search for duplicate or contradictory implementations and overloaded names. Resolve document precedence from explicit version/status metadata; do not silently select the most convenient claim. Produce a gap list and matrix; uninspected files remain UNKNOWN, not absent.

**Exit:** reproducible inventory, contradictions listed, every matrix row sourced or explicitly marked as an evidence gap.

### Gate 1 — miniHDC independent capability audit

Trace vector math, binding/bundling, similarity, quantization, serialization, integrity/signatures, store lifecycle, persistence, retrieval, metadata filters, and provenance. Check numerical properties and determinism against small reference vectors with hand-computable expected outputs. Test collisions, correlated vectors, empty/zero vectors, dimension mismatch, NaN/Inf, malformed payloads, quantization boundaries, capacity saturation. Measure exact retrieval before comparing approximate/hybrid modes. Audit persistence/recovery, duplicate identifiers, idempotent replay, tombstones, stale index/version handling, and crash points.

**Exit:** report separates mathematical support, implementation, and measured behavior; failed/untested claims remain visible.

### Gate 2 — miniSLM independent capability audit

Enumerate model/provider adapters, model files, tokenizers, encoder/classifier/router/decoder implementations, runtime requirements, licences, and fallbacks. Establish a no-network baseline and identify tests that silently use remote services or mocks. Test pinned model/config/seed repeatability, structured-output validity, confidence calibration, abstention, invalid inputs, truncation, prompt injection, timeout, OOM, unavailable model, fallback activation. Classify outputs as embedding, classification, ranking, generated text, structured proposal, or provider response; record whether each is learned, rule-based, template-based, or remote. Verify uncertainty cannot bypass miniGovern/SENTINEL.

**Exit:** model/runtime inventory has reproducible evidence, resource envelope, licence/operational constraints, and failure disposition.

### Gate 3 — Adapter and combined-path conformance

Test adapter operations Encode, Insert, Query, Delete, GetRecord, and GetHealth. Add batch/stream operations only if implementation and MVP need justify them. Validate contract versions, schema rejection, dimensions/normalization, idempotency, read-after-write, version conflicts, retry semantics, and tombstone filtering. Run encode/store/query/update/delete/restart/replay flows with a pinned corpus. Compare HDC retrieval with exact-search and miniSLM-only baselines. Preserve source IDs/hashes, model and transform versions, index version, thresholds, scores, timing, namespace, and correlation ID. Inject failures at every boundary and prove deterministic, fail-closed degradation.

**Exit:** repeatable offline end-to-end harness emits a sealed result bundle sufficient to reproduce the run.

### Gate 4 — miniSuite integration and application map

Map actual references and call sites in miniConcierge, miniMuse, miniMission/miniQueue, miniGovern/SENTINEL, miniBuild/miniForge, miniGit, ledger/receipt, and relevant .tubz contracts. Distinguish required MVP dependencies from optional adapters and future consumers; diagrams and roadmap mentions are not active integration evidence. Validate one bounded, authorized, scratch-only miniConcierge mission that reads/writes only its test corpus, obtains context/retrieval proposals, passes policy gates, and emits a verifiable receipt—without miniCube. HDC/SLM output remains advisory. Test core path without miniMuse and external providers.

**Exit:** dependency graph and one governed vertical slice have evidence; optional components can be removed without collapsing the core path.

### Gate 5 — Emergence discovery and classification

Run hypothesis-driven experiments for:
- compositional binding/bundling and relational retrieval;
- temporal/ordered episode recall and state-transition reconstruction;
- context compression and retrieval across paraphrase/noise;
- conflict-aware memory, contradiction detection, and supersession;
- adaptive threshold/calibration by namespace or task;
- hybrid ranking and uncertainty-aware abstention;
- prompt-bundle reuse, controlled-language rendering, evidence-linked synthesis;
- low-resource/edge operation, quantization, incremental updates, bounded RAM;
- cross-mission reuse, causal/sequence hints, task-conditioned retrieval;
- recursive/iterative planning support with hard depth/fanout/iteration and compute budgets;
- privacy boundaries, tenant isolation, deletion propagation, poisoned-memory resistance.

For every candidate record hypothesis, null hypothesis, controls, corpus, parameters, repeated trials, effect size, failures, cost, and independent reproduction. Use shuffled-label, random-vector, no-HDC, no-SLM, exact-search, and simple lexical baselines where relevant. A surprising single result is not an emergent capability.

**Exit:** each candidate is REPRODUCED, PROMISING_UNVERIFIED, NOT_REPRODUCED, or OUT_OF_SCOPE, with artifacts and next experiment.

### Gate 6 — MVP readiness ruling

Publish one disposition:
- READY_FOR_BOUNDED_MVP: all critical gates pass for the explicitly scoped slice;
- READY_WITH_BLOCKERS: slice is viable but named blockers remain;
- NOT_READY: safety, correctness, provenance, or utility bar fails;
- INSUFFICIENT_EVIDENCE: source or benchmark evidence is missing.

Include capability IDs, evidence links/hashes, commands/environment, unresolved contradictions, limitations, rollback, and smallest next authorized slice. A readiness ruling does not authorize implementation, deployment, model downloads, provider calls, or autonomous execution.

## 5. Required artifacts

1. CAPABILITY-MATRIX.md — capability inventory across each subsystem, combined operation, and miniSuite applications.
2. SOURCE-AND-CONTRADICTION-REGISTER.md — canonical docs/code/tests, precedence, duplicate claims, supersession, unknowns.
3. BENCHMARK-PROTOCOL.md — corpora, baselines, workloads, metrics, repeatability, resource profiles.
4. CONFORMANCE-AND-FAILURE-TESTS.md — contract tests, adversarial cases, fault injection, expected fail-closed behavior.
5. APPLICATION-AND-DEPENDENCY-MAP.md — individual, combined, and suite-wide use cases mapped to actual consumers/contracts.
6. EMERGENCE-REGISTER.md — hypotheses and experiment outcomes, including negative results.
7. MVP-READINESS-REPORT.md — final evidence-backed ruling, scope, blockers, next gate.
8. Sealed evidence bundle with source revision, environment, corpus hashes, configs, logs, benchmark results, and report hashes.

## 6. Matrix schema

Every capability row includes stable ID/layer, bounded behavior/application, input/output contract, source paths and exact implementation/test evidence, evidence state/confidence, dependencies/consumers, authority/security classification, provenance guarantees, resource profile and measured performance (or NOT MEASURED), failure behavior, MVP disposition (REQUIRED/OPTIONAL/DEFER/BLOCKED/UNKNOWN), and acceptance test/evidence artifact.

## 7. Initial acceptance criteria

- [ ] Full corpus search covers code, tests, fixtures, schemas, contracts, docs, benchmarks, configuration, and integrations.
- [ ] Every capability has distinct implementation and verification states.
- [ ] miniHDC is tested against reference math and storage/retrieval lifecycle cases.
- [ ] miniSLM model/runtime/provider claims are separated from rules, mocks, templates, and remote calls.
- [ ] Adapter conformance passes with version, idempotency, error, and provenance assertions.
- [ ] Combined retrieval is compared against exact-search, miniSLM-only, and simple baseline controls.
- [ ] Fault injection proves no silent data loss, stale-result mislabeling, or unsafe fallback.
- [ ] No memory/model output can grant authority or execute work.
- [ ] One scratch-only miniConcierge vertical slice is reproducible without miniCube, miniMuse, or external model provider.
- [ ] Benchmarks include latency percentiles, throughput, RAM/peak RSS, storage amplification, retrieval quality, failure rate, and reproducibility.
- [ ] Emerging capabilities are hypothesized, controlled, repeated, and classified.
- [ ] Contradictions, missing evidence, licensing questions, and unresolved decisions are explicit.
- [ ] Final ruling identifies one next bounded slice and does not imply implementation authorization.

## 8. Benchmark guardrails and provisional targets

Do not treat design-document targets as demonstrated performance. Reconcile v1.0/v2.0 requirements and select a profile before measurement.

- Correctness: zero authority/provenance violations; zero silent corruption; deterministic replay for fixed deterministic inputs and pinned versions.
- Retrieval: compare recall@1/@5/@10 and precision/MRR against exact search on the same corpus. For ANN, test the TRD v2.0 target of no more than 2% relative recall degradation rather than assuming it.
- Latency: measure cold/warm p50/p95/p99. TRD v2.0 proposes p50 <10 ms at 10^5 vectors and p99 <75 ms at 10^6; FRD v1.0 says p99 <50 ms at baseline. Resolve profile-specific target conflict before claiming pass.
- Resources: measure peak RSS, steady RAM, disk, raw vector payload, index amplification, model load, CPU/GPU use on declared hardware. Constrained-device claims require measurements on that device.
- Reliability: test restart/recovery, idempotent replay, compaction, index rebuild, partial write, model unavailable, corrupt record, and interrupted benchmark.
- Speed modes: if SUPER_SPEED/LAZY/KAIROS or equivalents exist, compare identical workloads and safety gates. No mode may trade authority, provenance, correctness, or verification for speed. Treat ≥15% p95 improvement as a hypothesis until workload and baseline are fixed.
- Bounded recursive experiments: if recursion is relevant, initial caps are depth=3, nodes=25, fanout=3, iterations=12; test enforcement and termination. Do not add recursion to MVP merely because possible.

## 9. Explicit non-goals

- Rewriting miniHDC or miniSLM before evidence review.
- Training a new foundation model or claiming emergent intelligence from demos.
- Making blockchain, swarm autonomy, broad catalog activation, polished UI/cockpit, or remote execution prerequisites.
- Introducing a second canonical vector store, encoder, policy engine, or provenance format.
- Adding miniCube to MVP scope or reopening postponed phone/Codespaces execution.
- Treating registered, specified, present, eligible, or benchmarked capabilities as production authorization.

## 10. Risk register

| Risk | Failure mode | Required control |
|---|---|---|
| Specification inflation | Documents claim more than code/tests support | Evidence-state taxonomy and crosswalk |
| Capability duplication | Encoders, stores, adapters, schemas diverge | Canonical ownership/contract map |
| False emergence | Correlation or leakage mistaken for capability | Controls, ablations, repeated trials |
| Silent retrieval degradation | ANN, quantization, or drift returns plausible wrong results | Exact baseline, calibration, adversarial tests |
| Model opacity | SLM label conceals rules, mocks, remote providers, or unpinned weights | Runtime provenance and offline tests |
| Authority leakage | Retrieved memory/model output treated as approval | Typed advisory output and negative tests |
| Provenance gaps | Results cannot be reproduced/audited | Hash-linked source/config/version/receipt chain |
| Resource overrun | Index/model/recursive tasks exceed limits | Budgets, load tests, admission checks, cancellation |
| Scope explosion | Latent ideas become MVP dependencies | Required/optional/defer labels and one vertical slice |
| Document contradiction | Older claims silently override retractions | Explicit precedence register |

## 11. Current disposition

This creates a readiness mission and evidence plan only. It does not claim either subsystem is MVP-ready, declare any emergent capability verified, or authorize implementation/execution. First action after mission authorization is Gate 0: read-only corpus and implementation inventory.
