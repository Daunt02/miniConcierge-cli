"""Adapter Registry for non‑scrape adapters.

Provides a central registry mapping adapter identifiers to implementation
classes. Currently registers the SQL adapter.
"""

from __future__ import annotations

# Import the concrete adapter implementation.
from .adapters.sql_adapter import SqlAdapter

_registry: dict[str, type[SqlAdapter]] = {
    "sql_adapter": SqlAdapter,
}


def get_adapter(name: str) -> type[SqlAdapter]:
    """Return the adapter class for *name*.

    Raises ``KeyError`` if the adapter is not registered.
    """
    try:
        return _registry[name]
    except KeyError as exc:
        raise KeyError(f"Adapter '{name}' is not registered") from exc
