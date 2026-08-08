"""Typed data structures for the three governance protocols.

* **FSIS** – File‑System Integrity Service.
* **EDFT** – Execution Determinism & Forensic Tracing.
* **FLRT** – Federal Ledger Reporting Template.

These are simple ``pydantic`` models that can be stored in the global config
or passed to the ledger service.
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, validator


class FSISConfig(BaseModel):
    """Configuration for the File‑System Integrity Service."""

    enabled: bool = Field(default=True, description="Whether FSIS checks are active.")
    root_path: str = Field(
        default=".", description="Root directory that FSIS monitors."
    )
    hash_algorithm: str = Field(default="blake3", description="Hash algorithm to use.")


class EDFTConfig(BaseModel):
    """Execution Determinism & Forensic Tracing configuration."""

    enabled: bool = Field(default=True)
    trace_level: int = Field(
        default=1,
        ge=0,
        le=3,
        description="0=off, 1=basic, 2=verbose, 3=full forensic.",
    )
    max_trace_size_mb: int = Field(
        default=100, description="Maximum size of a trace file before rotation."
    )
    retention_days: int = Field(default=30)


class FLRTConfig(BaseModel):
    """Federal Ledger Reporting Template configuration."""

    report_path: str = Field(default="reports/flrt_report.json")
    frequency: str = Field(
        default="daily", description="Reporting frequency (daily, weekly, monthly)."
    )
    include_sensitive: bool = Field(
        default=False, description="Whether to include privileged data."
    )
    # Example validator for frequency
    @validator("frequency")
    def _validate_frequency(cls, v: str) -> str:
        allowed = {"daily", "weekly", "monthly"}
        if v not in allowed:
            raise ValueError(f"frequency must be one of {allowed}")
        return v
