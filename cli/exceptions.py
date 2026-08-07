"""miniConcierge domain exception hierarchy with CLI exit codes."""
from __future__ import annotations


class MiniConciergeError(Exception):
    """Base exception for all miniConcierge errors. Exit code 5."""
    exit_code: int = 5

    def __init__(self, message: str, exit_code: int | None = None) -> None:
        super().__init__(message)
        if exit_code is not None:
            self.exit_code = exit_code


class ConfigError(MiniConciergeError):
    """Configuration error. Exit code 1."""
    exit_code = 1


class LedgerError(MiniConciergeError):
    """Ledger error. Exit code 2."""
    exit_code = 2


class SandboxError(MiniConciergeError):
    """HVM Sandbox error. Exit code 3."""
    exit_code = 3


class VerificationError(MiniConciergeError):
    """ΩΣ-CIV Verification error. Exit code 4."""
    exit_code = 4


class DiagnosticError(MiniConciergeError):
    """Matrix diagnostic error. Exit code 5."""
    exit_code = 5


class IntegrityError(MiniConciergeError):
    """WORM integrity / signature error. Exit code 3."""
    exit_code = 3
