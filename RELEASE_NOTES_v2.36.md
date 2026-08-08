# miniConcierge v2.36 — Official Release List

> **Codename:** ΔDeterminism
> **Status:** REQUIRED HARDENING / OFFICIAL RELEASE
> **Scope:** Core Kernel + ScrapeAllowed + LIVE + miniHack + miniSLM Integration
> **Effect Class:** STRUCTURAL
> **Upgrade Type:** MITIGATION + SPEC COMPLETION
> **Compatibility:** Backward compatible with v2.35 capsules (legacy runs marked `determinism_level: legacy-v2.35`)

---

## 0. Executive Summary

miniConcierge **v2.35** established the deterministic MVP kernel:

- Capsule-based execution
- Deterministic replay posture
- Receipt sealing
- Policy enforcement
- ScrapeAllowed realm
- miniSLM bounded local memory
- Actor governance model (Σ, Mnemos, Aster, Lumen, Null, Quorum, Forge)

However, four structural gaps prevented **full determinism enforcement**:

1. Execution trace is not first-class
2. Adapter/environment pinning is incomplete
3. Drift classification is undefined
4. Scrape replay semantics are underspecified

**v2.36 (ΔDeterminism) completes these areas**, turning miniConcierge into a **deterministic execution engine** that is forensically replayable, drift-classified, adapter-pinned, snapshot-safe, governance-enforced, and memory-bounded.

> **Guiding principle:** We are not adding features. We are sealing structural weaknesses.

---

## 1. New Entities

### 1.1 MC-090 EventLog — Canonical Execution Trace

Replaces the ambiguous "transcript hash" with a typed, append-only, canonicalized execution stream.

```json
{
  "event_id": "uuid",
  "seq": 12,
  "event_type": "TOOL_CALL",
  "actor": "Aster",
  "timestamp": "logical_clock",
  "payload_hash": "sha256",
  "deterministic": true,
  "nondeterministic_reason": null
}
```

**Allowed event types:**

`PLAN_PROPOSAL`, `TOOL_CALL`, `TOOL_RESULT`, `LLM_OUTPUT`, `CHECKPOINT_DECISION`, `BUDGET_TICK`, `EVIDENCE_ADD`, `POLICY_COMPILE`, `QUORUM_DECISION`, `TUB_WRITE`

**Invariants:**

- EventLog must be topologically ordered
- EventLog hash becomes the authoritative run hash
- RunReceipt references `event_log_hash`
- Replay uses EventLog as the source of truth

### 1.2 MC-040/041/042 — Deterministic Adapter Pinning

Eliminates hidden nondeterminism from model or runtime drift.

**MC-040 AdapterManifest**

```json
{
  "adapter_id": "scrape.adapter.v1",
  "adapter_version": "1.3.2",
  "schema_hash": "sha256",
  "effect_class": "READ",
  "idempotent": true,
  "retry_policy_hash": "sha256"
}
```

**MC-041 EnvironmentFingerprint**

```json
{
  "runtime": "node 20.11",
  "os": "linux",
  "lib_hashes": ["sha256"],
  "timezone": "UTC"
}
```

**MC-042 ModelConfig**

```json
{
  "model": "gpt-4.1-2026-01",
  "temperature": 0,
  "top_p": 1,
  "structured_mode": true,
  "provider_snapshot_hash": "sha256"
}
```

**Invariants:**

- Capsule sealing requires AdapterManifest
- ModelConfig is required for all LLM nodes
- EnvironmentFingerprint is required for ScrapeAllowed

### 1.3 MC-050 DriftPoint — Drift Taxonomy Completion

Transforms generic PASS/DRIFT into forensic classification.

```json
{
  "category": "DOM",
  "artifact_path": "evidence/html/page1.html",
  "expected_hash": "sha256",
  "actual_hash": "sha256",
  "nondeterminism_source": "live_web"
}
```

**Drift categories:** `SCHEMA`, `CONTENT`, `ORDER`, `DOM`, `TOOL`, `BUDGET`, `POLICY`, `MEMORY`

**Invariants:**

- ReplayReport must include `DriftPoint[]`
- Drift must never be generic
- Drift must map to EventLog `seq`

### 1.4 MC-070 PolicyCompiler — Policy Compilation & Effect Algebra

Turns declared policy into an executable constraint engine.

**Input:** raw policy
**Output:** `EffectivePolicy` including:

- Adapter allow list
- Effect ceilings (`READ | WRITE | TRANSACT`)
- Retry bounds
- Drift tolerance thresholds

**Effect Algebra:**

- Adapters must declare: `effect_class`, `data_sensitivity_class`, `side_effect_potential`
- Sentinel enforces: deny-by-default, no escalation without quorum

---

## 2. Behavior Changes & Protocol Completion

### 2.1 ScrapeAllowed Replay Semantics

Live web cannot be replayed. ScrapeAllowed now requires **explicit snapshot mode**:

| Level      | Contents                           |
| ---------- | ---------------------------------- |
| `MINIMAL`  | Extracted fields only              |
| `AUDIT`    | Raw HTML + extracted fields        |
| `FORENSIC` | HTML + DOM tree + headers + timing |

**New rules:**

- Replay operates over snapshot artifacts only
- Live web calls are prohibited during replay
- Snapshot artifacts must be included in EvidenceIndex
- Snapshot hash must appear in RunReceipt

### 2.2 Actor Message Protocol Finalization

New schema: `message.schema.json`

**Fields:** `message_id`, `from_actor`, `to_actor`, `type`, `payload_hash`, `event_ref`, `signature`

**Allowed message types:** `PLAN_PROPOSAL`, `BUDGET_DECISION`, `POLICY_OVERRIDE`, `QUORUM_DECISION`, `NULL_CHALLENGE`, `MEMORY_COMMIT`

**Invariants:**

- Only Mnemos may commit to ledger
- Only Quorum may escalate effect ceilings
- Null may challenge but not mutate

### 2.3 miniSLM Integration Boundaries

TUB writes must no longer create hidden state drift:

- TUB writes must appear as EventLog events
- TUB writes must appear in EvidenceIndex
- TUB writes must include TUB config hash
- TUB state must be rebuilt deterministically from EventLog

miniSLM becomes an **L1 cache**, not a side-channel mutation.

### 2.4 Acceptance Check DSL

Acceptance checks become structured and executable:

```json
{
  "type": "regex",
  "target": "report.md",
  "pattern": "Impact:"
}
```

Checkpoint must evaluate the acceptance DSL before PASS.

### 2.5 Deterministic Retry Strategy Hardening

Retries are allowed only when:

- Adapter `idempotent == true`
- `nondeterminism_source != POLICY`
- Retry bound ≤ `EffectivePolicy.max_retries`
- Retry schedule is a deterministic function of seed

---

## 3. Compatibility Matrix

| Concern                   | v2.35 (legacy)      | v2.36 (new)                               |
| ------------------------- | ------------------- | ----------------------------------------- |
| Sealed capsules           | Backward compatible | Backward compatible                       |
| EventLog                  | —                   | Required for new capsules                 |
| AdapterManifest           | —                   | Required for ScrapeAllowed + ToolsAllowed |
| DriftPoint classification | —                   | Mandatory for ReplayReport                |
| determinism_level         | `legacy-v2.35`      | Full determinism                          |

---

## 4. Final State After UM-2.36-ΔDeterminism

miniConcierge becomes:

- ✅ Deterministic execution engine
- ✅ Forensically replayable
- ✅ Drift-classified
- ✅ Adapter-pinned
- ✅ Snapshot-safe
- ✅ Governance-enforced
- ✅ Memory-bounded

> **No silent mutation. No implicit behavior. No replay illusions.**

---

## 5. Repository / CLI Notes (miniConcierge-cli)

This release list also covers the tracking repo `miniConcierge-cli` as it advances toward v2.36:

- **Capsule & integrity primitives** (WORM `.tubz` sealing, extraction, geometry-hash verification) remain the foundation; v2.36 adds EventLog-based run hashing on top of the existing forensic trace sealing (`ledger_integrity.py`).
- **HVM sandbox** (`cli/core/hvm.py`, `cli/core/hvm_engine.py`) — drift interception now aligns to typed DriftPoint categories (DOM/CONTENT/ORDER/TOOL/MEMORY) rather than opaque drift records.
- **miniHDC ledger** (`cli/core/hdc.py`) — append-only chain remains; RunReceipt now references `event_log_hash`.
- **ΩΣ-CIV gates (C0–C4)** (`cli/core/gate_engine.py`) — policy enforcement aligns with the compiled `EffectivePolicy` from MC-070.
- **Determinism** — retry behavior, adapter pinning, and model config follow the hardened rules in §2.5 and §1.2.

> **Note:** The most authoritative, detailed source for the v2.36 product-spec upgrade is the document
> **`miniConcierge v2.35 Upgrade Manifest UM-2.36-ΔDeterminism.docx`** in this repository.

---

## 6. Known Limitations / Non-Goals (v2.36)

- TRANSACT effects remain disabled (as in v2.35 MVP); revenue-grade escrow/cost proofs are deferred.
- FULL formal verification (TLA+) is not included in v2.36; it is a candidate for a future UM.
- Live web execution is not itself replayable; only snapshot artifacts are.
- No new governance actors were added; the protocol among existing actors was formalized.

---

## 7. Candidate Next Steps

- Draft **UM-2.37-Economic-Sealing** (revenue-grade escrow + cost proofs)
- Or **UM-2.36-Formal** (TLA+ machine-checkable invariants for EventLog + DriftPoint)
- Or compress all of this into a 12-entity **"Deterministic Kernel Core"** spec

---

_Version 2.36 Official Release List — Deterministic Hardening & Drift Finalization (UM-2.36-ΔDeterminism)._
