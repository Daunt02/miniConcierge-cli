# ScrapeAllowed: Checkpoint Execution Sequence (C0-C4)

A step-by-step sequence mapping the lifecycle of an autonomous scraping task as it proceeds through the five strict checkpoints of the `miniConcierge` protocol.

---

## The Execution Flow Matrix

```mermaid
sequenceDiagram
    autonumber
    actor User as Operator
    participant CD as CabDriver (C0)
    participant BD as BusDriver (C1-C2)
    participant SN as Sentinel (C3)
    participant WK as Worker (Execution)
    participant VC as Vault Sealer (C4)

    User->>CD: Ingest free-form scraping objective + Portal Name
    note over CD: C0: Parse flags & configs<br/>Assert ScrapeAllowed = True
    CD->>BD: Emit Normalized IntakeV2.json + Config Hash
    note over BD: C1: Build PlanGraph DAG<br/>Assert acyclic topology
    note over BD: C2: Verify token budget<br/>Pre-allocate rate quotas
    BD->>SN: Armed PlanGraph DAG
    
    rect rgb(10, 20, 40)
        note over SN, WK: Checkpoint C3: Governed Run
        loop For each Target URL
            WK->>SN: Request fetch permission
            alt Request Count <= 5 AND cooldown >= 2s
                SN->>WK: GRANT (Nominal)
                WK->>WK: Fetch target page content
                WK->>SN: Report success + DOM snapshot SHA-256
                SN->>SN: Append PASS receipt to receipt_ledger.jsonl
            else count > 5 OR cooldown < 2s (Breach!)
                SN->>WK: DENY & Abort Pipeline
                SN->>SN: Append DENIED receipt to ledger
                SN->>User: Halt run & Emit forensic error report
            end
        end
    end

    WK->>VC: Pipe telemetry & evidence snapshots
    note over VC: C4: Content-address evidence (CAS)<br/>Compute Merkle tree root<br/>ED25519 capsule signature
    VC->>User: Emit Sealed Capsule (TUB) + Merkle Proof
```

---

## Detailed Checkpoint Passages

### Checkpoint C0 (Schema & Policy verify)
- **Inputs**: User intent (`"Fetch pricing tables from top competitor SaaS pages"`) + Portal Name (`"miniConcierge v2.35 ScrapeAllowed + ToolsAllowed"`).
- **Execution**: CabDriver parses the portal name and identifies the `ScrapeAllowed` flag. It asserts that the portal schema is valid and generates `portal_config.json`.
- **Invariants**: `flags.ScrapeAllowed` must be `true` for any `Scrape` DAG verbs to compile.

### Checkpoint C1 (DAG Acyclic verify)
- **Inputs**: Normalized Intake.
- **Execution**: BusDriver builds the topological graph containing a scrape node (`n1`), extraction node (`n2`), and report synthesis node (`n3`). It runs Kahn's algorithm to confirm that there are no loops.
- **Invariants**: All nodes must map to allowed adapters (e.g. `scrape` for `n1`, `documents` for `n2` and `n3`).

### Checkpoint C2 (Budget reservation)
- **Execution**: Allocates maximum token boundaries and checks that the cost estimate is below the portal effect ceiling limit.

### Checkpoint C3 (Interception & Sentinel rate-limiting)
- **Execution**: During execution of node `n1`, Sentinel tracks target requests.
- **Limit Monitoring**:
  - Request 1-5: If requests happen at least 2 seconds apart, Sentinel returns `true` (approved). Each crawl creates a `PASS` receipt containing the retrieved DOM snapshot hash.
  - Request 6+: Sentinel raises a `Sentinel Policy Exception`, blocks the network request, records a `DENIED` receipt to the append-only log, and immediately halts execution.

### Checkpoint C4 (Cryptographic Sealing)
- **Execution**: If the DAG succeeds, the capsule sealer takes all DOM snapshots, writes them to `miniHDC_vault/`, calculates the final Merkle root, and writes the `SealedCapsule.json` metadata file containing the final hashes.
