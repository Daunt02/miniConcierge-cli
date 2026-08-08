# ObservabilityContract

Required OTEL Events:
- `IntentReceived`
- `IntentNormalized`
- `PlanGenerated`
- `DAGCompiled`
- `NodeExecutionStarted`
- `NodeExecutionCompleted`
- `ToolInvoked`
- `MemoryWritten`
- `VerificationCompleted`

**Required Payload Fields for ALL Events:**
- `traceId`: Matches W3C standard, deterministic based on DAG ID.
- `spanId`: Unique identifier for the specific operation span.
- `timestamp`: ISO-8601 UTC timestamp.
- `correlationId`: Passed through via `X-Correlation-Id` header.
- `payload`: Structured JSON object containing phase-specific context.
