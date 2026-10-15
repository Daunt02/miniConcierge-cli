"""Adapter Registry for non‑scrape adapters.

This module provides a simple central registry that maps adapter names to their
implementation classes. New adapters can be added by importing them here and
adding an entry to the ``_registry`` dictionary.
"""

from __future__ import annotations

from typing import Dict, Type

# Import the concrete adapters. Currently only the SQL adapter is required.
# The package ``mini_concierge.adapters`` is created under ``src``.
from .adapters.sql_adapter import SqlAdapter
from .adapters.test_adapter import TestAdapter
from .adapters.data_adapter import DataAdapter

# Registry mapping a short identifier to the adapter class.
_registry: Dict[str, Type] = {
    "sql_adapter": SqlAdapter,
    "test_adapter": TestAdapter,  # MVP-M02 (C5c, ruled Q5): deterministic no-side-effect probe
    "data_adapter": DataAdapter,  # MVP-X05 (miniData): deterministic governed data operations
    # Future adapters can be added here, e.g., "mqtt_adapter": MqttAdapter,
}


def get_adapter(name: str):
    """Return the adapter class for *name*.

    Args:
        name: The identifier used in the registry (e.g. ``"sql_adapter"``).

    Raises:
        KeyError: If the name is not registered.
    """
    try:
        return _registry[name]
    except KeyError as exc:
        raise KeyError(f"Adapter '{name}' is not registered") from exc
