import json
from pathlib import Path

from mini_concierge.cli.core.rewind_engine import execute_temporal_rewind, get_ledger_status


def test_execute_temporal_rewind_and_status(tmp_ledger_dir):
    run_id = "run-abc12345"
    trace_path = tmp_ledger_dir / f"{run_id}.json"
    trace = {
        "run_id": run_id,
        "timestamp": "2020-01-01T00:00:00Z",
        "target": "dummy.py",
        "status": "COMPLETED",
    }
    with open(trace_path, "w", encoding="utf-8") as f:
        json.dump(trace, f)

    revert_path = tmp_ledger_dir / f"{run_id}_REVERT.json"
    if revert_path.exists():
        revert_path.unlink()

    event = execute_temporal_rewind(run_id)
    assert event.get("event_type") == "TEMPORAL_REVERSION"
    assert event.get("target_run_id") == run_id

    status = get_ledger_status()
    found = [r for r in status if r.get("run_id") == run_id]
    assert len(found) == 1
    assert found[0]["temporal_state"] == "REVERTED"
