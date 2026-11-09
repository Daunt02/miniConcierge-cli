from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

from .model import Symbol, SynthesisReport

class MiniConciergeSink(Protocol):
    def submit(self, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        ...

@dataclass(frozen=True)
class PipeReceipt:
    schema: str
    registry_hash: str
    symbol_count: int
    payload_hash: str
    disposition: str
    response: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "registry_hash": self.registry_hash,
            "symbol_count": self.symbol_count,
            "payload_hash": self.payload_hash,
            "disposition": self.disposition,
            "response": self.response,
        }

class MiniConciergePipe:
    """Transport boundary; it does not execute ALPOmega itself."""

    def __init__(self, sink: MiniConciergeSink) -> None:
        self.sink = sink

    @staticmethod
    def build_payload(symbols: Sequence[Symbol], report: SynthesisReport,
                      mission_id: str = "ALPOMEGA-SYNTHESIS-001") -> dict[str, Any]:
        if not report.complete:
            raise ValueError("Pipe gate rejected incomplete ALPOmega registry.")
        return {
            "schema": "miniConcierge.ALPOmega.Registry.v1",
            "mission_id": mission_id,
            "registry_hash": report.registry_hash,
            "symbol_count": len(symbols),
            "symbols": [symbol.to_dict() for symbol in symbols],
            "governance": {
                "mode": "READ_ONLY_REGISTRY_HANDOFF",
                "execution_authority": "miniConcierge",
                "requires_c0_c4": True,
            },
        }

    def submit(self, symbols: Sequence[Symbol], report: SynthesisReport,
               mission_id: str = "ALPOMEGA-SYNTHESIS-001") -> PipeReceipt:
        payload = self.build_payload(symbols, report, mission_id)
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        payload_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        response = dict(self.sink.submit(payload))
        return PipeReceipt(
            schema="miniConcierge.ALPOmega.PipeReceipt.v1",
            registry_hash=report.registry_hash,
            symbol_count=len(symbols),
            payload_hash=payload_hash,
            disposition=str(response.get("disposition", "SUBMITTED")),
            response=response,
        )
