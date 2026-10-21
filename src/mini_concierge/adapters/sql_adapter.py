"""SQL Adapter placeholder.

Provides a minimal interface used by the rest of the system. Real
implementation would handle persistence via SQLite or another RDBMS.
"""

from __future__ import annotations

from typing import Any


class SqlAdapter:
    """Simple stub for the non‑scrape SQL adapter.

    The real adapter would implement methods such as ``connect``, ``query``
    and ``execute``. For now we expose a ``run`` method used by the registry
    example.
    """

    def __init__(self, connection_string: str = "sqlite:///:memory:") -> None:
        self.connection_string = connection_string
        # In a full implementation we would establish a DB connection here.

    def run(self, query: str, *params: Any) -> None:
        """Execute *query* with optional *params*.

        This stub simply logs the call; replace with real DB logic as needed.
        """
        print(f"[SqlAdapter] Would run query: {query} with params {params}")
