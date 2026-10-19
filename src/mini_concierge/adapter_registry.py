"""Adapter Registry for non‑scrape adapters.

This module provides a simple central registry that maps adapter names to their
implementation classes. New adapters can be added by importing them here and
adding an entry to the ``_registry`` dictionary.
"""

from __future__ import annotations

from typing import Dict, Type

from .adapters.build_adapter import BuildAdapter
from .adapters.data_adapter import DataAdapter
from .adapters.forge_adapter import MiniForgeAdapter
from .adapters.git_adapter import MiniGitAdapter
from .adapters.organize_adapter import OrganizeAdapter

# Import the concrete adapters.
# The package ``mini_concierge.adapters`` is created under ``src``.
from .adapters.test_adapter import TestAdapter
from .adapters.transfer_adapter import TransferAdapter

# Registry mapping a short identifier to the adapter class.
_registry: Dict[str, Type] = {
    "test_adapter": TestAdapter,  # MVP-M02 (C5c, ruled Q5): deterministic no-side-effect probe
    "data_adapter": DataAdapter,  # MVP-X05 (miniData): deterministic governed data operations
    "build_adapter": BuildAdapter,  # MVP-X06 (miniBuild): governed build operations
    "forge_adapter": MiniForgeAdapter,  # MVP-X07 (miniForge): governed forge operations (real forging)
    "git_adapter": MiniGitAdapter,  # MVP-X08 (miniGit): governed git operations (real authority)
    "transfer_adapter": TransferAdapter,  # MVP-X09 (miniTransfer): governed local transfer (real bytes move)
    "organize_adapter": OrganizeAdapter,  # MVP-X10 (miniOrganize): governed policy-defined placement (real state change)
    # Future adapters can be added here, e.g., "mqtt_adapter": MqttAdapter,
    # NOTE (ruled Q-X05-1, 2026-10-15): sql_adapter retired — non-AdapterBase
    # print stub; DataAdapter is the governed data vehicle.
}


def get_adapter(name: str):
    """Return the adapter class for *name*.

    Args:
        name: The identifier used in the registry (e.g. ``"data_adapter"``).

    Raises:
        KeyError: If the name is not registered.
    """
    try:
        return _registry[name]
    except KeyError as exc:
        raise KeyError(f"Adapter '{name}' is not registered") from exc
