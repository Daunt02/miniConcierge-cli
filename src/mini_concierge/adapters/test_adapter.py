"""Deterministic no-side-effect test adapter (Mission 02 / C5c, ruled Q5).

Capabilities: `test.noop`, `test.echo`. This is the §6 reference mission's
test operation ("a test operation with no external production side
effects").

The no-side-effect contract is enforced by TEST ASSERTION
(tests/unit/test_mvp_c5c_adapter.py::test_no_io_in_adapter_source), not by
this docstring: the test parses this module's AST and fails on any I/O
surface (imports of os/sys/subprocess/socket/pathlib, open() calls,
__import__).
"""

from __future__ import annotations

from typing import Any, Dict

from mini_concierge.adapter_base import AdapterBase, AdapterMetadata


def _noop_output() -> Dict[str, Any]:
    return {
        "ok": True,
        "capability": "test.noop",
        "effect": "NONE",
        "detail": "deterministic no-op: no state read, no state written",
    }


def _echo_output(payload: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "ok": True,
        "capability": "test.echo",
        "effect": "NONE",
        "echo": dict(payload),
    }


class TestAdapter(AdapterBase):
    """Purpose-built deterministic probe for the governed path."""

    _metadata = AdapterMetadata(
        adapter_id="test_adapter",
        version="0.1.0",
        provider="miniConcierge-mvp",
        capabilities=["test.noop", "test.echo"],
        input_schemas={
            "test.noop": {"type": "object", "properties": {}},
            "test.echo": {"type": "object"},
        },
        output_schemas={
            "test.noop": {"type": "object"},
            "test.echo": {"type": "object"},
        },
        effect_types=["NONE"],
        risk_classes=["none"],
        required_permissions=[],
        supported_environments=["local"],
        simulation_support=True,
        verification_method="deterministic-test",
    )

    def execute(self, capability_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if capability_id == "test.noop":
            return _noop_output()
        if capability_id == "test.echo":
            if not isinstance(payload, dict):
                raise TypeError("test.echo payload must be a dict")
            return _echo_output(payload)
        raise KeyError(f"TestAdapter has no capability {capability_id!r}")
