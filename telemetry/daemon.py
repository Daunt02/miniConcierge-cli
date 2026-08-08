import json
import time
from pathlib import Path
from telemetry import get_events, EVENT_LOG

AGGREGATED_LOG = Path(__file__).parent / "aggregated_events.json"

def aggregate_events():
    """Reads raw telemetry events and updates aggregate statistics."""
    events = list(get_events())
    summary = {
        "total_events": len(events),
        "event_types": {},
        "last_updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    }
    for ev in events:
        etype = ev.get("event_type", "unknown")
        summary["event_types"][etype] = summary["event_types"].get(etype, 0) + 1

    with open(AGGREGATED_LOG, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    return summary

def run_daemon(interval_seconds: int = 60, run_once: bool = False):
    """Real-time aggregation loop for telemetry events."""
    while True:
        try:
            aggregate_events()
        except Exception as e:
            print(f"[Telemetry Daemon Error] {e}")
        if run_once:
            break
        time.sleep(interval_seconds)

if __name__ == "__main__":
    run_daemon(run_once=True)
