"""Top‑level package for miniConcierge.

Exports the package version and makes the package importable when installed
in editable mode (e.g. `pip install -e .`).
"""

from importlib.metadata import version, PackageNotFoundError

try:
    __version__: str = version("mini_concierge")
except PackageNotFoundError:  # pragma: no cover
    __version__ = "0.0.0"
