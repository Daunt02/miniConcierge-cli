"""Unit tests for output sanitization controls."""
from __future__ import annotations

import json
import logging

import mini_concierge.cli.logging_cfg as logging_cfg
from mini_concierge.cli.core.sanitizer import sanitize_event, sanitize_text


def test_sanitize_text_strips_ansi_and_control_sequences():
    payload = "\x1b[31mERROR\x1b[0m\x00 hidden\x1b]0;spoofed-title\x07"

    assert sanitize_text(payload) == "ERROR hidden"


def test_sanitize_text_redacts_common_secret_shapes():
    payload = "token=abc123 API_KEY=live-secret sk-abcdefghijklmnopqrstuvwxyz"

    sanitized = sanitize_text(payload)

    assert "abc123" not in sanitized
    assert "live-secret" not in sanitized
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in sanitized
    assert "TOKEN=***" in sanitized
    assert "API_KEY=***" in sanitized
    assert "sk-***" in sanitized

    # PII and custom secrets
    pii_payload = (
        "Contact info: test.user@example.com and +1-555-123-4567. "
        "Azure key: AccountKey=abcdefghijklmnopqrstuvwxyz0123456789ABCDEF/+=. "
        "Certificate block:\n"
        "-----BEGIN CERTIFICATE-----\n"
        "MIIDdTCCAl2gAwIBAgILBAAAAAAB\n"
        "-----END CERTIFICATE-----"
    )
    pii_sanitized = sanitize_text(pii_payload)
    assert "test.user@example.com" not in pii_sanitized
    assert "+1-555-123-4567" not in pii_sanitized
    assert "AccountKey=" not in pii_sanitized or "AccountKey=***" in pii_sanitized
    assert "MIIDdTCCAl2gAwIBAgILBAAAAAAB" not in pii_sanitized
    assert "[REDACTED_EMAIL]" in pii_sanitized
    assert "[REDACTED_PHONE]" in pii_sanitized
    assert "AccountKey=***" in pii_sanitized
    assert "[REDACTED_PEM]" in pii_sanitized


def test_sanitize_event_recurses_through_json_like_payloads():
    event = {
        "message": "\x1b[2Jclear screen",
        "nested": [{"token": "TOKEN=super-secret"}],
    }

    assert sanitize_event(event) == {
        "message": "clear screen",
        "nested": [{"token": "TOKEN=***"}],
    }


def test_write_audit_entry_persists_sanitized_jsonl(tmp_path, monkeypatch):
    audit_dir = tmp_path / "diagnostics"
    monkeypatch.setattr(logging_cfg, "_AUDIT_DIR", audit_dir)

    logging_cfg.write_audit_entry(
        {
            "event": "tool_output",
            "stdout": "\x1b[31mboom\x1b[0m TOKEN=secret-value",
        }
    )

    files = list(audit_dir.glob("audit-*.jsonl"))
    assert len(files) == 1
    entry = json.loads(files[0].read_text(encoding="utf-8"))

    assert entry["stdout"] == "boom TOKEN=***"


def test_stdlib_json_logger_sanitizes_message(monkeypatch, capsys):
    monkeypatch.setitem(__import__("sys").modules, "structlog", None)
    logging_cfg.configure(level="INFO")

    logger = logging.getLogger("sanitize-test")
    logger.info("bad \x1b[31mred\x1b[0m TOKEN=secret-value")

    captured = capsys.readouterr()
    entry = json.loads(captured.err)
    assert entry["msg"] == "bad red TOKEN=***"
