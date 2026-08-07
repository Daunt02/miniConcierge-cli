# Agile Action Items: ScrapeAllowed Feature Rollout

An agile roadmap organizing the implementation of the `ScrapeAllowed` adapter across the planning, execution, monitoring, and verification phases.

---

## 1. Backlog & Task Status

| Task ID | Component | Summary | Status | Assignee |
|---|---|---|---|---|
| **MC-SCRP-001** | Documentation | Create Specification, Backlog, and Checkpoint Execution Trace documents | **COMPLETED** | Antigravity |
| **MC-SCRP-002** | Engine | Update `miniConcierge.js` parsing, C0 configurations, and C4 sealing | **IN PROGRESS** | Antigravity |
| **MC-SCRP-003** | Engine | Build Sentinel C3 Rate-Limit check and abortion engine in worker | **TODO** | Antigravity |
| **MC-SCRP-004** | Automation | Script the `schedule_scrape_commit.py` CLI automation pipeline | **TODO** | Antigravity |
| **MC-SCRP-005** | UI (Pinia) | Integrate `ScrapeAllowed` active permissions and mock telemetries | **TODO** | Antigravity |
| **MC-SCRP-006** | UI (Cockpit) | Build visual Scrape Telemetry, active logs, and DOM snapshots in Cockpit | **TODO** | Antigravity |
| **MC-SCRP-007** | UI (Adapters) | Update Adapters list and manage options for Domain and Rate Settings | **TODO** | Antigravity |
| **MC-SCRP-008** | Verification | Verify CLI run sequences, check console out hashes, and capture walkthrough | **TODO** | Antigravity |

---

## 2. Sprint Task Specifications

### [MC-SCRP-002] Engine Parser and Compiler Upgrades
- Modify the Javascript compiler command inside `scripts/miniConcierge.js` so that compiling a ScrapeAllowed intent produces an active DAG with a designated Scrape step (`n1`).
- Modify the `seal` logic to digest DOM snapshots, compute canonical SHA-256 hashes, and log forensic receipts.

### [MC-SCRP-003] Sentinel Rate-Limiting Interception
- Modify the worker execution engine `worker/run_worker.py` to support running `Scrape` tasks.
- Build a rate-limiter check under the C3 Gate. Log crawled sites. If request counts exceed 5 per node, or cooldowns are violated, raise a policy exception, emit a signed `DENIED` receipt, and cancel execution instantly.

### [MC-SCRP-005] UI telemetry integrations (Pinia Store)
- Register `ScrapeAllowed` adapter inside `frontend/src/store/index.js` with active capability checks.
- Supply high-fidelity telemetries (competitor domains crawled, page sizes, extraction speed, and rates).

### [MC-SCRP-006] Premium Operator Cockpit Telemetry Card
- Create an outstanding visual element in `Cockpit.vue` tracking the Scrape Telemetry:
  - Total sites crawled out of step maximums.
  - Active rate-limiting dials (e.g. Requests/sec, active domain status).
  - List of crawled websites.
  - Integration of DOM Snaps directly under Vault evidence.
- Include smooth CSS micro-animations for live crawling statuses.
