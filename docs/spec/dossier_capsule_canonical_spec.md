# Dossier & DigestCapsule – Canonical Technical Specification
**Version:** 1.0-0 | **Date:** 2026-08-07 | **Authors:** MiniSuite Architecture WG, Google AntiGravity, OpenAI SLM Team

> **Scope** – This document defines, in a deterministic-first manner, the end-to-end pipeline that produces the **DigestCapsule Core** (short-form) and the **Dossier** (long-form) artefacts. It describes how the four core runtime modules **miniBuild**, **miniHDC**, **miniSLM**, **miniConcierge** cooperate, how the **CabDriver** routing layer mediates traffic, and how **SENTINEL** validates every step. All message formats, APIs, security policies and performance targets are included.

---

## 1. Terminology & Acronyms

| Symbol | Meaning |
|--------|---------|
| **DigestCapsule Core** | The 2–3 minute, BLUF-oriented summary (named **Core**). |
| **Dossier** | The 10–15 minute, deep-dive synthesis (official name: **Dossier**). |
| **miniBuild** | Deterministic compiler that turns a user request into an immutable **DAG** of execution nodes. |
| **miniHDC** | Hyper-Dimensional Computing engine (10 240-bit vectors, SIMD-optimised). |
| **miniSLM** | Small Language Model – deterministic transformer that decodes hypervectors into text. |
| **miniConcierge** | Front-end façade that serves the artefacts to end-users (web, CLI, API). |
| **CabDriver** | Deterministic routing & load-balancing micro-service that moves artefacts between modules. |
| **SENTINEL** | Telemetry & safety wrapper (Kairos-Potentiate / Inverse-Artifact) that guarantees deterministic execution. |
| **HLC** | Hybrid Logical Clock (physical + logical component). |
| **DAG** | Directed Acyclic Graph – immutable execution plan produced by miniBuild. |
| **Ledger** | Append-only Merkle-Causal store used for replay, audit and provenance. |
| **KMS** | Cloud-Hosted Key Management Service (Google Cloud KMS). |
| **gRPC** | Remote-Procedure-Call protocol over HTTP/2 (primary IPC). |
| **OTLP** | OpenTelemetry Protocol – final ingestion sink (AntiGravity). |

---

## 2. High-Level Architecture

```
+------------------+   1. Request (JSON/CLI)   +------------------+
|   Client UI /   |------------------------>|   CabDriver       |
|   API Gateway   |                         | (Router + LB)     |
+------------------+                         +---------+--------+
                                                     |
                               2. gRPC/Proto (secure) |
                                                     v
+----------------+      3. DAG        +-----------------------+
| miniBuild      |------------------->| Execution Engine (DAG)|
+----------------+                     +-----------+-----------+
                                                 |
                              4. Hypervector   |
                              (miniHDC)       v
                         +----------------+ +-----------------+
                         | miniHDC        | | miniSLM Pass A  |
                         +----------------+ +-----------------+
                                 |                |
                                 |                |
                                 |                v
                                 |         +-----------------+
                                 |         | miniSLM Pass B  |
                                 |         +-----------------+
                                 |                |
                                 |                |
                                 v                v
                  +---------------------------+------------------------+
                  |          SENTINEL (validation, telemetry)          |
                  +---------------------------+------------------------+
                                 |                |
        5. Signed Envelope (proto) |                |
                                 v                v
                     +-------------------+   +-------------------+
                     |   CabDriver      |   |   CabDriver      |
                     |   (Cache Core)   |   |   (Cache Dossier)|
                     +-------------------+   +-------------------+
                                 |                |
                                 v                v
                     +-------------------------------------------+
                     |            miniConcierge (Frontend)       |
                     |  – Core delivered immediately (Core)      |
                     |  – Dossier streamed / cached (background) |
                     +-------------------------------------------+
                                 |
                                 v
                     +--------------------------+
                     |   AntiGravity / OTLP      |
                     |   (SENTINEL ingest)       |
                     +--------------------------+
```

---

## 3. Component Specification

### 3.1 miniBuild – Intent-to-Plan Compiler
* **Input:** `BuildRequest { request_id, source_uri, format, target = { core, dossier } }`
* **Output:** Immutable **DAG** (`dag.proto`)

### 3.2 miniHDC – Hyper-Dimensional Context Engine
* **Vector dimensionality:** $D = 10\,240$ bits.

### 3.3 miniSLM – Deterministic Small Language Model
* **Model:** 3-M-parameter 2-layer transformer, frozen weights; inference uses **temperature = 0** and **greedy decoding**.
* **Pass A (Core):** $V_{\text{core}} \to \text{DigestCapsuleCoreMessage}$ ($\le 30\text{ms}$).
* **Pass B (Dossier):** $V_{\text{dossier}} \to \text{DossierMessage}$ ($\le 120\text{ms}$).

### 3.4 miniConcierge – Front-End Delivery Node
* Synchronous Core delivery, SSE/gRPC streaming Dossier delivery.

### 3.5 CabDriver – Deterministic Routing & Load-Balancing
* Lock-free MPSC channels, LRU caching, edge synchronization.

### 3.6 SENTINEL – Telemetry, Validation & Determinism Guard
* Kairos-Potentiate deviation checks ($\delta \le \theta$), Inverse-Artifact baseline checks ($\sigma \le \mu$).

---

## 4. Message Schemas (Protobuf v3)

### 4.1 Core Envelope (`DigestCapsuleCoreMessage`)
```proto
message DigestCapsuleCoreMessage {
  string bluf = 1;
  repeated string bullets = 2;
  string impact = 3;
}
```

### 4.2 Dossier Envelope (`DossierMessage`)
```proto
message DossierMessage {
  DigestCapsuleCoreMessage summary = 1;
  string deep_dive = 2;
  repeated EvidenceItem evidence = 3;
  repeated ForecastItem forecasts = 4;
}

message EvidenceItem {
  string title = 1;
  string description = 2;
  bytes data_blob = 3;
  string source = 4;
}

message ForecastItem {
  string horizon = 1;
  string prediction = 2;
  double confidence = 3;
}
```

---

## 5. DIPF Ecosystem Canonical Volumes

The complete technical specification for the DigestCapsule / Dossier Intelligence Publication Framework (DIPF) ecosystem is modularized into seven canonical volumes under [`docs/spec/dipf/`](file:///c:/Users/yumja/miniConcierge-cli/docs/spec/dipf/):

1. **Volume I:** [`01_dipf_product_ontology_object_model.md`](file:///c:/Users/yumja/miniConcierge-cli/docs/spec/dipf/01_dipf_product_ontology_object_model.md) — Product Ontology & Immutable `IntelligenceObject` Model.
2. **Volume II:** [`02_dipf_minibuild_compiler_dag_spec.md`](file:///c:/Users/yumja/miniConcierge-cli/docs/spec/dipf/02_dipf_minibuild_compiler_dag_spec.md) — miniBuild Publication Compiler & Execution DAG.
3. **Volume III:** [`03_dipf_minihdc_semantic_memory_spec.md`](file:///c:/Users/yumja/miniConcierge-cli/docs/spec/dipf/03_dipf_minihdc_semantic_memory_spec.md) — miniHDC Hyperdimensional Context Algebra & SIMD Kernel.
4. **Volume IV:** [`04_dipf_minislm_language_renderer_spec.md`](file:///c:/Users/yumja/miniConcierge-cli/docs/spec/dipf/04_dipf_minislm_language_renderer_spec.md) — miniSLM Controlled Language Decoder & Schema Masking.
5. **Volume V:** [`05_dipf_miniconcierge_human_interface_spec.md`](file:///c:/Users/yumja/miniConcierge-cli/docs/spec/dipf/05_dipf_miniconcierge_human_interface_spec.md) — miniConcierge Progressive Disclosure & Cognitive State Sync.
6. **Volume VI:** [`06_dipf_cabdriver_mesh_orchestration_spec.md`](file:///c:/Users/yumja/miniConcierge-cli/docs/spec/dipf/06_dipf_cabdriver_mesh_orchestration_spec.md) — CabDriver Transport Mesh, Zero-Copy Lifecycle & Compute Arbitration.
7. **Volume VII:** [`07_dipf_sentinel_constitutional_authority_spec.md`](file:///c:/Users/yumja/miniConcierge-cli/docs/spec/dipf/07_dipf_sentinel_constitutional_authority_spec.md) — SENTINEL Constitutional Authority & Validation Pipeline.

