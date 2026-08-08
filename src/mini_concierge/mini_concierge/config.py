"""Global configuration loader.

Uses the standard library `tomllib` (Python 3.11+) and Pydantic for validation.
"""

from __future__ import annotations

import pathlib
import tomllib
from typing import Any, Dict

from pydantic import BaseModel, Field, ValidationError

# ----------------------------------------------------------------------
# Configuration model – extend as needed
# ----------------------------------------------------------------------
class GlobalConfig(BaseModel):
    """Typed schema for `miniconcierge.toml`."""

    # Core sections -------------------------------------------------------
    log_level: str = Field(
        default="INFO",
        description="Console log level – one of DEBUG, INFO, WARNING, ERROR, CRITICAL.",
    )
    ledger_path: pathlib.Path = Field(
        default=pathlib.Path("ledger.json"),
        description="Path to the WORM ledger file.",
    )
    # Example of a nested table – you can add more sections later
    governance: Dict[str, Any] = Field(
        default_factory=dict,
        description="Arbitrary key‑value store for FSIS / EDFT / FLRT policies.",
    )
    # Add any other global defaults you need:
    # e.g. `max_workers: int = 4`

    class Config:
        validate_assignment = True
        arbitrary_types_allowed = True


# ----------------------------------------------------------------------
# Loader helper
# ----------------------------------------------------------------------
def load_config(config_path: pathlib.Path) -> GlobalConfig:
    """
    Load a TOML file from *config_path* and return a validated ``GlobalConfig``.
    Raises ``ValidationError`` or ``FileNotFoundError`` for problems.
    """
    if not config_path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    with config_path.open("rb") as f:
        raw_data = tomllib.load(f)

    # Pydantic will coerce / validate everything
    config = GlobalConfig(**raw_data)
    return config
