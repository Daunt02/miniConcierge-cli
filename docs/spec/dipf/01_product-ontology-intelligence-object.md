# 01_product-ontology-intelligence-object.md
# Product Ontology & Intelligence Object Model
# Version: 1.0.0‑beta
# SPDX‑License‑Identifier: Apache‑2.0
# ----------------------------------------------------------------------
# 0.  Overview
# ----------------------------------------------------------------------
The DIPF ecosystem revolves around a **single immutable intelligence
artifact** – the `IntelligenceObject` – from which *all* downstream
outputs (DigestCapsule and Dossier) are derived.  
The object is produced once per *topic‑request* and is never mutated
after creation; all transformations are *pure* functions that dereference
or project the object into a lower‑ or higher‑resolution view.

# 1.  Terminology (alphabetical)
# ----------------------------------------------------------------------
| Term                | Definition                                                               |
|---------------------|--------------------------------------------------------------------------|
| **BLUF**            | Bottom‑Line‑Up‑Front – a single‑sentence conclusion rendered in a capsule.|
| **Capability**      | A discrete functional unit exposed by miniBuild (e.g. `SourceCollect`). |
| **ContextGraph**    | Directed acyclic graph of historic & relational nodes attached to an object.|
| **DigestCapsule**   | Low‑latency, compressed view of an `IntelligenceObject`.               |
| **Dossier**         | High‑resolution, expanded view of the same object.                      |
| **Hypervector**     | Binary (+1/‑1) high‑dimensional representation (10 240 bits).             |
| **IntelligenceID**  | Globally unique identifier (UUID v5, namespace = `dipf.io`).            |
| **SENTINEL**        | Constitutional authority that validates every
                         transformation step.                                           |
| **VectorBinding**   | XOR‑based binding (`⊗`) of hypervectors to encode a tuple.                |

# 2.  Immutable IntelligenceObject Schema
# ----------------------------------------------------------------------
The object is a **JSON‑LD** document that can be stored in any KV store.
All fields are *write‑once* after creation.

```json
{
  "$schema": "https://dipf.io/schemas/v1/intelligence_object.json",
  "IntelligenceID": "urn:uuid:3f2e4c9a‑b7d5‑4a7f‑a13d‑1e8f6c2d9b71",
  "Domain": "cyber‑threat‑analysis",
  "CreatedAt": "2026‑08‑07T04:12:33.014Z",
  "Expiration": "2027‑08‑07T04:12:33.014Z",
  "SourceGraph": {
    "Nodes": [
      { "NodeID": "src‑1", "Type": "Feed", "Origin": "OSINT‑RSS", "Timestamp": "2026‑08‑07T02:01:00Z" }
    ],
    "Edges": []
  },
  "ContextVector": "⟨+‑+‑…⟩",
  "EvidenceGraph": {
    "Claims": [
      {
        "ClaimID": "c‑001",
        "Statement": "New AI‑regulation draft issued",
        "Confidence": 0.87,
        "Sources": ["src‑1", "src‑18"],
        "Verification": "VERIFIED"
      }
    ],
    "Contradictions": []
  },
  "ConfidenceModel": {
    "OverallScore": 0.84,
    "Factors": [
      { "Factor": "SourceReputation", "Weight": 0.5, "Score": 0.9 },
      { "Factor": "TemporalFreshness", "Weight": 0.3, "Score": 0.8 },
      { "Factor": "Cross‑Check",      "Weight": 0.2, "Score": 0.78 }
    ]
  },
  "TemporalState": {
    "ValidFrom": "2026‑08‑07T02:00:00Z",
    "ValidTo":   "2026‑08‑07T22:00:00Z"
  },
  "OutputCapabilities": [
    "DigestCapsule",
    "Dossier"
  ]
}
```

*All numeric fields are **float64** with precision ≤ 10⁻⁶.*  
*All timestamps are **ISO‑8601** with UTC `Z` suffix.*  

# 3.  Dual‑Resolution Transformation Mechanics
# ----------------------------------------------------------------------
The transformation pipeline is a pair of pure functions:

```
DigestCapsule = f_low(IntelligenceObject)
Dossier        = f_high(IntelligenceObject)
```

Both functions read **only** the fields listed in §2.  
No external LLM calls are permitted after the object’s materialisation; any
additional inference is performed *inside* `f_low` / `f_high` using
pre‑cached *model weights* that are themselves versioned.

## 3.1  Low‑Resolution Projection (`f_low`)
1. Extract `IntelligenceID`, `Domain`, `CreatedAt`, `ConfidenceModel.OverallScore`.  
2. Run **BLUF eigen‑centrality** on `EvidenceGraph.Claims` to pick the
   claim with the highest **EigenScore** (PageRank‑like on claim‑relation
   graph).  
3. Assemble **SignalStack** (Event → Evidence → Impact → Action) from the
   top‑3 claims.  
4. Serialize to **DigestCapsule** schema (see §4).

### 3.1.1  BLUF Eigen‑Centrality Formula
```
EigenScore(c) = α·Confidence(c) + β·Degree(c) + γ·Recency(c)
α = 0.5, β = 0.3, γ = 0.2
```

## 3.2  High‑Resolution Projection (`f_high`)
1. Load `ContextVector` and bind with each claim’s vector
   (`ClaimVector = Hash(ClaimID)`).  
2. Compute **ContextGraph** by traversing `SourceGraph` up to depth 3,
   superposing hypervectors with **majority‐vote** (`⊕`).  
3. Build **EvidenceMatrix** (source, confidence, verification).  
4. Run **Risk‑Driver‑Opportunity (RDO) Engine** (deterministic rule‑set).  
5. Render the full **Dossier** structure (see §5).

# 4.  Canonical DigestCapsule Schema
# ----------------------------------------------------------------------
```json
{
  "$schema": "https://dipf.io/schemas/v1/digest_capsule.json",
  "CapsuleID": "urn:uuid:99a3c2e5‑c1b1‑44e0‑9a5c‑ff2b632e299e",
  "IntelligenceID": "urn:uuid:3f2e4c9a‑b7d5‑4a7f‑a13d‑1e8f6c2d9b71",
  "Topic": "AI‑Regulation Draft (EU‑2026‑Q3)",
  "Timestamp": "2026‑08‑07T04:15:10.123Z",
  "ConfidenceScore": 0.84,
  "BLUF": "The EU will introduce a tiered AI‑risk classification by Q4‑2026.",
  "SignalStack": {
    "Event": "Publication of AI‑Regulation draft (2026‑08‑06)",
    "Evidence": [
      "European Commission press release",
      "EU‑official Gazette entry"
    ],
    "Impact": "All AI‑systems > high risk must undergo conformity assessment.",
    "Action": "Update compliance roadmap; schedule legal‑review workshop."
  },
  "ExpansionPointer": {
    "DossierReferenceID": "urn:uuid:1c3d5e7a‑bf55‑4b83‑a3fe‑c8b212cdef34"
  }
}
```

*All fields are **read‑only** after capsule issuance.*  

# 5.  Canonical Dossier Schema (high‑level view)
# ----------------------------------------------------------------------
> The full Dossier schema exceeds a single page; only top‑level sections are shown.
```json
{
  "$schema": "https://dipf.io/schemas/v1/dossier.json",
  "DossierID": "urn:uuid:1c3d5e7a‑bf55‑4b83‑a3fe‑c8b212cdef34",
  "IntelligenceID": "...",
  "BaseCapsule": { "$ref": "digest_capsule.json" },
  "ContextGraph": { "nodes": [], "edges": [] },
  "EvidenceMatrix": { "claims": [], "contradictions": [] },
  "AnalysisEngineOutput": {
    "CurrentState": "Draft under public review",
    "Drivers": ["Regulatory pressure", "Public concern"],
    "Risks": ["Compliance cost", "Market disruption"],
    "Opportunities": ["Early‑mover advantage"]
  },
  "FutureProjection": {
    "6M": "Final regulation published",
    "12M": "Member‑state transposition",
    "18M": "Full enforcement"
  },
  "ActionIntelligence": {
    "RecommendedActions": [
      "Initiate internal policy review",
      "Allocate budget for compliance tooling"
    ],
    "DecisionPoints": [
      {"point":"Scope of affected products","deadline":"2026‑10‑01"}
    ],
    "MonitoringSignals": [
      {"signal":"Regulation tracking RSS","frequency":"hourly"}
    ]
  }
}
```

# 6.  Validation Rules (SENTINEL C‑Layers)
# ----------------------------------------------------------------------
| Rule ID | Layer | Description | Pass‑Criteria |
|--------|-------|-------------|---------------|
| V‑001  | C0    | JSON schema conformance | `ajv.validate(schema, payload) === true` |
| V‑002  | C1    | UUID v5 namespace correctness | `intelligenceID` uses `dipf.io` namespace |
| V‑003  | C2    | Confidence ∈ [0,1] | `0 ≤ ConfidenceScore ≤ 1` |
| V‑004  | C3    | Temporal coherence | `CreatedAt < Expiration` and `ValidFrom ≤ ValidTo` |
| V‑005  | C4    | Deterministic projection | `f_low` and `f_high` produce identical output for same input across runs (seed‑fixed) |

# 7.  Security & Confidentiality
# ----------------------------------------------------------------------
* **At‑Rest Encryption** – AES‑256‑GCM with per‑object DEK wrapped by KMS master key.  
* **In‑Transit** – HTTP/2 + TLS 1.3 with mutual authentication.  
* **Access Control** – RBAC policies defined in `policy.yaml`; capsule view is **public‑read** only for roles `operator` and `executive`, while `Dossier` is `confidential` and requires `clearance ≥ 2`.  
* **Audit Trail** – Immutable append‑only log recording `Create`, `Read`, `Transform`, `Delete` events with signed JWTs.

# 8.  Performance Targets
# ----------------------------------------------------------------------
| Metric                | Target                     |
|-----------------------|----------------------------|
| Capsule generation    | ≤ 4.8 s (99‑th percentile)|
| Dossier generation    | ≤ 55 s (median)            |
| Retrieval latency     | ≤ 150 ms (cache hit)      |
| Throughput (capsules) | ≥ 12 k capsules / hour      |

# 9.  Versioning & Change Management
# ----------------------------------------------------------------------
* **Semantic versioning** (`MAJOR.MINOR.PATCH`).  
* **Change‑log** stored in `CHANGELOG.md`.  
* **Backward compatibility** – field addition only; removal requires `C4` SENTINEL approval.  
* **Migration** – `dipf-migrate` CLI tool supports JSON‑LD -> JSON‑LD conversion.

# 10.  Appendices
# ----------------------------------------------------------------------
## A.  Hypervector Notation Cheat‑Sheet
```
⊗   – XOR binding (vector‑bind)
⊕   – Majority superposition (vector‑sum)
Π   – Cyclic permutation (rotate bits)
Ψ   – Confidence‑aware scaling (map [0,1] → [+1,‑1])
```

## B.  Sample `IntelligenceObject` with full ContextGraph (truncated)
```json
{
  "ContextGraph": {
    "nodes": [
      {"id":"e‑001","type":"Event","label":"Draft published"},
      {"id":"e‑002","type":"Event","label":"Public comment period"},
      {"id":"ent‑EU","type":"Entity","label":"European Commission"}
    ],
    "edges": [
      {"src":"ent‑EU","tgt":"e‑001","rel":"authored"},
      {"src":"e‑001","tgt":"e‑002","rel":"precedes"}
    ]
  }
}
```

---  
*End of 01_product‑ontology‑intelligence‑object.md*  
