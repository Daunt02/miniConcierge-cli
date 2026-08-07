# miniConcierge ScrapeAllowed Adapter Specification

## 1. Executive Summary
Autonomous agents need to harvest data from external domains to perform competitor landscape analysis, pricing comparisons, and context gathering. However, unthrottled crawling leads to IP bans, system blocks, and compliance violations.

`ScrapeAllowed` is a secure, rate-limited execution adapter that governs automated page fetching. It acts under the strict policy bounds of the miniConcierge Sentinel, providing mathematical audit trails and zero-drift guarantees.

---

## 2. Capabilities & Effects
A portal configured with the `ScrapeAllowed` flag (e.g., `miniConcierge v2.35 ScrapeAllowed + ToolsAllowed`) unlocks the following:

| Capability | Effect Level | Description |
|---|---|---|
| `scrape:fetch` | `READ` | Fetches the raw HTML/DOM or parsed markdown content of a target URL. |
| `scrape:extract` | `READ` | Filters structure data (e.g., tables, pricing details, headings) from harvested text. |
| `scrape:seal` | `WRITE` | Stores the final DOM snapshot or extracted data as content-addressed evidence inside the Vault. |

---

## 3. Rate-Limiting & Sentinel Policies (C3 Gate)
To protect target domains and secure user anonymity, all scraping fetches pass through a strict Sentinel Interceptor.

### 3.1 Rate Limit Thresholds
The default execution limits are as follows:

- **Step Ceiling**: Maximum **5 fetches** per active plan node.
- **Request Cooldown**: Minimum **2 seconds** delay between successive domain crawls (anti-throttling delay).
- **Request Timeout**: Strict **10 seconds** network timeout per page request.
- **Allowed Schemes**: Enforce `http://` or `https://` protocols only. Binary assets (images, PDFs) are bypassed.

### 3.2 Policy Violation & Abortion
If a worker execution exceeds these parameters, the Sentinel intercepts the operation:
1. It instantly terminates the network pipeline.
2. It writes a signed `DENIED` receipt into `receipt_ledger.jsonl` containing the breach metadata (e.g. `{"reason": "RATE_LIMIT_EXCEEDED"}`).
3. It aborts the run at Checkpoint C3, preventing the creation of any sealed C4 capsule.

---

## 4. Telemetry Ledger Schema

### 4.1 Forensic Scrape Receipt (receipt_ledger.jsonl)
Each successful fetch writes a receipt line:
```json
{
  "step": "n1",
  "action": "scrape:fetch",
  "url": "https://competitor.com/pricing",
  "status": "PASS",
  "status_code": 200,
  "bytes_received": 42104,
  "checksum": "sha256:d8eeffaa8c03e2c1e40c4a19b3eaa51fcd2dbe12aef9210b3ad3a1a01f845a901"
}
```

### 4.2 Sealed Evidence Descriptor (Vault Manifest)
The sealed DOM snapshot is stored inside the vault with an addressable hash:
```json
{
  "artifact_id": "SRC-SCRP-001",
  "type": "SRC",
  "runId": "RUN-CLSCAN-001",
  "title": "Competitor pricing raw DOM snapshot",
  "checksum": "sha256:d8eeffaa8c03e2c1e40c4a19b3eaa51fcd2dbe12aef9210b3ad3a1a01f845a901",
  "size_kb": 42,
  "schema_version": "2.35.0",
  "origin_adapter": "SCRAPE_ALLOWED_V1.1"
}
```
