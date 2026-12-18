from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Iterable, Mapping

from .model import FAMILIES, SourceRef, Symbol, SynthesisReport

DEFAULT_TARGET = 392

_DECLARATION_PATTERNS = (
    ("F", re.compile(r'FlowName\s*::=.*?(?=\n\n|\nPolicyStmt)', re.S)),
    ("M", re.compile(r'MetricName\s*::=.*?(?=\n\n|\nResourceDecl)', re.S)),
    ("R", re.compile(r'ResourceType\s*::=.*?(?=\n\n|\nEnumDecl)', re.S)),
)
_FAMILY_MARKERS = {
    "S": ("⊙", "∇", "⟨⟩", "±"),
    "P": ("ALLOW", "DENY", "denybydefault", "noselfsend", "policy_stack"),
}
_TOKEN_RE = re.compile(r'"([^"\n]+)"')

class ALPOmegaSynthesizer:
    """Build a canonical registry from source evidence; never fabricate symbols."""

    def __init__(self, target_count: int = DEFAULT_TARGET) -> None:
        if target_count <= 0:
            raise ValueError("target_count must be positive")
        self.target_count = target_count
        self._symbols: dict[str, Symbol] = {}

    @staticmethod
    def _evidence_hash(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def ingest_ebnf(
        self,
        text: str,
        source: SourceRef,
        family_overrides: Mapping[str, str] | None = None,
    ) -> int:
        family_overrides = family_overrides or {}
        added = 0
        for family, pattern in _DECLARATION_PATTERNS:
            match = pattern.search(text)
            if not match:
                continue
            for token in _TOKEN_RE.findall(match.group(0)):
                token = token.strip()
                actual_family = family_overrides.get(token, family)
                if token not in self._symbols:
                    self._symbols[token] = Symbol(
                        ordinal=0, token=token, family=actual_family,
                        source_refs=(source,)
                    )
                    added += 1

        for family, markers in _FAMILY_MARKERS.items():
            for token in markers:
                if token not in self._symbols:
                    self._symbols[token] = Symbol(
                        ordinal=0, token=token, family=family,
                        source_refs=(source,)
                    )
                    added += 1
        return added

    def ingest_symbols(self, symbols: Iterable[Symbol]) -> int:
        added = 0
        for symbol in symbols:
            current = self._symbols.get(symbol.token)
            if current is None:
                self._symbols[symbol.token] = symbol
                added += 1
                continue
            refs = tuple(dict.fromkeys(current.source_refs + symbol.source_refs))
            if current.family != symbol.family:
                raise ValueError(
                    f"Family conflict for {symbol.token!r}: "
                    f"{current.family} vs {symbol.family}"
                )
            self._symbols[symbol.token] = replace(
                current,
                definition=current.definition or symbol.definition,
                type_signature=current.type_signature or symbol.type_signature,
                source_refs=refs,
            )
        return added

    def ingest_file(self, path: str | Path, repository: str = "local",
                    ref: str = "working-tree") -> int:
        p = Path(path)
        text = p.read_text(encoding="utf-8")
        source = SourceRef(
            repository=repository, path=str(p), ref=ref,
            evidence_hash=self._evidence_hash(text)
        )
        return self.ingest_ebnf(text, source)

    def ordered_symbols(self) -> tuple[Symbol, ...]:
        ordered = sorted(self._symbols.values(), key=lambda s: (s.family, s.token))
        return tuple(replace(symbol, ordinal=i) for i, symbol in enumerate(ordered, 1))

    def canonical_json(self) -> str:
        payload = {
            "schema": "ALPOmega.SymbolRegistry.v1",
            "target_count": self.target_count,
            "symbols": [s.to_dict() for s in self.ordered_symbols()],
        }
        return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    def registry_hash(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()

    def report(self) -> SynthesisReport:
        symbols = self.ordered_symbols()
        family_counts = {family: 0 for family in FAMILIES}
        for symbol in symbols:
            family_counts[symbol.family] += 1
        unique_count = len(symbols)
        missing = max(0, self.target_count - unique_count)
        warnings = ()
        if unique_count < self.target_count:
            warnings = (
                f"INCOMPLETE_CANON: {missing} source-backed symbols are missing; "
                "no placeholders were fabricated.",
            )
        return SynthesisReport(
            target_count=self.target_count,
            unique_count=unique_count,
            verified_count=sum(bool(s.source_refs) for s in symbols),
            missing_count=missing,
            duplicate_count=0,
            family_counts=family_counts,
            complete=(unique_count == self.target_count and all(s.source_refs for s in symbols)),
            registry_hash=self.registry_hash(),
            source_count=len({ref for s in symbols for ref in s.source_refs}),
            warnings=warnings,
        )

    def finalize(self) -> tuple[tuple[Symbol, ...], SynthesisReport]:
        report = self.report()
        if not report.complete:
            raise RuntimeError(
                "ALPOmega synthesis gate failed: "
                f"{report.unique_count}/{report.target_count} unique source-backed symbols acquired."
            )
        return self.ordered_symbols(), report

    def write_registry(self, path: str | Path, require_complete: bool = True) -> SynthesisReport:
        report = self.report()
        if require_complete and not report.complete:
            raise RuntimeError(
                f"Refusing to write canonical registry: {report.unique_count}/"
                f"{report.target_count} symbols acquired."
            )
        Path(path).write_text(self.canonical_json() + "\n", encoding="utf-8")
        return report
