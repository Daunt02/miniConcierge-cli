# Chronological Ledger Format

The append-only forensic ledger that records HVM execution traces and temporal tombstone events.

## File layout

Ledger blocks are stored as JSON files in `.system_generated/ledgers/run-*.json`, plus legacy `*-REVERT.json` entries for rolled back runs.

## Block schema

```json
{
  "block_index": 0,
  "event_type": "GENESIS",
  "timestamp": "2026-06-23T00:00:00Z",
  "block_hash": "<sha256 hash string>",
  "metadata": {
    "tubz_source": "prompt_vault/pack_v1.0.0.tubz",
    "state_drifts_count": 0,
    "drifts": {}
  }
}
```

## Field semantics

| Field | Meaning |
|---|---|
| `block_index` | Monotonically increasing block number within the ledger chain. |
| `event_type` | One of the recorded event types (`GENESIS`, execution events, or temporal tombstone events). |
| `timestamp` | ISO-8601 style timestamp for the recorded event. |
| `block_hash` | Cryptographic hash of this block; used to form the hash chain. |
| `metadata.tubz_source` | Source `.tubz` used during the execution that produced this block. |
| `metadata.state_drifts_count` | Count of intercepted state drifts observed during the run. |
| `metadata.drifts` | Map of virtual filesystem paths to intercepted drift details. |

## Consistency guarantees

- The ledger is append-only. Writing new blocks extends the chain but never mutates prior entries.
- `ledger verify` checks the hash chain and raises on tampering or hash breaks.
- `run_id` values used in `execution audit-trail`, `ledger rewind`, and `civ verify` resolve against traces recorded into the Chronological Ledger.

## Reading the ledger

```bash
python -m cli.main ledger log
python -m cli.main ledger verify
python -m cli.main ledger status
```

## Rewind artifacts

When a run is reverted:
1. `ledger rewind <run_id>` writes a new chronological block marking the run as `REVERTED`.
2. A separate `*-REVERT.json` may be emitted in `.system_generated/ledgers/` to preserve reversion metadata.
3. The original trace and prior metadata remain intact; nothing is deleted, preserving audit history.
