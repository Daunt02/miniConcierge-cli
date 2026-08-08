# 06_cabdriver_mesh_orchestration_spec.md
# CabDriver Mesh & Orchestration Specification
# Version: 1.0.0‑beta
# SPDX‑License‑Identifier: Apache‑2.0
# ----------------------------------------------------------------------
# 0.  Purpose
# ----------------------------------------------------------------------
CabDriver is the **transport fabric** that moves immutable `IntelligenceObject`
instances and their derived artifacts between subsystem boundaries.  It
provides **intelligent routing**, **lifecycle management**, and **compute
arbitration** while staying stateless and policy‑agnostic; all policy is
enforced by SENTINEL.

# 1.  Architectural Topology
# ----------------------------------------------------------------------
```
          +-------------------+
          |      miniBuild    |
          +----------+--------+
                     |
   gRPC Stream      |    (Control Plane)
   (Bidirectional)  v
+---------------------------+       +--------------------+
|   CabDriver Mesh (gRPC)   |<----->|   SENTINEL Service |
+-----------+---------------+       +--------+-----------+
            |                            |
   +--------+--------+          +--------+--------+
   |                 |          |                 |
+------+          +------+   +------+          +------+
|miniHDC|          |miniSLM|   |miniConcierge|   |CabDriver|
+------+          +------+   +------+          +------+
```

*All nodes are **peer‑to‑peer**; there is no central broker.*  

# 2.  Core Data Types (ProtoBuf)
# ----------------------------------------------------------------------
```proto
syntax = "proto3";

package dipf.cabdriver;

// Routing request from a producer to a consumer.
message RouteRequest {
  string payload_id = 1;          // e.g., IntelligenceID or CapsuleID
  string source_service = 2;     // e.g., "miniBuild"
  string target_service = 3;     // e.g., "miniSLM"
  bytes   payload = 4;           // serialized artifact (JSON, HyperVector, etc.)
  map<string,string> metadata = 5; // TTL, cost budget, security labels
}

// Routing response confirming acceptance.
message RouteResponse {
  enum Status { ACCEPTED = 0; REJECTED = 1; }
  Status status = 1;
  string reason = 2;
  string receipt_id = 3;   // for tracing
}

// Health‑check for mesh node.
message Ping {
  string node_id = 1;
  int64 timestamp_ms = 2;
}
message Pong { string node_id = 1; int64 timestamp_ms = 2; }
```

# 3.  Intelligent Routing Algorithm
# ----------------------------------------------------------------------
CabDriver evaluates **four** cost dimensions for each candidate route:

```
Score = α·Latency + β·ComputeCost + γ·SecurityLevel + δ·CacheHit
```

* `Latency` – estimated round‑trip network latency (ms).  
* `ComputeCost` – projected CPU‑seconds for the downstream node.  
* `SecurityLevel` – numeric ranking of required security clearance (0‑5).  
* `CacheHit` – binary (1 if artifact already cached locally).  

**Default weights:** `α=0.4, β=0.3, γ=0.2, δ=0.1`.  
Weights are **runtime‑configurable** via the `routing_policy.yaml` ConfigMap.

### 3.1  Pseudo‑code
```go
func ChooseRoute(req RouteRequest) (target string) {
    candidates := discoverTargets(req.TargetService)
    bestScore := math.Inf(+1)
    var best string
    for _, c := range candidates {
        latency := probeLatency(c.Address)
        compute := c.CostProfile.EstimatedCPU
        sec := c.SecurityLevel
        cache := 0.0
        if c.HasCache(req.PayloadID) { cache = 1.0 }

        score := α*latency + β*compute + γ*float64(sec) - δ*cache
        if score < bestScore {
            bestScore = score
            best = c.NodeID
        }
    }
    return best
}
```

# 4.  Compute Arbitration (N‑to‑1 Coalescing)
# ----------------------------------------------------------------------
When many users request the **same** capsule/dossier simultaneously,
CabDriver aggregates the requests into a **single compute pass**.

## 4.1  Aggregation Window
* Fixed window: **200 ms**.  
* All `RouteRequest`s with identical `payload_id` arriving within the window
  are **merged**; a single **ExecutionTicket** is generated.

## 4.2  Ticket Lifecycle
```
TicketCreated → ExecutionStarted → ExecutionCompleted → Dissemination
```

* `TicketCreated` – CabDriver stores request IDs in a **pending pool**.  
* `ExecutionStarted` – miniBuild (or MiniSLM) is invoked *once*.  
* `ExecutionCompleted` – output is cached; all pending requesters receive the same receipt ID.  

# 5.  Lifecycle Management
# ----------------------------------------------------------------------
| Phase          | Description | TTL |
|----------------|-------------|-----|
| **Created**    | Object instantiated by miniBuild. | 0 |
| **Validated** | SENTINEL `C4` approval. | 5 s |
| **Cached**     | Stored in hot‑cache (Redis) for fast capsule delivery. | 30 min |
| **Published** | Delivered to miniConcierge / external API. | Until `Expiration`. |
| **Expired**   | Auto‑purged by CabDriver sweeper. | N/A |

CabDriver runs a **background sweeper** every 10 minutes to remove
expired objects and free hypervector memory.

# 6.  Security Enforcement (Integration with SENTINEL)
# ----------------------------------------------------------------------
* All **RouteRequests** embed a **SignedPolicyToken** (JWT with `scope`,
  `cost_limit`, `valid_until`).  
* CabDriver validates the token against the SENTINEL policy engine *before*
  forwarding.  
* If validation fails, CabDriver returns `REJECTED` with a diagnostic `reason`.

# 7.  Fault Tolerance & Recovery
# ----------------------------------------------------------------------
| Failure Type | Detection | Recovery |
|--------------|-----------|----------|
| **Node Crash** | gRPC heartbeat missing > 2 s | Re‑route pending tickets to next‑best node; retry execution. |
| **Network Partition** | Mesh health check reports `unreachable` | Switch to **fallback route** (e.g., secondary data‑center). |
| **Cache Miss Spike** | Cache hit‑rate < 20 % in 30‑s window | Scale up `miniSLM` rendering pods via HorizontalPodAutoscaler. |
| **Policy Violation** | SENTINEL returns `C2` error | Abort ticket, log, and surface error to requesting client. |

# 8.  Monitoring & Telemetry
# ----------------------------------------------------------------------
* **Prometheus metrics** (exposed on `:9090/metrics`):
  * `cabdriver_requests_total{service="miniSLM",status="accepted"}`
  * `cabdriver_latency_seconds_bucket{service="miniHDC"}`
  * `cabdriver_aggregation_hits_total`
  * `cabdriver_sentinel_rejects_total`
* **OpenTelemetry** traces carry `trace_id = payload_id` enabling end‑to‑end
  latency view from user click to final artifact delivery.

# 9.  Configuration Files
# ----------------------------------------------------------------------
## 9.1  `routing_policy.yaml`
```yaml
default_weights:
  latency: 0.4
  compute: 0.3
  security: 0.2
  cache: 0.1
services:
  miniSLM:
    max_cpu_seconds: 120
    cache_enabled: true
  miniHDC:
    max_cpu_seconds: 60
    cache_enabled: true
  miniConcierge:
    max_cpu_seconds: 30
    cache_enabled: false
```

## 9.2  `mesh_peers.yaml`
```yaml
peers:
  - node_id: minibuild-001
    address: minibuild-001.cabdriver.svc:50051
    capabilities: ["CompileIntent","SubmitPlan"]
    security_level: 2
  - node_id: miniHDC-01
    address: minihdc-01.cabdriver.svc:50052
    capabilities: ["EncodeSignal","Bind","Superpose"]
    security_level: 1
  - node_id: miniSLM-01
    address: minislm-01.cabdriver.svc:50053
    capabilities: ["RenderCapsule","RenderDossier"]
    security_level: 2
  - node_id: miniConcierge-01
    address: miniconcierge-01.cabdriver.svc:50054
    capabilities: ["Subscribe","Expand"]
    security_level: 1
```

# 10.  Testing & Verification
# ----------------------------------------------------------------------
| Test | Goal | Pass Criteria |
|------|------|---------------|
| **Unit Route** | Validate scoring function produces deterministic output | `Score` stable across runs (seed=0). |
| **Integration Mesh** | End‑to‑end flow: miniBuild → CabDriver → miniSLM → miniConcierge | 99 % of requests succeed within SLA. |
| **Load Test** | 20 k concurrent requests for the same capsule | Aggregation efficiency ≥ 95 % (only 1 compute pass). |
| **Security Test** | Reject malformed SignedPolicyToken | `REJECTED` with `InvalidSignature`. |
| **Chaos Monkey** | Randomly kill a mesh node for 5 s | No request loss; automatic failover. |

# 11.  Future Directions
# ----------------------------------------------------------------------
* **Geo‑Distributed Mesh** – Multi‑region CabDriver with latency‑aware routing.  
* **Zero‑Copy RDMA** – Leverage InfiniBand for hypervector transport, reducing CPU overhead.  
* **Policy‑as‑Code** – Extend SENTINEL policies to be versioned Terraform modules, automatically synced to CabDriver.  

---  
*End of 06_cabdriver_mesh_orchestration_spec.md*  
