"""A very small WORM‑ledger abstraction.

In production you would likely use an append‑only JSONL store, a merkle‑tree,
or an immutable database.  For the scaffold we write a JSON line per event.
"""

from __future__ import annotations

import json
import pathlib
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from mini_concierge.mini_concierge.utils import console


class Ledger:
    """
    Append‑only ledger that stores events as JSON Lines.

    The ledger is **write‑once** – once a line is written it should never be
    altered.  This class does not implement tamper‑proofing; that is left to
    the host system (e.g., WORM storage, digital signatures).
    """

    def __init__(self, path: pathlib.Path | str = "ledger.json"):
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, event_type: str, payload: Mapping[str, Any] | None = None) -> None:
        """Append a new event to the ledger."""
        entry = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "event_type": event_type,
            "payload": payload or {},
        }
        try:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
            console.print(f"[dim]Ledger entry written: {event_type}[/dim]")
        except OSError as exc:
            console.print(f"[red]Failed to write ledger event:[/red] {exc}")

    def read_all(self) -> list[dict[str, Any]]:
        """Read the entire ledger as a list of dicts (for debugging)."""
        if not self.path.is_file():
            return []
        with self.path.open("r", encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
