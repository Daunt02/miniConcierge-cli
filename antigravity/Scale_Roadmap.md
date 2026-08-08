# Scale-Roadmap

**Phase 1: MVP Validation (Current)**
- Single tenant, Docker-Compose environment.
- Strict limitations (25 nodes, depth 3) to validate the deterministic state machine.
- In-memory rate limiting and basic pgvector usage.

**Phase 2: Performance Tuning**
- Introduce HNSW indexes for PgVector.
- Optimize DAG topological compilation via memoization.
- Implement UI caching. No new distributed components added.

**Phase 3: Security Hardening**
- Integrate Secret Manager.
- Move from regex to ML-based PII extraction.
- Implement stringent Audit Logs.

**Phase 4: High Availability (Transition Phase)**
- Replicate API instances.
- Setup PostgreSQL HA cluster.
- (Only after this phase is stabilized will distributed tracing / K8s scale-out be considered).

## Production Hardening Action Items

These items consolidate hardening requirements found across the miniConcierge documentation set, including `ThreatModel.md`, `SecurityPipeline.md`, `SYSTEM_CONTRACT.md`, `MemoryContract.md`, `FailureContract.md`, `ObservabilityContract.md`, `Production_Migration_Plan.md`, `Key_Lifecycle.md`, `node_implementation/SECURITY_CONTROLS.md`, and the miniSLM/miniHDC TRD.

| ID | Area | Action Item | Production Acceptance Gate |
|---|---|---|---|
| MC-HARD-001 | Threat Modeling | Complete `STRIDE.md` with spoofing, tampering, repudiation, information disclosure, denial-of-service, and elevation-of-privilege risks for CLI, API, worker, vault, ledger, UI, SDK, and adapter paths. | Every STRIDE row has owner, severity, mitigation, test evidence, and residual-risk decision. |
| MC-HARD-002 | AuthN/AuthZ | Replace bearer-token-only access with scoped JWT/API-key policies, explicit roles, and deny-by-default authorization for ChatOnly, WebAllowed, ToolsAllowed, ScrapeAllowed, vault, replay, and admin commands. | Unauthorized and cross-scope attempts return structured denial receipts and are covered by integration tests. |
| MC-HARD-003 | Secret Management | Move all environment-variable secrets into a managed secret provider or OS vault, with just-in-time injection and zero persistence in Python/Node/C# workers. | No production secret is present in env dumps, logs, capsules, ledgers, screenshots, crash dumps, or generated evidence. |
| MC-HARD-004 | Key Lifecycle | Formalize Ed25519/RSA key generation, custody, rotation, revocation, emergency re-signing, and audit export for C4 capsules and worker identities. | Rotation drill succeeds without breaking historical capsule verification, and revoked keys are rejected. |
| MC-HARD-005 | Anti-Replay | Implement cryptographic nonce plus timestamp validation for API, CLI-to-worker IPC, SDK calls, and adapter invocations. | Requests outside the allowed clock window or reusing a nonce are rejected and logged with correlation ID. |
| MC-HARD-006 | Input Validation | Enforce schema-first validation for intents, DAG IR, adapter manifests, prompt packs, receipts, evidence ledgers, SDK payloads, and gRPC/HTTP boundaries. | Fuzz and malformed-payload tests fail closed before planning, execution, memory write, or vault commit. |
| MC-HARD-007 | Prompt Security | Upgrade prompt-injection detection from simple regex/heuristics to a versioned scoring pipeline with policy thresholds and golden adversarial tests. | Known attacks such as instruction override, system-prompt disclosure, forbidden tool use, and scraped-page injection are blocked or quarantined. |
| MC-HARD-008 | Tool Sandbox | Harden the tool sandbox with process isolation, filesystem allowlists, network egress policy, timeout enforcement, memory/CPU quotas, and capability ceilings. | A compromised tool cannot read host secrets, mutate unauthorized paths, call forbidden network destinations, or exceed resource budgets. |
| MC-HARD-009 | DAG Budget Guard | Enforce depth, node count, fan-out, tool-call count, execution-time, token, and cost budgets at compile time and runtime. | Over-budget DAGs never start execution, and runtime budget breaches emit deterministic failure receipts. |
| MC-HARD-010 | Determinism | Standardize canonical JSON, UTF-8 normalization, newline handling, seed management, timestamp treatment, and cross-language hashing across Python, Node.js, and C#. | The same intent and evidence snapshot produce identical DAG, receipt, capsule, and replay hashes on all supported runtimes. |
| MC-HARD-011 | WORM Ledger | Promote receipt/evidence ledgers to append-only, hash-chained, lock-protected storage with tamper checks before every write. | Manual ledger mutation is detected before new execution begins and produces a high-severity drift report. |
| MC-HARD-012 | Replay Audit | Make replay verification mandatory for release candidates and high-risk production runs, including WebAllowed/ScrapeAllowed evidence snapshot replay. | Replay drift is measured, reported, and blocks promotion unless explicitly approved by a documented exception. |
| MC-HARD-013 | Memory Privacy | Replace regex-only PII filtering with layered detection, redaction, retention controls, and memory-class enforcement for transient, session, and persistent stores. | PII test corpus is redacted before prompt assembly, vector storage, ledger write, and UI rendering. |
| MC-HARD-014 | Vector Store | Harden pgvector/HDC storage with HNSW index strategy, schema versioning, provenance fields, backup/restore drills, recall benchmarks, and drift monitoring. | Recall, p50/p99 latency, index freshness, storage amplification, and replay provenance meet TRD targets. |
| MC-HARD-015 | Observability | Implement the full OpenTelemetry contract for every execution phase and propagate `traceId`, `spanId`, `timestamp`, and `correlationId` across CLI, API, UI, workers, adapters, and SDKs. | Every production incident can be traced from user intent through DAG, tool calls, memory writes, ledger commits, and verification. |
| MC-HARD-016 | Logging Hygiene | Sanitize logs, terminal output, UI telemetry, evidence exports, and metrics labels to prevent secret leakage, PII leakage, and ANSI/VT100 terminal injection. | Log scanners and terminal-injection tests pass in CI, with redaction verified for representative payloads. |
| MC-HARD-017 | Rate Limiting | Replace in-memory rate limiting with distributed token buckets keyed by user, token, IP, tenant, adapter, domain, and tool capability. | Scale-out API instances enforce consistent limits and emit denial receipts under load. |
| MC-HARD-018 | CI/CD Security | Build the release pipeline as lint, typecheck, unit tests, integration tests, replay tests, SAST, dependency scan, container scan, SBOM generation, signing, and deploy gate. | Unsigned, vulnerable, untested, or non-reproducible builds cannot be promoted. |
| MC-HARD-019 | Production Deployment | Complete the migration from Docker Compose to Kubernetes/managed services with ingress, WAF, TLS, network policies, managed Postgres/pgvector, backups, restore drills, and rolling deploys. | A production environment can survive pod loss, database failover, restart, and rollback without losing ledger integrity. |
| MC-HARD-020 | Incident Response | Create operational runbooks for key compromise, ledger drift, prompt-injection outbreak, adapter abuse, PII leak, DB outage, replay failure, and runaway DAG execution. | Tabletop exercises produce verified detection, containment, recovery, and postmortem artifacts for each scenario. |

## Implementation Progress

| ID | Status | Implemented Slice | Verification |
|---|---|---|---|
| MC-HARD-016 | Started | Added core output sanitization for ANSI/VT100 controls, non-printable controls, common API key/token shapes, OpenAI-style `sk-` secrets, and private-key blocks. Wired sanitizer into stdlib JSON logs, audit JSONL writes, and HVM forensic stdout/stderr persistence. | `python -m pytest -p no:cacheprovider --basetemp .system_generated\pytest-tmp tests\unit -q` -> 85 passed. |
| MC-HARD-011 | Started | Added tamper-evident hash/signature metadata for newly persisted HVM forensic traces. `get_forensic_trace` now rejects edited sealed traces, while legacy unsealed records remain readable during migration. Worker spectral introspection now reports sealed-ledger integrity failures as operational gaps. | `python -m pytest -p no:cacheprovider --basetemp .system_generated\pytest-tmp tests\unit -q` -> 91 passed. |
| MC-HARD-006 / MC-HARD-008 | Started | Added mandatory HVM target validation and CIV deontic preflight before sandbox execution. Non-files, non-`.py` targets, and forbidden script patterns now fail before run ID allocation or forensic ledger creation. | `python -m pytest -p no:cacheprovider --basetemp .system_generated\pytest-tmp tests\unit -q` -> 93 passed. |
