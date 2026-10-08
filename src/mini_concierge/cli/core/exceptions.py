"""
exceptions.py — Custom exception hierarchy for miniConcierge CLI.

All exceptions carry an exit_code attribute for consistent CLI error handling.
"""
from typing import Optional


class MiniConciergeError(Exception):
    """Base exception for all miniConcierge errors."""
    exit_code: int = 1

    def __init__(self, message: str = "", exit_code: Optional[int] = None):
        super().__init__(message)
        if exit_code is not None:
            self.exit_code = exit_code


class ConfigError(MiniConciergeError):
    """Raised when configuration is invalid or missing."""
    exit_code = 2


class LedgerError(MiniConciergeError):
    """Raised when ledger operations fail."""
    exit_code = 3


class SandboxError(MiniConciergeError):
    """Raised when HVM sandbox execution fails."""
    exit_code = 4


class VerificationError(MiniConciergeError):
    """Raised when CIV / deontic verification fails."""
    exit_code = 5


class DiagnosticError(MiniConciergeError):
    """Raised when matrix diagnostics cannot complete."""
    exit_code = 6


class IntegrityError(MiniConciergeError):
    """Raised when WORM seal or geometry hash integrity check fails."""
    exit_code = 7
