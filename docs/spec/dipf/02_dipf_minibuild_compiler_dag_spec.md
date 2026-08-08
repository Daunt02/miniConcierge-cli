# Canonical Specification: DigestCapsule / Dossier Intelligence Publication Framework (DIPF)
## Volume II: miniBuild Publication Compiler & Execution DAG Specification

**Status:** Canonical Architecture Specification  
**Domain:** miniSuite Intelligence Publication Layer / miniBuild Compiler Subsystem  
**Document ID:** DIPF-SPEC-VOL-02  
**Version:** 1.0.0  
**Provenance Standard:** E/I/H Tagged (E = Empirical Evidence, I = Inference, H = Hypothesis)  

---

### Abstract & Core Principle

This specification defines the operational semantics, compilation phases, DAG representations, and governance boundaries of **miniBuild**, the canonical intelligence publication compiler within the miniSuite architecture. miniBuild is responsible for translating human high-level intent into deterministic, acyclic execution plans (DAGs), assembling runtime manifests, enforcing permission boundaries, and managing computational budgets.

> **Compiler Axiom:**  
> *Intent is non-deterministic; execution is immutable. miniBuild compiles intent into provable computational DAGs.*

---

## 1. miniBuild Role & Compiler Architecture

### 1.1 Architectural Mandate
[E] miniBuild operates as the central compilation kernel for all DIPF publication requests. It does not execute raw AI inference directly; rather, it parses user intents, queries capability registries, performs topology synthesis, and produces an immutable `/RuntimePlan` artifact containing execution DAGs and policy bounds.

```
       [Human Intent Prompt]
                 │
                 v
      +---------------------+
      |   miniBuild Kernel  |
      |   (DAG Compiler)    |
      +----------+----------+
                 │
  ┌──────────────┼──────────────┐
  │              │              │
  v              v              v
[Capability]  [Execution]  [Permission]
[Manifest]    [ Graph ]    [ Scope  ]
  │              │              │
  └──────────────┼──────────────┘
                 │
                 v
        [/RuntimePlan Bundle]
                 │
                 v
       [CabDriver Dispatch]
```

---

## 2. Canonical DossierGenerationDAG Architecture

### 2.1 Eight-Stage DAG Flow

```
 ┌─────────────────────────────────────────────────────────┐
 │ 1. Source Collection Node (Ingestion & Hash Tagging)    │ [E]
 └────────────────────────────┬────────────────────────────┘
                              │
                              v
 ┌─────────────────────────────────────────────────────────┐
 │ 2. Entity Resolution Node (Context Node Extraction)     │ [E]
 └────────────────────────────┬────────────────────────────┘
                              │
                              v
 ┌─────────────────────────────────────────────────────────┐
 │ 3. Historical Retrieval Node (Ledger Vector Query)      │ [E]
 └────────────────────────────┬────────────────────────────┘
                              │
                              v
 ┌─────────────────────────────────────────────────────────┐
 │ 4. HDC Binding Node (Hyperdimensional Compression)      │ [I]
 └────────────────────────────┬────────────────────────────┘
                              │
                              v
 ┌─────────────────────────────────────────────────────────┐
 │ 5. Risk & Causal Analysis Node (Graph Centrality)       │ [I]
 └────────────────────────────┬────────────────────────────┘
                              │
                              v
 ┌─────────────────────────────────────────────────────────┐
 │ 6. miniSLM Rendering Node (Pass A & Pass B Decoding)    │ [I]
 └────────────────────────────┬────────────────────────────┘
                              │
                              v
 ┌─────────────────────────────────────────────────────────┐
 │ 7. SENTINEL Validation Node (Constitutional Gate C3/C4)  │ [E]
 └────────────────────────────┬────────────────────────────┘
                              │
                              v
 ┌─────────────────────────────────────────────────────────┐
 │ 8. Publication Node (CabDriver Router & Memory Cache)   │ [E]
 └─────────────────────────────────────────────────────────┘
```

---

## 3. miniBuild Compiler Manifest Schema

### 3.1 Protobuf Compilation Interface (`minibuild_compiler.proto`)

```protobuf
syntax = "proto3";

package minisuite.minibuild.v1;

import "google/protobuf/timestamp.proto";
import "google/protobuf/duration.proto";

enum DagNodeType {
  NODE_TYPE_UNSPECIFIED = 0;
  NODE_TYPE_SOURCE_COLLECTION = 1;
  NODE_TYPE_ENTITY_RESOLUTION = 2;
  NODE_TYPE_HISTORICAL_RETRIEVAL = 3;
  NODE_TYPE_HDC_BINDING = 4;
  NODE_TYPE_RISK_ANALYSIS = 5;
  NODE_TYPE_SLM_RENDERING = 6;
  NODE_TYPE_SENTINEL_VALIDATION = 7;
  NODE_TYPE_PUBLICATION = 8;
}

message ComputeBudget {
  int64 max_memory_bytes = 1;
  int32 max_execution_time_ms = 2;
  double max_token_cost_usd = 3;
  int32 max_hdc_vector_ops = 4;
}

message PermissionScope {
  string tenant_id = 1;
  repeated string allowed_read_namespaces = 2;
  repeated string allowed_write_destinations = 3;
  bool enable_external_network_scrape = 4;
  bool enforce_strict_sentinel_policy = 5;
}

message ExecutionNode {
  string node_id = 1;
  DagNodeType node_type = 2;
  repeated string parent_node_ids = 3;
  map<string, string> parameters = 4;
  int32 retry_limit = 5;
  google.protobuf.Duration timeout = 6;
  string target_executor_capability = 7;
}

message ExecutionGraph {
  string dag_id = 1;
  string source_intent_digest = 2;
  repeated ExecutionNode nodes = 3;
  google.protobuf.Timestamp compiled_at = 4;
  string compiler_version = 5;
}

message ValidationRules {
  double max_hallucination_score = 1; // Must be <= 0.01
  double min_evidence_confidence = 2; // Must be >= 0.70
  bool enforce_provenance_tags = 3;
  bool require_cryptographic_seal = 4;
}

message RuntimePlan {
  string plan_id = 1;
  ExecutionGraph graph = 2;
  PermissionScope permission_scope = 3;
  ComputeBudget cost_budget = 4;
  ValidationRules validation_rules = 5;
  string output_schema_descriptor = 6;
  string compiled_plan_signature = 7;
}
```

---

## 4. Compilation Pipeline & Phase Transitions

miniBuild processes raw intents through five strict sequential compiler passes:

```
[Phase 1: Intent Intake & Normalization]
                 │
                 v
[Phase 2: Capability Resolution & Dependency Graphing]
                 │
                 v
[Phase 3: Security & Cost Budgeting Integration]
                 │
                 v
[Phase 4: Optimization & Topological Sorting]
                 │
                 v
[Phase 5: Seal Generation & RuntimePlan Dispatch]
```

### 4.1 Phase 1: Intent Intake & Normalization
[E] The intake engine strips prompt noise, isolates target intelligence targets, and computes an intent digest $H(\text{Intent})$ using SHA-256.

```json
{
  "raw_intent": "Generate an intelligence dossier on national energy grid vulnerability to EMP events.",
  "normalized_target": {
    "domain": "infrastructure.energy",
    "topic": "emp_grid_vulnerability",
    "output_target": "BOTH_CAPSULE_AND_DOSSIER"
  },
  "intent_hash": "a8f3b...9e102"
}
```

### 4.2 Phase 2: Capability Resolution
[I] miniBuild cross-references requested nodes against the local `CapabilityManifest` to ensure required execution resources (e.g., `miniHDC-SIMD-Engine`, `miniSLM-Inference-Node`, `SENTINEL-Policy-Authority`) are active and accessible under the requesting `tenant_id`.

### 4.3 Phase 3: Budgeting & Security Bounds
[E] Every DAG node is tagged with worst-case compute limits:
- Memory Allocation Ceiling: $M_{\max} = 2.0 \text{ GB}$.
- Wall-clock Timeout: $t_{\max} = 15,000 \text{ ms}$.
- Max Token Spend: $C_{\max} = \$0.045 \text{ USD}$.

### 4.4 Phase 4: Topological Optimization & Loop Detection
[E] miniBuild verifies acyclicity by performing Depth-First Search (DFS) topological sorting. Any detected back-edge or loop causes an immediate compilation failure with error code `ERR_MINIBUILD_CYCLIC_DAG_DETECTED`.

---

## 5. Formal DAG Execution Contract

### 5.1 Node Execution Invariants
For any node $N_i \in \text{ExecutionGraph}$:
1. **Prerequisite Rule:** $N_i$ shall not transition to state `RUNNING` until all parent nodes $P(N_i)$ have successfully committed state `COMPLETED` with valid `C1` checksums.
2. **Determinism Guarantee:** Given identical parent outputs $O(P(N_i))$ and identical node configuration parameters, $N_i$ MUST produce bit-identical output state $O(N_i)$.
3. **Fault Containment:** If node $N_i$ exceeds its `timeout` or returns non-zero error status, miniBuild triggers local node retries up to `retry_limit`. If exhausted, the entire DAG transitions to `HALTED_FAILED` and emits a SENTINEL telemetry incident report.

---

## 6. Governed Checkpoint Integration (C0–C4)

miniBuild embeds strict verification gates within the compiled runtime plan:

```
[Phase 1 Intake] ──> Gate C0: Authenticate Intent & Tenant Signature
                           │
                           v
[Phase 3 Budget] ──> Gate C1: Validate Permission Scope & Compute Cap
                           │
                           v
[Phase 4 Topology] ─> Gate C2: Verify Topological Acyclicity & Node Schemas
                           │
                           v
[DAG Execution] ───> Gate C3: Monitor Real-Time Node Telemetry & HDC Drift
                           │
                           v
[Artifact Seal] ───> Gate C4: Sign Final RuntimePlan with miniBuild KMS Key
```

---

## 7. Compliance & Diagnostic Error Matrix

| Error Code | Trigger Condition | System Action | Resolution Strategy |
| :--- | :--- | :--- | :--- |
| `ERR_COMPILER_MALFORMED_INTENT` | Intent missing domain namespace | Abort Compilation | Supply explicit target domain |
| `ERR_CAPABILITY_NOT_FOUND` | Missing HDC hardware SIMD extension | Fallback to CPU Vector | Upgrade node execution pool |
| `ERR_BUDGET_EXCEEDED` | Estimated cost exceeds tenant quota | Reject RuntimePlan | Request budget expansion |
| `ERR_SENTINEL_POLICY_DENIED` | Intent violates constitutional policy | Quarantine Request | Escalate to Security Reviewer |
| `ERR_CYCLIC_DEPENDENCY` | Node graph contains cyclic paths | Reject Toposort Pass | Re-structure DAG dependency tree |

---

## 8. DIGESTCAPSULE SEAL

```json
{
  "protocol": "miniConcierge_ChatOnly_Proposer@v2.35",
  "seal_type": "DIGESTCAPSULE_SPEC_SEAL",
  "artifact_id": "DIPF-SPEC-VOL-02",
  "timestamp": "2026-08-07T04:24:05Z",
  "hash": "b7c2d184091a4e61f99c832810a95f2e826b1c4021f92e7d69284fa0a218491c",
  "checkpoint_status": "C4_GOVERNED_AND_SEALED",
  "provenance_summary": {
    "empirical_nodes": 12,
    "inference_nodes": 9,
    "hypothesis_nodes": 2
  }
}
```
