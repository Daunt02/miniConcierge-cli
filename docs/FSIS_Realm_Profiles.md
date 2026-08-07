# FSIS Realm Profiles

This document defines expandable FSIS (Fractal Sovereign Intelligence Swarm) sandbox realm profiles for miniConcierge/miniAuto integrations. Each profile includes purpose, governance constraints, agent roles, scheduling, data sources, privacy & retention, and a sample profile (JSON/YAML) suitable for the sandbox.

---

## 1) Default Realm

- Purpose: General-purpose sandbox for bounded agent experiments.
- Governance: Human-in-the-loop review at capsule boundary; low-sensitivity data only.
- Agents: Manager, QA, Worker, Observer.
- Scheduling: Ad-hoc runs only.
- Data sources: Synthetic or allowed public datasets.
- Retention: 7 days by default.

Sample (YAML):

```yaml
realm: default
purpose: "General-purpose sandbox"
governance:
  review_gate: human
  sensitivity: low
agents:
  - manager
  - qa
  - worker
  - observer
scheduling: ad-hoc
retention_days: 7
```

---

## 2) Watchtower Realm (Surveillance / Longitudinal Monitoring)

- Purpose: Long-running monitoring of specified sources for changes, anomalies, or drift.
- Governance: Strict access controls, periodic human review, automated receipts for each scrape/observation. Must implement rate-limiting and adhere to ScrapeAllowed constraints.
- Agents: Scheduler/Orchestrator, ScraperAgents, Aggregator, Verifier (lightweight on-chain or Merkle anchor), Alerting/Reporter, Observer.
- Scheduling: Cron-like recurrent schedules with jitter and backoff; supports prioritization windows.
- Data sources: Public web endpoints, approved feeds, enterprise telemetry (per policy).
- Privacy & retention: Data retention policy per-source; PII redaction pipeline required; retention configurable (default 90 days) with secure archival for longer-term evidence.
- Compliance: Must emit signed receipts (Merkle/root hash) per capsule; governance wallet/anchor node records anchors.
- Limits: Rate limits, concurrency caps, per-source polite scraping headers, and opt-out handling.

Operational notes:

- Use envelope-level receipts so each observation has cryptographic provenance.
- Aggregator computes longitudinal deltas and HDC/hypervector summaries for efficient drift detection.
- Alerting uses quorum-based verification to reduce false positives (e.g., 3 independent ScraperAgents must corroborate a change before raising high-severity alert).

Sample (JSON):

```json
{
  "realm": "watchtower",
  "purpose": "Longitudinal surveillance and change-monitoring",
  "governance": {
    "review_gate": "periodic_human",
    "access_control": "role_based",
    "signed_receipts": true,
    "sensitivity": "medium"
  },
  "agents": [
    "scheduler",
    "scraper_agent",
    "aggregator",
    "verifier",
    "alert_reporter",
    "observer"
  ],
  "scheduling": {
    "type": "recurring",
    "cron": "@hourly",
    "jitter_seconds": 30,
    "backoff": "exponential",
    "priority_windows": ["business_hours"]
  },
  "data_sources": [
    { "type": "http", "politeness": "strict", "max_rps": 1 },
    { "type": "rss", "max_rps": 2 }
  ],
  "privacy": {
    "pii_redaction": true,
    "retention_days": 90,
    "archival_after_days": 365
  },
  "limits": {
    "concurrency": 5,
    "daily_quota": 10000
  }
}
```

---

## 3) Verifier Realm

- Purpose: High-assurance verification, cross-checking, and validation of evidence/claims produced by other realms.
- Governance: Strong crypto anchoring (Merkle/chain anchors), multi-signer approval for critical anchors.
- Agents: Verifier, OracleAdapter, Auditor.
- Scheduling: Triggered by capsule completion or on-demand.
- Retention: Anchors persisted; raw evidence retained per policy.

Sample (YAML):

```yaml
realm: verifier
purpose: "High-assurance verification and anchoring"
agents:
  - verifier
  - oracle_adapter
  - auditor
go_vetting: multi-sign
scheduling: on-demand
retention_days: 365
```

---

## 4) Auditor / Compliance Realm

- Purpose: Internal audits, policy compliance checks, and post-hoc investigations.
- Governance: Read-only access to anchored evidence; strict audit logs for investigators.
- Agents: Auditor, Reporter, InvestigatorAssist.
- Scheduling: On-demand or periodic (quarterly).
- Data handling: Read-only derivatives; no uncontrolled external writes.

---

## 5) Research Sandbox Realm

- Purpose: Experimental agents, model training, and HDC experiments with synthetic or provably-sealed datasets.
- Governance: Isolated network, deterministic seeds, replayable runs, ephemeral credentials.
- Agents: Trainer, Evaluator, ResearchObserver.
- Scheduling: Batch runs.

Sample (JSON):

```json
{
  "realm": "research",
  "purpose": "Experimental and reproducible research",
  "governance": { "isolation": true, "replayable": true },
  "agents": ["trainer", "evaluator", "research_observer"],
  "scheduling": { "type": "batch" },
  "retention_days": 30
}
```

---

## Implementation Tips for Sandbox Integration

- Profiles should map to runtime policies enforced by the orchestration layer (rate limits, agent quotas, anchor policies).
- Store profiles as JSON/YAML under `config/realms/` for programmatic loading and validation.
- Implement a profile validator that enforces required fields: `realm`, `purpose`, `governance`, `agents`, `scheduling`, `retention`.
- Ensure every run emits a signed capsule receipt summarizing source hashes, schedule, agent roster, and governance anchor.

If you'd like, I can:

- Add programmatic JSON/YAML files under `config/realms/` and a small Python validator in `mini_concierge_app` to load and validate them.
- Update any existing sandbox README to reference these profiles.
