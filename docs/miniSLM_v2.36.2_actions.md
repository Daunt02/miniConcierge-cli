# miniSLM v2.36.2 — Full Action List & Feature Expression

> **Codename:** ΔDeterminism · Local-SLM Hardening + Storage/Embedding Admin UI + Tenant Isolation
> **Scope:** All three v2.36.2 miniSLM expressions combined:
>
> 1. **Gemma3 local-SLM hardening** (context-window + prompt-template optimization)
> 2. **Admin UI – Storage & Embedding Dashboard** (Vue 3 / Quasar miniSLM cockpit)
> 3. **Multi-Tenant & Namespace Isolation** (tenant-scoped miniSLM state)
>
> **Baseline (current tag):** `v2.36.1` — determinism checkpoint (EventLog, AdapterManifest, DriftPoint, PolicyCompiler)
> **Authoritative spec refs:**
>
> - `RELEASE_NOTES_v2.36.md` §2.3 (miniSLM integration boundaries)
> - `IMPLEMENTATION_PLAN_UM-2.36.md` §2.3 (miniSLM TUB-write → EventLog)
> - `TODO.md` item 12 (miniSLM boundaries: `slm_adapter.py`, TUB writes → EventLog)
> - `docs/spec/dipf/04_minislm_language_renderer_spec.md` (language renderer spec)
> - `whitepapers/current_state_and_roadmap.md` §4.2 (`v2.36.2_hardening_gemma3`)
> - `The miniConcierge Blueprint_ v2.35 to v2.36.txt` (miniSLM+miniHDC extension v2.36.2 Admin UI)
> - `miniConcierge_ Release & Operations Roadmap.txt` (v2.36.2 Multi-Tenant)

---

## 0. Executive Summary

miniConcierge reached **v2.36.1** determinism checkpoint (authoritative EventLog run hash,
typed AdapterManifest/DriftPoint, PolicyCompiler). **miniSLM v2.36.2** hardens the local
semantic layer so it is:

1. **Gemma3-native** — tuned context windows and prompt templates for local small-model execution.
2. **Observable-by-admin** — a browser session window (Vue 3 / Quasar cockpit) exposing live
   storage, embedding, quota, key-rotation, audit, and terminal controls powered by the full
   miniConcierge + ALPOmega engine.
3. **Tenant-isolated & deterministic** — miniSLM state becomes a set of **L1 caches** whose
   TUB writes surface as `TUB_WRITE` EventLog events + EvidenceIndex entries + TUB config hash,
   rebuilt deterministically from the EventLog (never a side-channel mutation).

---

## 1. Scope & Feature Expression Overview

| Feature Area                              | v2.36.2 Feature Expression                                                                                      | Primary Files                                        |
| ----------------------------------------- | --------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------- |
| **A. Local-SLM / Gemma3 Hardening**       | `v2.36.2_hardening_gemma3`: local context-window tuning + prompt-template optimization                          | `slm_adapter.py`, `mini_slm_translator.py`, `slm.py` |
| **B. Storage & Embedding Admin UI**       | Vue 3 + Quasar cockpit for storage metrics, embedding re-index, quota, key rotation, audit log, read-only mode  | `frontend/src/**`, new `admin_ui` endpoints          |
| **C. Multi-Tenant & Namespace Isolation** | Tenant-prefixed `IntakeV2`/`PlanGraph`/`Receipt`/`Capsule`; tenant-scoped vault, quota, RBAC, audit segregation | `slm_adapter.py`, `hdc.py`, `event_log.py`, `vault`  |
| **D. Determinism Integration (L1 cache)** | TUB writes → `TUB_WRITE` EventLog events + EvidenceIndex + TUB config hash; deterministic rebuild               | `event_log.py`, `slm_adapter.py`, `orchestrator.py`  |
| **E. Browser Session Window**             | Launch miniConcierge cockpit in browser with full engine + ALPOmega utilization                                 | `frontend/`, `/api/cli/stream` SSE                   |

---

## 2. Action List — Grouped by Feature

### A. Local-SLM / Gemma3 Hardening (`v2.36.2_hardening_gemma3`)

| #   | Action                                                                                                  | Feature Expression                                           | Acceptance Criterion                                                  |
| --- | ------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------ | --------------------------------------------------------------------- |
| A1  | Detect Gemma 3 backend and set native context-window length (e.g. 8k/16k tokens)                        | `get_slm_adapter()` returns a Gemma3-aware adapter profile   | `slm health` reports `runtime=gemma3` + `context_window=N`            |
| A2  | Add prompt-template registry tuned for local SLM (compact system prompt, no external tool-call grammar) | `mini_slm_translator` uses frozen templates per payload type | Deterministic, byte-identical translation for same input              |
| A3  | Add 2048-token overflow decay (`v_new = v_old · e^(−γ·Δt)`) for long inputs                             | hypervector eviction on token-limit breach                   | No context overflow; oldest vectors evicted by cosine threshold       |
| A4  | Freeze vocabulary per release; require C4 upgrade for new tokens                                        | token-mask enforcement                                       | `slm calibrate` emits deterministic calibration hash                  |
| A5  | Zero-temperature (`T=0.00`) + schema-mask enforcement for all local renders                             | CFG-schema mask (Capsule/Dossier)                            | `slm encode`/`insert` produce machine-identical vectors for same seed |
| A6  | Citation-embedding + confidence-prefix (`【c=0.84】`) on rendered artifacts                             | `<fact source=… confidence=…>` tags                          | Every fact tag maps to EvidenceMatrix claim (Sentinel C2)             |
| A7  | Add `MINICONCIERGE_REDACT_DEBUG` redaction guard on telemetry translation                               | `[REDACTED]` for hashes/deviation/state-vector               | No sensitive value leaks through logs when flag set                   |

### B. Storage & Embedding Admin UI (Browser Session Cockpit)

| #   | Action                                                                       | Feature Expression                                            | Acceptance Criterion                                    |
| --- | ---------------------------------------------------------------------------- | ------------------------------------------------------------- | ------------------------------------------------------- |
| B1  | Stand up Vue 3 + Quasar cockpit served in-browser                            | `frontend/` app with `CliTerminal`, `Cockpit`, `AdaptersList` | Browser session window opens at the cockpit route       |
| B2  | Quota Management control (slider → `POST /admin/quota`)                      | visible quota, used bytes, eviction count                     | UI reflects quota state; readonly role disables control |
| B3  | Key Rotation control (`POST /admin/keys/rotate`)                             | last rotation timestamp, key fingerprint                      | Rotation triggers new DEK; audit receipt emitted        |
| B4  | Batch Import/Export Bundle (`/export`, `/import`)                            | tar.gz download/upload, validation results                    | Round-trip preserves hashes; invalid bundle rejected    |
| B5  | Embedding Re-index All Profiles (`POST /admin/reindex`)                      | progress bar, re-indexed count                                | All profiles re-indexed; vectors match golden set       |
| B6  | TTL / Expiration daemon toggle                                               | daemon state, next run time                                   | TTL eviction respects quota; receipts logged            |
| B7  | Audit Log Viewer (paginated, searchable → `GET /admin/audit`)                | total entries, latest hash, filter by operation               | Hash-chain verified; entries immutable                  |
| B8  | Read-Only Mode toggle (`POST /admin/read-only`)                              | current mode + reason                                         | Mutating controls disabled when ON                      |
| B9  | Metrics Panel (embedded Prometheus graphs)                                   | storage, HDC latency, eviction rates                          | Live charts render from metric endpoints                |
| B10 | Live CLI terminal via SSE (`/api/cli/stream`), append-only, mutation-blocked | full miniConcierge + ALPOmega command surface                 | Real-time intent stream; edits to history blocked       |

### C. Multi-Tenant & Namespace Isolation

| #   | Action                                                                          | Feature Expression   | Acceptance Criterion                                     |
| --- | ------------------------------------------------------------------------------- | -------------------- | -------------------------------------------------------- |
| C1  | Add `tenant_id` to every miniSLM record (IntakeV2, PlanGraph, Receipt, Capsule) | tenant-scoped hashes | Same seed under different tenants yields distinct hashes |
| C2  | Tenant-scoped vault folders (`/vault/{tenant}/`)                                | storage segregation  | Writes land in tenant-specific path                      |
| C3  | Per-tenant quotas (bytes, runs, embeddings)                                     | quota enforcement    | Exceeding quota returns 413 / rejects write              |
| C4  | Per-tenant RBAC + audit-trail segregation                                       | role-gated endpoints | Cross-tenant read is denied; audit separated             |
| C5  | Tenant-scoped HDC/FAISS shards (`/data/hdc/{tenant}`)                           | vector sharding      | Queries route to correct tenant shard                    |

### D. Determinism Integration (miniSLM = L1 cache)

| #   | Action                                                                    | Feature Expression          | Acceptance Criterion                                     |
| --- | ------------------------------------------------------------------------- | --------------------------- | -------------------------------------------------------- |
| D1  | Emit `TUB_WRITE` EventLog event on every TUB write                        | `EventType.TUB_WRITE`       | Each TUB write appears in `event_log`                    |
| D2  | Include TUB config hash in the TUB-write event payload                    | `tub_config_hash`           | Hash verifiable from event payload                       |
| D3  | Surface TUB writes in EvidenceIndex                                       | evidence entries            | `EvidenceIndex` lists all TUB writes                     |
| D4  | Make miniSLM an L1 cache (reads consult EventLog for authoritative state) | no side-channel mutation    | Rebuilt state == original state from EventLog            |
| D5  | Rebuild TUB state deterministically from EventLog on replay               | replay path                 | Byte-identical rebuild; drift → typed DriftPoint(MEMORY) |
| D6  | Wire `ModelConfig` (temp=0, top_p=1) for all SLM LLM nodes                | deterministic model pinning | `validate_determinism` rejects non-zero temp             |

### E. Browser Session Window (Launch miniConcierge + ALPOmega)

| #   | Action                                                                                               | Feature Expression                                                                   | Acceptance Criterion                                                       |
| --- | ---------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ | -------------------------------------------------------------------------- |
| E1  | Provide a launch command opening the cockpit in a browser                                            | `start`-style command OR `python -m cli.main system build-pipeline` + serve frontend | Browser opens to the miniSLM cockpit session URL                           |
| E2  | Wire cockpit to the full `cli.main` command surface (run, dag, slm, hdc, cab, civ, portal, minitest) | full engine utilization                                                              | `slm`/`hdc`/`cab translate`/`civ chat` usable from the terminal in-browser |
| E3  | Expose ALPOmega gate pipeline (`CheckpointGate.run_gates`, `IntentParser`) in the cockpit            | ALPOmega utilization                                                                 | `cab explain <intent>` shows DAG + ΩΣ-CIV trace in-browser                 |

---

## 3. Feature Expression Details (per spec)

### 3.1 miniSLM Language Renderer (from `04_minislm_language_renderer_spec.md`)

- **Mode A – RenderCapsule → DigestCapsule**: ≤30 ms, ≤300 words.
- **Mode B – RenderDossier → Dossier**: ≤120 ms/section, ≤2000 words total.
- Zero-temperature, schema-masking, citation-embedding, confidence-prefix, deterministic tokenisation.
- SENTINEL layers C0–C4: JSON-schema conformity, token-mask compliance, citation existence,
  confidence consistency (±0.02), deterministic repeatability (byte-identical).

### 3.2 miniSLM → CLI surface (from `cli/commands/slm.py`)

| Command                                           | Purpose                               |
| ------------------------------------------------- | ------------------------------------- |
| `slm encode <prompt> [--seed]`                    | Encode text to normalized hypervector |
| `slm insert <id> <prompt> [--category]`           | Encode + store in associative memory  |
| `slm query <prompt> [--k] [--threshold]`          | Semantic retrieval                    |
| `slm health`                                      | Adapter health + corpus stats         |
| `slm calibrate [--target-drift] [--quantization]` | Deterministic self-calibration        |

### 3.3 CabDriver/miniSLM integration (from `cli/commands/cab.py`)

`cab translate`, `cab explain`, `cab route`, `cab help slm`, `cab help hdc` all route through
`MiniSLMTranslator.translate(...)` for deterministic plain-English telemetry.

---

## 4. Suggested Repo-Delta / File Touches

| File                                                 | v2.36.2 Change                                                                        |
| ---------------------------------------------------- | ------------------------------------------------------------------------------------- |
| `src/mini_concierge/cli/core/slm_adapter.py`         | Gemma3 profile, tenant-scoped adapter, L1-cache read path, `TUB_WRITE` event emission |
| `src/mini_concierge/cli/core/mini_slm_translator.py` | Gemma3 prompt templates, redaction guard, vocabulary freeze                           |
| `src/mini_concierge/cli/commands/slm.py`             | tenant flags, `--tenant`, extended health/calibrate output                            |
| `src/mini_concierge/cli/core/event_log.py`           | ensure `TUB_WRITE` carries `tub_config_hash` + EvidenceIndex linkage                  |
| `src/mini_concierge/cli/core/hdc.py`                 | tenant-scoped shards, `event_log_hash` in receipts                                    |
| `src/mini_concierge/cli/core/model_config.py`        | enforce temp=0/top_p=1 for SLM nodes                                                  |
| `frontend/src/**`                                    | Admin UI storage/embedding dashboard; `/api/admin/*` + `/api/cli/stream` wiring       |

---

## 5. Browser Session Launch Command

To open a **miniConcierge session window in the browser** with full engine + ALPOmega utilization:

```bash
# 1. Build the repo pipeline (pack/compile docs/minibuild)
python -m cli.main system build-pipeline --no-backend --no-frontend --minibuild-all

# 2. Start the minibuild change-monitor daemon (records source-change events;
#    it does not execute builds), serve the frontend cockpit (Vue 3), and open
#    a browser session window (the cockpit exposes the SSE terminal at
#    /api/cli/stream plus the slm/hdc/cab controls)
python -m cli.main minibuild engine-start --daemon
npm --prefix frontend run serve   # or your project's Vite dev server
```

Once running, open the cockpit URL in a browser and utilize the full surface from the in-browser
append-only terminal:

```bash
slm health                         # Gemma3 runtime profile + corpus stats
slm encode "Explain HDC" --seed 42
cab translate "pack_publish + hvm_execute"
cab explain "pack_publish + hvm_execute"    # shows DAG + ΩΣ-CIV convergence trace (ALPOmega)
civ chat "Extract metrics and analyze trends"
dag compile "Extract metrics" --out plan.json
hdc similarity <a> <b>
```

---

## 6. Tests & Acceptance

| Test                                | Pass Criteria                                           |
| ----------------------------------- | ------------------------------------------------------- |
| `unit_render_capsule`               | output hash matches golden set ≥99.9%                   |
| `unit_render_dossier`               | C0–C4 all pass                                          |
| TUB-write → EventLog visibility     | every `TUB_WRITE` in `event_log` with `tub_config_hash` |
| Deterministic rebuild from EventLog | rebuilt state byte-identical                            |
| Tenant isolation                    | cross-tenant read denied; shards segregated             |
| Admin UI read-only                  | mutating controls disabled in readonly role             |
| Gemma3 overflow decay               | no token-limit breach; oldest vectors evicted           |
| Backward compat v2.35 capsules      | flagged `determinism_level: legacy-v2.35`               |

---

## 7. Non-Goals (v2.36.2)

- No new governance actors (protocol among existing Σ, Mnemos, Aster, Lumen, Null, Quorum, Forge is formalized, not extended).
- No TLA+ formal verification (candidate UM-2.36-Formal).
- TRANSACT effects remain disabled (deferred to Economic-Sealing UM).
- Live web is not replayable; only snapshot artifacts are.

---

_Version 2.36.2 miniSLM Action List — Local-SLM (Gemma3) Hardening + Storage/Embedding Admin UI + Multi-Tenant Isolation, aligned to the ΔDeterminism kernel._
