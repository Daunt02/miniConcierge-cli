"""Adapter Registry for non‑scrape adapters.

Provides a central registry mapping adapter identifiers to implementation
classes. Currently registers the SQL adapter.
"""

from __future__ import annotations

from typing import Dict, Type

# Import the concrete adapter implementation.
from .adapters.sql_adapter import SqlAdapter

_registry: Dict[str, Type] = {
    "sql_adapter": SqlAdapter,
}


def get_adapter(name: str):
    """Return the adapter class for *name*.

    Raises ``KeyError`` if the adapter is not registered.
    """
    try:
        return _registry[name]
    except KeyError as exc:
        raise KeyError(f"Adapter '{name}' is not registered") from exc
