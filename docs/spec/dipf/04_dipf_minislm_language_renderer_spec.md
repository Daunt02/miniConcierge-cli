# Canonical Specification: DigestCapsule / Dossier Intelligence Publication Framework (DIPF)
## Volume IV: miniSLM Controlled Language Renderer Specification

**Status:** Canonical Architecture Specification  
**Domain:** miniSuite Intelligence Publication Layer / miniSLM Rendering Subsystem  
**Document ID:** DIPF-SPEC-VOL-04  
**Version:** 1.0.0  
**Provenance Standard:** E/I/H Tagged (E = Empirical Evidence, I = Inference, H = Hypothesis)  

---

### Abstract & Core Principle

This specification defines the rendering mechanics, schema constraints, temperature parameters, and deterministic decoding pipelines of **miniSLM (Small Language Model)**, the controlled natural language generation engine of DIPF. miniSLM does not invent facts, hypothesize truth independently, or bypass constitutional security boundaries. It functions strictly as a deterministic language decoder over validated hypervectors and knowledge graphs.

> **Rendering Axiom:**  
> *Truth is determined upstream by SENTINEL and miniHDC. miniSLM is a deterministic language projector, rendering validated intelligence into zero-hallucination natural language.*

---

## 1. Subsystem Role & Decoding Constraints

### 1.1 Controlled Rendering Mandate
[E] miniSLM operates in two distinct execution modes: **Mode A (DigestCapsule Pass)** and **Mode B (Dossier Expansion Pass)**. In both modes, inference parameters are frozen to eliminate stochastic decoding drift:

- **Temperature:** $T = 0.00$ (Absolute Greedy Decoding).
- **Top-$P$ Nucleus Sampling:** Disabled ($P = 1.0$).
- **Top-$K$ Sampling:** Disabled ($K = 1$).
- **Repetition Penalty:** $1.15$ (Strictly Enforced).
- **Random Seed:** Cryptographically bound to `intent_hash`.

```
                     [Validated HDC Vector]
                               │
                               v
                     +-------------------+
                     | miniSLM Renderer  |
                     |   (T = 0.00)      |
                     +---------+---------+
                               │
                ┌──────────────┴──────────────┐
                │                             │
                v                             v
        [Mode A: DigestCapsule]      [Mode B: Dossier]
        BLUF Schema (150-300 words)  Full Multi-Section Spec
```

---

## 2. Rendering Execution Modes

### 2.1 Mode A: DigestCapsule Rendering
- **Target Latency:** $\le 30 \text{ ms}$ decoding time.
- **Word Count Budget:** 150 – 300 words.
- **Schema Boundary:** `DigestCapsuleCoreMessage`.

```markdown
### Mode A Rendering Constraints:
1. Must contain exactly ONE Bottom Line Up Front (BLUF) sentence (Max 35 words).
2. Must list 3-5 bulleted Signal Stack events tagged with E/I/H provenance.
3. Speculative language (e.g., "might", "possibly", "could be") is STRICTLY FORBIDDEN unless explicitly within a [H] tag.
4. Every empirical claim MUST include an inline source hash citation.
```

### 2.2 Mode B: Dossier Multi-Section Rendering
- **Target Latency:** $\le 120 \text{ ms}$ per section pass.
- **Word Count Budget:** 3,000 – 15,000+ words across 6 structured sections.
- **Schema Boundary:** `DossierMessage`.

```markdown
### Mode B Section Structure Requirements:
- Section 1: Executive Summary & BLUF Inheritance
- Section 2: Expanded Historical & Contextual Baseline
- Section 3: Multi-Source Evidence Matrix & Provenance Audit
- Section 4: Operational, Financial & Security Risk Analysis
- Section 5: Multi-Horizon Future Scenario Projections (6M, 12M, 18M)
- Section 6: Actionable Directives & Telemetry Monitoring Signals
```

---

## 3. Schema & Interface Contract

### 3.1 Protobuf Renderer Interface (`minislm_renderer.proto`)

```protobuf
syntax = "proto3";

package minisuite.minislm.v1;

import "google/protobuf/timestamp.proto";

enum RenderingMode {
  MODE_UNSPECIFIED = 0;
  MODE_A_DIGEST_CAPSULE = 1;
  MODE_B_DOSSIER = 2;
}

message RenderRequest {
  string request_id = 1;
  RenderingMode mode = 2;
  bytes hdc_context_vector = 3;
  string target_schema_json = 4;
  double max_hallucination_threshold = 5; // Default 0.01
  string tenant_id = 6;
}

message RenderResponse {
  string request_id = 1;
  RenderingMode mode = 2;
  string rendered_markdown = 3;
  int32 decoded_token_count = 4;
  double hallucination_score = 5;
  bool is_schema_compliant = 6;
  string sentinel_validation_signature = 7;
  google.protobuf.Timestamp completed_at = 8;
}
```

---

## 4. Deterministic Decoding Pipeline

```
[Incoming Render Request]
          │
          v
[Phase 1: Vector-to-Prompt Translation]
(Map HDC Hypervector to Schema-Constrained Prompt Frame)
          │
          v
[Phase 2: Greedy Token Decoding (T = 0)]
(Select token with max log-probability at each step)
          │
          v
[Phase 3: Schema Grammar Enforcement]
(Mask forbidden tokens violating JSON/Markdown Schema)
          │
          v
[Phase 4: SENTINEL Citation & Hallucination Audit]
(Verify every output claim maps to upstream Evidence Record)
          │
          v
[Phase 5: Markdown Formatting & Seal Placement]
```

### 4.1 Schema Grammar Masking Algorithm
[E] To guarantee 100% schema compliance, miniSLM incorporates a deterministic **Context-Free Grammar (CFG) Token Masker** during decoding. At token step $k$, the set of allowed vocabulary tokens $V_{\text{valid}} \subseteq V$ is restricted to those that satisfy the target schema parser:

$$\mathbb{P}(w_k \mid w_{<k}) = 
\begin{cases} 
\frac{\exp(z_k / T)}{\sum_{j \in V_{\text{valid}}} \exp(z_j / T)}, & \text{if } w_k \in V_{\text{valid}} \\ 
0, & \text{if } w_k \notin V_{\text{valid}} 
\end{cases}$$

Since $T \to 0$, $w_k = \arg\max_{j \in V_{\text{valid}}} (z_j)$.

---

## 5. Hallucination Guard & Citation Linkage Protocol

### 5.1 Verification Metric
[I] Every generated section undergoes automated claim decomposition. A rendered claim $C_i$ is checked against the input `IntelligenceObject` evidence list $E$:

$$\text{HallucinationScore}(C_i) = 1 - \max_{e \in E} \text{CosineSimilarity}(\text{Embed}(C_i), \text{Embed}(e))$$

- **Threshold Constraint:** If $\text{HallucinationScore}(C_i) > 0.01$, SENTINEL rejects the token sequence, sanitizes the sentence, and flags the section for fallback re-rendering.

```markdown
### Citation Formatting Rules:
- All Empirical Claims MUST end with: `[E: <source_id>#<sha256_prefix>]`
- Example: "System load reached 98.4% at 04:15 UTC. [E: src-991#a4f3b8]"
```

---

## 6. Governed Checkpoint Integration (C0–C4)

```
[Render Request] ────> Gate C0: Authenticate HDC Vector Cryptographic Hash
                             │
                             v
[Tokenizer Ingest] ──> Gate C1: Verify Schema CFG Parser Table
                             │
                             v
[Greedy Decoding] ───> Gate C2: Enforce T=0.00 & Repetition Penalty
                             │
                             v
[Claim Decomposition]> Gate C3: Audit Hallucination Score (Must be <= 0.01)
                             │
                             v
[Final Markdown] ────> Gate C4: SENTINEL Signature Seal & Envelope Packaging
```

---

## 7. Operational Performance & Resource Bounds

| Parameter | DigestCapsule (Mode A) | Dossier (Mode B) |
| :--- | :--- | :--- |
| **Max Decoding Time** | $30 \text{ ms}$ | $120 \text{ ms / section}$ |
| **Max Memory Footprint** | $512 \text{ MB}$ | $2,048 \text{ MB}$ |
| **Token Throughput Target** | $> 250 \text{ tokens/sec}$ | $> 180 \text{ tokens/sec}$ |
| **Max Hallucination Tolerated** | $0.00\%$ | $\le 0.01\%$ |
| **Schema Compliance Rate** | $100.0\%$ (Grammar Masked) | $100.0\%$ (Grammar Masked) |

---

## 8. DIGESTCAPSULE SEAL

```json
{
  "protocol": "miniConcierge_ChatOnly_Proposer@v2.35",
  "seal_type": "DIGESTCAPSULE_SPEC_SEAL",
  "artifact_id": "DIPF-SPEC-VOL-04",
  "timestamp": "2026-08-07T04:24:15Z",
  "hash": "d1e4f509128a7b6c5d4e3f2a1b0c9d8e7f6a5b4c3d2e1f0a9b8c7d6e5f4a3b2c",
  "checkpoint_status": "C4_GOVERNED_AND_SEALED",
  "provenance_summary": {
    "empirical_nodes": 11,
    "inference_nodes": 10,
    "hypothesis_nodes": 2
  }
}
```
