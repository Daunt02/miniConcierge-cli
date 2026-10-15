"""Deterministic-governed build adapter (Expansion X06 / miniBuild).

Capabilities: `build.compile`, `build.inspect`.

This is the honest governed build vehicle for the MVP: it runs the REAL
`compile_tubz_artifact` (sealing actually happens — no receipts for builds
that never ran, the X05/Q5 verification-theater rule) and the REAL
`inspect_tubz_geometry` (read-only introspection).

Determinism honesty: the sealed artifact's `geometry_hash` is
content-based and deterministic (sorted file walk, sha256 of rel paths +
contents). The `.tubz` BYTES are NOT byte-reproducible (manifest
timestamp, zip entry mtimes) — byte-identical reproducibility is NOT
claimed. Receipts record content hashes; `verify_build_integrity`
recomputes the geometry hash from the source tree.

Out of scope by design: the build daemon (process/pid state, not a build
operation), `simulate-history` (miniSLM-dependent), and the aspirational
spec machinery (ALPOmega interpreter, HDC pipeline) — none of it is
claimed or receipted here.
"""

from __future__ import annotations

from typing import Any, Dict

from mini_concierge.adapter_base import AdapterBase, AdapterMetadata
from mini_concierge.cli.core import build_engine


def _compile_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "required": ["target", "source_dir", "version"],
        "properties": {
            "target": {"type": "string"},
            "source_dir": {"type": "string"},
            "version": {"type": "string"},
        },
    }


def _inspect_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "required": ["tubz_path"],
        "properties": {"tubz_path": {"type": "string"}},
    }


class BuildAdapter(AdapterBase):
    """AdapterBase wrapper around the real miniBuild engine functions."""

    _metadata = AdapterMetadata(
        adapter_id="build_adapter",
        version="0.1.0",
        provider="miniConcierge",
        capabilities=["build.compile", "build.inspect"],
        input_schemas={
            "build.compile": _compile_schema(),
            "build.inspect": _inspect_schema(),
        },
        output_schemas={
            "build.compile": {"type": "object"},
            "build.inspect": {"type": "object"},
        },
        effect_types=["PERSIST"],  # honest: build.compile writes an artifact file
        risk_classes=["filesystem-write"],
        required_permissions=[],
        supported_environments=["local"],
        simulation_support=False,
        verification_method="content-hash",
    )

    def execute(self, capability_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if capability_id == "build.compile":
            return self._compile(payload)
        if capability_id == "build.inspect":
            return self._inspect(payload)
        raise ValueError(f"BuildAdapter: unknown capability '{capability_id}'")

    def _compile(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        target = payload.get("target")
        source_dir = payload.get("source_dir")
        version = payload.get("version")
        if not target or not source_dir or not version:
            raise ValueError("build.compile requires target, source_dir, version")
        # The build really runs — receipts are earned, never manufactured.
        result = build_engine.compile_tubz_artifact(source_dir, version)
        manifest = result["manifest"]
        return {
            "ok": True,
            "target": target,
            "output_path": result["output_path"],
            "version": manifest.get("version"),
            "status": manifest.get("status"),
            "geometry_hash": manifest.get("geometry_hash"),
            "hypervector_hash": manifest.get("hypervector_hash"),
            "build_duration_sec": result.get("build_duration_sec"),
        }

    def _inspect(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        tubz_path = payload.get("tubz_path")
        if not tubz_path:
            raise ValueError("build.inspect requires tubz_path")
        inspection = build_engine.inspect_tubz_geometry(tubz_path)
        return {
            "ok": True,
            "tubz_path": tubz_path,
            "manifest": inspection.get("manifest", {}),
            "geometry": inspection.get("geometry", []),
        }
