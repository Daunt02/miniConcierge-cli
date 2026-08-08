import csv
import json
from pathlib import Path
from telemetry import get_events

def export_to_csv(output_path: str = "telemetry_events.csv") -> Path:
    """Exports logged telemetry events into CSV format."""
    events = list(get_events())
    out = Path(output_path)
    
    fieldnames = ["event_id", "timestamp", "event_type", "user_consent", "anonymized", "payload"]
    with open(out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for ev in events:
            row = dict(ev)
            if isinstance(row.get("payload"), (dict, list)):
                row["payload"] = json.dumps(row["payload"])
            writer.writerow(row)
    return out

if __name__ == "__main__":
    exported = export_to_csv()
    print(f"Exported telemetry to {exported}")
