import json
import uuid
from datetime import datetime
from pathlib import Path

SCHEMA_PATH = Path(__file__).parent.parent / "telemetry_schema.json"
if not SCHEMA_PATH.exists():
    SCHEMA_PATH = Path(__file__).parent / "telemetry_schema.json"

EVENT_LOG = Path(__file__).parent / "events.log"

def load_schema():
    """Load the JSON schema for telemetry events if present."""
    if SCHEMA_PATH.exists():
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

SCHEMA = load_schema()

def log_event(event_type: str, payload: dict, user_consent: bool = True, anonymized: bool = False) -> None:
    """Append a telemetry event to the local log file.

    The event conforms to the JSON schema defined in `telemetry_schema.json`.
    """
    event = {
        "event_id": str(uuid.uuid4()),
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "event_type": event_type,
        "payload": payload,
        "user_consent": user_consent,
        "anonymized": anonymized,
    }
    # Simple validation placeholder – full schema validation could be added later.
    with open(EVENT_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")

def get_events():
    """Yield all logged telemetry events as dictionaries."""
    if not EVENT_LOG.exists():
        return []
    with open(EVENT_LOG, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue
