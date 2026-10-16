"""Governed forge adapter (Expansion X07 / miniForge).

`MiniForgeAdapter` is the AdapterBase bridge to the REAL miniForge engine
(`mini_concierge.forge`): forging really happens — a real forge
materializer produces real artifact bytes, verification really runs.
No receipts for artifacts that were never forged (the X05/Q5
verification-theater rule).

The forge engine is ASYNC; the MVP invoke seam is synchronous. The bridge
runs each forge coroutine to completion with `asyncio.run()` in a fresh
event loop. Consequence, recorded not hidden: the governed forge path
must be called from synchronous code (true of the MVP invoke seam and
its tests). Calling from inside a running event loop raises RuntimeError.

Determinism discipline: only forge adapters whose capability declares
`determinism="deterministic"` are admitted. A nondeterministic adapter
is refused fail-closed AT THE ADAPTER — the governed path never promises
reproducibility it cannot keep.

Effect honesty: `forge.forge` produces artifact BYTES in memory. Nothing
is written to disk by this adapter — effect_types=["NONE"]. Persisting
forged artifacts is a caller decision, ledgered as its own effect.

Note on names: the forge package's own ABC is `ForgeAdapter`
(`forge.adapter_contract`); this MVP bridge is `MiniForgeAdapter` to
keep the two namespaces unambiguous.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from mini_concierge.adapter_base import AdapterBase, AdapterMetadata

if TYPE_CHECKING:
    from mini_concierge.forge.adapter_contract import ForgeAdapter
    from mini_concierge.forge.types import ArtifactSpec


class ForgeCapabilityRegistryUnavailable(Exception):
    """K5 fail-closed: the hardened forge contract is present but no REAL
    capability registry is honestly available from `create_default_forge()`.

    A fabricated registry would make the fail-closed admission gates
    decorative — the refusal is the correct outcome. Never caught and
    replaced with a hand-built context."""


def _forge_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "required": ["artifact_id", "forge_adapter_id", "type", "format", "version",
                     "mission_id", "node_id"],
        "properties": {
            "artifact_id": {"type": "string"},
            "forge_adapter_id": {"type": "string"},
            "type": {"type": "string"},
            "format": {"type": "string"},
            "version": {"type": "string"},
            "source": {"type": "object"},
            "config": {"type": "object"},
            # X12 mission linkage: the governed forge path requires both.
            # mission_id: the authorizing mission (MVP: queue entry
            # mission_id, or the operator's current mission).
            # node_id: caller-supplied; recommended convention is the
            # executing queue slice_id (documented, not defaulted).
            "mission_id": {"type": "string"},
            "node_id": {"type": "string"},
        },
    }


def _verify_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "required": ["artifact_id", "forge_adapter_id", "type", "format", "version",
                     "artifact_bytes", "mission_id", "node_id"],
        "properties": {
            "artifact_id": {"type": "string"},
            "forge_adapter_id": {"type": "string"},
            "type": {"type": "string"},
            "format": {"type": "string"},
            "version": {"type": "string"},
            "source": {"type": "object"},
            "config": {"type": "object"},
            "artifact_bytes": {},
            "expected_output_hash": {"type": "string"},
            # X12 mission linkage (same semantics as forge.forge above).
            "mission_id": {"type": "string"},
            "node_id": {"type": "string"},
        },
    }


def _build_spec(payload: dict[str, Any]) -> ArtifactSpec:
    """Build a forge ArtifactSpec from an MVP payload (no forging here).

    X12 mission linkage: `mission_id` / `node_id` are read from the payload
    and bound onto the spec. They are bound via `object.__setattr__`
    (not constructor kwargs): the pre-hardening ArtifactSpec is
    `@dataclass(frozen=True)` and declares no such fields, while the
    hardened ArtifactSpec declares them as `Optional[str]` fields —
    attribute binding works against both generations, and the hardened
    engine reads them via plain attribute access before failing closed
    with ENVELOPE_INCOMPLETE when absent. Presence is validated
    fail-fast at the MVP seam (`execute_forge_operation`), so the
    governed path never forwards an unlinked spec — binding here only
    carries values the seam already required.
    """
    from mini_concierge.forge.types import ArtifactSource, ArtifactSpec, ArtifactTarget

    source_cfg = payload.get("source") or {}
    if not isinstance(source_cfg, dict):
        raise ValueError("forge payload 'source' must be an object")
    source = ArtifactSource(
        kind=source_cfg.get("kind", "inline"),
        uri=source_cfg.get("uri"),
        artifactId=source_cfg.get("artifactId"),
        inlineData=source_cfg.get("inlineData"),
    )
    config = payload.get("config") or {}
    if not isinstance(config, dict):
        raise ValueError("forge payload 'config' must be an object")
    spec = ArtifactSpec(
        id=payload["artifact_id"],
        type=payload["type"],
        category=payload.get("category", "data"),
        format=payload["format"],
        version=payload["version"],
        source=source,
        target=ArtifactTarget(format=payload["format"]),
        dependencies=[],
        config=config,
        metadata={},
        createdAt=0,
    )
    # Mission linkage binding (X12). object.__setattr__ is the
    # frozen-dataclass-safe binding; see docstring for the rationale.
    object.__setattr__(spec, "mission_id", payload.get("mission_id"))
    object.__setattr__(spec, "node_id", payload.get("node_id"))
    return spec


def _resolve_forge_adapter(forge_adapter_id: str, factory: dict[str, Any]) -> ForgeAdapter:
    """Resolve a real forge adapter by id, enforcing determinism.

    `factory` is the `create_default_forge()` mapping (callers hold it so
    the registry can be reused for the execution context without
    reconstructing the factory twice per call).
    """
    registry = factory["adapters"]
    adapter = registry.get(forge_adapter_id)
    if adapter is None:
        raise ValueError(f"MiniForgeAdapter: unknown forge adapter {forge_adapter_id!r}")
    if adapter.capability.determinism != "deterministic":
        raise ValueError(
            f"MiniForgeAdapter: forge adapter {forge_adapter_id!r} declares "
            f"determinism={adapter.capability.determinism!r} — refused (governed "
            "forge path admits deterministic adapters only)"
        )
    return adapter  # type: ignore[no-any-return]  # registry is untyped (pre-existing); value is a ForgeAdapter per contract


def _execution_ctx(adapter: ForgeAdapter, factory: dict[str, Any]) -> dict[str, Any]:
    """Build the adapter execution context (X13 / P3 choke point).

    Hardened contract: the single choke point is
    `build_execution_context(adapter, capability_registry)` fed by the
    REAL frozen CapabilityRegistry from `create_default_forge()`. The
    admission path consults the registry read-only ("P3 never mutates
    lifecycle semantics").

    K1 (his ruling 2026-10-16): the MVP forge path fails closed on
    main's P0/P2 capability demotion decisions. Accepted behavior —
    a demoted adapter blocks here with SIMULATION_TOKEN_BLOCKED,
    which is the honest outcome, not a bug to work around.

    K5: never fabricate a registry. If the hardened contract is present
    but the real registry is honestly unavailable, fail closed.

    Pre-hardening engine: no choke point exists in this generation —
    `build_execution_context` is absent and `create_default_forge()`
    returns no `capability_states`. The hand-built ctx below is the
    engine's native expectation there, not a bypass of a contract that
    isn't present. (Cross-generation compat: stack-level tests run
    against the pre-hardening engine; the integration candidate runs
    the hardened one.)
    """
    from mini_concierge.forge import adapter_contract

    build_execution_context = getattr(adapter_contract, "build_execution_context", None)
    if build_execution_context is None:
        # Pre-hardening generation: no choke point exists.
        ctx: dict[str, Any] = {
            "adapterId": adapter.id,
            "version": adapter.version,
            "schemaHash": adapter.schema_hash,
            "executionMode": "portable",
            "dryRun": False,
            "permissions": [],
        }
        return ctx
    capability_states = factory.get("capability_states")
    if capability_states is None:
        raise ForgeCapabilityRegistryUnavailable(
            "MiniForgeAdapter: hardened forge contract is present but "
            "create_default_forge() provided no real capability registry — "
            "refusing to fabricate one (K5); failing closed"
        )
    # P3 choke point. permissions=[] preserves the MVP's declared posture
    # (required_permissions=[]; effect_types=["NONE"]); simulation stays
    # False (simulation_support=False) so a demoted adapter fails closed.
    choke_ctx: dict[str, Any] = build_execution_context(
        adapter, capability_states, permissions=[]
    )
    return choke_ctx


class MiniForgeAdapter(AdapterBase):
    """AdapterBase wrapper around the real miniForge engine."""

    _metadata = AdapterMetadata(
        adapter_id="forge_adapter",
        version="0.1.0",
        provider="miniConcierge",
        capabilities=["forge.forge", "forge.verify"],
        input_schemas={
            "forge.forge": _forge_schema(),
            "forge.verify": _verify_schema(),
        },
        output_schemas={
            "forge.forge": {"type": "object"},
            "forge.verify": {"type": "object"},
        },
        effect_types=["NONE"],  # honest: bytes are produced in memory; nothing persisted
        risk_classes=[],
        required_permissions=[],
        supported_environments=["local"],
        simulation_support=False,
        verification_method="content-hash",
    )

    def execute(self, capability_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        if capability_id == "forge.forge":
            return self._forge(payload)
        if capability_id == "forge.verify":
            return self._verify(payload)
        raise ValueError(f"MiniForgeAdapter: unknown capability '{capability_id}'")

    def _forge(self, payload: dict[str, Any]) -> dict[str, Any]:
        spec = _build_spec(payload)
        from mini_concierge.forge import create_default_forge

        factory = create_default_forge()  # type: ignore[no-untyped-call]  # pre-existing untyped factory, out of scope
        adapter = _resolve_forge_adapter(payload["forge_adapter_id"], factory)
        valid = asyncio.run(adapter.validate(spec))
        if not valid["valid"]:
            raise ValueError(f"forge validation failed: {valid['errors']}")
        ctx = _execution_ctx(adapter, factory)
        result = asyncio.run(adapter.execute(spec, ctx))
        manifest = asdict(result["manifest"])
        verification = asdict(result["verification"])
        return {
            "artifact_id": spec.id,
            "forge_adapter_id": adapter.id,
            "adapter_version": adapter.version,
            "schema_hash": adapter.schema_hash,
            "bytes": result["bytes"],
            "manifest": manifest,
            "verification": verification,
            "output_hash": manifest["outputHash"],
            "input_hash": manifest["inputHash"],
            "config_hash": manifest["configHash"],
        }

    def _verify(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Re-verify previously forged bytes (read-only observation).

        Does NOT re-forge: the bytes are supplied, `verify()` re-runs the
        forge adapter's checks against them and recomputes the output hash.
        """
        spec = _build_spec(payload)
        from mini_concierge.forge import create_default_forge

        adapter = _resolve_forge_adapter(
            payload["forge_adapter_id"],
            create_default_forge(),  # type: ignore[no-untyped-call]  # pre-existing untyped factory, out of scope
        )
        data = payload.get("artifact_bytes")
        if not isinstance(data, (bytes, bytearray)):
            raise ValueError("forge.verify payload 'artifact_bytes' must be bytes")
        data = bytes(data)
        verification = asyncio.run(adapter.verify(spec, data))
        from mini_concierge.forge.hash_utils import content_hash

        output_hash = content_hash(data)
        expected = payload.get("expected_output_hash")
        return {
            "artifact_id": spec.id,
            "forge_adapter_id": adapter.id,
            "output_hash": output_hash,
            "expected_output_hash": expected,
            "match": (expected is None) or (expected == output_hash),
            "verification": asdict(verification),
            "verification_status": verification.status,
        }
