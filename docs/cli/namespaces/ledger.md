# Namespace: ledger

Chronological Ledger of HVM execution traces and temporal tombstones.

## Commands

| Command | Purpose |
|---|---|
| `ledger log` | Inspect historical blocks with source, event type, timestamp, and drift counts. |
| `ledger verify` | Validate the cryptographic hash chain for ledger integrity. |
| `ledger rewind <run_id>` | Create a temporal tombstone returning a run to `REVERTED` state. |
| `ledger status` | Summarize run IDs, targets, timestamps, base status, and temporal state. |

## Usage notes

- `rewind` never removes the original run record; it appends or updates the temporal state.
- `ledger status` queries the consolidated `.system_generated/ledgers/` directory.

## Example

```bash
python -m cli.main ledger status
python -m cli.main ledger rewind run-abc123
python -m cli.main ledger verify
python -m cli.main ledger log
```

## Related

- [reference.md](../reference.md#namespace-ledger)
- [data-formats/ledger.md](../data-formats/ledger.md)
