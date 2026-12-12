"""
Packaging regression test for the SENTINEL chat telemetry sink.

Root cause it guards: ``mini_concierge.sentinel.chat_stream`` imports the
repo-root ``telemetry`` package at runtime (``from telemetry import
log_event``). If the wheel build omits ``telemetry``, an installed
distribution silently drops every SENTINEL transition (the sink fails
closed by design), while the dev/pytest layout keeps working because
``.`` is on ``pythonpath``.

This test fails fast if ``telemetry`` is ever removed from the wheel
package list or if the ``log_event`` symbol the stream depends on
disappears. It parses pyproject.toml with plain text handling so it runs
on any supported Python (no tomllib dependency).
"""
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _build_table():
    """Split pyproject.toml into {table_name: joined_text} (comments stripped)."""
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    tables = {}
    current = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0]
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("["):
            current = stripped.strip("[]")
            tables.setdefault(current, [])
            continue
        if current:
            tables[current].append(line)
    return {name: "\n".join(lines) for name, lines in tables.items()}


def _wheel_packages():
    """Extract the `packages` list from [tool.hatch.build.targets.wheel]."""
    tables = _build_table()
    body = tables.get("tool.hatch.build.targets.wheel", "")
    m = re.search(r"packages\s*=\s*\[(.*?)\]", body, re.S)
    assert m, "no [tool.hatch.build.targets.wheel] packages found"
    return re.findall(r'"([^"]+)"', m.group(1))


def test_wheel_build_includes_telemetry_package():
    packages = _wheel_packages()
    assert "src/mini_concierge" in packages
    assert "telemetry" in packages, (
        "wheel must ship the repo-root 'telemetry' package or installed "
        "'civ chat' silently drops SENTINEL transitions"
    )


def test_wheel_build_includes_minihdc_package():
    # cli.commands.tubz_cmd hard-imports miniHDC at module top level and
    # cli.main imports tubz_cmd on every startup, so an installed
    # distribution cannot run any command (including `civ chat`) without it.
    assert "miniHDC" in _wheel_packages()


def test_wheel_build_excludes_telemetry_runtime_data():
    # A fresh install must start with an empty telemetry log, never with
    # this checkout's events.
    tables = _build_table()
    patterns = []
    for table in ("tool.hatch.build", "tool.hatch.build.targets.wheel"):
        body = tables.get(table, "")
        for m in re.finditer(r"exclude\s*=\s*\[(.*?)\]", body, re.S):
            patterns.extend(re.findall(r'"([^"]+)"', m.group(1)))
    assert "telemetry/events.log" in patterns
    assert "telemetry/aggregated_events.json" in patterns


def test_telemetry_package_exposes_log_event():
    # importlib against the repo-root package directory, independent of
    # whatever happens to be on sys.path in the test runner
    import importlib.util

    init = REPO_ROOT / "telemetry" / "__init__.py"
    assert init.exists()
    spec = importlib.util.spec_from_file_location("telemetry", init)
    module = importlib.util.module_from_spec(spec)
    old = sys.modules.get("telemetry")
    sys.modules["telemetry"] = module
    try:
        spec.loader.exec_module(module)
    finally:
        if old is None:
            sys.modules.pop("telemetry", None)
        else:
            sys.modules["telemetry"] = old
    assert callable(module.log_event)
