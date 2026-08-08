"""
tests/unit/test_dashboard_engine.py — Unit tests for cli.core.dashboard_engine

Validates the layout hierarchy, panels, and integration with the diagnostics/ledger engines.
"""
from __future__ import annotations

import pytest
from rich.layout import Layout

from mini_concierge.cli.core.dashboard_engine import generate_dashboard_layout


def test_generate_dashboard_layout_structure(tmp_ledger_dir, dummy_toml):
    """
    Validates that generate_dashboard_layout returns a valid Layout object
    with the expected panel structure.
    """
    layout = generate_dashboard_layout()

    assert isinstance(layout, Layout)
    assert layout.name is None  # root layout has no name

    # Check top-level splits
    children = [child.name for child in layout.children]
    assert "header" in children
    assert "body" in children
    assert "footer" in children

    # Check body splits
    body_layout = layout["body"]
    body_children = [child.name for child in body_layout.children]
    assert "left" in body_children
    assert "right" in body_children

    # Check right splits
    right_layout = layout["right"]
    right_children = [child.name for child in right_layout.children]
    assert "right_top" in right_children
    assert "right_bottom" in right_children


def test_generate_layout_with_populated_ledger(populated_ledger, dummy_toml):
    """
    Validates that layout rendering executes cleanly when ledger runs exist.
    """
    layout = generate_dashboard_layout()
    assert isinstance(layout, Layout)

    from rich.console import Console
    console = Console()
    with console.capture() as capture:
        console.print(layout)
    rendered_text = capture.get()

    assert "miniConcierge Live Dashboard" in rendered_text
    assert "Matrix Status" in rendered_text
    assert "Cryptographic Ledger" in rendered_text
    assert "Recent Executions" in rendered_text
    assert "run-aabbccdd" in rendered_text
    assert "run-11223344" in rendered_text
