# 02_minibuild_compiler_dag_spec.md
# miniBuild Publication Compiler & Execution DAG Specification
# Version: 1.0.0‑beta
# SPDX‑License‑Identifier: Apache‑2.0
# ----------------------------------------------------------------------
# 0.  Purpose
# ----------------------------------------------------------------------
`miniBuild` is the **declarative compiler** that translates a user Intent
into an immutable `RuntimePlan` and an executable Directed‑Acyclic‑Graph
(`ExecutionDAG`).  The DAG is the *single source of truth* for every
sub‑system involved in a DIPF publication.

# 1.  Core Concepts
# ----------------------------------------------------------------------
| Concept            | Description                                                                      |
|--------------------|----------------------------------------------------------------------------------|
| **Intent**         | High‑level user request (e.g., “Brief on AI‑regulation”).                     |
| **Capability**     | Discrete functional unit offered by a subsystem (`SourceCollect`, `EntityResolve`, …). |
| **ExecutionNode**  | Atomic step in the DAG; has an `Operator`, `Inputs`, `Outputs`, `Resources`.   |
| **RuntimePlan**    | JSON document describing required capabilities, budgets, and validation rules. |
| **CostBudget**     | Upper bound on compute‑seconds (`CPU`), GPU RAM, and external API calls.        |
| **PermissionScope**| RBAC token set required to invoke each node.                                     |

# 2.  DAG Construction Algorithm
# ----------------------------------------------------------------------
Pseudo‑code (deterministic, pure function `compile(Intent) → ExecutionDAG`):

```python
def compile(intent: str) -> ExecutionDAG:
    # 1. Parse intent → IntentAST
    ast = parse_intent(intent)

    # 2. Resolve required capabilities via CapabilityMap
    caps = resolve_capabilities(ast)

    # 3. Topologically sort capabilities into stages
    stages = topological_sort(caps)

    # 4. Allocate resources respecting CostBudget
    budget = allocate_budget(stages)

    # 5. Emit ExecutionNode objects
    nodes = []
    for stage in stages:
        for cap in stage:
            node = ExecutionNode(
                id = generate_uuid(),
                operator = cap.operator,
                inputs = resolve_inputs(cap, nodes),
                outputs = define_outputs(cap),
                resources = budget[cap]
            )
            nodes.append(node)

    # 6. Assemble DAG
    dag = ExecutionDAG(nodes=nodes, edges=derive_edges(nodes))
    return dag
```

*All steps are **idempotent** – identical intent yields identical DAG.*  

# 3.  RuntimePlan JSON Schema
# ----------------------------------------------------------------------
```json
{
  "$schema": "https://dipf.io/schemas/v1/runtime_plan.json",
  "PlanID": "urn:uuid:5d9a3c2e‑b1f2‑4b6a‑acd3‑ffe44d9876ab",
  "CreatedBy": "user‑42",
  "CreatedAt": "2026‑08‑07T04:20:01.012Z",
  "Intent": "Create intelligence briefing on AI regulation",
  "CapabilityManifest": [
    {
      "CapabilityID": "cap‑src‑collect‑001",
      "Operator": "miniHDC.SourceCollect",
      "Parameters": {
        "feed": "EU‑Official‑RSS",
        "window": "48h"
      }
    },
    {
      "CapabilityID": "cap‑entity‑resolve‑014",
      "Operator": "miniHDC.EntityResolve",
      "Parameters": { "maxDepth": 3 }
    },
    {
      "CapabilityID": "cap‑risk‑analyze‑007",
      "Operator": "miniSLM.RiskEngine",
      "Parameters": { "riskThreshold": 0.6 }
    },
    {
      "CapabilityID": "cap‑render‑capsule‑002",
      "Operator": "miniSLM.RenderCapsule",
      "Parameters": { "maxWords": 300 }
    },
    {
      "CapabilityID": "cap‑render‑dossier‑003",
      "Operator": "miniSLM.RenderDossier",
      "Parameters": { "sectionTimeoutMs": 120 }
    }
  ],
  "ExecutionGraph": {
    "nodes": [
      {"id":"node‑01","capability":"cap‑src‑collect‑001"},
      {"id":"node‑02","capability":"cap‑entity‑resolve‑014"},
      {"id":"node‑03","capability":"cap‑risk‑analyze‑007"},
      {"id":"node‑04","capability":"cap‑render‑capsule‑002"},
      {"id":"node‑05","capability":"cap‑render‑dossier‑003"}
    ],
    "edges": [
      {"src":"node‑01","tgt":"node‑02"},
      {"src":"node‑02","tgt":"node‑03"},
      {"src":"node‑03","tgt":"node‑04"},
      {"src":"node‑03","tgt":"node‑05"}
    ]
  },
  "PermissionScope": [
    "role:operator",
    "role:analyst"
  ],
  "CostBudget": {
    "cpu_seconds": 195.0,
    "gpu_memory_mb": 8192,
    "external_api_calls": 42
  },
  "ValidationRules": [
    {"rule":"V‑001","description":"All nodes must have exactly one input edge unless source node."},
    {"rule":"V‑010","description":"Total CPU seconds ≤ CostBudget.cpu_seconds"}
  ]
}
```

# 4.  DAG Staging & Optimisation
# ----------------------------------------------------------------------
| Stage | Primary Purpose | Nodes (examples) | Optimisation Rules |
|-------|-----------------|------------------|--------------------|
| **S0 – Ingestion** | Pull raw signals | `SourceCollect`, `FeedIngest` | Prefetch & cache via `hot‑store` |
| **S1 – Normalisation** | Entity resolution, de‑duplication | `EntityResolve`, `Dedup` | Merge duplicate claims before binding |
| **S2 – Contextualisation** | Build `ContextGraph` | `HDCBinding`, `TemporalAlign` | Use **majority superposition** to limit vector size |
| **S3 – Reasoning** | Risk/Opportunity computation | `RiskEngine`, `OpportunityEngine` | Rule‑engine short‑circuit on confidence < 0.4 |
| **S4 – Rendering** | Produce capsule & dossier | `RenderCapsule`, `RenderDossier` | Zero‑temperature greedy decoding (`T=0.00`) |
| **S5 – Validation** | SENTINEL gating | `SentinelValidate` | Abort on any `C4` failure |

*The compiler *collapses* any **identical sub‑DAGs** (e.g., two parallel entity‑resolve
operations with the same parameters) into a single node to avoid duplicated work.*

# 5.  Cost‑Budget Enforcement (C0‑C4)
# ----------------------------------------------------------------------
* **C0** – *Schema* – `RuntimePlan` must validate against the JSON schema.  
* **C1** – *Capability* – Every node’s operator must be registered in the
  `CapabilityRegistry` (typo‑proof).  
* **C2** – *Resource* – Scheduler checks that cumulative `cpu_seconds` do not exceed the declared budget; if they do, the plan is rejected.  
* **C3** – *Security* – `PermissionScope` is verified against the requestor’s JWT.  
* **C4** – *Determinism* – `SENTINEL` records a cryptographic hash of the DAG and the **seed** used for any stochastic sub‑components; any mismatch on re‑run triggers a **re‑compile** request.

# 6.  Execution Engine Interfaces
# ----------------------------------------------------------------------
All subsystems expose **gRPC** services defined in `dipf.proto`.

```proto
service MiniBuild {
  rpc CompileIntent (CompileRequest) returns (RuntimePlan);
  rpc SubmitPlan   (RuntimePlan) returns (ExecutionHandle);
}
message CompileRequest {
  string intent = 1;
  string requester_id = 2;
}
message RuntimePlan { /* JSON‑encoded payload */ }
message ExecutionHandle {
  string execution_id = 1;
  enum Status { PENDING = 0; RUNNING = 1; SUCCESS = 2; FAILED = 3; }
}
```

*The `CompileIntent` RPC is **pure** – it must not cause side‑effects.*  

# 7.  Monitoring & Telemetry
# ----------------------------------------------------------------------
* **Metrics** – `dag.nodes`, `dag.edges`, `budget.cpu_consumed`, `sentinel.c4_passes`.  
* **Export** – OpenTelemetry `OTLP` over gRPC to central collector.  
* **Alerting** – `CPU budget exceeded` → `PagerDuty` incident `DIPF‑CPU‑OVER`.  

# 8.  Failure Modes & Recovery
# ----------------------------------------------------------------------
| Failure | Detection | Recovery Path |
|---------|------------|----------------|
| **Node Timeout** | gRPC deadline exceeded | Retry up to **3** times; back‑off 200 ms |
| **Budget Overrun** | SENTINEL C2 violation | Abort DAG, return partial capsule, log `budget_exceeded` |
| **Schema Drift**   | C0 validation error | Halt compilation, request manifest update |
| **Unauthorized Access** | C3 check failure | Return `PERMISSION_DENIED` without DAG materialisation |

# 9.  Versioning of Capability Implementations
# ----------------------------------------------------------------------
* Each capability registers a **semantic version** (`major.minor.patch`).  
* The `RuntimePlan` records the exact version; any incompatibility forces a
  **re‑compile** with the newer implementation.  

# 10.  Appendices
# ----------------------------------------------------------------------
## A.  Capability Registry Sample (YAML)
```yaml
capabilities:
  - id: cap-src-collect-001
    operator: miniHDC.SourceCollect
    version: 2.3.1
    description: Retrieve data from registered feeds.
    parameters:
      - name: feed
        type: string
        required: true
      - name: window
        type: duration
        default: "24h"
  - id: cap-entity-resolve-014
    operator: miniHDC.EntityResolve
    version: 1.5.0
    description: Resolve entities, build adjacency list up to maxDepth.
    parameters:
      - name: maxDepth
        type: integer
        default: 2
```

## B.  DAG Visualisation (GraphViz DOT)
```dot
digraph DIPF_DAG {
  rankdir=LR;
  node[shape=box style=filled color="#E0F7FA"];
  src1 -> ent1 -> risk -> capsule;
  risk -> dossier;
}
```

---  
*End of 02_minibuild_compiler_dag_spec.md*  
