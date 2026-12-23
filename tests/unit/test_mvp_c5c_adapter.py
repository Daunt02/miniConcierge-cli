"""Mission 02 / C5c tests: deterministic test adapter (ruled Q5).

The no-side-effect contract is a TEST ASSERTION here: the adapter module's
AST is checked for any I/O surface. Determinism is asserted by repeated
execution.
"""

import ast
from pathlib import Path

import pytest

from mini_concierge.adapter_registry import get_adapter
from mini_concierge.adapters.test_adapter import TestAdapter

ADAPTER_SRC = Path(__file__).resolve().parents[2] / "src" / "mini_concierge" / "adapters" / "test_adapter.py"

FORBIDDEN_IMPORTS = {"os", "sys", "subprocess", "socket", "pathlib", "shutil", "io"}


def test_registered_in_registry():
    cls = get_adapter("test_adapter")
    assert cls is TestAdapter


def test_metadata_declares_no_effects():
    meta = TestAdapter().metadata
    assert set(meta.capabilities) == {"test.noop", "test.echo"}
    assert meta.effect_types == ["NONE"]
    assert meta.risk_classes == ["none"]


def test_noop_deterministic():
    adapter = TestAdapter()
    out1 = adapter.execute("test.noop", {})
    out2 = adapter.execute("test.noop", {})
    assert out1 == out2
    assert out1["ok"] is True
    assert out1["effect"] == "NONE"


def test_echo_deterministic():
    adapter = TestAdapter()
    payload = {"a": [1, 2, 3], "b": {"c": "d"}}
    out1 = adapter.execute("test.echo", payload)
    out2 = adapter.execute("test.echo", payload)
    assert out1 == out2
    assert out1["echo"] == payload


def test_unknown_capability_raises():
    adapter = TestAdapter()
    with pytest.raises(KeyError):
        adapter.execute("test.bogus", {})


def test_no_io_in_adapter_source():
    """Anti-theater guard: the no-side-effect contract as a test assertion."""
    tree = ast.parse(ADAPTER_SRC.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    bad_imports = imported & FORBIDDEN_IMPORTS
    assert not bad_imports, f"forbidden imports in test adapter: {bad_imports}"

    io_calls = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id in {"open", "__import__", "eval", "exec"}
    ]
    assert not io_calls, "forbidden I/O call in test adapter"
