"""Top-level shim to expose the Typer app for tests and CLI wrappers.

This re-exports `app` from the package implementation so tests that
`from mini_concierge_cli import app` succeed without requiring an
editable install.
"""
from mini_concierge_app.scripts.mini_concierge_cli import app  # type: ignore

__all__ = ["app"]
