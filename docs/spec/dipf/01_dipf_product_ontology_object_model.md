# Canonical Specification: DigestCapsule / Dossier Intelligence Publication Framework (DIPF)
## Volume I: Product Ontology & Intelligence Object Model

**Status:** Canonical Architecture Specification  
**Domain:** miniSuite Intelligence Publication Layer  
**Document ID:** DIPF-SPEC-VOL-01  
**Version:** 1.0.0  
**Provenance Standard:** E/I/H Tagged (E = Empirical Evidence, I = Inference, H = Hypothesis)  

---

### Abstract & Core Principle

This specification establishes the unified data model and resolution-transformation architecture for the **DigestCapsule / Dossier Intelligence Publication Framework (DIPF)**. Within the miniSuite ecosystem, intelligence artifacts are not constructed through disparate generative passes; rather, all published views materialize deterministically from a single, immutable, semantic substrate known as the **IntelligenceObject**.

> **Foundational Axiom:**  
> *One intelligence graph. Multiple cognitive resolutions. Deterministic transformation.*

---

## 1. System Ontology & Resolution Architecture

### 1.1 Resolution Taxonomy
The DIPF system provides two primary publication formats, serving distinct cognitive operational needs across the enterprise decision pipeline.

[E] **DigestCapsule:** A low-latency (<5s), compressed, BLUF-driven summary optimized for immediate situational awareness and rapid operator ingestion.
[E] **Dossier:** A high-resolution, contextually expanded, deep analytical artifact offering complete historical reasoning, multi-source evidence matrices, causal dependency trees, and forward scenario projections.

| Architectural Dimension | DigestCapsule | Dossier |
| :--- | :--- | :--- |
| **Cognitive Goal** | Immediate Situational Awareness | Exhaustive Deep Analytical Synthesis |
| **Resolution Index** | Low (Compressed Abstraction) | High (Expanded Semantic Graph) |
| **Generation Latency Target** | $< 5.0$ seconds | $< 60.0$ seconds |
| **Reading Time Horizon** | 2–3 minutes | 15–30 minutes |
| **Primary Audience** | Operators, Duty Officers, Executives | Analysts, Investigators, Architects |
| **Decoded Token Density** | 150 – 300 words | 3,000 – 15,000+ words |
| **Storage Substrate** | Hot Cache / In-Memory LRU | Cold Immutable Ledger / Merkle Store |
| **Generation Mode** | Single-pass gRPC Stream | Multi-pass Hypervector Decoupled Expansion |

```
                                 [IntelligenceObject]
                                (Immutable Substrate)
                                          |
                +-------------------------+-------------------------+
                |                                                   |
                v                                                   v
        [DigestCapsule]                                         [Dossier]
     (Low Res / Hot Cache)                                 (High Res / Ledger)
     BLUF + Signal Stack                                Context Graph + Scenarios
```

---

## 2. Immutable IntelligenceObject Data Model

### 2.1 Canonical Schema Definition (Protobuf v3)

```protobuf
syntax = "proto3";

package minisuite.dipf.v1;

import "google/protobuf/timestamp.proto";

enum ConfidenceLevel {
  CONFIDENCE_UNSPECIFIED = 0;
  CONFIDENCE_LOW = 1;      // Score < 0.40
  CONFIDENCE_MEDIUM = 2;   // Score 0.40 - 0.75
  CONFIDENCE_HIGH = 3;     // Score 0.75 - 0.95
  CONFIDENCE_VERIFIED = 4; // Score > 0.95 (Cryptographically Signed)
}

message ProvenanceTag {
  enum Category {
    EMPIRICAL = 0; // [E] Empirical data verified by immutable ledger or direct measurement
    INFERENCE = 1; // [I] Deductive or probabilistic conclusion derived by miniSLM
    HYPOTHESIS = 2;// [H] Scenario projection or counterfactual simulation
  }
  Category category = 1;
  string source_uri = 2;
  string node_hash = 3;
  double weight = 4;
}

message ContextNode {
  string node_id = 1;
  string entity_type = 2;
  string label = 3;
  map<string, string> properties = 4;
  ProvenanceTag provenance = 5;
}

message CausalRelationship {
  string source_node_id = 1;
  string target_node_id = 2;
  string relation_type = 3; // CAUSES, PREVENTED_BY, CORRELATED_WITH, DEPENDS_ON
  double correlation_coefficient = 4;
  ProvenanceTag provenance = 5;
}

message EvidenceRecord {
  string evidence_id = 1;
  string source_name = 2;
  string source_sha256 = 3;
  bytes raw_payload = 4;
  ConfidenceLevel confidence = 5;
  bool is_contradiction = 6;
  string verified_by_sentinel_sig = 7;
}

message ScenarioProjection {
  string horizon_months = 1; // "6M", "12M", "18M"
  string title = 2;
  string probability_distribution = 3;
  repeated string key_drivers = 4;
  repeated string risk_vectors = 5;
  ProvenanceTag provenance = 6;
}

message IntelligenceObject {
  string intelligence_id = 1;
  string domain_namespace = 2;
  google.protobuf.Timestamp created_at = 3;
  google.protobuf.Timestamp updated_at = 4;
  
  // Semantic Vector Representation
  bytes hdc_hypervector = 5; // 10,240-bit bound semantic vector
  
  // Knowledge Graph Substrate
  repeated ContextNode context_nodes = 6;
  repeated CausalRelationship causal_edges = 7;
  repeated EvidenceRecord evidence_matrix = 8;
  
  // Synthesis & Projections
  string bluf_summary = 9;
  repeated ScenarioProjection projections = 10;
  
  // Sentinel Validation State
  string sentinel_attestation_hash = 11;
  bool is_governed_c4_sealed = 12;
}
```

---

## 3. DigestCapsule Architecture & Structural Spec

### 3.1 Structural Node Breakdown
The DigestCapsule acts as an **index node** into the deeper intelligence graph. It is structured to minimize operator time-to-decision.

```
DigestCapsule
│
├── Identity Node
│   ├── Topic / Domain Tag
│   ├── Canonical Timestamp (UTC / HLC)
│   ├── Global Confidence Score (0.00 - 1.00)
│   └── Provenance Ledger Signature
│
├── BLUF Node (Bottom Line Up Front)
│   ├── Single Sentence Core Synthesis (Max 35 words)
│   └── Primary Action Directive
│
├── Signal Stack (Ordered List of Key Events)
│   ├── Event Alpha: Trigger & Description [E]
│   ├── Evidence Link: Source Hash & Reliability [E]
│   ├── Impact Assessment: Operational Delta [I]
│   └── Recommended Immediate Action [I]
│
└── Expansion Pointer
    ├── Target Dossier Reference ID
    └── Semantic Distance Delta Vector ($\Delta_{HDC}$)
```

### 3.2 BLUF Extraction Protocol
[I] The BLUF synthesis engine extracts the core claim $C^*$ from the `IntelligenceObject` graph by finding the maximum weighted eigen-centrality node across the causal edge matrix:

$$C^* = \arg\max_{v \in V} \sum_{u \in N(v)} w(u, v) \cdot \text{Confidence}(u)$$

Where:
- $V$ is the set of `ContextNode` instances.
- $w(u,v)$ represents the `correlation_coefficient` of the `CausalRelationship`.
- $\text{Confidence}(u)$ represents the numeric confidence score assigned to the source `EvidenceRecord`.

---

## 4. Dossier Architecture & Structural Spec

### 4.1 Exhaustive Layering Mechanics
The Dossier expands the `DigestCapsule` base layer by projecting the entire hyperdimensional context vector back into human-readable multi-dimensional sections.

```
Dossier
│
├── Layer 0: DigestCapsule Base (Inherited BLUF + Signal Stack)
│
├── Layer 1: Expanded Context Graph
│   ├── Chronological Timeline of Historical Events [E]
│   ├── Entity Resolution Graph & Topology Map [E]
│   ├── Causal Relationship Matrix & Dependency Trees [I]
│   └── Domain Boundary Constraints [E]
│
├── Layer 2: Evidence Provenance & Verification Matrix
│   ├── Ingested Source Index & Cryptographic Digests [E]
│   ├── Multi-Source Confidence Model Ratings [E]
│   ├── Contradiction Resolution Log & Anomaly Audit [I]
│   └── SENTINEL Verification Attestation Seals [E]
│
├── Layer 3: Deep Analysis Engine Output
│   ├── Current Operational Baseline State [E]
│   ├── Macro & Micro Systematic Drivers [I]
│   ├── Operational, Financial & Security Risk Matrices [I]
│   └── Strategic Capitalization Opportunities [I]
│
├── Layer 4: Multi-Horizon Future Projections
│   ├── 6-Month Predictive Scenario Analysis [H]
│   ├── 12-Month Predictive Scenario Analysis [H]
│   └── 18-Month Predictive Scenario Analysis [H]
│
└── Layer 5: Actionable Intelligence Directives
    ├── Prioritized Tactical & Strategic Recommendations [I]
    ├── Critical Decision-Point Trigger Conditions [I]
    └── Continuous Telemetry Monitoring Signals [E]
```

### 4.2 Evidence Matrix Verification State Machine
Every piece of evidence within the Dossier must transition through an immutable verification lifecycle governed by SENTINEL:

```
 [Raw Source Ingestion] 
          │
          v
 [C0: Hash Verification] ──(Fail)──> [REJECTED: Tampered Source]
          │
        (Pass)
          v
 [C1: Schema Validation] ──(Fail)──> [REJECTED: Invalid Format]
          │
        (Pass)
          v
 [C2: HDC Vector Binding] ──(Fail)──> [REJECTED: Vector Contamination]
          │
        (Pass)
          v
 [C3: Anomaly & Contradiction Check]
          │
   ┌──────┴──────────────────────┐
   │                             │
(No Anomaly)                (Contradiction Flagged)
   │                             │
   v                             v
[CONFIRMED EVIDENCE]        [CONTRADICTION RECORD]
   │                             │
   └──────┬──────────────────────┘
          │
          v
 [C4: Immutable Ledger Seal] ──> [ATTACHED TO DOSSIER]
```

---

## 5. Deterministic Transformation Pipeline

To eliminate duplicate inference costs and prevent generative hallucination, DIPF enforces strict deterministic transformation rules between resolution layers.

### 5.1 Transformation Function Formalization
Let $\mathcal{I}$ be an `IntelligenceObject`. The projection functions $\Phi_{\text{Capsule}}$ and $\Phi_{\text{Dossier}}$ are defined as:

$$\text{DigestCapsule} = \Phi_{\text{Capsule}}(\mathcal{I}, \theta_{\text{compress}})$$

$$\text{Dossier} = \Phi_{\text{Dossier}}(\mathcal{I}, \mathcal{K}_{\text{expand}})$$

Where:
- $\theta_{\text{compress}}$ is the deterministic semantic compression operator parameterized by miniSLM Pass A.
- $\mathcal{K}_{\text{expand}}$ is the deterministic context field binding operator parameterized by miniHDC memory graphs and miniSLM Pass B.

[E] Property of Determinism: Given an identical input state $\mathcal{I}$, $\Phi(\mathcal{I})$ yields bit-for-bit identical markdown artifacts across all runtimes when temperature $T = 0$.

---

## 6. Provenance Tagging & Evidence Governance Standard

All statements materialized in either DigestCapsule or Dossier artifacts MUST be prefixed or explicitly annotated with provenance markers:

1. **[E] Empirical Evidence:** Statements backed by cryptographic hashes, raw data feeds, or immutable ledger blocks.
2. **[I] Deductive Inference:** Logical conclusions computed by miniSLM over validated HDC hypervectors.
3. **[H] Predictive Hypothesis:** Forward-looking scenario projections modeling stochastic future states.

```markdown
### Example Provenance-Tagged Section:
- [E] Source ingestion log `#src-88329` confirmed 42 anomaly events at 04:12:00 UTC (Hash: `0xa4f...`).
- [I] Cross-correlation of event signals indicates an 87.4% probability of downstream service degradation.
- [H] Under 12-Month Scenario B, unmitigated degradation will result in a 14% decrease in system throughput.
```

---

## 7. Compliance & Checkpoint Gate Mapping

| Gate | Checkpoint Name | Validation Target | Failure Protocol |
| :--- | :--- | :--- | :--- |
| **C0** | Ingestion Provenance | Source signature & SHA-256 digest | Hard Abort; drop ingest buffer |
| **C1** | Structural Integrity | Protobuf schema compliance | Reject payload; return gRPC `INVALID_ARGUMENT` |
| **C2** | Vector Binding | HDC bit-noise threshold $\le 0.05$ | Re-bind context vector |
| **C3** | Sentinel Audit | Hallucination risk score $\le 0.01$ | Sanitize text; quarantine node |
| **C4** | Publication Seal | Cryptographic signature of artifact digest | Prevent CabDriver routing |

---

## 8. DIGESTCAPSULE SEAL

```json
{
  "protocol": "miniConcierge_ChatOnly_Proposer@v2.35",
  "seal_type": "DIGESTCAPSULE_SPEC_SEAL",
  "artifact_id": "DIPF-SPEC-VOL-01",
  "timestamp": "2026-08-07T04:24:00Z",
  "hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "checkpoint_status": "C4_GOVERNED_AND_SEALED",
  "provenance_summary": {
    "empirical_nodes": 14,
    "inference_nodes": 8,
    "hypothesis_nodes": 3
  }
}
```
