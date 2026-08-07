# Cross-System Execution Pipeline Matrix & End-to-End Systems Integration

This specification provides the comprehensive master reference for the cross-system execution pipeline matrix and end-to-end integration mapping across the **Python reference worker**, the **C# standard Core**, the **Node.js/TypeScript sync modules**, and the **Vue 3 Operator Cockpit**.

---

## 1. Cross-System Execution Pipeline Matrix

The matrix below maps the inputs, execution components, schemas, outputs, and validation checks across all three backend runtimes:

| Execution Phase | Python Reference Worker | C# Standard Core | Node.js / TypeScript Sync | Input Payload | Output Payload | Cryptographic Validation Anchor |
|---|---|---|---|---|---|---|
| **Intake (C0)** | `run_worker.py` (C0 stage) | `PortalParser.cs` | `@mini-concierge/core` (`planner.ts`) | Raw free-form text CLI arguments | `IntakeV2.json` (Canonical JSON schema) | `IntakeV2` Canonical JSON SHA-256 hash |
| **Planning (C1)** | `run_worker.py` (C1 stage) | `PlanGraph.cs` | `@mini-concierge/core` (`planner.ts`) | `IntakeV2.json` | `PlanGraph.json` (DAG nodes & edges) | Tarjan's SCC acyclic graph check & DAG root hash |
| **Budgeting (C2)** | `run_worker.py` (C2 stage) | `BudgetTracker.cs` | `@mini-concierge/core` (`checkpoints.ts`) | `PlanGraph.json` | Pre-budget status receipt | Total cost sum $\le$ `max_cost_usd` |
| **Execution (C3)** | `run_worker.py` (C3 stage) | `Sentinel.cs` | `@mini-concierge/core` (`sentinel.ts`) | `PlanGraph.json` | `receipt_ledger.jsonl` lines & evidences | Sentinel capability check & adapter authorization logs |
| **Sealing (C4)** | `run_worker.py` (C4 stage) | `VaultSealService.cs` | `@mini-concierge/core` (`capsule.ts`) | Ledgers & evidence streams | `SealedCapsule.json` (signed JSON metadata) | Merkle Tree Root Hash & Ed25519 signature |
| **HDC Memory** | `run_worker.py` | `HdcArchive.cs` | `@mini-concierge/core` (`vectorDb.ts`) | `SealedCapsule.json` | Semantic Vector ($\vec{v} \in \mathbb{R}^{10000}$) | Cosine similarity similarity threshold check $\ge 0.85$ |
| **Agora Cons** | `vickrey.py` | `AgoraMarket.cs` | `@mini-concierge/core` (`auctions.ts`) | Signed VCG Bid Matrix JSON | Normalized weights vector | Social Welfare Maximization check |
| **Arena Sim** | `simulation_protocol.py` | `ArenaSimulator.cs` | `@mini-concierge/core` (`simulator.ts`) | `PERSONA_PROFILE` logs | Virtual conversational logs | VM context scope check & thread timeouts |
| **Telemetry** | `process_prompt_packs.py` | `SignalRTelemetry.cs` | `@mini-concierge/core` (`mqtt.ts` + SSE) | Real-time events JSON | SSE / WebSocket frames | TLS/WSS Client Certificate handshakes |
| **Replay Audit** | `validate_ledger.py` | `ReplayCommand.cs` | `@mini-concierge/core` (`replay.ts`) | `SealedCapsule.json` | `DriftReport.json` | Parity comparison: Computed vs. Stored Hash |

---

## 2. End-to-End Systems Integration Specifications

### A. CLI & Ingestion Lifecycle (CLI -> Core)
- **Input Parse**: CLI (`packages/cli`) accepts parameters, validates paths to block traversal attacks, and routes calls to `@mini-concierge/core`.
- **Intake Creation**: Core parses the `portal_name` (e.g. `miniConcierge v2.35 ToolsAllowed`), resolves capability mappings, and writes a validated `IntakeV2` JSON payload.
- **Data Flow Integration**:
  ```
  CLI Command Ingest ──> Core Intake Parser ──> C0 Check ──> Save to Ingest Vault
  ```

### B. miniAuto Alignment & Training (Human & AI Integration)
- **Feedback Collection**: `miniAuto` collects supervisor scores ($r \in [-1, 1]$) from human operators (via Cockpit UI panels) or AI model heuristics.
- **HDC Memory Update**: The training module applies the score feedback to update the target agent's reputation vector using a Mulberry32 PRNG seed to guarantee reproducible decay.
- **Consensus simplex update**:
  $$ \vec{v}_{\text{reputation}}^{(t+1)} = \alpha \vec{v}_{\text{reputation}}^{(t)} + (1-\alpha) r \vec{v}_{\text{feedback}} $$
- Adjust weight limits dynamically inside the C2 planner bounds on subsequent DAG runs.

### C. Adapter Layer Integration Rules (Core -> Adapters)
- **MQTT Telemetry**: Connection streams (`packages/core/src/adapters/mqtt.ts`) publish execution events to `telemetry/<capsule_id>/event` using secure client TLS certificates.
- **Supabase Storage**: The client bridges local vault repositories with Supabase buckets, uploading snapshots indexed by their Blake3 hashes and resolving files locally on cache hits.
- **Google GenAI wrapper**: The wrapper (`packages/core/src/llm/googleGenai.ts`) acts as the LLM interface, caching queries under system prompt seeds, checking JSON formats, and deducting token cost from C2 budgets.

### D. Agora Marketplace VCG Auctions
- **Sealed-Bid Auctions**: Multi-agent consensus rounds are processed using Vickrey-Clarke-Groves rules.
- **Welfare Maximization**: Bidders request allocation of tasks by submitting utility bidding matrices. Agora computes allocations that maximize total welfare and charges winning agents opportunity costs.
- **Integration Flow**:
  ```
  Collect Agent Bids ──> Maximize welfare ──> Calculate VCG payments ──> Commit to WORM Ledger
  ```

### E. Arena Sandboxed Simulation
- **Context Isolation**: Multi-agent dialogue simulations execute inside Node.js `vm` scopes. Scoped containers cannot import native node modules.
- **Headless & Graphic Rendering**: Telemetry loops coordinate tick rates. The runtime coordinates frame state updates over WebSocket streams with a Unity3D graphics client and a background Blender renderer, saving frame outputs directly to the Vault.

### F. miniHDC Hyperdimensional Vector Math
- **Circular Binding**:
  $$ \vec{z} = \text{DFT}^{-1}(\text{DFT}(\vec{x}) \circ \text{DFT}(\vec{y})) $$
- Circular binding encodes variable-value relationships, maintaining bijectivity and entropy bounds under the constraint layer $\Lambda$.
- **Holographic Bundling**:
  $$ \vec{v}_{\text{consensus}} = \text{norm}(\sum_i w_i \vec{v}_i) $$
  Coherence similarity metric verifies similarity angles against targets:
  $$ \text{similarity} = \frac{\vec{u} \cdot \vec{v}}{\|\vec{u}\| \|\vec{v}\|} \ge 0.85 $$

### G. WORM Ledger Validation Chain
- Every receipt appended to `receipt_ledger.jsonl` contains the hash of the preceding receipt, constructing a cryptographic blockchain lineage:
  $$ h_t = \text{SHA256}(h_{t-1} \mathbin{\Vert} \text{Receipt}_t) $$
- **Tamper checks**: Before processing new DAG runs, the Auditor reconstructs the path chain to verify consistency against the Sealed Capsule. If drift is found, it reports anomalies in `DriftReport.json`.
