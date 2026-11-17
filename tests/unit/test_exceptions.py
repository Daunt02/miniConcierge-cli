"""
tests/unit/test_exceptions.py — Unit tests for cli.exceptions

Covers: domain exceptions hierarchy and exit codes
"""
from __future__ import annotations

from mini_concierge.cli.exceptions import (
    ConfigError,
    DiagnosticError,
    IntegrityError,
    LedgerError,
    MiniConciergeError,
    SandboxError,
    VerificationError,
)


def test_exceptions_exit_codes():
    """Verify that domain exceptions yield the correct exit code mapping."""
    assert MiniConciergeError("err").exit_code == 5
    assert ConfigError("err").exit_code == 1
    assert LedgerError("err").exit_code == 2
    assert SandboxError("err").exit_code == 3
    assert VerificationError("err").exit_code == 4
    assert DiagnosticError("err").exit_code == 5
    assert IntegrityError("err").exit_code == 3

def test_exception_exit_code_override():
    """Verify exceptions support custom exit code override."""
    ex = MiniConciergeError("custom exit", exit_code=99)
    assert ex.exit_code == 99
