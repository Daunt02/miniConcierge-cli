"""Top-level shim to expose the Typer app for tests and CLI wrappers.

This re-exports `app` from the package implementation so tests that
`from mini_concierge_cli import app` succeed without requiring an
editable install.
"""
from mini_concierge.cli_main import app

__all__ = ["app"]
