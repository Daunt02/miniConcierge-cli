# FailureContract

| Stage | RetryPolicy | Fallback | Timeout | TerminationCondition |
|---|---|---|---|---|
| **IntentCompiler** | None | Reject Input | 5s | Invalid Syntax |
| **PlannerAgent** | 1 Retry (Temperature 0) | Default Safe Plan | 10s | Token Budget Exceeded |
| **ExecutorAgent** | 2 Retries (Exponential) | Graceful Degradation | 30s | System Constraint Violation |
| **VerifierAgent** | None | Flag for Manual Review | 10s | Verification Failed |
| **ToolExecution** | 1 Retry (if transient) | ToolResult.Failure | 5s | ABI Validation Failure |
