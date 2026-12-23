from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any

FAMILIES = ("S", "O", "D", "P", "F", "M", "R", "L")

@dataclass(frozen=True)
class SourceRef:
    repository: str
    path: str
    ref: str
    evidence_hash: str
    locator: str = ""

@dataclass(frozen=True)
class Symbol:
    ordinal: int
    token: str
    family: str
    definition: str = ""
    type_signature: str = ""
    source_refs: tuple[SourceRef, ...] = ()

    def __post_init__(self) -> None:
        if self.family not in FAMILIES:
            raise ValueError(f"Unknown ALPOmega family: {self.family}")
        if self.ordinal < 1:
            raise ValueError("Symbol ordinal must be positive")
        if not self.token.strip():
            raise ValueError("Symbol token cannot be empty")

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["source_refs"] = [asdict(ref) for ref in self.source_refs]
        return data

@dataclass(frozen=True)
class SynthesisReport:
    target_count: int
    unique_count: int
    verified_count: int
    missing_count: int
    duplicate_count: int
    family_counts: dict[str, int]
    complete: bool
    registry_hash: str
    source_count: int
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
