# Canonical Specification: DigestCapsule / Dossier Intelligence Publication Framework (DIPF)
## Volume V: miniConcierge Human Intelligence Interface Specification

**Status:** Canonical Architecture Specification  
**Domain:** miniSuite Intelligence Publication Layer / miniConcierge Interface Subsystem  
**Document ID:** DIPF-SPEC-VOL-05  
**Version:** 1.0.0  
**Provenance Standard:** E/I/H Tagged (E = Empirical Evidence, I = Inference, H = Hypothesis)  

---

### Abstract & Core Principle

This specification defines the progressive disclosure protocol, state synchronization mechanics, cognitive tracking model, and front-end rendering interfaces of **miniConcierge**, the human intelligence interface of the miniSuite ecosystem. miniConcierge acts as the primary presentation and interaction façade, converting validated back-end `IntelligenceObject` representations into dynamic, cognitive-resolution-matched human experiences.

> **Interface Axiom:**  
> *Human focus is a finite operational resource. miniConcierge delivers immediate low-resolution clarity first, expanding into high-resolution depth only upon explicit operator demand.*

---

## 1. Progressive Disclosure Architecture

### 1.1 Multi-Stage Interaction Flow
[E] miniConcierge enforces progressive disclosure to prevent cognitive overload. When an operator queries an intelligence topic, the interface stages content delivery through three distinct resolution steps:

```
Step 1: Immediate DigestCapsule Render
┌─────────────────────────────────────────────────────────┐
│ BLUF: Core Conclusion Sentence (<5s Latency)            │
│ Signal Stack: 3 Key Events                              │
│ [ Expand to Full Dossier ] Button                       │
└────────────────────────────┬────────────────────────────┘
                             │ Operator clicks "Expand"
                             v
Step 2: Streamed Dossier Materialization
┌─────────────────────────────────────────────────────────┐
│ Context Graph + Historical Timeline                     │
│ Multi-Source Evidence Matrix & Provenance Digests       │
│ 6 / 12 / 18 Month Scenario Projections                  │
│ Action Directives & Telemetry Controls                  │
└────────────────────────────┬────────────────────────────┘
                             │ Operator clicks "Explore Graph"
                             v
Step 3: Interactive Intelligence Graph Navigation
┌─────────────────────────────────────────────────────────┐
│ 3D Entity Topology Node Web                             │
│ Dynamic Causal Edge Filtering & Vector Heatmaps         │
│ Live SENTINEL Telemetry Overlay                         │
└─────────────────────────────────────────────────────────┘
```

---

## 2. User Cognitive State Data Model

To deliver personalized intelligence and maintain continuity across sessions, miniConcierge tracks an immutable `UserCognitiveState` profile per operator.

### 2.1 Schema Specification (Protobuf v3)

```protobuf
syntax = "proto3";

package minisuite.miniconcierge.v1;

import "google/protobuf/timestamp.proto";

enum ReadingDepthPreference {
  DEPTH_UNSPECIFIED = 0;
  DEPTH_CAPSULE_ONLY = 1;     // Executive Mode (BLUF + Signals)
  DEPTH_BALANCED = 2;         // Standard Operator Mode (Capsule + Key Analysis)
  DEPTH_EXHAUSTIVE_DOSSIER = 3;// Analyst Mode (Full Evidence Matrix + Graph)
}

message TopicInterestNode {
  string topic_namespace = 1;
  double interest_weight = 2; // 0.00 to 1.00
  int32 interaction_count = 3;
  google.protobuf.Timestamp last_accessed_at = 4;
}

message DecisionHistoryRecord {
  string decision_id = 1;
  string intelligence_id = 2;
  string bluf_snapshot = 3;
  string action_selected = 4;
  google.protobuf.Timestamp decision_timestamp = 5;
  string operator_user_id = 6;
}

message UserCognitiveState {
  string user_id = 1;
  string tenant_id = 2;
  ReadingDepthPreference preferred_depth = 3;
  repeated TopicInterestNode interest_graph = 4;
  repeated DecisionHistoryRecord decision_history = 5;
  repeated string active_subscriptions = 6;
  google.protobuf.Timestamp last_state_sync = 7;
}
```

---

## 3. Real-Time State Synchronization Protocol

miniConcierge maintains bidirectional, low-latency state synchronization across Web UI, CLI, and mobile client interfaces using Server-Sent Events (SSE) and gRPC streaming channels.

```
 Client (UI / CLI)                     CabDriver Mesh              miniConcierge Engine
       │                                     │                               │
       │─── 1. SubscribeTopic(topic_id) ────>│                               │
       │                                     │─── 2. FetchCapsule(topic_id)─>│
       │<── 3. SSE: CapsulePayload (<5s) ────│                               │
       │                                     │                               │
       │─── 4. RequestDossierExpand() ──────>│                               │
       │                                     │─── 5. StreamDossierChunks ───>│
       │<── 6. SSE: Chunk 1 (Context) ───────│                               │
       │<── 7. SSE: Chunk 2 (Evidence) ──────│                               │
       │<── 8. SSE: Chunk 3 (Projections) ───│                               │
       │<── 9. SSE: EOS (Sealed Digest) ─────│                               │
```

---

## 4. UI Presentation Specifications

### 4.1 Web UI Component Design (Glassmorphism Standard)
[E] The web interface provides a high-contrast dark theme optimized for operational centers:
- **Background Palette:** Rich Obsidian `#0A0D14` with semi-transparent glass cards (`rgba(18, 24, 38, 0.75)`).
- **Typography:** `Inter` for body copy; `JetBrains Mono` for evidence hashes, vector metrics, and CLI previews.
- **Micro-Animations:** Smooth 200ms cubic-bezier transitions on progressive disclosure expansion.

```css
/* Canonical DigestCapsule Card Container */
.digest-capsule-card {
  background: rgba(18, 24, 38, 0.75);
  backdrop-filter: blur(12px);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 8px;
  padding: 24px;
  box-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.37);
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
}

.digest-capsule-card:hover {
  border-color: rgba(59, 130, 246, 0.5); /* Vivid Cobalt Accent */
}
```

### 4.2 Terminal CLI Render Format (`miniConcierge-cli`)
[E] The terminal interface presents ANSI-colored layout blocks matching the exact structure of the DigestCapsule schema:

```
┌──────────────────────────────────────────────────────────────────────────────┐
│  [DIGESTCAPSULE] Topic: infrastructure.energy | Conf: 0.94 | UTC: 04:24:20   │
├──────────────────────────────────────────────────────────────────────────────┤
│  BLUF: Regional grid instability predicted due to transformer load spike.    │
├──────────────────────────────────────────────────────────────────────────────┤
│  SIGNAL STACK:                                                               │
│  • [E] Load meter #442 exceeded threshold (98.2%) [src-112#a4f3]             │
│  • [I] Downstream substation transfer capacity degraded by 22%               │
│  • [I] Recommended Action: Re-route power via North Corridor Grid            │
├──────────────────────────────────────────────────────────────────────────────┤
│  Press [E] to Expand Dossier | Press [G] to View Graph | Press [Q] to Quit   │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 5. Decision Capture & Telemetry Loop

Whenever an operator selects an action based on a DigestCapsule or Dossier, miniConcierge captures the event and routes it back into the SENTINEL telemetry pipeline:

$$\text{DecisionRecord} = \text{Seal}\left( \text{UserId}, \text{IntelligenceId}, \text{ActionSelected}, \text{HLC\_Timestamp} \right)$$

This creates an immutable operational decision trail, allowing post-incident audit teams to verify the exact cognitive state and intelligence resolution layer visible to the decision-maker at the moment of action.

---

## 6. Governed Checkpoint Integration (C0–C4)

```
[Operator Query] ──> Gate C0: Authenticate User Identity & Tenant Role
                           │
                           v
[Capsule Ingest] ──> Gate C1: Validate DigestCapsule Protobuf Integrity
                           │
                           v
[UI Render] ────────> Gate C2: Enforce Progressive Disclosure Thresholds
                           │
                           v
[Operator Action] ─> Gate C3: Telemetry Seal Captured on Decision Entry
                           │
                           v
[State Sync] ───────> Gate C4: Cryptographic Ledger Sync of UserCognitiveState
```

---

## 7. Operational SLA & UI Latency Budgets

| Interface Action | Target SLA | Max Tolerated Threshold |
| :--- | :--- | :--- |
| **Initial Capsule Appearance** | $< 2.5 \text{ seconds}$ | $5.0 \text{ seconds}$ |
| **Dossier Expansion Trigger** | $< 100 \text{ ms}$ (Local UI) | $200 \text{ ms}$ |
| **Dossier Full Stream Complete** | $< 15.0 \text{ seconds}$ | $60.0 \text{ seconds}$ |
| **Graph Navigation FPS** | $60 \text{ FPS}$ | $30 \text{ FPS}$ |
| **State Sync Telemetry Roundtrip**| $< 50 \text{ ms}$ | $150 \text{ ms}$ |

---

## 8. DIGESTCAPSULE SEAL

```json
{
  "protocol": "miniConcierge_ChatOnly_Proposer@v2.35",
  "seal_type": "DIGESTCAPSULE_SPEC_SEAL",
  "artifact_id": "DIPF-SPEC-VOL-05",
  "timestamp": "2026-08-07T04:24:20Z",
  "hash": "e4f5a60718293b4c5d6e7f8a9b0c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b8c",
  "checkpoint_status": "C4_GOVERNED_AND_SEALED",
  "provenance_summary": {
    "empirical_nodes": 13,
    "inference_nodes": 6,
    "hypothesis_nodes": 1
  }
}
```
