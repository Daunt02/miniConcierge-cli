"""Structured logging configuration for miniConcierge CLI."""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mini_concierge.cli.core.sanitizer import sanitize_event

_AUDIT_DIR = Path(".system_generated/diagnostics")


def configure(level: str = "INFO", log_file: str | None = None) -> None:
    """Configure structlog (or stdlib JSON fallback) at the given log level.

    Tries to import structlog and configure it with a JSON renderer and
    timestamper. If structlog is not installed, falls back to stdlib logging
    with a minimal JSON formatter that emits ``{timestamp, level, module, msg}``.
    Sets the root logger to *level*.

    Args:
        level: Log level string — one of DEBUG, INFO, WARNING, ERROR, CRITICAL.
        log_file: Optional file path. When provided, structured JSON log lines
            are also written to this file in addition to stderr.
    """
    numeric_level = getattr(logging, level.upper(), logging.INFO)

    class _JsonFormatter(logging.Formatter):
        def format(self, record: logging.LogRecord) -> str:  # type: ignore[override]
            entry: dict[str, Any] = {
                "timestamp": datetime.fromtimestamp(
                    record.created, tz=timezone.utc
                ).isoformat(),
                "level": record.levelname,
                "module": record.name,
                "msg": record.getMessage(),
            }
            return json.dumps(sanitize_event(entry))

    try:
        import structlog  # type: ignore[import]

        structlog.configure(
            processors=[
                structlog.processors.add_log_level,
                lambda logger, method_name, event_dict: event_dict.update(logger=getattr(logger, "name", "root")) or event_dict,
                structlog.processors.TimeStamper(fmt="iso", utc=True),
                structlog.processors.StackInfoRenderer(),
                structlog.processors.format_exc_info,
                structlog.processors.JSONRenderer(),
            ],
            wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
            context_class=dict,
            logger_factory=structlog.PrintLoggerFactory(sys.stderr),
            cache_logger_on_first_use=True,
        )
    except ImportError:
        # Fallback: stdlib JSON formatter
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(_JsonFormatter())
        root = logging.getLogger()
        root.handlers.clear()
        root.addHandler(handler)

    logging.getLogger().setLevel(numeric_level)

    # Optionally mirror structured logs to a file
    if log_file:
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setFormatter(_JsonFormatter())
        fh.setLevel(numeric_level)
        logging.getLogger().addHandler(fh)


def get_logger(name: str) -> Any:
    """Return a structured logger for the given module name.

    Returns a structlog bound logger when structlog is available; otherwise
    returns a standard :class:`logging.Logger`.
    """
    try:
        import structlog  # type: ignore[import]

        return structlog.get_logger(name)
    except ImportError:
        return logging.getLogger(name)


def write_audit_entry(event: dict[str, Any]) -> None:
    """Append a JSON-line audit entry to the daily audit file.

    Creates ``_AUDIT_DIR`` if it does not exist, then appends one JSON line to
    ``audit-YYYY-MM-DD.jsonl`` with the current UTC timestamp merged into
    *event*.
    """
    _AUDIT_DIR.mkdir(parents=True, exist_ok=True)

    now = datetime.now(timezone.utc)
    date_str = now.strftime("%Y-%m-%d")
    audit_file = _AUDIT_DIR / f"audit-{date_str}.jsonl"

    merged: dict[str, Any] = sanitize_event({"timestamp": now.isoformat(), **event})
    with open(audit_file, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(merged) + "\n")
