"""Adapter Registry (nested package shim).

Single live registry: this module re-exports the canonical registry at
``mini_concierge.adapter_registry``. The previous duplicate registry defined
here was a broken false capability (it imported a nonexistent
``.adapters.sql_adapter`` module). Unknown adapter names raise KeyError;
they are never synthesized.
"""

from __future__ import annotations

from mini_concierge.adapter_registry import get_adapter  # noqa: F401

try:
    from mini_concierge.adapter_registry import _registry  # noqa: F401
except ImportError:  # pragma: no cover
    _registry = {}
