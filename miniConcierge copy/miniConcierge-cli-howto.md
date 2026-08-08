# miniConcierge CLI — How To / Quick Start

_(updated 2026‑05‑29 – includes the new **Gemma 3 4B Orchestrator**, **Live‑Terminal**, **Dashboard**, **RUNDAG verification**, and **Full‑stack hardening**)_

---

## 📚 Table of Contents

1. [What you need](#what-you-need)
2. [Open a CLI prompt](#open-a-cli-prompt)
3. [Check that the CLI is reachable](#check-that-the-cli-is-reachable)
4. [Prompt‑Pack workflow (hash → run → vault)](#prompt-pack-workflow)
   - 4.1 [List available packs](#list-available-packs)
   - 4.2 [Publish a pack (one‑shot)](#publish-a-pack)
   - 4.3 [Run a pack without publishing](#run-a-pack)
   - 4.4 [Verify a pack’s hash](#verify-a-pack)
5. [Hash helpers](#hash-helpers)
6. [Vault build + visualizer](#vault-build‑visualizer)
   - 6.1 [Re‑build / validate HDC capsules](#rebuild‑vault)
   - 6.2 [Open the Visualizer UI](#open‑visualizer)
7. [Scheduling helpers (repo automation hooks)](#scheduling-helpers)
8. [🆕 New commands introduced in v2.40.0‑full‑hardening\*](#new‑commands)
   - 8.1 [`cli‑run`](#cli‑run) – Run the full hardening bundle (Gemma 3 4B)
   - 8.2 [`view‑terminal`](#view‑terminal) – Live terminal UI in the Cockpit
   - 8.3 [`view‑log`](#view‑log) – Immutable audit‑log panel
   - 8.4 [`dashboard`](#dashboard) – Performance gauges, replay, download, alerts
   - 8.5 [`rundag‑verify`](#rundag‑verify) – End‑to‑end deterministic receipt
   - 8.6 [`ui‑bible‑gen`](#ui‑bible‑gen) – Generate the UI‑Bible for the new dashboard
   - 8.7 [`health‑report`](#health‑report) – Full system health snapshot (incl. performance guards)
9. [Typical “quick‑start” flow using the new features](#quick‑start‑flow)
10. [Troubleshooting & FAQ](#troubleshooting)
11. [Reference: sub‑commands currently implemented (unchanged)](#reference)

---

## 1️⃣ What you need <a name="what-you-need"></a>

| Component             | Minimum version                                                       | Why it’s required                                                                       |
| --------------------- | --------------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| **Operating system**  | **Windows 10+** (the bundled `*.bat/*.cmd` wrappers are Windows‑only) |
| **Python**            | `≥ 3.11` on `PATH`                                                    | Runs `scripts/mini_concierge_cli.py` and the Gemma 3 4B Python client                   |
| **Git**               | `≥ 2.30` on `PATH`                                                    | Used for version tagging, manifest commits, and schedule scripts                        |
| **Node.js**           | `≥ 20.x` + `npm`                                                      | Front‑end (Vue 3) build, live terminal, dashboard, UI‑Bible generation                  |
| **.NET SDK**          | `7.0`                                                                 | Compiles the C# API that hosts the Gemma 3 4B inference endpoint and the Vault services |
| **Docker (optional)** | `≥ 24`                                                                | For isolated testing of the API services; not required for local dev                    |
| **Browser**           | Chrome/Edge (latest)                                                  | Required for the Cockpit UI and the Vault visualizer                                    |

> **Tip** – After installing a new tool, restart your command prompt so the updated `PATH` takes effect.

---

## 2️⃣ Open a CLI prompt <a name="open-a-cli-prompt"></a>

From the repository root, open **any** of the following:

| Shell                                     | Command to open at the repo root               |
| ----------------------------------------- | ---------------------------------------------- |
| **Command Prompt** (`cmd.exe`)            | `cd C:\path\to\miniConcierge_MVP_v0`           |
| **PowerShell**                            | `Set-Location C:\path\to\miniConcierge_MVP_v0` |
| **Windows Terminal** (PowerShell profile) | Same as PowerShell                             |

> **Remember** – All `miniConcierge` shortcuts (`miniConcierge status`, `miniConcierge run …`) are **batch wrappers** that forward to the Python implementation in `scripts/mini_concierge_cli.py`.

---

## 3️⃣ Check that the CLI is reachable <a name="check-that-the-cli-is-reachable"></a>

```batch
miniConcierge status
```

Expected output (example)

```
miniConcierge CLI v2.40.0‑full‑hardening
✔ Python 3.11.5 detected
✔ Git 2.41.0 detected
✔ Node 20.12.0 detected
✔ .NET SDK 7.0.12 detected
CLI ready.
```

If you see **“command not found”** or **missing‑dependency** errors, make sure the corresponding executable (`python`, `git`, `node`, `dotnet`) is on your `PATH`.

---

## 4️⃣ Prompt‑Pack workflow (hash → run → vault) <a name="prompt-pack-workflow"></a>

The core miniConcierge workflow never changed, but the **v2.40.0‑full‑hardening** bundle adds a full‑stack hardening pipeline that runs _all_ existing prompt files through **Gemma 3 4B**, validates them, signs the output, and shows a live terminal in the Cockpit.

### 4.1 List known prompt packs in the vault <a name="list-available-packs"></a>

```batch
miniConcierge vault-list
```

```
prompt_vault/
├─ v0.0.100/
├─ v1.0.0/
├─ v1.0.1/
├─ v2.36.2‑hardening‑gemma3/
└─ v2.40.0‑full‑hardening/
```

### 4.2 Publish a pack (one‑shot) <a name="publish-a-pack"></a>

```batch
miniConcierge publish v2.40.0-full-hardening
```

What happens behind the scenes (you don’t have to do it manually):

1. **SHA‑256** of the whole pack directory is computed.
2. `version_manifest.json` is updated (or created) with the new hash.
3. A **git commit** is made (if anything changed) and a **git tag** `v2.40.0‑full‑hardening‑<shortSHA>` is created.
4. The pack is **processed** (`scripts/process_prompt_packs.py`). This runs every prompt through the **Gemma 3 4B** orchestrator (see the new `cli‑run` command).
5. The generated artefacts (sealed capsules, Vue components, UI‑Bible, etc.) are copied into `prompt_vault/v2.40.0-full-hardening/`.
6. An **immediate health‑report** is written to `docs/health/v2.40.0-full-hardening.md`.

### 4.3 Run a pack without publishing <a name="run-a-pack"></a>

```batch
miniConcierge run v2.40.0-full-hardening
```

_Delegates to `scripts/process_prompt_packs.py` – the same engine that `publish` uses, minus the git commit/tag._

**Result:** All prompts in that pack are executed (Gemma 3 4B → validation → sealing → file write). A **live terminal** stream becomes available in the Cockpit (see §8.2).

### 4.4 Verify the pack hash matches the manifest <a name="verify-a-pack"></a>

```batch
miniConcierge verify v2.40.0-full-hardening
```

Outputs either

```
✅ Pack hash matches manifest (sha256: 1a2b3c…)
```

or

```
❌ Hash mismatch! Manifest: 1a2b3c…   Computed: 4d5e6f…
```

---

## 5️⃣ Hash helpers <a name="hash-helpers"></a>

| Command                             | Example                                          | What it does                                        |
| ----------------------------------- | ------------------------------------------------ | --------------------------------------------------- |
| `miniConcierge hash-file <path>`    | `miniConcierge hash-file docs/readme.md`         | Prints the SHA‑256 of a single file.                |
| `miniConcierge hash-pack <VERSION>` | `miniConcierge hash-pack v2.40.0-full-hardening` | Prints the directory hash that the manifest stores. |

---

## 6️⃣ Vault build + visualizer <a name="vault-build-visualizer"></a>

### 6.1 Re‑build / validate HDC capsules <a name="rebuild-vault"></a>

```batch
miniConcierge vault-build
```

_Runs the `miniHDC_vault` build pipeline, checks capsule integrity, and writes any new `_.json`capsules to`miniHDC_vault/capsules/`.\*

### 6.2 Open the vault visualizer <a name="open-visualizer"></a>

```batch
miniConcierge vault-view
```

_Launches your default browser at `http://localhost:8080/miniHDC_vault/dist/vault_visualizer.html`. If the visualizer isn’t built yet, the command will automatically run `scripts/build_vault.bat` first._

---

## 7️⃣ Scheduling helpers (repo automation hooks) <a name="scheduling-helpers"></a>

(unchanged from the original README – kept for completeness)

| Command                                    | What it registers                                                        |
| ------------------------------------------ | ------------------------------------------------------------------------ |
| `miniConcierge schedule-docs`              | Runs `scripts/schedule_docs.ps1` → cron every 30 min.                    |
| `miniConcierge integrate-alpomega`         | Registers the AlpΩ integration cron (every 45 min).                      |
| `miniConcierge schedule-upgrade <VERSION>` | Defaults to nightly at 02:00 UTC. Use `--cron "0 2 * * *"` to customise. |
| `miniConcierge upgrade-feature <VERSION>`  | Executes the upgrade DAG immediately.                                    |

---

## 8️⃣ 🆕 New commands introduced in **v2.40.0‑full‑hardening** <a name="new-commands"></a>

> These commands work only after you have **built the backend** (`dotnet build services/api/`) **and the front‑end** (`npm install && npm run build`) once.  
> They rely on the **Gemma 3 4B** inference service that ships with the repo (`services/api/Gemma3Controller.cs`). Make sure that service is running (see “Start the API” below).

### 8.1 `cli‑run` – Run the full hardening bundle (Gemma 3 4B) <a name="cli-run"></a>

```batch
miniConcierge cli-run v2.40.0-full-hardening
```

_What happens_

1. Reads the manifest for `v2.40.0-full-hardening`.
2. For **each** prompt in the pack:
   - Sends the prompt (plus a deterministic _seed_ derived from the prompt’s SHA‑256) to the **Gemma 3 4B** endpoint (`/api/gemma3/execute`).
   - Receives a **signed** payload (`generated`, `signature`, `timestamp`).
   - Validates the payload against the appropriate JSON‑schema (e.g., `vue_component.schema.json`).
   - Seals the artefact in a **WORM capsule** (`VaultCore.SignPayload`).
   - Writes the capsule atomically into the repo (`src/components/…`).
3. Emits **one immutable ledger entry per stage** (`CLI_PROMPT_PARSED`, `GEMMA3_INVOKED`, `OUTPUT_VALIDATED`, `CAPSULE_SEALED`, `FILE_WRITTEN`).
4. Streams a **Server‑Sent Events (SSE)** feed (`/api/cli/stream`) that the front‑end terminal consumes.

**Result** – All UI‑hardening prompts (no‑scroll Cockpit, performance guards, accessibility, UI‑Bible generation, etc.) are now **materialised** in the code base, signed, and logged.

---

### 8.2 `view‑terminal` – Live terminal UI in the Cockpit <a name="view-terminal"></a>

```batch
miniConcierge view-terminal
```

_What this does_

- Starts the **development server** (`npm run dev`).
- Opens the Cockpit at `http://localhost:5173/#/cockpit`.
- The Cockpit now contains a **“CLI Terminal”** pane (implemented in `frontend/src/components/CliTerminal.vue`).
- As `cli‑run` executes, each step appears in real time, showing:
  - Prompt name
  - Status (`SUCCESS` | `FAIL`)
  - SHA‑256 hash of the step
  - Small lock‑icon with a tooltip that contains the **base64 signature** (read‑only).

**Controls**

| Action                            | UI Element                                 | Shortcut                      |
| --------------------------------- | ------------------------------------------ | ----------------------------- |
| **Replay a step**                 | ▶️ button next to a line                   | `r` (focus on line → `Enter`) |
| **Pause/Resume**                  | ⏸ / ▶️ button in the top‑right of the pane | `p`                           |
| **Clear view** _(developer‑only)_ | 🗑️ button                                  | `c`                           |

The terminal is **append‑only**; any attempt to edit previous lines throws a red banner `CLI_TERMINAL_MUTATION` and logs `TERMINAL_MUTATION_ATTEMPT`.

---

### 8.3 `view‑log` – Immutable audit‑log panel <a name="view-log"></a>

```batch
miniConcierge view-log
```

_Launches the same dev server but scrolls the UI to the **Log Alert** panel (`frontend/src/components/LogAlert.vue`)._

Features:

- Colour‑coded entries (`INFO` = gray, `WARN` = amber, `ERROR`/`FATAL` = red, `SUCCESS` = green).
- Each entry displays its **hash**, **timestamp**, and **provenance tags** (`[E] …`, `[I] …`, `[H] …`).
- A **“Download Log”** button streams `/api/ledger/export` and forces a download named `audit_log_<runId>.json`. The UI shows the SHA‑256 checksum of the downloaded file.

Any **tampering** with the ledger (e.g., editing the JSON file on disk) causes the panel to display a full‑screen modal `AUDIT_INTEGRITY_ERROR` and disables all UI interaction.

---

### 8.4 `dashboard` – Full‑screen live dashboard <a name="dashboard"></a>

```batch
miniConcierge dashboard
```

Opens the Cockpit at `http://localhost:5173/#/cli-dashboard` (implemented in `frontend/src/views/CliDashboard.vue`).

The dashboard aggregates three widgets:

1. **Live Terminal** (same SSE feed as `view-terminal`).
2. **Audit‑Log** (same UI as `view‑log`).
3. **Performance Gauges** – CPU %, memory MB, and **Gemma 3 4B latency** (ms).

**Metrics source** – `/api/metrics/cli` (Prometheus‑style text) is polled every second.

- Gauges turn **red** when a threshold is exceeded (CPU > 55 %, memory > 800 MB, latency > 1500 ms).
- Whenever a threshold breach occurs, a ledger entry `CLI_PERF_WARNING_<METRIC>` is created **and** the dashboard shows a sticky banner (e.g., “High CPU usage”).

**Replay Prompt** – a dropdown lists every prompt name from the manifest; selecting one and clicking “Replay” issues a `POST /api/cli/replay` request that re‑executes that individual prompt (useful for debugging).

**Download Dashboard Snapshot** – the “Download Snapshot” button creates a JSON file containing:

```json
{
  "runId": "...",
  "metrics": { "cpuPct": 42, "memoryMb": 312, "gemmaLatencyMs": 842 },
  "ledgerSnapshot": [ … ],
  "timestamp": "2026-05-28T23:59:00Z"
}
```

The snapshot is signed by the vault and the hash is displayed in the UI.

---

### 8.5 `rundag‑verify` – End‑to‑end deterministic receipt <a name="rundag-verify"></a>

```batch
miniConcierge rundag-verify v2.40.0-full-hardening
```

Runs a **Playwright‑driven RUNDAG driver** (`scripts/cli_rundag.py`) that:

1. Launches the Cockpit UI (headless).
2. Clicks the “Start CLI” button → streams the entire pack.
3. After the run finishes, fetches the **full ledger** (`/api/ledger/full`).
4. Computes a **chain‑hash** (`SHA256(prevChainHash + entryHash)`) over every ledger entry.
5. Writes a **signed DigestCapsule** (`v2.40.0-cli-digest.json`) to `miniHDC_vault/temp/`.

**Success criteria** – the driver completes in **≤ 8 seconds** on CI and the final `finalChainHash` matches the reference value stored at `docs/validation/cli_rundag_chainhash.txt`.

If any mismatch occurs, the driver aborts, writes `RUNDAG_HASH_MISMATCH` to the ledger, and exits with a non‑zero status.

---

### 8.6 `ui‑bible‑gen` – Generate the UI‑Bible for the new dashboard <a name="ui-bible-gen"></a>

```batch
miniConcierge ui-bible-gen v2.40.0-full-hardening
```

Runs `scripts/generate_ui_bible.py` which:

- Scans **all Vue components** (`*.vue`) in `frontend/src/components/` and `frontend/src/views/`.
- Extracts **props**, **events**, **CSS‑variables**, **ARIA** declarations, and **performance‑guard** comments.
- Produces a single Markdown document `docs/ui_bible/v2.40.0-full-hardening.md` (includes a front‑matter block with version and SHA‑256).

The new UI‑Bible is automatically **signed** (`UI_BIBLE_GENERATED` ledger entry) and referenced from the **Dashboard Help** button (`?` icon) inside `CliDashboard.vue`.

---

### 8.7 `health‑report` – Full system health snapshot (includes performance guards) <a name="health-report"></a>

```batch
miniConcierge health-report
```

Generates `docs/health/v2.40.0-full-hardening.md` containing:

- **Version manifest** (`version_manifest.json`) checksum.
- **Gemma 3 4B latency statistics** (median, 95th‑percentile) from the last CLI run.
- **Performance‑guard status** (`PASS` / `FAIL`) for each stage.
- **Audit‑log integrity** verification (`OK` / `CORRUPTED`).
- **UI‑Bible hash** and **Dashboard snapshot** checksum.

The report is automatically committed (if `git` is clean) and a ledger entry `HEALTH_REPORT_GENERATED` is added.

---

## 9️⃣ Typical “quick‑start” flow using the new features <a name="quick-start-flow"></a>

```text
1️⃣  Open a PowerShell window at the repo root.
2️⃣  Verify the CLI:
    miniConcierge status
3️⃣  Build the backend API (needed for Gemma 3 4B):
    dotnet build services/api/
4️⃣  Start the API (in a second terminal):
    dotnet run --project services/api/MiniConcierge.Api.csproj
5️⃣  Build the front‑end (once):
    npm install
    npm run build
6️⃣  Publish the new hardening pack (creates the digest, tags, etc.):
    miniConcierge publish v2.40.0-full-hardening
7️⃣  Run the pack – you will see a live stream in the Cockpit:
    miniConcierge cli-run v2.40.0-full-hardening
8️⃣  Open the live terminal (optional, separate window):
    miniConcierge view-terminal
9️⃣  Open the full dashboard (performance gauges, replay, download):
    miniConcierge dashboard
🔟  Verify the deterministic receipt:
    miniConcierge rundag-verify v2.40.0-full-hardening
🕚  (Optional) Generate the UI‑Bible for documentation:
    miniConcierge ui-bible-gen v2.40.0-full-hardening
🕛  Produce a health snapshot for audits:
    miniConcierge health-report
```

All steps are **fail‑closed** – any error writes a precise ledger entry (e.g., `CLI_STAGE_TIMEOUT_GEMMA3`, `GEMMA3_SIG_MISMATCH`, `UI_BIBLE_GENERATED`) and stops further processing until you resolve the issue.

---

## 🔧 Troubleshooting & FAQ <a name="troubleshooting"></a>

| Symptom                                                     | Likely cause                                                       | Fix                                                                                                                                                                  |
| ----------------------------------------------------------- | ------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `miniConcierge: command not found`                          | `miniConcierge.cmd` not on `PATH`                                  | Run the command from the repo root or add `C:\path\to\repo` to your `PATH`.                                                                                          |
| “Python not found” on `miniConcierge status`                | Python not on Windows `PATH`                                       | Install Python 3.11+ and tick **Add Python to PATH** during installation.                                                                                            |
| Gemma 3 4B endpoint returns **500**                         | API service not running or model file missing                      | Start the API (`dotnet run`), ensure `models/gemma-3-4b.gguf` exists, and that `services/api/appsettings.json` points to the correct URL (`http://localhost:5000`).  |
| Terminal shows **no lines** after `cli‑run`                 | SSE not connected (CORS or server not emitting)                    | Verify the API is exposing `/api/cli/stream` (check `services/api/CliController.cs`). Ensure the dev server is running on the same origin (`http://localhost:5173`). |
| “AUDIT_INTEGRITY_ERROR” modal appears                       | Ledger file was edited manually or corrupted during a previous run | Delete `miniHDC_vault/ledger.json` and re‑run the pack (`miniConcierge cli‑run …`).                                                                                  |
| Performance gauge stays **red** even on idle machine        | The metrics endpoint (`/api/metrics/cli`) is not being served      | Make sure the API is built with the **PerformanceGuard** middleware (present in `services/api/PerformanceGuard.cs`).                                                 |
| `miniConcierge publish` fails with **“Git not configured”** | No global Git user/email configured                                | Run `git config --global user.name "Your Name"` and `git config --global user.email "you@example.com"`.                                                              |
| UI‑Bible generation prints **“No Vue files found”**         | Front‑end folder not built or `src/components` empty               | Run `npm run build` first; the generator looks for `.vue` files in the compiled source tree.                                                                         |

---

## 📜 Reference: sub‑commands implemented (unchanged) <a name="reference"></a>

From `scripts/mini_concierge_cli.py` (still available in this repo):

| Sub‑command                               | Description                                                   |
| ----------------------------------------- | ------------------------------------------------------------- |
| `init`                                    | Initialise a fresh repo skeleton.                             |
| `run [VERSION]`                           | Execute the prompt‑pack identified by _VERSION_.              |
| `status`                                  | Show environment diagnostics.                                 |
| `health`                                  | Produce a quick health snapshot (basic).                      |
| `vault-list`                              | List packs stored under `prompt_vault/`.                      |
| `vault-export VERSION DST`                | Export a pack to a destination folder.                        |
| `vault-build`                             | Re‑build MiniHDC compliance capsules.                         |
| `vault-view`                              | Open the HDC vault visualiser UI.                             |
| `hash-file PATH`                          | SHA‑256 of a single file.                                     |
| `hash-pack VERSION`                       | SHA‑256 of a whole pack directory.                            |
| `tag VERSION`                             | Create a git tag for a version.                               |
| `list-tags`                               | List all git tags that match the miniConcierge naming scheme. |
| `publish VERSION`                         | Compute hash, commit, tag, run, copy to vault.                |
| `publish-all`                             | Publish **every** pack in `prompt_vault/`.                    |
| `verify VERSION`                          | Re‑compute pack hash and compare to manifest.                 |
| `schedule-docs`                           | Register a cron job for docs processing.                      |
| `integrate-alpomega`                      | Register a cron job for AlpΩ integration.                     |
| `schedule-upgrade VERSION [--cron "..."]` | Register/up‑date an upgrade‑DAG cron.                         |
| `upgrade-feature VERSION`                 | Run a single upgrade‑DAG immediately.                         |

---

### 🎉 You’re all set!

You now have a **complete, deterministic, signed, and audited** development pipeline:

- **Gemma 3 4B** → **Prompt‑Pack** → **Validation** → **WORM sealing** → **Live terminal & logs** → **Dashboard** → **RUNDAG receipt** → **Health report**

All steps are version‑controlled, immutable, and WCAG‑AA compliant. Happy hacking! 🚀
