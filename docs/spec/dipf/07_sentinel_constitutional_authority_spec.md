# 07_sentinel_constitutional_authority_spec.md
# SENTINEL — Constitutional Validation & Governance Specification
# Version: 1.0.0‑beta
# SPDX‑License‑Identifier: Apache‑2.0
# ----------------------------------------------------------------------
# 0.  Executive Summary
# ----------------------------------------------------------------------
SENTINEL is the **constitution‑layer** that guarantees:
* **Determinism** – identical inputs → identical outputs.
* **Security** – isolation, least‑privilege, cryptographic attestation.
* **Cost‑control** – enforce per‑request budgets.
* **Correctness** – schema compliance, citation integrity, confidence sanity.

All runtime components (miniBuild, miniHDC, miniSLM, CabDriver,
miniConcierge) must obtain a **SENTINEL‑signed attestation** before
performing any state‑changing operation.

# 1.  Policy Model & Checkpoint Hierarchy
# ----------------------------------------------------------------------
SENTINEL defines **six** sequential gates (C0‑C5).  A request must
pass each gate before proceeding to the next stage.

| Gate | Name          | Primary Concern | Implementation |
|------|---------------|----------------|-----------------|
| C0   | Schema        | JSON‑LD conformance | `ajv` schema validator |
| C1   | Capability    | Registered operator existence | `CapabilityRegistry` lookup |
| C2   | Resource      | Budget compliance (CPU, GPU, API) | `BudgetEngine` |
| C3   | Security      | RBAC, token signature, confidentiality label | `AuthZ` + HMAC |
| C4   | Determinism   | Repeatability & deterministic RNG | `DeterminismChecker` |
| C5   | Auditing      | Immutable audit trail & attestation sealing | `AuditLog` + `EIP‑712` signing |

Failure at any gate returns a **structured error**:

```json
{
  "gate":"C3",
  "code":"UNAUTHORIZED",
  "message":"User role does not permit access to Capability cap‑render‑dossier‑003",
  "timestamp":"2026‑08‑07T04:45:09.567Z"
}
```

# 2.  Cryptographic Foundations
# ----------------------------------------------------------------------
* **Signing Alg** – ECDSA‑secp256k1 for all attestation signatures.  
* **Hash Alg** – SHA‑256 for payload digests.  
* **HMAC** – Keyed‑hash for inter‑service message authentication (per‑service secret).  
* **Attestation Structure** (`SentinelSeal`) – A signed JSON payload:

```json
{
  "seal_id":"SENTINEL-2026-08-07-001",
  "payload_hash":"sha256:8f9e2c…",
  "gate":"C4",
  "timestamp":"2026‑08‑07T04:45:10Z",
  "signer":"svc‑miniSLM-01",
  "signature":"0x3045022100…"
}
```

# 3.  Gate C0 – Schema Validation
# ----------------------------------------------------------------------
All incoming JSON‑LD artifacts must validate against the versioned schema
registered in the **Schema Registry Service** (`schemas.dipf.io`).  
SENTINEL caches compiled validators (AJV) for ≤ 1 minute TTL.

* **Schema Version Pinning** – The `RuntimePlan` or `IntelligenceObject`
  must declare `"$schema": "https://dipf.io/schemas/v1/...json"`.  
* **Backward‑Compatibility** – New fields must be **optional**; removal
  requires a major version bump and a `C4` re‑approval.

# 4.  Gate C1 – Capability Registry
# ----------------------------------------------------------------------
The registry holds a **deterministic mapping**:

```
CapabilityID → {Operator, Version, AllowedRoles, CostProfile}
```

*Attempted use of an unknown `CapabilityID` triggers `C1` failure.*

## 4.1  Example Entry (YAML)
```yaml
capabilities:
  cap-render-dossier-003:
    operator: miniSLM.RenderDossier
    version: "v1.4.2"
    allowed_roles: ["analyst","executive"]
    cost_profile:
      cpu_seconds: 95
      gpu_memory_mb: 2048
```

# 5.  Gate C2 – Budget Enforcement
# ----------------------------------------------------------------------
Each **ExecutionTicket** carries an explicit **CostBudget** (see doc 02).  
SENTINEL tracks **cumulative consumption** per ticket and aborts
if any limit is exceeded.

* **CPU Accounting** – `perf_event_open` on Linux; values reported in
  micro‑seconds.  
* **GPU Accounting** – NVIDIA Management Library (NVML) reports memory
  usage per process.  
* **API Call Quota** – Middleware intercepts outbound HTTP calls and
  increments `external_api_calls` counter.

# 6.  Gate C3 – Security & Authorization
# ----------------------------------------------------------------------
## 6.1  Token Model
* JWT signed with the **cluster‑wide** ECDSA key.  
* Claims:
  * `sub` – user or service identifier.  
  * `roles` – array of RBAC strings.  
  * `exp` – expiration epoch.  
  * `scope` – list of permitted capabilities (e.g., `["cap‑render‑capsule‑002"]`).  

## 6.2  Confidentiality Labels
Each artifact may be labeled with a **Confidentiality Level** (0 = public,
5 = top‑secret).  The routing decision in CabDriver must respect the
label; attempts to downgrade level result in `C3` rejection.

# 7.  Gate C4 – Deterministic Repeatability
# ----------------------------------------------------------------------
### 7.1  Determinism Checklist
| Item | Requirement |
|------|-------------|
| **Randomness** | All PRNGs seeded with SHA‑256 of the *IntelligenceObject* ID. |
| **Floating‑Point** | IEEE‑754 `binary64`; round‑to‑nearest‑even enforced. |
| **Env‑variables** | Must be declared in `determinism.env` and locked (no runtime changes). |
| **Version Lock** | All binaries must report `git sha` that matches the `RuntimePlan` version field. |

### 7.2  Determinism Checker Implementation (Go)
```go
func VerifyDeterminism(req ExecutionTicket) error {
    // 1. Compute hash of all input blobs
    h := sha256.New()
    for _, b := range req.InputBlobs {
        h.Write(b)
    }
    inputHash := hex.EncodeToString(h.Sum(nil))

    // 2. Retrieve stored hash from prior run (if any)
    prev, ok := db.GetHash(req.TicketID)
    if ok && prev != inputHash {
        return fmt.Errorf("C4 violation: input hash mismatch")
    }
    // 3. Record hash for future runs
    db.PutHash(req.TicketID, inputHash)
    return nil
}
```

# 8.  Gate C5 – Auditing & Attestation Sealing
# ----------------------------------------------------------------------
*Every successful gate transition appends a record to the immutable audit
log (append‑only, hash‑linked).*

## 8.1  Log Entry Format (Protobuf)
```proto
message AuditEntry {
  string entry_id = 1; // UUID v5
  string ticket_id = 2;
  string gate = 3;    // "C0".."C5"
  string outcome = 4; // "PASS" | "FAIL"
  string actor = 5;   // service or user
  uint64 timestamp_ms = 6;
  string signature = 7; // EIP‑712 signed by SENTINEL private key
}
```

## 8.2  Tamper‑Evidence
* Each entry’s `signature` covers the **hash of the previous entry**,
  forming a **hash chain** akin to a blockchain.  
* Verification tool (`sentinel-audit-verify`) walks the chain and
  recomputes hashes; any break results in a fatal alert.

# 9.  Policy Language (Sentinel Policy DSL)
# ----------------------------------------------------------------------
SENTINEL policies are expressed in a **YAML‑based declarative DSL**.
A policy file may contain **global** constraints and **per‑capability**
overrides.

```yaml
global:
  max_cpu_seconds: 300
  max_gpu_memory_mb: 16384
  allowed_roles: ["operator","analyst","executive"]
  confidentiality_levels:
    public: 0
    internal: 2
    secret: 4
    top_secret: 5

capabilities:
  cap-render-dossier-003:
    max_cpu_seconds: 120
    allowed_roles: ["analyst","executive"]
    confidentiality_level: 2
  cap-source-collect-001:
    max_external_api_calls: 100
    allowed_roles: ["operator"]
```

SENTINEL loads the policy at startup; any change requires a **C5** re‑certification.

# 10.  Integration Points (Hook Interfaces)
# ----------------------------------------------------------------------
| Component | Hook | Description |
|-----------|------|-------------|
| `miniBuild` | `PreCompileHook` | Validate `RuntimePlan` against C0‑C2 before DAG generation. |
| `miniHDC`   | `PostEncodeHook` | Verify hypervector drift (`ΔVector ≤ 0.001`) before caching. |
| `miniSLM`   | `PreRenderHook` | Enforce C0‑C4 masks; inject `SentinelSeal` into rendered JSON. |
| `CabDriver` | `RoutingHook` | Consult SENTINEL C3 for security label match before forwarding. |
| `miniConcierge` | `UserActionHook` | Record actions to audit log (C5). |

# 11.  Performance Metrics & SLAs
# ----------------------------------------------------------------------
| Metric | Target |
|--------|--------|
| Gate‑check latency (average) | ≤ 4 ms |
| Full request (C0‑C5) overhead | ≤ 12 ms |
| Audit log write latency | ≤ 3 ms (append‑only in etcd) |
| Policy reload time (hot‑swap) | ≤ 150 ms |
| Cryptographic verification (ECDSA‑secp256k1) | ≤ 1.5 ms per signature |

# 12.  Testing & Certification
# ----------------------------------------------------------------------
* **Unit Tests** – each gate has 100 % coverage with mock inputs.  
* **Integration Test Suite** – Simulates a full end‑to‑end request from
  `miniBuild` through all gates; asserts that the final `SentinelSeal`
  matches the expected payload hash.  
* **Compliance Certification** – A **SENTINEL‑Compliance‑Score** (0‑100) is
  generated after each CI run; score ≥ 90 required for production merge.  

# 13.  Incident Response Playbook
# ----------------------------------------------------------------------
| Incident | Detection | Response |
|----------|------------|----------|
| **C3 Unauthorized Access** | SENTINEL emits alert to PagerDuty | Immediately revoke offending JWT, rotate service secret, audit logs. |
| **C4 Determinism Drift** | Hash mismatch on repeat execution | Freeze affected capability, trigger hot‑patch with deterministic seed, notify engineering lead. |
| **C5 Audit Log Tampering** | Chain verification failure | Roll back to last good checkpoint, forensic analysis, rotate attestation keys. |

# 14.  Future Work
# ----------------------------------------------------------------------
* **Policy‑as‑Code CI/CD** – Automate policy linting and automated C5
  sealing on PR merge.  
* **Zero‑Knowledge Proofs** – Enable verification of hypervector binding
  without revealing raw bits (future miniHDC integration).  
* **Dynamic Risk Scores** – Allow SENTINEL to ingest external threat‑intel feeds
  and adjust `C2` budget limits in real time.  

---  
*End of 07_sentinel_constitutional_authority_spec.md*  
