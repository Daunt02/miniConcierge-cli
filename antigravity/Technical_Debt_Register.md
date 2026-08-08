# Technical-Debt Register

| ID | Description | Severity | Remediation Plan |
|---|---|---|---|
| TD-01 | In-memory API rate limit store | Medium | Migrate to Redis provider |
| TD-02 | Hardcoded PII regex patterns | High | Implement NLP-based PII detection model |
| TD-03 | Basic topological sort without caching | Low | Implement DAG signature memoization |
| TD-04 | No secret rotation for DB | High | Integrate HashiCorp Vault / AWS Secrets |
| TD-05 | Vue UI lacks comprehensive unit tests | Medium | Implement Vitest suite for UI components |
| TD-06 | Single global timeout for all tools | Medium | Parameterize timeout limits per Tool ABI |
| TD-07 | PgVector queries unoptimized for scale | High | Add HNSW indexing to PostgreSQL schema |
| TD-08 | Minimal error context in UI | Low | Bind SSE error messages directly to toast UI |
| TD-09 | No CI/CD pipeline | High | Implement GitHub Actions for test & build |
| TD-10 | OTEL collector runs in basic config | Medium | Tune batch processing and memory limiters |
