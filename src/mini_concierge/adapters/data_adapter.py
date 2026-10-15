"""Deterministic in-memory data adapter (Expansion X05 / miniData).

Capabilities: `data.read`, `data.write`, `data.delete` on named namespaces.

This is the honest governed data vehicle for the MVP: REAL persistence
semantics (namespaced key/value store) with ZERO I/O ambiguity —
in-memory only, deterministic for a fixed operation sequence, no fixture
files, no database server, no unspecified machinery (the miniJudge-rejected
Q5 ambiguity class). It is NOT a production database; it proves the
governed data-access contracts (admission-bound invocation, scope-bound
operations, ledgered effects, content-hashed receipts) with minimum payload
noise.

Contrast with `sql_adapter.py` (RETIRED, ruled Q-X05-1 2026-10-15): that
module was a non-AdapterBase print stub (no `_metadata`, no `execute()`);
it could not be routed through `invoke_admitted` and its "persistence" was
a log line. It has been retired in favor of this adapter.
"""

from __future__ import annotations

import copy
import json
from typing import Any, Dict

from mini_concierge.adapter_base import AdapterBase, AdapterMetadata


def _namespace_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "required": ["namespace", "key"],
        "properties": {
            "namespace": {"type": "string", "minLength": 1},
            "key": {"type": "string", "minLength": 1},
        },
    }


_WRITE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["namespace", "key", "value"],
    "properties": {
        "namespace": {"type": "string", "minLength": 1},
        "key": {"type": "string", "minLength": 1},
        "value": {},
    },
}


class DataAdapter(AdapterBase):
    """Namespaced key/value store with governed capability dispatch.

    The store is `{namespace: {key: value}}`; values must be JSON-serializable
    (enforced on write — a non-serializable value is a deterministic
    TypeError, never a silent corruption). `snapshot()` exposes a deep copy
    for integrity verification; `reset()` clears all state (tests).
    """

    _metadata = AdapterMetadata(
        adapter_id="data_adapter",
        version="0.1.0",
        provider="miniConcierge-mvp",
        capabilities=["data.read", "data.write", "data.delete"],
        input_schemas={
            "data.read": _namespace_schema(),
            "data.write": _WRITE_SCHEMA,
            "data.delete": _namespace_schema(),
        },
        output_schemas={
            "data.read": {"type": "object"},
            "data.write": {"type": "object"},
            "data.delete": {"type": "object"},
        },
        effect_types=["PERSIST"],
        risk_classes=["data"],
        required_permissions=[],
        supported_environments=["local"],
        simulation_support=True,
        verification_method="deterministic-in-memory",
    )

    def __init__(self) -> None:
        self._store: Dict[str, Dict[str, Any]] = {}

    # -- store primitives ------------------------------------------------

    def snapshot(self, namespace: str) -> Dict[str, Any]:
        """Deep copy of one namespace's contents (integrity verification)."""
        return copy.deepcopy(self._store.get(namespace, {}))

    def reset(self) -> None:
        """Clear all namespaces (tests only)."""
        self._store.clear()

    # -- AdapterBase contract --------------------------------------------

    def execute(self, capability_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        namespace = payload.get("namespace")
        key = payload.get("key")
        if not isinstance(namespace, str) or not namespace:
            raise ValueError("data operation requires a non-empty 'namespace'")
        if not isinstance(key, str) or not key:
            raise ValueError("data operation requires a non-empty 'key'")

        if capability_id == "data.write":
            if "value" not in payload:
                raise ValueError("data.write requires 'value'")
            value = payload["value"]
            try:
                json.dumps(value, sort_keys=True, separators=(",", ":"))
            except (TypeError, ValueError) as exc:
                raise TypeError(f"data.write value must be JSON-serializable: {exc}") from exc
            self._store.setdefault(namespace, {})[key] = copy.deepcopy(value)
            stored = copy.deepcopy(value)
            return {
                "ok": True,
                "capability": capability_id,
                "namespace": namespace,
                "key": key,
                "value": stored,
                "effect": "stored",
            }

        if capability_id == "data.read":
            ns = self._store.get(namespace, {})
            if key not in ns:
                raise KeyError(f"data.read: no such key {key!r} in namespace {namespace!r}")
            return {
                "ok": True,
                "capability": capability_id,
                "namespace": namespace,
                "key": key,
                "value": copy.deepcopy(ns[key]),
                "effect": "read",
            }

        if capability_id == "data.delete":
            ns = self._store.get(namespace, {})
            if key not in ns:
                raise KeyError(f"data.delete: no such key {key!r} in namespace {namespace!r}")
            removed = ns.pop(key)
            return {
                "ok": True,
                "capability": capability_id,
                "namespace": namespace,
                "key": key,
                "value": copy.deepcopy(removed),
                "effect": "deleted",
            }

        raise KeyError(f"DataAdapter has no capability {capability_id!r}")
