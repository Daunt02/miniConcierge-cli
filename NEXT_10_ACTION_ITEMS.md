# Next 10 Action Items — miniConcierge CLI

> **Baseline (current HEAD):** `bb67311` — restructured source tree + comprehensive test suite, `main` branch
> **Released:** v2.36.1 ΔDeterminism checkpoint (EventLog, AdapterManifest, DriftPoint, PolicyCompiler)
> **In flight:** v2.36.2 Phase 1 (miniSLM L1-cache / ΔDeterminism + Gemma3 hardening)
> **Authoritative refs:** `TODO.md`, `IMPLEMENTATION_PLAN_UM-2.36.md`, `CHANGELOG.md`,
> `antigravity/Scale_Roadmap.md`, `docs/HARDENING_PLAN.md`, `docs/cli/reference.md`
>
> **Item 1 status:** VERIFICATION HALF DONE — `tests/test_p06_eventlog_semantics.py` +
> `tests/test_phase1_slm_hardening.py`: **82 passed in 10.31 s** (`_item1_verify.txt` exists and was
> read back). `TODO.md` reconciled against `src/`
> (done/partial items annotated with file pointers and Next-10 handoffs); `CHANGELOG.md` gained a
> `## [Unreleased] — v2.36.2 Phase 1` section; `.gitignore` now excludes stray probe files (`_*.txt`),
> `*.snap`, `*.tubz`, `.system_generated/`, `.miniconcierge/`, `ledger.json`, `SealedCapsule.json`.
> NOT done: full-suite green (only the 2 targeted files were run — full run was never observed to
> completion) and `git commit` (no commit made by the agent).

---

## Reality Check (why these items, in this order)

1. The v2.36.2 core modules already exist (`event_log.py`, `event_log_v2.py`, `tub_config.py`,
   `evidence_index.py`, `l1_cache.py`, `gemma3_profile.py`, `prompt_template_registry.py`) but the tracking
   docs (`TODO.md`) flag them as TODO — **the tracker lags the code**.
2. There are **uncommitted modifications** to core determinism files (`event_log.py`, `ledger_integrity.py`,
   `hvm_engine.py`, `dag_replay.py`, `digestcapsule.py`, `fractal_manager.py`, `web_adapter.py`) — the
   ΔDeterminism loop is **not yet closed end-to-end** (EventLog not yet the authoritative run hash on every
   write path; `gate_engine` not yet enforcing compiled `EffectivePolicy`; `slm_adapter` not yet emitting
   `TUB_WRITE`).
3. The `release.yml` exists but **releases are not yet replayed/signed as a gate** (MC-HARD-012, MC-HARD-018).
4. `config/realms/*.json` exist but have **no validator wired into `matrix diagnostics`** (HARDENING_PLAN #14).

So: close the in-flight determinism loop first, expose it through the CLI and tests, then lock it down with
replay/signing/runbooks. Each item below is a single verify-then-continue unit (per `AGENTS.md`).

---

## The Next 10 Action Items

### 1. Baseline freeze — reconcile source with tracking docs — ✅ DOC-RECONCILIATION DONE, targeted tests green (full suite + commit left to maintainer)
- **Area:** Engineering hygiene / ΔDeterminism closeout
- **Do:** Commit the in-flight EventLog/ΔDeterminism work **after** a full green test run; update `TODO.md`
  checkboxes (items 3/5/7/9/10/12/20-23/25-27 are now partially or fully done in `src/`) and add the
  `[Unreleased]` entries to `CHANGELOG.md`.
- **Files:** `src/mini_concierge/cli/core/*`, `tests/test_p06_eventlog_semantics.py`,
  `tests/test_phase1_slm_hardening.py`, `TODO.md`, `CHANGELOG.md`
- **Acceptance:** targeted suites green (**82 passed in 10.31 s** — see `_item1_verify.txt`, read back ✅);
  `TODO.md` reflects actual implementation state with checked boxes ✅;
  `CHANGELOG.md` has the Phase 1 Unreleased section ✅; full `python -m pytest tests/` + commit
  left to maintainer (agent makes no commits; earlier full-suite attempt never returned observable output).
- **Verify:**
  ```bash
  python -m pytest tests/ -q
  ruff check src/mini_concierge tests/
  mypy --strict src/mini_concierge --ignore-missing-imports
  bandit -r src/mini_concierge -c .bandit -lll
  ```

### 2. MC-090 — Wire EventLog as the authoritative run hash on every write path
- **Area:** ΔDeterminism core
- **Do:** Make every execution path (`ledger_integrity`, `hdc`, `hvm_engine`, `dag_replay`) append to the
  typed EventLog and derive the run hash from canonical EventLog ordering (`event_log_hash`); ensure
  `RunReceipt` references `event_log_hash`; legacy v2.35 runs carry `determinism_level: legacy-v2.35`.
- **Files:** `src/mini_concierge/cli/core/{event_log.py,event_log_v2.py,ledger_integrity.py,hdc.py,hvm_engine.py,dag_replay.py}`
- **Acceptance:** A sandboxed run produces a hash-chained EventLog; replaying the run re-derives a
  byte-identical run hash; no write path persists a sealed trace without `trace_hash`/`trace_signature`.
- **Verify:** `python -m pytest tests/test_p06_eventlog_semantics.py -v` (extend for replay hash equality).

### 3. MC-040/041/042 — Finish adapter/manifest/environment/model pinning
- **Area:** Determinism + scope enforcement
- **Do:** Wire `AdapterManifest` (version + schema-hash pin, `effect_class`, `idempotent`,
  `retry_policy_hash`), `EnvironmentFingerprint` (runtime/OS/lib-hash/timezone), and `ModelConfig`
  (`temperature: 0`, `top_p: 1`, structured mode) into `dag_sealer`, `web_adapter`, and the LLM/SLM path;
  enforce at runtime so scoped portals fail closed.
- **Files:** `src/mini_concierge/cli/core/{adapter_manifest.py,environment_fingerprint.py,model_config.py,dag_sealer.py,web_adapter.py}`
- **Acceptance:** Sealing without a valid manifest/schema-hash is rejected; a model node with `temperature != 0`
  or `top_p != 1` is rejected before execution.
- **Verify:** new unit + hypothesis tests calling `dag seal`/`slm` with invalid pinning; full `python -m pytest tests/`.

### 4. MC-070 — Enforce compiled `EffectivePolicy` in C0–C4 gates
- **Area:** ΩΣ-CIV governance
- **Do:** Rewire `gate_engine.py` so C0–C4 consult the compiled `EffectivePolicy` (deny-by-default, effect
  ceilings, retry bounds, drift-tolerance thresholds) instead of hard-coded checks; emit a `POLICY_COMPILE`
  EventLog event on compile and signed `DENIED` receipts on gate failures; no effect-ceiling escalation
  without Quorum.
- **Files:** `src/mini_concierge/cli/core/{policy_compiler.py,gate_engine.py,retry_policy.py}`
- **Acceptance:** A policy compile produces an `EffectivePolicy` + `POLICY_COMPILE` event; over-ceiling or
  deny-by-default intents fail at the correct gate with a signed denial receipt; retries only on idempotent,
  non-POLICY drift within `max_retries` on a seed-deterministic schedule.
- **Verify:** extend `tests/unit/test_civ_engine.py` + `tests/unit/test_gate_engine.py`; `python -m pytest tests/`.

### 5. miniSLM L1 cache — emit `TUB_WRITE` from `slm_adapter` and prove deterministic rebuild
- **Area:** ΔDeterminism / miniSLM boundary
- **Do:** Wire `slm_adapter.insert` to emit `TUB_WRITE` EventLog events carrying `tub_config_hash`, index them
  via `EvidenceIndex` (keyed `(tenant_id, tub_id)`), and make the L1 cache read path a pure
  `rebuild_from_eventlog()` reconstruction — no side-channel mutation files.
- **Files:** `src/mini_concierge/cli/core/{slm_adapter.py,l1_cache.py,evidence_index.py,tub_config.py,event_log.py}`
- **Acceptance:** Every SLM insert is visible as a `TUB_WRITE` event + `EvidenceIndex` row; a state rebuilt
  from the EventLog is byte-identical to the original; cross-tenant reads are denied.
- **Verify:** `python -m pytest tests/test_phase1_slm_hardening.py -v` (extend with rebuild-equality test).

### 6. ScrapeAllowed — snapshot modes (`MINIMAL`/`AUDIT`/`FORENSIC`) + snapshot-only replay
- **Area:** Portal scope / forensic evidence
- **Do:** Complete `web_adapter` snapshot capture for the three modes; replay must operate **only** over
  snapshot artifacts (never live calls); snapshot hash appears in `RunReceipt`; add `snapshot replay` flow.
- **Files:** `src/mini_concierge/cli/core/web_adapter.py`, `scrapeallowed/action_items.md` (tracker),
  tests for `web_allowed`
- **Acceptance:** A ScrapeAllowed DAG replays with network disabled and re-derives identical evidence hashes;
  mode selection changes evidence verbosity but not evidence hashes for identical DOM snapshots.
- **Verify:** extend `tests/test_web_allowed.py`; run end-to-end `dag seal` → `dag replay` on a ScrapeAllowed capsule.

### 7. CLI — add and register `eventlog` / `policy` / `replay` / `snapshot` commands
- **Area:** User-facing surface
- **Do:** Implement and register the four commands (`eventlog inspect <run_hash>`, `policy compile <policy.json>`,
  `replay <capsule|run_hash>`, `snapshot capture/replay`), update `docs/cli/reference.md`,
  `CLI_REFERENCE.md`, and the `docs/cli/namespaces/*` pages; the doc-lint CI job must pass with zero drift.
- **Files:** `src/mini_concierge/cli/commands/{eventlog.py,policy.py,replay.py,snapshot.py}`, `cli/main.py`, `docs/cli/**`
- **Acceptance:** Each command has help, typed args, exit-code behavior, and one documented example; a
  doc-lint comparison of registered command names vs `docs/cli/reference.md` passes in CI.
- **Verify:** `python -m mini_concierge.cli_main eventlog --help` (repeat for the other three); run the doc-lint job locally.

### 8. Tests + CI gates green across the new ΔDeterminism surface
- **Area:** Quality gates
- **Do:** Add the missing coverage (EventLog chaining + replay hash equality, evidence-index replay,
  gemma3 profile, overflow decay, zero-temperature/schema-mask enforcement, `TUB_WRITE` emission, and
  legacy v2.35 backward-compat flags); keep `ruff`, `mypy --strict`, `bandit`, and `safety` green for the
  new modules and confirm the `ci.yml` matrix (py 3.9/3.11/3.12 × 3 OS) passes.
- **Files:** `tests/`, `.github/workflows/ci.yml`
- **Acceptance:** Full suite green locally and in CI; coverage threshold (≥55%, raise if feasible) met;
  no `# type: ignore` regressions in `src/`.
- **Verify:** `python -m pytest tests/ -q --cov=src/mini_concierge --cov-report=term-missing --cov-fail-under=55`.

### 9. MC-HARD-012 — Mandatory replay audit for release candidates & high-risk runs
- **Area:** Governance / release gate
- **Do:** Enforce deterministic replay (EventLog + snapshot-only evidence) for every release candidate and
  high-risk production run; a `ReplayReport` with typed `DriftPoint[]` that shows drift **blocks promotion**
  unless an explicit, logged exception is approved; wire this gate into `release.yml` and
  `scripts/golden_run_verify.py`.
- **Files:** `src/mini_concierge/cli/core/dag_replay.py` (extend), `.github/workflows/release.yml`,
  `scripts/golden_run_verify.py`, `antigravity/Scale_Roadmap.md` (mark progress)
- **Acceptance:** A deliberately drifted capsule fails the replay gate with a typed `DriftPoint[]`; an
  approved exception is recorded in the audit trail; the golden-run check stays green.
- **Verify:** tamper a test capsule → `dag replay` emits drift and blocks; run `python scripts/golden_run_verify.py`.

### 10. Release sealing & operational closeout — signed artifacts, realm validation, incident runbooks
- **Area:** Production hardening (HARDENING_PLAN #14/#15/#16)
- **Do:** (a) `release.yml` produces Ed25519-signed `.tubz` release assets so `pack verify <release.tubz>`
  succeeds; (b) build a realm-profile validator that `matrix diagnostics` runs against
  `config/realms/*.json` (`default`, `auditor`, `research`, `verifier`, `watchtower`), failing on missing
  required fields; (c) author task-completable incident runbooks (key compromise, ledger drift,
  prompt-injection outbreak, replay failure).
- **Files:** `.github/workflows/release.yml`, `src/mini_concierge/cli/core/matrix_engine.py`,
  `src/mini_concierge/cli/core/digestcapsule.py` (sign path), `config/realms/*.json`, `docs/security/` or `antigravity/`
- **Acceptance:** `pack verify` accepts a release-signed `.tubz` and rejects an unsigned one; `matrix
  diagnostics` reports realm-profile validation; each runbook is a testable playbook (detect → contain →
  recover → postmortem).
- **Verify:** `python -m mini_concierge.cli_main pack verify <signed.tubz>`; `python -m mini_concierge.cli_main matrix diagnostics`.

---

## Sequencing

1. **Items 1–2 first** — they un-deadlock the tracking docs and make the EventLog authoritative end-to-end
   (everything downstream depends on the run hash).
2. **Items 3–6 next** — wire pinning, policy, L1-cache, and snapshot boundaries against the stable EventLog.
3. **Items 7–8** — expose the new surface via CLI and lock it in with tests + CI gates.
4. **Items 9–10** — release-facing governance (replay gate, signed artifacts, runbooks) once the kernel is stable.

## Non-goals (for this cycle, per UM-2.36 §8)

- Enabling TRANSACT effects (deferred to Economic-Sealing UM).
- TLA+ formal verification (candidate UM-2.36-Formal).
- New governance actors (protocol is formalized, not extended).
- Live-web replay (only snapshot artifacts are replayable).

---
_Version 1.0 — next-10 action items for miniConcierge CLI, aligned to the v2.36 ΔDeterminism kernel and the
MC-HARD/Technical-Debt/Hardening-Plan registers._