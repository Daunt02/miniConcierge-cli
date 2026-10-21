"""
tests/unit/test_cab_commands.py — Unit tests for the full `cab` CLI command group.

Covers: status, route, help, explain, inspect, educate, translate, create
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mini_concierge.cli.commands.cab import app

runner = CliRunner()


# ---------------------------------------------------------------------------
# cab status
# ---------------------------------------------------------------------------

def test_cab_status_default():
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 0
    assert "CabDriver" in result.output or "Portal" in result.output


def test_cab_status_custom_portal():
    result = runner.invoke(app, ["status", "--portal", "miniConcierge v2.35 ChatOnly"])
    assert result.exit_code == 0
    assert "2.35" in result.output


# ---------------------------------------------------------------------------
# cab route
# ---------------------------------------------------------------------------

def test_cab_route_valid_intent():
    result = runner.invoke(app, ["route", "pack_publish + hvm_execute"])
    assert result.exit_code == 0
    assert "gate" in result.output.lower() or "Route" in result.output


def test_cab_route_vague_triggers_educator():
    result = runner.invoke(app, ["route", "help"])
    assert result.exit_code == 0
    assert "CabDriver" in result.output or "miniConcierge" in result.output


# ---------------------------------------------------------------------------
# cab help
# ---------------------------------------------------------------------------

def test_cab_help_no_topic_lists_all():
    result = runner.invoke(app, ["help"])
    assert result.exit_code == 0
    for topic in ("dag", "worm", "portal", "civ", "hvm", "ledger", "slm", "hdc"):
        assert topic in result.output


def test_cab_help_dag():
    result = runner.invoke(app, ["help", "dag"])
    assert result.exit_code == 0
    assert "DAG" in result.output or "Directed Acyclic" in result.output


def test_cab_help_civ():
    result = runner.invoke(app, ["help", "civ"])
    assert result.exit_code == 0
    assert "Banach" in result.output or "CIV" in result.output or "coherence" in result.output.lower()


def test_cab_help_portal():
    result = runner.invoke(app, ["help", "portal"])
    assert result.exit_code == 0
    assert "Portal" in result.output or "boundary" in result.output.lower()


def test_cab_help_unknown_topic_fallback():
    result = runner.invoke(app, ["help", "unknowntopic_xyz"])
    assert result.exit_code == 0
    assert "Unknown topic" in result.output or "miniSLM" in result.output


# ---------------------------------------------------------------------------
# cab explain
# ---------------------------------------------------------------------------

def test_cab_explain_valid_intent():
    result = runner.invoke(app, ["explain", "pack_publish + hvm_execute"])
    assert result.exit_code == 0
    # Should show DAG node table
    assert "pack_publish" in result.output or "Compiled" in result.output


def test_cab_explain_vague_triggers_educator():
    result = runner.invoke(app, ["explain", "hello"])
    assert result.exit_code == 0
    assert "CabDriver" in result.output or "miniConcierge" in result.output


# ---------------------------------------------------------------------------
# cab inspect
# ---------------------------------------------------------------------------

def test_cab_inspect_default():
    result = runner.invoke(app, ["inspect"])
    assert result.exit_code == 0
    assert "SHA-256" in result.output or "Effect Ceiling" in result.output


def test_cab_inspect_full_portal():
    result = runner.invoke(app, [
        "inspect", "--portal", "miniConcierge v2.35 WebAllowed + ToolsAllowed"
    ])
    assert result.exit_code == 0
    assert "WRITE" in result.output or "ToolsAllowed" in result.output or "WebAllowed" in result.output


# ---------------------------------------------------------------------------
# cab educate
# ---------------------------------------------------------------------------

def test_cab_educate_no_args():
    result = runner.invoke(app, ["educate"])
    assert result.exit_code == 0
    assert "CabDriver" in result.output or "miniConcierge" in result.output


def test_cab_educate_with_intent():
    result = runner.invoke(app, ["educate", "I want to run a DAG"])
    assert result.exit_code == 0
    assert "miniConcierge" in result.output


# ---------------------------------------------------------------------------
# cab translate
# ---------------------------------------------------------------------------

def test_cab_translate_intent():
    result = runner.invoke(app, ["translate", "pack_publish + hvm_execute"])
    assert result.exit_code == 0
    assert "MiniSLM" in result.output or "translation" in result.output.lower()


def test_cab_translate_phrase():
    result = runner.invoke(app, ["translate", "what is a worm capsule"])
    assert result.exit_code == 0


# ---------------------------------------------------------------------------
# cab create (non-interactive via --no-tty simulation)
# ---------------------------------------------------------------------------

def test_cab_create_with_defaults(tmp_path):
    out = tmp_path / "portal_config.json"
    # Provide answers: version=2.35, ChatOnly=Y, write=N
    result = runner.invoke(
        app,
        ["create", "--output", str(out)],
        input="2.35\ny\ny\n",  # version, ChatOnly=yes, write=yes
    )
    assert result.exit_code == 0
    assert out.exists()
    data = json.loads(out.read_text())
    assert "effect_ceiling" in data
    assert data["chat_only"] is True


def test_cab_create_full_portal(tmp_path):
    out = tmp_path / "full_portal.json"
    result = runner.invoke(
        app,
        ["create", "--output", str(out)],
        input="2.35\nn\ny\ny\nn\nn\ny\n",  # version, ChatOnly=no, Web=yes, Tools=yes, Scrape=no, Transact=no, write=yes
    )
    assert result.exit_code == 0
    assert out.exists()
    data = json.loads(out.read_text())
    # Requested flags reflect the wizard answers...
    assert data["requested"]["web_allowed"] is True or data["requested"]["tools_allowed"] is True
    # ...but granted authority is never elevated by the request.
    assert data["granted"]["effect_ceiling"] == "READ"
    assert data["granted"]["allowed_adapters"] == []
    assert data["effect_ceiling"] == "READ"
