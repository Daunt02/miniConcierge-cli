# Failure-Mode Analysis

| Failure | Impact | Detection | Mitigation |
|---|---|---|---|
| 1. Planner exceeds token budget | Plan fails to generate | Token counter trips `PlannerAgent` | Fallback to safe default plan |
| 2. Tool execution timeout | Node execution hangs | Cancellation token triggers | Return `ToolResult.Failure`, retry once |
| 3. Memory write during planning | Corruption of state | Write-barrier throws exception | Isolate memory DI scope per phase |
| 4. DAG cyclic dependency | Infinite loop in graph | Topological sort returns null | Reject DAG immediately during compilation |
| 5. Fan-out exceeds 3 | Overloads concurrency | Engine budget check fails | Abort execution before starting |
| 6. DB connection drops | Memory retrieval fails | Connection health check | Circuit breaker in EF Core / PgVector |
| 7. PII leaks into Prompt | Security breach | `PromptSecurityService` regex | Redact PII strings, alert Security |
| 8. Execution time > 60s | Resource exhaustion | Global cancellation token | Fast-fail engine, return timeout error |
| 9. LLM hallucinated tool | Unknown ABI invoked | IntentCompiler schema check | Return validation error to user |
| 10. Missing Trace ID | Broken observability | Middleware validates header | Generate new correlation ID, flag log |
