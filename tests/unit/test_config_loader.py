"""
tests/unit/test_config_loader.py — Unit tests for cli.core.config_loader

Covers: load_config, redact_config, get_config_value
"""
from __future__ import annotations

import os
import pytest
from pathlib import Path

from mini_concierge.cli.core.config_loader import load_config, redact_config, get_config_value

def test_load_config_missing(tmp_path):
    """Loading a missing config path returns an empty/default structure."""
    res = load_config(tmp_path / "ghost.toml")
    assert isinstance(res, dict)
    assert "worker_pool" in res

def test_load_config_valid(tmp_path):
    """Loading a valid TOML file extracts fields properly."""
    c_file = tmp_path / "mini.toml"
    c_file.write_text("[worker_pool]\nmax_workers = 12\n", encoding="utf-8")
    
    res = load_config(c_file)
    assert res["worker_pool"]["max_workers"] == 12

def test_load_config_env_overlay(tmp_path, monkeypatch):
    """Environment variables override TOML values during loading (correct spelling)."""
    c_file = tmp_path / "mini.toml"
    c_file.write_text("[worker_pool]\nmax_workers = 12\n", encoding="utf-8")

    monkeypatch.setenv("MINICONCIERGE_MAX_WORKERS", "99")
    res = load_config(c_file)
    assert res["worker_pool"]["max_workers"] == 99


def test_load_config_legacy_env_var_warns(tmp_path, monkeypatch):
    """Old misspelled env-var names emit a DeprecationWarning."""
    c_file = tmp_path / "mini.toml"
    c_file.write_text("[worker_pool]\nmax_workers = 12\n", encoding="utf-8")

    monkeypatch.setenv("MINICONCIERE_MAX_WORKERS", "99")
    with pytest.warns(DeprecationWarning, match="deprecated"):
        load_config(c_file)

def test_redact_config():
    """Secrets and auth-related configuration keys are automatically redacted."""
    cfg = {
        "auth": {
            "api_key": "supersecret",
            "non_secret": "hello"
        },
        "worker_pool": {
            "max_workers": 4
        }
    }
    redacted = redact_config(cfg)
    assert redacted["auth"]["api_key"] == "[REDACTED]"
    assert redacted["auth"]["non_secret"] == "hello"
    assert redacted["worker_pool"]["max_workers"] == 4

def test_get_config_value(monkeypatch):
    """get_config_value resolves env-vars first, then config dicts, then defaults."""
    cfg = {"worker_pool": {"max_workers": 5}}

    # Resolves from dict
    assert get_config_value("max_workers", cfg) == 5

    # Resolves from env-var first (correct spelling)
    monkeypatch.setenv("MINICONCIERGE_MAX_WORKERS", "22")
    assert get_config_value("max_workers", cfg) == 22

    # Resolves to default
    assert get_config_value("nonexistent_key", cfg, default="xyz") == "xyz"
