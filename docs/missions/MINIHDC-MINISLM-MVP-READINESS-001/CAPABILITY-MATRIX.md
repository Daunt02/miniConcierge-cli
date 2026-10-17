# miniHDC + miniSLM Capability Matrix

**Mission:** MINIHDC-MINISLM-MVP-READINESS-001  
**Status:** Initial audit map — NOT a verified inventory  
**Baseline:** main@343b7341b47bc9baefe9b9b514bb665653e233b0 (2026-10-17)  
**Rule:** Architecture/spec mentions are leads, not proof. Unless evidence is recorded from code, tests, and reproducible runs, status is UNKNOWN or DOCUMENTED. Do not infer readiness from a class name, roadmap entry, or passing synthetic demonstration.

## 1. Evidence-state vocabulary

| State | Meaning |
|---|---|
| DOCUMENTED | Described in a specification/roadmap; implementation not established |
| CODE_PRESENT | Relevant code exists; behavior not yet verified |
| UNIT_VERIFIED | Focused tests demonstrate the bounded behavior |
| INTEGRATION_VERIFIED | Real components pass a contract/end-to-end test |
| BENCHMARK_VERIFIED | Reproducible measurement with corpus, controls, configuration, hardware, and raw output |
| MVP_ACCEPTED | Required acceptance gates pass for a declared profile and use case |
| DEFERRED | Intentionally outside the MVP slice |
| BLOCKED | Known unmet prerequisite or failure |
| UNKNOWN | Not yet inspected or insufficient evidence |
| CONTRADICTED | Sources or tests conflict; resolve explicitly |

## 2. Initial source anchors to inspect

These are discovered repository leads, not a declaration that every requirement is implemented:

- miniHDC engine: miniHDC/engine.py — search excerpt describes hypervector math, binding, bundling, similarity, int8 quantization, capacity bounds, optional NumPy acceleration.
- miniHDC TUBz engine: miniHDC/tubz.py — search excerpt describes serialization, mmap deserialization, integrity checks, ECDSA-P256 verification, and a vector registry.
- miniHDC subsystem spec: docs/spec/dipf/03_minihdc_semantic_memory_spec.md.
- miniSLM renderer spec: docs/spec/dipf/04_minislm_language_renderer_spec.md.
- Combined FRD: miniSLM/miniSLM-miniHDC-FRD-v1.0.md.
- Combined TRD v1: miniSLM/miniSLM-miniHDC-TRD-v1.0.md.
- Combined TRD v2: miniSLM/miniSLM-miniHDC-TRD-v2.0.md.
- Adapter contract: miniSLM/miniSLM-miniHDC-Adapter-Contract-v1.0.md.
- Architecture/prompt bundle: miniSLM/miniSLM-miniHDC-Full-Architecture-Prompt-Bundle-Pack-v2.0.md.
- Active draft: miniSLM/miniSLM-miniHDC-Prompt-Bundle-Suite-Simulator-Active-Draft.md.
- Loader lead: miniSLM/loader.py.
- Golden run generator lead: scripts/generate_golden_runs.py.
- Existing golden report lead: results/golden_runs_report.md.

Gate 0 must inspect these in full, enumerate their tests and callers, identify superseding versions, and record exact source revisions/hashes. The initial state for capabilities below is deliberately UNKNOWN unless otherwise stated.

## 3. miniHDC-only capabilities

| ID | Capability / bounded application | Required inputs → outputs | Evidence to establish | Primary failure/risk | Initial MVP disposition |
|---|---|---|---|---|---|
| HDC-001 | Hypervector representation and dimension management | values/config → typed vector with dimension/type metadata | engine implementation, edge-case tests, reference vectors | silent dimension/type mismatch | REQUIRED core |
| HDC-002 | Similarity scoring and ranking primitives | query + candidates → scores/ranking | hand-computable tests; numeric stability | misleading score or invalid normalization | REQUIRED core |
| HDC-003 | Binding/composition | typed vectors + role/context → composite representation | algebraic properties and recovery tests | role collision / non-invertible assumptions | OPTIONAL pending utility proof |
| HDC-004 | Bundling/aggregation | vectors + weights → aggregate representation | permutation/weight tests; capacity/noise curves | superposition interference | OPTIONAL pending utility proof |
| HDC-005 | Permutation/order encoding | vector + operation/position → ordered representation | order discrimination and inverse tests | sequence information loss | DEFER unless an MVP workload needs it |
| HDC-006 | Quantization/compression | vector + quantizer profile → compressed vector | score error, recall, memory/CPU measurements | precision loss, unstable thresholds | OPTIONAL; exact baseline first |
| HDC-007 | Associative memory lookup | key/query + memory → ranked candidates | collision/false-positive tests across corpus sizes | capacity claims exceed measured limits | REQUIRED only if proven to power slice |
| HDC-008 | Exact retrieval baseline | query + corpus → exact top-k | correctness reference against independent implementation | faulty “ground truth” | REQUIRED benchmark primitive |
| HDC-009 | Approximate nearest-neighbour retrieval | query + index → approximate candidates | recall vs exact, p50/p95/p99, memory amplification | silent recall regression/index drift | DEFER until measured need |
| HDC-010 | Hybrid exact + ANN retrieval | query + hot/cold tiers → merged ranking | candidate recall, duplicate suppression, deterministic tie-breaks | inconsistent ranking across tiers | DEFER unless corpus scale requires it |
| HDC-011 | Metadata/namespace filtering | query + scope/filter → eligible records | positive and exclusion tests; isolation tests | cross-namespace leakage | REQUIRED if namespaces are exposed |
| HDC-012 | Bundle and component lineage | bundle manifest → parent/child records and provenance | lineage round-trip, partial-update/retrieval tests | orphaned or misattributed components | REQUIRED for bundle use; otherwise defer |
| HDC-013 | Persistence and read-after-write | record → durable retrievable record | restart, crash-point, idempotent insert, recovery tests | acknowledged data loss | REQUIRED for durable MVP |
| HDC-014 | Update/version/supersession | record update → explicit version transition | concurrent update and stale-reader tests | stale result presented as current | REQUIRED for mutable data; otherwise immutable snapshot |
| HDC-015 | Delete/tombstone/retention | delete request → excluded record + audit metadata | tombstone filtering, replay, retention and deletion propagation | deleted data reappears | REQUIRED for persistent user data |
| HDC-016 | Canonical source hash/deduplication | canonical input → stable hash and duplicate disposition | canonicalization tests, cross-version behavior | false dedupe or duplicate growth | REQUIRED for provenance |
| HDC-017 | TUBz serialization/packaging | store/manifest → serialized artifact | format conformance, corruption, version compatibility | malformed or unsafe deserialization | OPTIONAL for MVP unless chosen transport |
| HDC-018 | mmap/zero-copy loading | artifact → bounded-memory view | lifetime, truncation, alignment, concurrent access tests | use-after-close / malformed offset | DEFER until profile proves need |
| HDC-019 | Integrity/signature verification | artifact + trust key → verified/rejected status | tamper tests, key rotation, algorithm/version checks | integrity confused with trust/authority | REQUIRED only if signed artifacts are in slice |
| HDC-020 | Capacity/collision/noise characterization | corpus/workload → capacity and error curves | controlled load/noise experiments, repeated seeds | theoretical bound misrepresented as observed guarantee | REQUIRED readiness evidence |
| HDC-021 | Temporal/episode memory | ordered events → episode retrieval/reconstruction | temporal vs shuffled controls, missing/out-of-order event tests | false causal/sequence inference | EMERGENCE candidate |
| HDC-022 | Conflict/contradiction-aware memory | conflicting records + versions → surfaced conflict/supersession | contradictory fixtures, precedence rules, no silent overwrite | contradiction hidden by score | EMERGENCE candidate; policy stays external |
| HDC-023 | Incremental maintenance/compaction | update stream → consistent index/store | interrupted compaction/rebuild, bounded pause, replay tests | committed items dropped or index diverges | DEFER unless required by MVP |
| HDC-024 | Constrained-device profile | corpus + hardware budget → bounded operation | real target-device peak RSS/latency/storage tests | workstation results extrapolated to edge | DEFER until target profile selected |

## 4. miniSLM-only capabilities

| ID | Capability / bounded application | Required inputs → outputs | Evidence to establish | Primary failure/risk | Initial MVP disposition |
|---|---|---|---|---|---|
| SLM-001 | Runtime/model inventory | installed models/providers/config → declared runtime catalogue | loader/config/model-file inspection | “SLM” label masks missing model | REQUIRED audit |
| SLM-002 | Text/structured-content canonicalization | content + schema → canonical payload | Unicode, whitespace, ordering, malformed-input tests | semantically different inputs collapse | REQUIRED if encode/store path uses it |
| SLM-003 | Embedding/semantic encoding | content + pinned model/seed → vector + metadata | actual model provenance, determinism, quality tests | mock/rule-based output presented as learned embedding | REQUIRED only for semantic slice |
| SLM-004 | Deterministic projection/encoder fallback | input + seed/version → stable representation | source inspection and independent reproducibility | projection mistaken for semantic model | OPTIONAL fallback, clearly typed |
| SLM-005 | Local inference/offline execution | request + local weights/runtime → result | network-disabled run, licence/runtime audit | hidden remote dependency | REQUIRED if local-first claim is made |
| SLM-006 | Model/provider routing | request/profile → selected provider/model | routing table tests, provider-offline tests | accidental external call or silent provider change | OPTIONAL; no external call in initial MVP |
| SLM-007 | Classification/intent routing | content → class + confidence + provenance | labelled holdout, calibration, confusion matrix | overconfident misclassification | OPTIONAL advisory capability |
| SLM-008 | Reranking | candidates + query/context → reordered candidates | NDCG/MRR/recall and ablation tests | ranking gains are corpus leakage | OPTIONAL; compare against no-rerank |
| SLM-009 | Structured decoding/schema masking | schema + context → typed output | malformed/adversarial output, schema property tests | invalid output passes downstream | REQUIRED only if structured output is in slice |
| SLM-010 | Controlled-language renderer | evidence object → capsule/dossier/rendered artifact | grammar/schema/citation and deterministic-repeat tests | fluent text invents unsupported facts | DEFER unless a real consumer requires it |
| SLM-011 | Citation/evidence binding | claims + source map → claim-linked output | missing/false source IDs and confidence mismatch tests | fabricated provenance | REQUIRED for evidence-linked synthesis |
| SLM-012 | Confidence calibration and abstention | prediction + calibration data → confidence/abstain | ECE/Brier/coverage-risk curves on holdout | score treated as probability without calibration | REQUIRED for threshold-based decisions |
| SLM-013 | Prompt/template/model version pinning | request + config → output plus full version metadata | repeat-run and cross-version regression | irreproducible outputs | REQUIRED for auditability |
| SLM-014 | Timeout/cancellation/resource budget | request + budget → result or bounded failure | slow model, OOM, cancellation and queue tests | stuck process or resource starvation | REQUIRED |
| SLM-015 | Safe fallback behavior | model failure → typed fallback or explicit unavailable | injected model/provider failure tests | fallback silently changes semantics | REQUIRED if fallback exists |
| SLM-016 | Prompt injection/untrusted input resistance | hostile input + retrieval context → bounded output | attack fixtures and information-flow tests | retrieved instructions override policy | REQUIRED for any retrieved text passed to a model |
| SLM-017 | Model licensing/supply-chain provenance | model identifier/weights → licence/hash/source record | licence audit, checksum, version manifest | unlawful or untraceable model distribution | REQUIRED before packaging/distribution |
| SLM-018 | Quantization/runtime acceleration | model + precision/runtime → output | quality/latency/RAM comparison per hardware | quality regressions hidden by speed | DEFER until measured need |
| SLM-019 | Language/semantic generalization | held-out paraphrases/domains → stable intent/meaning | out-of-distribution and lexical baseline tests | benchmark overfit | EMERGENCE candidate |
| SLM-020 | Controlled recursive planning support | bounded task graph → proposal only | cap enforcement, termination, ablation, cost tracking | runaway loops or authority leakage | DEFER; not an MVP prerequisite |

## 5. Combined miniHDC + miniSLM capabilities

| ID | Capability / bounded application | Required inputs → outputs | Evidence to establish | Primary failure/risk | Initial MVP disposition |
|---|---|---|---|---|---|
| INT-001 | Canonical encode-store-retrieve path | source → encoded vector → HDC record → ranked retrieval | real components, pinned corpus, sealed replay | docs-only integration | REQUIRED vertical-slice candidate |
| INT-002 | Stable adapter contract | versioned request → typed response/error | contract tests against actual implementations | contract drift or adapter bypass | REQUIRED |
| INT-003 | Model/vector compatibility | vector + model/dimension/normalization metadata → accepted/rejected | mismatch and migration tests | comparing incompatible vector spaces | REQUIRED |
| INT-004 | Bundle-aware prompt/context memory | bundle sources → component and bundle retrieval | lineage and component-level relevance tests | context leakage across bundle boundaries | OPTIONAL; strong candidate |
| INT-005 | Semantic retrieval with metadata constraints | query + namespace/category/filters → scoped candidates | recall and strict filter-exclusion tests | semantically relevant but forbidden record returned | REQUIRED if scoped retrieval is MVP |
| INT-006 | Hybrid ranking with calibrated threshold | query + candidates + metadata → ranked/abstain result | exact/no-rerank baselines, calibration curves | score fusion creates false confidence | DEFER until measured |
| INT-007 | Evidence-linked synthesis | retrieved records → structured answer/proposal with claim IDs | citation coverage and unsupported-claim tests | model fabricates source support | OPTIONAL; no unsupported claims accepted |
| INT-008 | Reproducible retrieval receipt | request + config + candidates → hash-linked evidence | repeat/replay and hash verification | insufficient metadata to reproduce | REQUIRED |
| INT-009 | Model/store degraded operation | component failure → explicit unavailable/partial result | fault injection for each dependency | silent stale cache or unsafe fallback | REQUIRED |
| INT-010 | Memory/encoder recalibration | changed model/threshold/index → versioned calibration | old/new corpus evaluation and rollback test | old vectors mixed with new space | REQUIRED before model/index upgrades |
| INT-011 | Memory-guided task/context proposals | mission context → relevant evidence and proposed next context | usefulness ablation, no-authority negative tests | retrieved content treated as authorization | OPTIONAL advisory |
| INT-012 | Temporal and relational reasoning substrate | episodes/relations → reconstructed context | sequence and relation controls; error bounds | associative proximity mistaken for causality | EMERGENCE candidate |
| INT-013 | Cross-mission learning/reuse | prior receipts/context → reusable evidence bundle | isolation, provenance, freshness and opt-out tests | stale/poisoned context crosses missions | EMERGENCE candidate |
| INT-014 | Adaptive retrieval by workload | task profile → bounded retrieval strategy | fixed workload comparison, drift monitoring | unstable or unexplainable strategy shifts | DEFER |
| INT-015 | Low-resource combined mode | small model + quantized HDC → bounded-memory retrieval | target hardware measurements and quality controls | untested assumptions about phone RAM/latency | DEFER pending selected profile |

## 6. miniSuite-wide applications and integration contracts

| ID | Consumer/domain | Candidate application of HDC/SLM | Required boundary and proof | Initial disposition |
|---|---|---|---|---|
| SUITE-001 | miniConcierge lifecycle | Mission-scoped context retrieval and structured proposals before deterministic gates | request correlation, bounded payload, explicit advisory type, no lifecycle bypass | REQUIRED integration target |
| SUITE-002 | miniMission | Retrieve prior mission templates, dependencies, acceptance criteria, and similar receipts | mission identity/scope filters; stale-version warning | OPTIONAL |
| SUITE-003 | miniQueue | Rank context or explain relevance for queue items; never grant priority authority by semantic score alone | queue policy remains canonical; explainable score and tie-break | DEFER unless current queue uses it |
| SUITE-004 | miniGovern | Supply evidence/context to a policy evaluation | policy engine remains sole authority; test that HDC/SLM cannot mint grants | REQUIRED negative boundary test; not policy implementation |
| SUITE-005 | SENTINEL | Retrieve policy/evidence references and propose schema-valid analysis | deterministic validators and explicit decision owner | OPTIONAL advisory |
| SUITE-006 | miniBuild | Resolve capability/documentation context for DAG compilation | manifest remains authoritative; semantic match is suggestion only | OPTIONAL |
| SUITE-007 | miniForge | Retrieve format/adapter examples and prior build evidence | registry/format validator remains authoritative; provenance on every reused artifact | OPTIONAL |
| SUITE-008 | miniGit | Find related changes, mission receipts, source lineage, and regression context | commit SHA/path/version anchors; no semantic inference changes Git truth | OPTIONAL |
| SUITE-009 | Ledger/sealed receipts | Index receipts for semantic lookup while retaining canonical ledger truth | hash-chain verification and source-of-truth distinction | REQUIRED only if receipt retrieval is in vertical slice |
| SUITE-010 | miniMuse | Intake/observation summarization and memory retrieval | optional, unprivileged, non-blocking; no authority implication | OPTIONAL, never required for core proof |
| SUITE-011 | miniTransfer | Package versioned HDC/SLM evidence or proposals for transport | typed envelope, schema/version, scope, integrity, replay controls | DEFER until transport use case selected |
| SUITE-012 | .tubz ecosystem | Package capability manifests, prompt bundles, HDC records, or inference profiles | manifest/schema version, signature verification, compatibility and rollback | OPTIONAL; distinguish file format from capability |
| SUITE-013 | Product/project consumers | Domain-specific retrieval/classification/semantic context | consumers remain outside miniSuite core registry where they are separate projects; adapter and tenant isolation | DEFER until canonical consumer list verified |
| SUITE-014 | Telemetry/observability | Retrieval quality, latency, model health, drift, and resource metrics | no sensitive prompt leakage; correlation IDs; cardinality limits | REQUIRED operational evidence |
| SUITE-015 | Install/build/capability registry | Declare HDC/SLM capabilities and dependencies | registration ≠ installed ≠ instantiated ≠ verified ≠ authorized | REQUIRED metadata semantics; install/execution not in this mission |
| SUITE-016 | Security/privacy/retention | Namespace isolation, data minimization, deletion propagation, poisoned-memory controls | threat model, adversarial tests, audit events | REQUIRED before non-synthetic/user data |
| SUITE-017 | UI/UX/cockpit | Inspect memory, model profile, source provenance, retrieval candidates, and degraded state | read-only truthful status, no implied readiness/authority | DEFER; polished UI is not MVP gate |
| SUITE-018 | Recursive/swarm workflows | Retrieve prior state and supply bounded proposals to planning loops | fixed depth/fanout/iteration/resource caps and explicit authority gates | DEFER; prove basic path first |

## 7. Application catalogue by operating pattern

| Pattern | miniHDC contribution | miniSLM contribution | Combined value hypothesis | MVP stance |
|---|---|---|---|---|
| Semantic memory | store, associate, retrieve, retain provenance | encode input/query into compatible representation | reusable contextual recall | Candidate core |
| Prompt-bundle library | represent and retrieve bundle/component links | encode prompts and optionally classify/rerank | retrieve reusable prompt assets with lineage | Candidate optional |
| Evidence dossier/capsule | preserve source IDs, claims, relationships, versions | render schema-constrained output with claim references | evidence-linked synthesis | Later unless MVP consumer is confirmed |
| Mission memory | retrieve prior mission facts, receipts, failures | classify intent and form structured proposal | less repeated context and better mission continuity | Candidate optional |
| Temporal episode recall | encode ordered events/associations | interpret query and reconstruct a proposal | sequence/state reconstruction | Research only until reproduced |
| Contradiction-aware knowledge | retain competing versions and lineage | classify conflict candidates and explain them | explicit conflict surfacing rather than silent overwrite | Research/optional |
| Local/edge assistant | compact memory representation and bounded storage | local model/classifier or deterministic fallback | useful offline context with controlled RAM | Requires device-specific evidence |
| Controlled DSL/ALPomega support | retrieve grammar/examples/versioned symbols | parse/classify/render proposals where implementation supports it | context-aware language assistance | Consumer and code evidence required |
| Capability resolution | retrieve descriptions/examples | rank semantic matches | candidate discovery beyond exact names | Suggestions only; manifest is authority |
| Audit/replay | index evidence and related receipts | normalize or summarize evidence without changing truth | faster investigation with reproducible provenance | Receipt truth remains ledger-based |
| Recursive planning | retrieve state/history | produce bounded next-step proposals | potentially better context across iterations | Not an MVP prerequisite |
| Learning from feedback | retain outcome-linked examples | calibrate/rank based on labelled outcomes | measurable improvement across missions | Requires privacy, drift, and data-quality controls |

## 8. Cross-cutting nonfunctional matrix

| ID | Dimension | Acceptance evidence | Gate |
|---|---|---|---|
| NFR-001 | Determinism/reproducibility | fixed input/config/model/index yields repeatable output within declared tolerance; hashes recorded | Gates 1–4 |
| NFR-002 | Retrieval quality | recall@1/@5/@10, precision/MRR, exact-search baseline, confidence intervals where feasible | Gates 1, 3, 5 |
| NFR-003 | Latency | cold/warm p50/p95/p99 and throughput on declared hardware/corpus | Gates 1–5 |
| NFR-004 | Memory/storage | peak RSS, steady RAM, disk, raw vector bytes, index amplification, model load | Gates 1–5 |
| NFR-005 | Failure recovery | restart, interrupted write, rebuild, corruption, timeout, OOM, provider absence | Gates 1–4 |
| NFR-006 | Isolation/privacy | namespace/tenant exclusion tests, retention and deletion propagation, no cross-scope leakage | Gates 1–4 |
| NFR-007 | Supply chain/licensing | model/weights/provider licence, checksum, version and provenance | Gate 2 |
| NFR-008 | Observability | structured logs, counters, histograms, request IDs, model/index/config versions, no sensitive-content leakage | Gates 2–4 |
| NFR-009 | Compatibility | contract/schema version negotiation, migration and rollback tests | Gate 3 |
| NFR-010 | Authority separation | negative tests show proposals and retrieved memories cannot create grants, execute missions, or bypass SENTINEL | Gate 4 |
| NFR-011 | Bounded compute | enforce deadlines, cancellation, max records/tokens/nodes/fanout/iterations, and explicit budgets | Gates 2–5 |
| NFR-012 | Evidence integrity | hash-linked corpus/config/output/test logs; receipt can be independently checked | Gates 3–6 |

## 9. Known specification tension to resolve

The combined FRD v1.0 specifies p99 below 50 ms at baseline corpus size. The combined TRD v2.0 proposes p50 below 10 ms at 100,000 vectors and p99 below 75 ms at 1,000,000 vectors, plus no more than 2% relative recall degradation for ANN compared with exact search. These targets are not directly comparable because workload/profile definitions differ. Do not report pass/fail until Gate 0 maps the intended profile and Gate 1/3 pins corpus, hardware, query mix, warm/cold state, and measurement method.

The FRD describes Encode/Store/Retrieve, bundle-aware storage, metadata filtering, lifecycle management, and administrative inspection. The adapter contract describes Encode/Insert/Query/Delete/GetRecord/GetHealth. Gate 3 must map naming and semantic differences explicitly; do not create duplicate operations merely to preserve inconsistent labels.

The renderer spec describes controlled-language outputs, schema masks, citation checks, and deterministic rendering. This is a distinct miniSLM capability from semantic embedding and must not be treated as proof that the local inference/embedding runtime exists or is production-ready.

## 10. Initial MVP shortlist — provisional only

1. HDC-001/002/008/011/013/016: typed representation, similarity, exact baseline, required scope filters, durable persistence, stable source hashes.
2. SLM-001/002/003/013/014/015: honest runtime inventory, canonicalization, a verified encoder (or explicitly typed deterministic fallback), pinned versions, bounded failure and fallback.
3. INT-001/002/003/008/009: real encode-store-retrieve path, stable adapter, compatibility validation, reproducible evidence receipt, explicit degraded mode.
4. SUITE-001/004/010/014/016: miniConcierge integration, authority-separation tests, optional miniMuse, observability, privacy/security controls.
5. One scratch-only, synthetic-corpus mission; no miniCube, no external provider, no deployment, no user-data ingestion.

This shortlist is not accepted until Gate 0 confirms implementation and the user authorizes a bounded slice. Any required capability found absent becomes a blocker, not an excuse to mark the matrix green.

## 11. Emergence register template

| Candidate ID | Hypothesis | Null/control | Corpus + parameters | Repeated trials | Measured effect | Counterexamples/failures | Status | Next test |
|---|---|---|---|---|---|---|---|---|
| EM-001 | HDC bundling preserves useful relational context beyond a flat embedding | exact retrieval, no bundling, shuffled relations | TBD at Gate 5 | NOT RUN | NOT MEASURED | NOT INSPECTED | UNKNOWN | Define task and labelled corpus |
| EM-002 | Ordered encodings recover event order/state transitions | shuffled sequence, lexical baseline | TBD at Gate 5 | NOT RUN | NOT MEASURED | NOT INSPECTED | UNKNOWN | Define order-sensitive benchmark |
| EM-003 | Combined HDC+SLM improves retrieval utility over SLM-only | no-HDC and exact-search baselines | TBD at Gate 5 | NOT RUN | NOT MEASURED | NOT INSPECTED | UNKNOWN | Controlled ablation |
| EM-004 | Conflict-aware memory surfaces superseded/contradictory facts | latest-only and score-only controls | TBD at Gate 5 | NOT RUN | NOT MEASURED | NOT INSPECTED | UNKNOWN | Define precedence-labelled corpus |
| EM-005 | Quantized edge profile retains acceptable quality under bounded RAM | full precision, smaller corpus, no ANN | target hardware TBD | NOT RUN | NOT MEASURED | NOT INSPECTED | UNKNOWN | Select hardware/profile first |
| EM-006 | Mission-conditioned recall reduces repeated context without harming correctness | no memory, lexical retrieval, random context | TBD at Gate 5 | NOT RUN | NOT MEASURED | NOT INSPECTED | UNKNOWN | Define task success and contamination controls |

## 12. Decision rules

- Missing evidence is UNKNOWN, never PASS.
- A spec-level MUST is a requirement; it is not evidence that the code implements it.
- A passing unit test is not integration evidence; integration success is not a scale benchmark.
- A retrieval score is not calibrated confidence unless validated against labelled outcomes.
- Integrity/signature validity is not policy approval or execution authority.
- Semantic similarity is not identity, causal proof, permission, or freshness.
- miniHDC/miniSLM output is advisory; miniGovern/SENTINEL and the canonical authorization procedure remain the authority boundary.
- The MVP does not require every listed capability. It requires an honest map of all of them and a tested, narrow slice.
