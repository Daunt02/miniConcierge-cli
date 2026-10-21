"""SQL Adapter.

Executes queries against a SQLite database. The connection string selects the
database: ``sqlite:///:memory:`` (default, ephemeral) or
``sqlite:////absolute/path.db`` / ``sqlite:///relative/path.db`` for a file
database. Non-sqlite schemes are rejected, not silently downgraded.
"""

from __future__ import annotations

import sqlite3
from typing import Any, List, Tuple


def _resolve_db_path(connection_string: str) -> str:
    prefix = "sqlite:///"
    if not connection_string.startswith(prefix):
        raise ValueError(
            f"Unsupported connection string '{connection_string}': "
            "only sqlite:/// URLs are supported."
        )
    return connection_string[len(prefix):] or ":memory:"


class SqlAdapter:
    """Executes SQL against the configured SQLite database."""

    def __init__(self, connection_string: str = "sqlite:///:memory:") -> None:
        self.connection_string = connection_string
        self._db_path = _resolve_db_path(connection_string)
        # Validate eagerly so a bad connection string fails at construction.
        self._connect().close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def run(self, query: str, *params: Any) -> List[Tuple[Any, ...]]:
        """Execute *query* with optional *params*.

        SELECT-like statements return a list of row tuples; other statements
        are committed and return a one-row ``(rowcount,)`` summary. Transport
        and SQL errors propagate to the caller -- failures stay failures.
        """
        conn = self._connect()
        try:
            cur = conn.execute(query, params)
            if cur.description is not None:
                rows = [tuple(row) for row in cur.fetchall()]
            else:
                conn.commit()
                rows = [(cur.rowcount,)]
            return rows
        finally:
            conn.close()
