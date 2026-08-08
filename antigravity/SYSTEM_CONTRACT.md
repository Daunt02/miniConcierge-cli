# SYSTEM_CONTRACT

## 1.1 Runtime State Machine & Deterministic Execution Flow
The system operates as a strict state machine with the following sequence:
1. `Intent Received`: Raw user intent is captured.
2. `Intent Normalized`: Intent is sanitized and parsed.
3. `Plan Generated`: PlannerAgent synthesizes a plan.
4. `DAG Compiled`: IntentCompiler generates the DAG IR.
5. `Execution`: ExecutionEngine runs the DAG (topological sort, isolated nodes).
6. `Verification`: VerifierAgent checks outcomes against constraints.
7. `Memory Written`: Validated state is committed to memory.
8. `Completed / Failed`: Final state is reached.

## 1.2 Determinism Guarantees
- The exact same intent string must yield the exact same DAG IR JSON.
- Tool executions are isolated; repeated execution of idempotent tools yields identical results.
- OpenTelemetry trace ID generation is deterministically seeded from the DAG ID and Execution ID.

## 1.3 Invariant Rules (I1-I5)
- **I1**: Execution depth shall never exceed 3 levels.
- **I2**: The DAG shall contain no more than 25 nodes.
- **I3**: A node's maximum fan-out to dependencies is strictly 3.
- **I4**: No memory writes are permitted during planning; writes only occur in the Execution or Verification phases.
- **I5**: Any cycle detected during topological sort immediately terminates the execution.

## 1.4 DAG IR Specification (JSON schema)
The DAG Intermediate Representation strictly conforms to the `dag-ir-schema.json` defined in Section 2.

## 1.5 Tool Execution ABI
All tools must implement the `ITool` interface defined in `ToolAbi.cs` (Section 3). Requests and responses must be serializable to JSON.

## 1.6 Failure Handling Contract
Failures are handled per-stage according to the policies defined in `FailureContract.md` (Section 4). Unhandled exceptions return structured `AgentResult.Failure` responses rather than throwing runtime exceptions.

## 1.7 Observability Contract
The system must emit OpenTelemetry (OTEL) traces according to the specification in `ObservabilityContract.md` (Section 5), propagating `traceId`, `spanId`, `timestamp`, and `correlationId`.

## 1.8 Memory Contract
Memory operations are partitioned into Transient, Session, and Persistent classes as specified in `MemoryContract.md` (Section 6), with strict PII filtering and deduplication rules.

## 1.9 Budget Enforcement Contract
ExecutionEngine strictly enforces the following limits per execution:
- Maximum Depth: 3
- Maximum Nodes: 25
- Maximum Fan-out: 3
- Maximum Tool Calls: 10
- Total Execution Time: <= 60 seconds
