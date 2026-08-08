# miniConcierge-Demo-v0 SYSTEM CONTRACT + EXECUTION CORE

This document defines the deterministic execution system contract, acting as a strict build specification for the .NET 8 + Vue 3 system.

## 1. RUNTIME STATE MACHINE & DETERMINISTIC EXECUTION FLOW

### 1.1 State Machine
The core execution engine operates on a strictly forward-moving state machine. Transitions are immutable, and backtracking or recursive transitions are prohibited.

- `IntentReceived`: Initial state. System validates the prompt and auth.
- `CompilingDAG`: The PlannerAgent is converting intent to DAG IR.
- `DAGCompiled`: IR validated against constraints.
- `ExecutionStarted`: Engine traverses the DAG in topological order.
- `NodeExecuting`: Individual tool or action execution.
- `NodeCompleted` / `NodeFailed`: Node result recorded.
- `VerificationRunning`: VerifierAgent inspecting the execution trace.
- `Completed` / `Terminated` / `Cancelled` / `Persisted`: Terminal states. No further execution allowed.

### 1.2 Determinism Guarantees
- Single-pass execution only.
- Strict constraint enforcement on topological traversal.
- Deterministic Scheduler: Parallel execution batches are sorted lexicographically by node ID to ensure absolute execution order determinism.
- Randomness removed from LLM generation where applicable (e.g., structured output generation with low temperature, precise schemas).
- Idempotent tool executions.

## 2. DAG INTERMEDIATE REPRESENTATION (IR)

The canonical schema for execution graphs.

### Schema Definition
```json
{
  "dagId": "uuid",
  "version": "SemVer (e.g., 1.0.0)",
  "nodes": [
    {
      "nodeId": "string",
      "type": "ToolExecution | MemoryWrite | SystemAction",
      "action": "string",
      "inputs": { "key": "value or reference" }
    }
  ],
  "edges": [
    {
      "sourceNodeId": "string",
      "targetNodeId": "string",
      "condition": "success | always | conditional_expr"
    }
  ]
}
```

### Edge Conditions Expression Grammar
Edge `condition` field supports a mini-expression grammar of the form:
`{{var}} == "value"` or `{{var}} != "value"` or `{{var}} > number`. All variables are resolved from the current execution context scope.

### Constraints Model (Hard Limits)
- **MaxDepth**: 3
- **MaxNodes**: 25
- **MaxFanout**: 3
- **Structural Integrity**: DAG must be a Directed Acyclic Graph. Cycles, recursion, and infinite loops are strictly blocked by the compiler validator. Uncontrolled fanout is blocked if degree > `MaxFanout`.

## 3. TOOL EXECUTION ABI (C#)

Whitelist-only execution layer. Reflection-based invocation, shell execution, and broad filesystem access are strictly prohibited.

```csharp
namespace MiniConcierge.Core.Tools
{
    public interface ITool
    {
        string Name { get; }
        string Description { get; }
        ToolSchema GetSchema();
        Task<ToolResult> ExecuteAsync(ToolRequest request, CancellationToken cancellationToken);
    }

    public record ToolSandboxPolicy(
        long MaxCpuMs,
        long MaxMemoryMb,
        long MaxWallTimeSec
    );

    public record ToolSchema(
        string Name,
        string Description,
        IReadOnlyDictionary<string, ParameterSchema> Parameters,
        ToolSandboxPolicy SandboxPolicy
    );

    public record ParameterSchema(string Type, string Description, bool Required);

    public record ToolRequest(
        string ExecutionId,
        string NodeId,
        IReadOnlyDictionary<string, object> Arguments
    );

    public record ToolResult(
        bool IsSuccess,
        string? Output,
        string? ErrorMessage,
        IReadOnlyDictionary<string, object>? StructuredData
    );
}
```

## 4. FAILURE CONTRACT

Per-stage failure behavior with strict termination conditions and isolation rules. No single agent failure crashes the workflow.

| Stage | Retry Policy | Fallback Behavior | Timeout | Termination |
|-------|--------------|-------------------|---------|-------------|
| **Intent Compiler** | 1 Retry | Reject request with `ProblemDetails` | 5s | Invalid syntax |
| **Planner Agent** | 2 Retries | Fallback to minimal safe plan | 10s | Plan exceeds constraints |
| **Executor Agent** | No retries | Fail specific node, mark dependent nodes as failed | 20s | Node exceeds timeout |
| **Verifier Agent** | No retries | Annotate unverified, return raw output | 5s | Verifier exceeds timeout |
| **Tool Execution** | Specific per-tool | Return `IsSuccess = false` | 10s | Tool throws exception |

## 5. OBSERVABILITY CONTRACT

OpenTelemetry (OTEL) compatible structured events tracing every phase of the workflow.

### Structured Event Types
All events emit: `traceId`, `spanId`, `timestamp`, `correlationId`, `structuredPayload`.
- `IntentReceived`: Validation results.
- `IntentNormalized`: Sanitized prompt and context.
- `PlanGenerated`: Planner raw output.
- `DAGCompiled`: DAG structure and constraint checks.
- `NodeExecutionStarted`: Node details, tool name.
- `NodeExecutionCompleted`: Execution duration, result.
- `ToolInvoked`: ABI request boundaries.
- `MemoryWritten`: Memory classification, token count.
- `VerificationCompleted`: Verifier decision and summary.

### 5.2 X-Correlation-Id Header & Span Propagation
Every API response must echo back the incoming `X-Correlation-Id` header (or a freshly generated UUID if missing) in the response headers. This Correlation ID must be embedded in all OpenTelemetry (OTEL) traces and spans created during the request's lifecycle.

### 5.3 PII Redaction Policy
To prevent data leakage through logging pipelines, any OTEL event, log, or trace that contains user-provided input text (such as prompt texts, intents, or unstructured tool outputs) must have all potential PII fields replaced with the string `[REDACTED]` before sending/exporting.

## 7. TUBZ PAYLOAD INTEGRITY & CHECKPOINT GATE C5

### 7.1 TUBz Envelope Invariants
Every execution capsule containing hyper-dimensional vector assets must include a `tubz_refs` array in `envelope.json`. Each entry must record:
- `uuid`: Canonical RFC 4122 string.
- `relative_path`: Relative filepath within capsule root.
- `payload_sha256`: Hexadecimal SHA-256 digest of payload (bytes 256 to payload end).
- `signature_fingerprint`: Key fingerprint or null if unsigned.

### 7.2 Deterministic Ordering & Decoupling
- **Tarball Ordering:** `.tubz` files inside sealed capsule archives must be sorted alphabetically by relative path.
- **Pre-Seal Digesting:** Payload SHA-256 digests are computed and stored in `envelope.json` *before* the envelope signature is generated.
- **Timestamp Decoupling:** Binary header stores strictly logical-clock ticks (`u64`). Physical wall-clock timestamps are prohibited inside `.tubz` files.

### 7.3 Checkpoint Gate C5 (TUBz Integrity)
- **Gate ID:** `C5_TUBZ_INTEGRITY`
- **Evaluation:** Triggered automatically on `⊙tubz_load` or `load-tubz`.
- **Enforcement:** Computes SHA-256 digest of mmap payload, verifies against header hash, and validates ECDSA-P256 signature against trusted keys. Mismatch throws `C5_TUBZ_INTEGRITY_VIOLATION` and halts execution.

## 6. MEMORY CONTRACT

Hardened memory model to prevent poisoning and restrict operations.

### Memory Classes
- **Transient**: Request-scoped, discarded post-verification.
- **Session**: User-session bound, expires after 2 hours of inactivity.
- **Persistent**: Long-term storage (pgvector), strictly curated.

### Rules
- **PII Detection**: Regex + heuristic flagging before writing.
- **Deduplication**: Vector similarity cosine > 0.95 prevents new row insertion.
- **Retrieval Scoring**: Recency + semantic similarity hybrid scoring.
- **Poisoning Prevention**: Input validation middleware enforces strict length and token limits.
- **Write Policy**: Memory writes MUST NEVER occur during the planning phase. Writes are strictly reserved for the Execution, Verification, or Post-processing phases.

## 7. EXECUTION ENGINE

The core runtime loop enforcing single-pass execution.

```csharp
public async Task<ExecutionResult> RunAsync(ExecutionDag dag, CancellationToken ct)
{
    // 1. Single-pass traversal (Topological sort)
    var sortedNodes = TopologicalSort(dag);
    
    // 2. Bounded Concurrency (MaxFanout = 3 enforced). Batches are ordered lexicographically by node ID.
    var sortedNodesOrdered = sortedNodes.Select(batch => batch.OrderBy(node => node.NodeId).ToList()).ToList();
    var executionOptions = new ExecutionDataflowBlockOptions { MaxDegreeOfParallelism = 3 };
    
    // 3. Retry-safe loop
    foreach(var batch in sortedNodesOrdered) 
    {
        // 4. Node-level isolation and Tool Sandbox Integration
        await Task.WhenAll(batch.Select(node => ExecuteNodeIsolatedAsync(node, ct)));
    }
    
    // 5. Output Verification
    var verification = await verifierAgent.VerifyAsync(dag.ExecutionId, ct);
    
    return new ExecutionResult(dag.ExecutionId, verification);
}
```
*Guarantees: No recursive execution, no uncontrolled branching, no runtime graph mutation.*

## 8. AGENT MODEL

Strictly bounded to exactly three agents. No additional agents or swarm architectures allowed.

1. **PlannerAgent**
   - **Responsibility**: Translates intents into valid DAG IR.
   - **Constraints**: No tool execution. No memory writes. Execution budget: 10s. Token budget: 2000 output tokens.
   - **Isolation**: Stateless parsing only.
2. **ExecutorAgent**
   - **Responsibility**: Dispatches nodes to the Tool Sandbox.
   - **Constraints**: Execution budget: 30s. Purely reactionary to DAG.
   - **Isolation**: Runs within constrained AppDomain/Process limitations if applicable.
3. **VerifierAgent**
   - **Responsibility**: Inspects traces and outputs against initial intent.
   - **Constraints**: Read-only access to traces. Execution budget: 5s.

## 9. API CONTRACTS (ASP.NET 8)

```http
POST /api/v1.0.0/intent/submit
Accept: application/json
X-Correlation-Id: req-550e8400-e29b-11d4-a716-446655440000
{ "intent": "Find top AI orchestration frameworks" }

POST /api/v1.0.0/execution/run/{dagId}
GET /api/v1.0.0/dag/visualize/{executionId}
GET /api/v1.0.0/memory/query?q={term}&type={class}
GET /api/v1.0.0/trace/{traceId}
```
*Features*: `CancellationToken` support, `ProblemDetails` error responses, Correlation IDs echoed back in header response, and global timeout enforcement via ASP.NET middleware.

## 10. SECURITY MODEL

Zero Trust Pipeline enforced via request lifecycle.
**Flow**: `Request → Validation → Auth → Policy Engine → Execution`

- **Authentication**: JWT & API Key middleware.
- **Rate Limiting**: 10 requests/minute per user.
- **Prompt Injection Scoring**: Heuristic block if score > threshold.
- **Sandbox Enforcement**: File I/O mapped to read-only or strictly isolated scratch directories. Network restricted by proxy.
- **Memory Security**: Immediate discard of high-risk payloads.

## 11. DAG VIEW MODEL (VUE 3)

```typescript
interface DAGVisualizationModel {
    executionId: string;
    status: 'Running' | 'Completed' | 'Failed' | 'Cancelled' | 'Persisted';
    nodes: Array<{
        id: string;
        label: string;
        type: 'tool' | 'memory' | 'system';
        state: 'pending' | 'active' | 'success' | 'error';
        x: number;
        y: number;
    }>;
    edges: Array<{
        source: string;
        target: string;
        animated: boolean; // true if running
    }>;
}
```
*Modules*: Chat Interface, DAG Viewer (e.g., Vue Flow), Memory Explorer, Execution Timeline, Observability Console.

## 12. DOCKER COMPOSE RUNTIME

```yaml
version: '3.8'
services:
  api:
    build: ./src/MiniConcierge.Api
    ports: ["5000:80"]
    environment:
      - ConnectionStrings__Postgres=Host=db;Database=mini_concierge;Username=postgres;Password=password
      - OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4317
  
  frontend:
    build: ./src/MiniConcierge.UI
    ports: ["8080:80"]
    
  db:
    image: ankane/pgvector
    environment:
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: password
      POSTGRES_DB: mini_concierge
      
  otel-collector:
    image: otel/opentelemetry-collector:latest
    ports: ["4317:4317"]
```

## 13. MINIMAL REPO STRUCTURE

```text
/src
  /MiniConcierge.Api
    /Controllers
    /Middleware
  /MiniConcierge.Core
    /Agents
    /Execution
    /Memory
    /Tools
  /MiniConcierge.Infrastructure
    /Database
    /Observability
/frontend
  /components
  /views
  /store
/docs
  SYSTEM_CONTRACT.md
docker-compose.yml
```

## 14. SCENARIO VERIFICATION (DEMO REQUIREMENT)

1. **"Find top AI orchestration frameworks"**: 
   - Intent → Compile (MaxNodes constraint) → DAG (SearchTool) → Execute (Timeout bounds) → Verification → Result.
2. **"Create content marketing workflow"**: 
   - Planner constructs DAG with fanout for research, writing, and SEO. Rendered in Vue DAG View Model. Execution bounded to MaxFanout=3.
3. **"Remember this business objective"**: 
   - Planner returns DAG with a MemoryWrite node. Bypasses execution of complex tools. Memory Contract guarantees vector storage and deduplication.

## 15. SEQUENCE DIAGRAM (TEXT-BASED)

```text
User -> API: POST /api/intent/submit
API -> Security: Validate JWT & Injection check
Security -> PlannerAgent: Compile Intent
PlannerAgent -> API: Return DAG IR
API -> User: Return DAG visualization payload

User -> API: POST /api/execution/run
API -> ExecutionEngine: Initialize Single-pass
ExecutionEngine -> ExecutorAgent: Execute Node 1
ExecutorAgent -> ToolABI: Invoke Tool
ToolABI -> ExecutorAgent: Return ToolResult
ExecutorAgent -> MemorySystem: Write Transient Result
ExecutionEngine -> VerifierAgent: Evaluate Trace
VerifierAgent -> ExecutionEngine: Verification Result
ExecutionEngine -> API: Final Response
API -> User: Display Result + Trace
```

## 16. FAILURE MODE ANALYSIS

- **Planner Hallucinates Node Types**: Compiler strictly validates against ToolABI whitelist. Rejects DAG if invalid.
- **Infinite Loop Creation**: Prevented by DAG compilation limits (MaxDepth=3, MaxNodes=25) and cycle detection in Topological Sort.
- **Executor Agent Hangs**: 20s timeout token triggers cancellation, node marked failed, engine gracefully terminates.
- **Memory Poisoning Attack**: PII scanner and token limits reject malicious saves before reaching pgvector.
- **Database Unavailability**: Circuit breaker pattern implemented. Fallback to gracefully failing the workflow without crashing the API.

## 17. EXECUTION INVARIANT CONTRACT

### 17.1 SYSTEM-WIDE INVARIANTS (NON-VIOLABLE)

- **Invariant I1 — DAG Purity**: DAG must be immutable after compilation. Any mutation → hard reject + trace termination.
- **Invariant I2 — Execution Determinism**: Same intent + same seed → identical DAG structure. Tool outputs are the ONLY nondeterministic boundary.
- **Invariant I3 — Agent Isolation**: Planner cannot access execution results. Executor cannot modify DAG. Verifier cannot trigger execution.
- **Invariant I4 — Memory Write Barrier**: Memory writes are ONLY allowed if `ExecutionPhase == NodeCompleted` OR `VerificationCompleted`. Any write attempt outside these phases → security rejection.
- **Invariant I5 — Tool Firewall Rule**: Tools are pure functions from system perspective (`input → output only`). No side effects beyond declared schema.

## 18. DAG COMPILATION VALIDATION ALGORITHM

Compile-Time Validator enforces the constraints. The DAG is rejected BEFORE the execution engine sees it.

```csharp
public class DagValidator
{
    public ValidationResult Validate(ExecutionDag dag)
    {
        EnsureAcyclic(dag);
        EnsureMaxDepth(dag, 3);
        EnsureMaxNodes(dag, 25);
        EnsureFanoutLimit(dag, 3);
        EnsureToolWhitelistCompliance(dag);
        EnsureNoMemoryWritesInPlanning(dag);
        return ValidationResult.Success();
    }
}
```

## 19. EXECUTION STATE MACHINE ENFORCEMENT LAYER

State Transition Guard explicitly encodes allowed transitions.

```csharp
public class ExecutionStateGuard
{
    public void AssertValidTransition(State from, State to)
    {
        if (!AllowedTransitions[from].Contains(to))
            throw new InvalidOperationException("Illegal state transition");
    }
}
```

## 20. TOOL EXECUTION SANDBOX

Tool Execution Isolation Model enforces boundaries.
- No static state retention.
- No cross-tool memory sharing.
- No shared mutable context.

```csharp
public interface IToolSandbox
{
    Task<ToolResult> ExecuteAsync(ITool tool, ToolRequest request);
}
```

## 21. EXECUTION GRAPH PROVENANCE MODEL

Provenance Node Schema explains why system decisions were made, making the system debuggable.

```json
{
  "nodeId": "string",
  "selectedTool": "string",
  "selectionReason": "planner_rationale",
  "confidenceScore": 0.0,
  "alternativesRejected": []
}
```

## 22. MEMORY REINJECTION PROTECTION

Memory cannot influence Planning stage unless explicitly rehydrated via filtered retrieval layer.

```csharp
public interface IMemoryRetrievalGuard
{
    MemoryContext Filter(Query q);
}
```
- No raw vector dump into prompt.
- Only ranked + sanitized memory results.
- Max top-k = 5.

## 23. EXECUTION BUDGET ENFORCEMENT LAYER

Budget Controller terminates execution when exceeded.

```csharp
public class ExecutionBudget
{
    public TimeSpan MaxExecutionTime { get; } = TimeSpan.FromSeconds(60);
    public int MaxToolCalls { get; } = 10;
    public int MaxTokens { get; } = 8000;
}
```
Must emit `BudgetExceeded` event. Partial results allowed but flagged.

---
**END OF CONTRACT**
