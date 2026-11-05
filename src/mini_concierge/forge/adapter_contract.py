"""Universal Forge Adapter Contract — FORGE-02 (extended by P3: Artifact Contract)."""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import asdict
from typing import Any

from .hash_utils import canonical_hash, content_hash, stable_stringify
from .types import (
    ARTIFACT_ENVELOPE_CONTRACT_VERSION,
    ENVELOPE_EXTENSION_FIELDS,
    ENVELOPE_REQUIRED_FIELDS,
    AdapterCapability,
    ArtifactEnvelope,
    ArtifactManifest,
    ArtifactReceipt,
    ArtifactSpec,
    ArtifactVerification,
    CapabilityState,
    ForgeError,
    VerificationCheck,
)

AdapterContext = dict[str, Any]

# Known P0/P2 capability states (imported read-only; P3 never mutates
# lifecycle semantics — it only consults them).
_KNOWN_CAPABILITY_STATES = frozenset(s.value for s in CapabilityState)

# P3 — the state that must never enter the production pathway.
_SIMULATION_TOKEN = CapabilityState.SIMULATION_TOKEN.value


def build_execution_context(adapter, capability_registry, *,
                            simulation: bool = False,
                            execution_mode: str = "portable",
                            dry_run: bool = False,
                            permissions: list[str] | None = None) -> AdapterContext:
    """Single choke point for building an adapter execution context (P3).

    Every caller of ForgeAdapter.execute() must build its context here so
    the contract admission check always sees a capability registry and an
    explicit simulation flag. Hand-built context dicts are a bypass vector
    and must not be used.
    """
    return {
        "adapterId": adapter.id,
        "version": adapter.version,
        "schemaHash": adapter.schema_hash,
        "executionMode": execution_mode,
        "dryRun": dry_run,
        "permissions": list(permissions) if permissions is not None else ["read", "write"],
        # P3 contract fields:
        "capabilityRegistry": capability_registry,  # P0/P2 CapabilityRegistry (read-only)
        "simulation": bool(simulation),             # explicit simulation context
    }


def _is_hex64(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(
        c in "0123456789abcdef" for c in value.lower())


def validate_envelope(envelope: Any) -> dict[str, Any]:
    """Machine validator for the canonical artifact envelope (P3 choke point).

    Fail-closed: any missing or malformed field → {"valid": False, errors}.
    Returns {"valid": True, "errors": []} only for a complete envelope.
    """
    errors: list[str] = []
    if not isinstance(envelope, ArtifactEnvelope):
        return {"valid": False,
                "errors": [f"envelope must be ArtifactEnvelope, got {type(envelope).__name__}"]}
    data = asdict(envelope)
    for field_name in ENVELOPE_REQUIRED_FIELDS + ENVELOPE_EXTENSION_FIELDS:
        if field_name not in data:
            errors.append(f"missing envelope field: {field_name}")
    for field_name in ("artifact_id", "mission_id", "node_id", "adapter_id",
                       "adapter_version", "capability_state"):
        value = data.get(field_name)
        if not isinstance(value, str) or not value:
            errors.append(f"envelope.{field_name} must be a non-empty string")
    input_hashes = data.get("input_hashes")
    if not isinstance(input_hashes, dict):
        errors.append("envelope.input_hashes must be an object")
    else:
        for key in ("source", "config", "dependencies"):
            if key not in input_hashes:
                errors.append(f"envelope.input_hashes missing key: {key}")
            elif not _is_hex64(input_hashes[key]):
                errors.append(f"envelope.input_hashes[{key}] must be sha256 hex")
    if not _is_hex64(data.get("output_hash")):
        errors.append("envelope.output_hash must be sha256 hex")
    schema = data.get("schema")
    if not isinstance(schema, dict):
        errors.append("envelope.schema must be an object")
    else:
        for key in ("contract", "contract_version", "adapter_schema_hash"):
            if not schema.get(key):
                errors.append(f"envelope.schema missing key: {key}")
        if schema.get("contract_version") != ARTIFACT_ENVELOPE_CONTRACT_VERSION:
            errors.append(
                f"envelope.schema.contract_version must be "
                f"{ARTIFACT_ENVELOPE_CONTRACT_VERSION!r}, got {schema.get('contract_version')!r}")
    provenance = data.get("provenance")
    if not isinstance(provenance, dict) or not provenance:
        errors.append("envelope.provenance must be a non-empty object")
    else:
        for key in ("sourceHash", "buildPlanId", "parentArtifacts", "toolVersions",
                    "mission_id", "node_id", "capability_state"):
            if key not in provenance:
                errors.append(f"envelope.provenance missing key: {key}")
    timestamp = data.get("timestamp")
    if not isinstance(timestamp, int) or isinstance(timestamp, bool) or timestamp <= 0:
        errors.append("envelope.timestamp must be a positive integer (ms)")
    receipt_ref = data.get("verification_receipt")
    if not isinstance(receipt_ref, dict):
        errors.append("envelope.verification_receipt must be an object")
    else:
        if not receipt_ref.get("receipt_id"):
            errors.append("envelope.verification_receipt missing key: receipt_id")
        if not _is_hex64(receipt_ref.get("receipt_hash")):
            errors.append("envelope.verification_receipt.receipt_hash must be sha256 hex")
        if receipt_ref.get("verification_status") not in ("passed", "failed", "skipped"):
            errors.append("envelope.verification_receipt.verification_status must be "
                          "passed|failed|skipped")
    if data.get("capability_state") not in _KNOWN_CAPABILITY_STATES:
        errors.append(f"envelope.capability_state {data.get('capability_state')!r} "
                      f"is not a known CapabilityState")
    if not isinstance(data.get("production_pathway"), bool):
        errors.append("envelope.production_pathway must be a boolean")
    return {"valid": len(errors) == 0, "errors": errors}


def validate_envelope_linkage(envelope: ArtifactEnvelope,
                              receipt: ArtifactReceipt,
                              verification: ArtifactVerification) -> dict[str, Any]:
    """Validate verification ↔ receipt ↔ artifact linkage in both directions.

    - envelope → receipt: envelope.verification_receipt.receipt_id == receipt.receiptId
    - receipt → artifact: receipt.artifactId == envelope.artifact_id
    - verification → artifact: verification.artifactId == envelope.artifact_id
      and verification.outputHash == envelope.output_hash == receipt.outputHash
    - mission/node linkage consistent across envelope and receipt.
    """
    errors: list[str] = []
    if envelope.artifact_id != receipt.artifactId:
        errors.append(f"receipt.artifactId {receipt.artifactId!r} != envelope.artifact_id "
                      f"{envelope.artifact_id!r}")
    if envelope.artifact_id != verification.artifactId:
        errors.append(f"verification.artifactId {verification.artifactId!r} != "
                      f"envelope.artifact_id {envelope.artifact_id!r}")
    if envelope.output_hash != receipt.outputHash:
        errors.append("receipt.outputHash != envelope.output_hash")
    if envelope.output_hash != verification.outputHash:
        errors.append("verification.outputHash != envelope.output_hash")
    if envelope.verification_receipt.get("receipt_id") != receipt.receiptId:
        errors.append(f"envelope.verification_receipt.receipt_id "
                      f"{envelope.verification_receipt.get('receipt_id')!r} != "
                      f"receipt.receiptId {receipt.receiptId!r}")
    if envelope.mission_id != receipt.mission_id:
        errors.append(f"receipt.mission_id {receipt.mission_id!r} != envelope.mission_id "
                      f"{envelope.mission_id!r}")
    if envelope.node_id != receipt.node_id:
        errors.append(f"receipt.node_id {receipt.node_id!r} != envelope.node_id "
                      f"{envelope.node_id!r}")
    return {"valid": len(errors) == 0, "errors": errors}


def envelope_identity_hash(envelope: ArtifactEnvelope) -> str:
    """Canonical identity hash of an envelope.

    Determinism rule (P3 §5.6): the timestamp is recorded but NEVER hashed
    into artifact identity, so two executions of the same spec produce the
    same identity hash regardless of wall-clock skew.
    """
    data = asdict(envelope)
    data.pop("timestamp", None)
    return canonical_hash(data)


def receipt_identity_hash(receipt: ArtifactReceipt) -> str:
    """Canonical identity hash of a receipt.

    Same determinism rule: the receipt's wall-clock timestamp and its
    signature are recorded but NEVER hashed into identity. Two executions
    of the same spec must produce the same receipt identity hash even when
    their timestamps differ (this keeps the pre-existing createdAt
    ms-boundary flake out of the envelope, per P3 §5.6).
    """
    data = asdict(receipt)
    data.pop("signature", None)
    data.pop("timestamp", None)
    return canonical_hash(data)


def describe_adapter(adapter: ForgeAdapter) -> dict[str, Any]:
    """Describe stage of the contract: machine-readable adapter description."""
    cap = adapter.capability
    return {
        "adapter_id": adapter.id,
        "version": adapter.version,
        "schema_hash": adapter.schema_hash,
        "contract": "forge-adapter-contract",
        "contract_version": ARTIFACT_ENVELOPE_CONTRACT_VERSION,
        "stages": ["describe", "execute", "verify"],
        "input_artifacts": list(cap.inputArtifacts),
        "output_artifacts": list(cap.outputArtifacts),
        "supported_formats": list(cap.supportedFormats),
        "execution_modes": list(cap.executionModes),
        "determinism": cap.determinism,
    }


def check_contract_conformance(adapter: ForgeAdapter) -> dict[str, Any]:
    """Machine-checkable Describe/Execute/Verify conformance (P3).

    Structural check: the adapter exposes every contract member with the
    right callability, and materialize() is concretely implemented (not the
    abstract placeholder). Behavioral conformance (envelope production) is
    proven by the execute() tests, not by this function.
    """
    errors: list[str] = []
    describe_members = ("capability", "discover", "validate", "plan", "can_handle")
    execute_members = ("execute", "materialize", "prepare", "dry_run", "rollback")
    verify_members = ("verify", "run_verification_checks", "receipt")
    for name in describe_members:
        if not hasattr(adapter, name):
            errors.append(f"missing Describe member: {name}")
    for name in execute_members + verify_members:
        if not callable(getattr(adapter, name, None)):
            errors.append(f"missing or non-callable member: {name}")
    materialize = getattr(type(adapter), "materialize", None)
    if getattr(materialize, "__isabstractmethod__", False):
        errors.append("materialize() is still abstract: adapter does not implement Execute")
    return {"valid": len(errors) == 0, "errors": errors,
            "contract": describe_adapter(adapter)}

class ForgeAdapter(ABC):
    capability: AdapterCapability

    @property
    def id(self): return self.capability.adapterId
    @property
    def version(self): return self.capability.version
    @property
    def schema_hash(self): return self.capability.schemaHash

    async def discover(self): return {"available": True}
    async def validate(self, spec: ArtifactSpec):
        errors=[]
        if spec.type not in self.capability.inputArtifacts:
            errors.append(f"Adapter {self.id} does not support {spec.type}")
        if spec.format not in self.capability.supportedFormats:
            errors.append(f"Adapter {self.id} does not support {spec.format}")
        return {"valid": len(errors)==0, "errors": errors}
    async def plan(self, spec: ArtifactSpec): return {"adapterId": self.id, "version": self.version, "schemaHash": self.schema_hash, "deterministic": self.capability.determinism!="nondeterministic"}
    async def prepare(self, spec: ArtifactSpec, ctx: AdapterContext): pass  # noqa: B027
    @abstractmethod
    async def materialize(self, spec: ArtifactSpec, ctx: AdapterContext) -> bytes: ...

    async def run_verification_checks(self, spec: ArtifactSpec, data: bytes) -> list[VerificationCheck]:
        return [VerificationCheck(name="hash-present", status="passed")]

    async def verify(self, spec: ArtifactSpec, data: bytes) -> ArtifactVerification:
        h = content_hash(data)
        checks = await self.run_verification_checks(spec, data)
        status = "passed" if all(c.status in ("passed","skipped") for c in checks) else "failed"
        return ArtifactVerification(artifactId=spec.id, status=status, checks=checks, outputHash=h, verifiedAt=int(time.time()*1000), verifierVersion="forge-verifier-1.0.0")

    async def receipt(self, spec: ArtifactSpec, data: bytes, verification: ArtifactVerification, ctx: AdapterContext) -> ArtifactReceipt:
        output_hash = content_hash(data)
        input_hash = canonical_hash({"id": spec.id, "type": spec.type, "source": str(spec.source)})
        config_hash = canonical_hash(spec.config)
        lineage = [d.artifactId for d in spec.dependencies] + [spec.id]
        provenance = {"sourceHash": input_hash, "buildPlanId": f"plan-{spec.id}", "parentArtifacts": [d.artifactId for d in spec.dependencies], "toolVersions": {self.id: self.version}, "permissions": list(ctx.get("permissions",[])), "sentinelDecision": "approved"}
        sig_payload = stable_stringify({"artifactId": spec.id, "outputHash": output_hash, "adapterId": self.id, "version": self.version, "schemaHash": self.schema_hash})
        sig = "sig-" + canonical_hash(sig_payload)[:32]
        rid = "rcpt-" + canonical_hash(sig_payload)[:16]
        return ArtifactReceipt(receiptId=rid, artifactId=spec.id, adapterId=self.id, adapterVersion=self.version, schemaHash=self.schema_hash, inputHash=input_hash, outputHash=output_hash, configHash=config_hash, verificationStatus=verification.status, provenance=provenance, lineage=lineage, timestamp=int(time.time()*1000), signature=sig, mission_id=spec.mission_id or "", node_id=spec.node_id or "")

    def _contract_admission(self, spec: ArtifactSpec, ctx: AdapterContext) -> dict[str, Any]:
        """P3 contract-level production-pathway admission (no bypass).

        Relocates the P0/P2 SIMULATION_TOKEN exclusion from the CLI into the
        contract execution path, so direct adapter.execute() calls cannot
        sidestep it. Consults the P0/P2 CapabilityRegistry read-only; never
        mutates lifecycle semantics. This is the single choke point: every
        execute() — including dry-run — passes through here.

        Checks, in order (fail-closed):
        1. mission_id / node_id present on the spec. An artifact without
           mission linkage cannot be sealed → ENVELOPE_INCOMPLETE.
        2. A capability registry is present in the context (build it with
           build_execution_context; hand-built contexts are a bypass vector)
           → NO_CAPABILITY_REGISTRY.
        3. The adapter has a capability state record → NO_CAPABILITY_RECORD.
        4. Unless the call carries an explicit simulation context
           (ctx["simulation"] is True), a SIMULATION_TOKEN adapter is refused
           → SIMULATION_TOKEN_BLOCKED (with the P0/P2 demotion reason).

        Any other state is admitted; the envelope carries the honest
        capability_state (no promotion implied).
        """
        if not spec.mission_id or not spec.node_id:
            raise ForgeError(
                f"ArtifactSpec {spec.id!r} is missing mission_id/node_id: "
                f"fail closed (an artifact without mission linkage cannot be sealed)",
                "ENVELOPE_INCOMPLETE", spec.id)
        simulation = ctx.get("simulation") is True
        registry = ctx.get("capabilityRegistry")
        if registry is None:
            raise ForgeError(
                f"No capability registry in execution context for {self.id}: "
                f"fail closed (build the context with build_execution_context)",
                "NO_CAPABILITY_REGISTRY", spec.id)
        rec = registry.get(self.id)
        if rec is None:
            raise ForgeError(
                f"{self.id} has no capability state record: fail closed",
                "NO_CAPABILITY_RECORD", spec.id)
        if not simulation and rec.state == _SIMULATION_TOKEN:
            detail = rec.demotion_reason or rec.state
            raise ForgeError(
                f"{self.id} is SIMULATION_TOKEN, not a production capability: "
                f"blocked for production execution ({detail}). "
                f"Re-run with an explicit simulation context to accept non-production output.",
                "SIMULATION_TOKEN_BLOCKED", spec.id)
        return {"admitted": True, "simulation": simulation,
                "capability_state": rec.state,
                "reason": ("explicit simulation context (non-production)"
                           if simulation else f"{self.id} is {rec.state}")}

    def _build_envelope(self, spec: ArtifactSpec, data: bytes,
                        verification: ArtifactVerification, receipt: ArtifactReceipt,
                        ctx: AdapterContext, capability_state: str,
                        simulation: bool) -> ArtifactEnvelope:
        """Assemble the canonical 11-field envelope (P3). Fail-closed: the
        caller validates the result with validate_envelope() and raises on
        any incompleteness rather than returning a partial artifact.

        Precondition (enforced by _contract_admission): spec carries
        mission_id/node_id and capability_state is the adapter's real
        P0/P2 state.
        """
        input_hash = canonical_hash({"id": spec.id, "type": spec.type, "source": str(spec.source)})
        config_hash = canonical_hash(spec.config)
        dependencies_hash = canonical_hash(sorted(d.artifactId for d in spec.dependencies))
        output_hash = content_hash(data)
        production_pathway = (not simulation) and verification.status == "passed"
        return ArtifactEnvelope(
            artifact_id=spec.id,
            mission_id=spec.mission_id,
            node_id=spec.node_id,
            adapter_id=self.id,
            adapter_version=self.version,
            input_hashes={"source": input_hash, "config": config_hash,
                          "dependencies": dependencies_hash},
            output_hash=output_hash,
            schema={"contract": "forge-artifact-envelope",
                    "contract_version": ARTIFACT_ENVELOPE_CONTRACT_VERSION,
                    "adapter_schema_hash": self.schema_hash},
            provenance={
                "sourceHash": input_hash,
                "buildPlanId": f"plan-{spec.id}",
                "parentArtifacts": [d.artifactId for d in spec.dependencies],
                "toolVersions": {self.id: self.version},
                "permissions": list(ctx.get("permissions", [])),
                "sentinelDecision": "approved",
                "mission_id": spec.mission_id,
                "node_id": spec.node_id,
                "capability_state": capability_state,
            },
            timestamp=int(time.time() * 1000),
            verification_receipt={
                "receipt_id": receipt.receiptId,
                # P3 §5.6: identity hash excludes the receipt timestamp.
                "receipt_hash": receipt_identity_hash(receipt),
                "verification_status": verification.status,
            },
            capability_state=capability_state,
            production_pathway=production_pathway,
        )

    async def rollback(self, spec: ArtifactSpec): pass  # noqa: B027
    async def dry_run(self, spec: ArtifactSpec, ctx: AdapterContext):
        v=await self.validate(spec)
        if not v["valid"]:
            return {"wouldSucceed": False, "estimatedBytes": 0, "errors": v["errors"]}
        return {"wouldSucceed": True, "estimatedBytes": 1024, "errors": []}

    async def execute(self, spec: ArtifactSpec, ctx: AdapterContext):
        # P3: contract-level admission — no bypass via direct invocation.
        admission = self._contract_admission(spec, ctx)
        v=await self.validate(spec)
        if not v["valid"]:
            raise ForgeError(f"Validation failed: {'; '.join(v['errors'])}", "VALIDATION_FAILED", spec.id)
        await self.prepare(spec, ctx)
        if ctx.get("dryRun"):
            verification = ArtifactVerification(artifactId=spec.id, status="skipped", checks=[VerificationCheck(name="dry-run", status="skipped")], outputHash="dry-run", verifiedAt=int(time.time()*1000), verifierVersion="dry-run")
            receipt = await self.receipt(spec, b"", verification, ctx)
            manifest = self._build_manifest(spec, b"", ctx, verification, receipt,
                                            admission["capability_state"], admission["simulation"])
            return {"artifactId": spec.id, "bytes": b"", "manifest": manifest, "verification": verification, "receipt": receipt}
        data = await self.materialize(spec, ctx)
        verification = await self.verify(spec, data)
        if verification.status=="failed":
            raise ForgeError(f"Verification failed for {spec.id}", "VERIFICATION_FAILED", spec.id)
        receipt = await self.receipt(spec, data, verification, ctx)
        manifest = self._build_manifest(spec, data, ctx, verification, receipt,
                                        admission["capability_state"], admission["simulation"])
        # P3: the envelope is the sealed unit. Fail-closed: incomplete → raise.
        envelope = self._build_envelope(spec, data, verification, receipt, ctx,
                                        admission["capability_state"], admission["simulation"])
        check = validate_envelope(envelope)
        if not check["valid"]:
            raise ForgeError(f"Envelope incomplete for {spec.id}: {'; '.join(check['errors'])}",
                             "ENVELOPE_INCOMPLETE", spec.id)
        linkage = validate_envelope_linkage(envelope, receipt, verification)
        if not linkage["valid"]:
            raise ForgeError(f"Envelope linkage broken for {spec.id}: {'; '.join(linkage['errors'])}",
                             "ENVELOPE_LINKAGE_BROKEN", spec.id)
        return {"artifactId": spec.id, "bytes": data, "manifest": manifest, "verification": verification, "receipt": receipt, "envelope": envelope}

    def _build_manifest(self, spec: ArtifactSpec, data: bytes, ctx: AdapterContext,
                        verification: ArtifactVerification, receipt: ArtifactReceipt,
                        capability_state: str, simulation: bool) -> ArtifactManifest:
        output_hash = content_hash(data)
        input_hash = canonical_hash({"id": spec.id, "type": spec.type})
        config_hash = canonical_hash(spec.config)
        return ArtifactManifest(manifestId=f"mfst-{spec.id}", artifactId=spec.id, type=spec.type, format=spec.format, version=spec.version, inputHash=input_hash, outputHash=output_hash, configHash=config_hash, adapterId=self.id, adapterVersion=self.version, schemaHash=self.schema_hash, dependencies=list(spec.dependencies), provenance={"sourceHash": input_hash, "buildPlanId": f"plan-{spec.id}", "parentArtifacts": [d.artifactId for d in spec.dependencies], "toolVersions": {self.id: self.version}, "permissions": list(ctx.get("permissions",[]))}, createdAt=int(time.time()*1000),
            # P3 — envelope linkage (required fields; no defaults).
            mission_id=spec.mission_id or "", node_id=spec.node_id or "",
            verification_receipt_id=receipt.receiptId,
            # P3 §5.6: identity hash excludes the receipt timestamp.
            verification_receipt_hash=receipt_identity_hash(receipt),
            capability_state=capability_state,
            production_pathway=(not simulation) and verification.status == "passed")

    def can_handle(self, type_: str, fmt: str, mode: str | None=None) -> bool:
        type_ok = type_ in self.capability.inputArtifacts
        fmt_ok = fmt in self.capability.supportedFormats
        mode_ok = (mode is None) or (mode in self.capability.executionModes)
        return type_ok and fmt_ok and mode_ok

class AdapterCapabilityRegistry:
    def __init__(self): self._adapters: dict[str, ForgeAdapter] = {}
    def register(self, adapter: ForgeAdapter): self._adapters[adapter.id]=adapter
    def get(self, adapter_id: str): return self._adapters.get(adapter_id)
    def adapter_ids(self): return sorted(self._adapters.keys())
    def list(self): return [a.capability for a in self._adapters.values()]
    def resolve(self, type_: str, fmt: str, mode: str | None=None):
        for a in self._adapters.values():
            if a.can_handle(type_, fmt, mode):
                return a
        return None
    def check_compatibility(self, spec: ArtifactSpec, adapter_id: str):
        a=self._adapters.get(adapter_id)
        if not a:
            return {"compatible": False, "reason": f"Adapter {adapter_id} not registered"}
        if not a.can_handle(spec.type, spec.format):
            return {"compatible": False, "reason": f"Adapter {adapter_id} cannot handle {spec.type} -> {spec.format}"}
        return {"compatible": True}
    def hash(self): return canonical_hash(sorted([{"id": a.id, "v": a.version, "h": a.schema_hash} for a in self._adapters.values()], key=lambda x: x["id"]))

def validate_adapter_capability(cap: AdapterCapability):
    errors=[]
    if not cap.adapterId:
        errors.append("adapterId required")
    if not cap.version:
        errors.append("version required")
    if not cap.schemaHash:
        errors.append("schemaHash required")
    if not cap.inputArtifacts:
        errors.append("inputArtifacts required")
    if not cap.supportedFormats:
        errors.append("supportedFormats required")
    if not cap.executionModes:
        errors.append("executionModes required")
    return {"valid": len(errors)==0, "errors": errors}

def validate_artifact_spec(spec: ArtifactSpec):
    errors=[]
    if not spec.id:
        errors.append("id required")
    if not spec.type:
        errors.append("type required")
    if not spec.format:
        errors.append("format required")
    return {"valid": len(errors)==0, "errors": errors}
