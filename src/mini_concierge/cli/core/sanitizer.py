"""Output sanitization helpers for logs, ledgers, and terminal rendering."""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

_ANSI_RE = re.compile(r"[\x1b\u001b]\[[0-?]*[ -/]*[@-~]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"), "sk-***"),
    (re.compile(r"\b[A-Za-z0-9_]*API[_-]?KEY[A-Za-z0-9_]*\s*=\s*[^ \t\r\n]+", re.IGNORECASE), "API_KEY=***"),
    (re.compile(r"\b[A-Za-z0-9_]*TOKEN[A-Za-z0-9_]*\s*=\s*[^ \t\r\n]+", re.IGNORECASE), "TOKEN=***"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.DOTALL), "[REDACTED_PRIVATE_KEY]"),
    # HTTP Authorization Bearer tokens
    (re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), "Bearer ***"),
    # AWS access key IDs (20-char, starts with AKIA/ABIA/ACCA/ASIA)
    (re.compile(r"\b(AKIA|ABIA|ACCA|ASIA)[A-Z0-9]{16}\b"), "[REDACTED_AWS_KEY]"),
    # GCP OAuth2 access tokens
    (re.compile(r"\bya29\.[A-Za-z0-9\-_]{20,}\b"), "[REDACTED_GCP_TOKEN]"),
    # Email addresses
    (re.compile(r"\b[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+\b"), "[REDACTED_EMAIL]"),
    # Phone numbers
    (re.compile(r"\b\+?[1-9]\d{1,3}[-.\s]?\(?\d{1,3}\)?[-.\s]?\d{3,4}[-.\s]?\d{3,4}\b"), "[REDACTED_PHONE]"),
    # Azure Account Keys in connection strings
    (re.compile(r"\bAccountKey=[A-Za-z0-9+/=]{40,}\b"), "AccountKey=***"),
    # Generic PEM blocks
    (re.compile(r"-----BEGIN [A-Z0-9 ]+-----.*?-----END [A-Z0-9 ]+-----", re.DOTALL), "[REDACTED_PEM]"),
)


_OSC_RE = re.compile(r"\x1b\][^\x07]*(?:\x07|\x1b\\)")


def sanitize_text(value: str) -> str:
    """Remove terminal controls, stray OS sequences, and redact secret-shaped strings."""
    sanitized = _OSC_RE.sub("", value)
    sanitized = _ANSI_RE.sub("", sanitized)
    sanitized = _CONTROL_RE.sub("", sanitized)

    for pattern, replacement in _SECRET_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)

    return sanitized


def sanitize_event(value: Any) -> Any:
    """Recursively sanitize JSON-like event data without changing its shape."""
    if isinstance(value, str):
        return sanitize_text(value)

    if isinstance(value, Mapping):
        return {
            sanitize_text(str(key)): sanitize_event(item)
            for key, item in value.items()
        }

    if isinstance(value, tuple):
        return tuple(sanitize_event(item) for item in value)

    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        return [sanitize_event(item) for item in value]

    return value
