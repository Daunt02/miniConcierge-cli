"""Universal Forge Adapter Contract — FORGE-02"""
from __future__ import annotations
import time
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Any
from .types import ArtifactSpec, ArtifactManifest, ArtifactVerification, VerificationCheck, ArtifactReceipt, AdapterCapability, ForgeError
from .hash_utils import canonical_hash, stable_stringify, content_hash

AdapterContext = Dict[str, Any]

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
        if spec.type not in self.capability.inputArtifacts: errors.append(f"Adapter {self.id} does not support {spec.type}")
        if spec.format not in self.capability.supportedFormats: errors.append(f"Adapter {self.id} does not support {spec.format}")
        return {"valid": len(errors)==0, "errors": errors}
    async def plan(self, spec: ArtifactSpec): return {"adapterId": self.id, "version": self.version, "schemaHash": self.schema_hash, "deterministic": self.capability.determinism!="nondeterministic"}
    async def prepare(self, spec: ArtifactSpec, ctx: AdapterContext): pass
    @abstractmethod
    async def materialize(self, spec: ArtifactSpec, ctx: AdapterContext) -> bytes: ...

    async def run_verification_checks(self, spec: ArtifactSpec, data: bytes) -> List[VerificationCheck]:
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
        return ArtifactReceipt(receiptId=rid, artifactId=spec.id, adapterId=self.id, adapterVersion=self.version, schemaHash=self.schema_hash, inputHash=input_hash, outputHash=output_hash, configHash=config_hash, verificationStatus=verification.status, provenance=provenance, lineage=lineage, timestamp=int(time.time()*1000), signature=sig)

    async def rollback(self, spec: ArtifactSpec): pass
    async def dry_run(self, spec: ArtifactSpec, ctx: AdapterContext):
        v=await self.validate(spec)
        if not v["valid"]: return {"wouldSucceed": False, "estimatedBytes": 0, "errors": v["errors"]}
        return {"wouldSucceed": True, "estimatedBytes": 1024, "errors": []}

    async def execute(self, spec: ArtifactSpec, ctx: AdapterContext):
        v=await self.validate(spec)
        if not v["valid"]: raise ForgeError(f"Validation failed: {'; '.join(v['errors'])}", "VALIDATION_FAILED", spec.id)
        await self.prepare(spec, ctx)
        if ctx.get("dryRun"):
            verification = ArtifactVerification(artifactId=spec.id, status="skipped", checks=[VerificationCheck(name="dry-run", status="skipped")], outputHash="dry-run", verifiedAt=int(time.time()*1000), verifierVersion="dry-run")
            receipt = await self.receipt(spec, b"", verification, ctx)
            manifest = self._build_manifest(spec, b"", ctx)
            return {"artifactId": spec.id, "bytes": b"", "manifest": manifest, "verification": verification, "receipt": receipt}
        data = await self.materialize(spec, ctx)
        verification = await self.verify(spec, data)
        if verification.status=="failed": raise ForgeError(f"Verification failed for {spec.id}", "VERIFICATION_FAILED", spec.id)
        receipt = await self.receipt(spec, data, verification, ctx)
        manifest = self._build_manifest(spec, data, ctx)
        return {"artifactId": spec.id, "bytes": data, "manifest": manifest, "verification": verification, "receipt": receipt}

    def _build_manifest(self, spec: ArtifactSpec, data: bytes, ctx: AdapterContext) -> ArtifactManifest:
        output_hash = content_hash(data); input_hash = canonical_hash({"id": spec.id, "type": spec.type}); config_hash = canonical_hash(spec.config)
        return ArtifactManifest(manifestId=f"mfst-{spec.id}", artifactId=spec.id, type=spec.type, format=spec.format, version=spec.version, inputHash=input_hash, outputHash=output_hash, configHash=config_hash, adapterId=self.id, adapterVersion=self.version, schemaHash=self.schema_hash, dependencies=list(spec.dependencies), provenance={"sourceHash": input_hash, "buildPlanId": f"plan-{spec.id}", "parentArtifacts": [d.artifactId for d in spec.dependencies], "toolVersions": {self.id: self.version}, "permissions": list(ctx.get("permissions",[]))}, createdAt=int(time.time()*1000))

    def can_handle(self, type_: str, fmt: str, mode: Optional[str]=None) -> bool:
        type_ok = type_ in self.capability.inputArtifacts
        fmt_ok = fmt in self.capability.supportedFormats
        mode_ok = (mode is None) or (mode in self.capability.executionModes)
        return type_ok and fmt_ok and mode_ok

class AdapterCapabilityRegistry:
    def __init__(self): self._adapters: Dict[str, ForgeAdapter] = {}
    def register(self, adapter: ForgeAdapter): self._adapters[adapter.id]=adapter
    def get(self, adapter_id: str): return self._adapters.get(adapter_id)
    def adapter_ids(self): return sorted(self._adapters.keys())
    def list(self): return [a.capability for a in self._adapters.values()]
    def resolve(self, type_: str, fmt: str, mode: Optional[str]=None):
        for a in self._adapters.values():
            if a.can_handle(type_, fmt, mode): return a
        return None
    def check_compatibility(self, spec: ArtifactSpec, adapter_id: str):
        a=self._adapters.get(adapter_id)
        if not a: return {"compatible": False, "reason": f"Adapter {adapter_id} not registered"}
        if not a.can_handle(spec.type, spec.format): return {"compatible": False, "reason": f"Adapter {adapter_id} cannot handle {spec.type} -> {spec.format}"}
        return {"compatible": True}
    def hash(self): return canonical_hash(sorted([{"id": a.id, "v": a.version, "h": a.schema_hash} for a in self._adapters.values()], key=lambda x: x["id"]))

def validate_adapter_capability(cap: AdapterCapability): 
    errors=[]
    if not cap.adapterId: errors.append("adapterId required")
    if not cap.version: errors.append("version required")
    if not cap.schemaHash: errors.append("schemaHash required")
    if not cap.inputArtifacts: errors.append("inputArtifacts required")
    if not cap.supportedFormats: errors.append("supportedFormats required")
    if not cap.executionModes: errors.append("executionModes required")
    return {"valid": len(errors)==0, "errors": errors}

def validate_artifact_spec(spec: ArtifactSpec):
    errors=[]
    if not spec.id: errors.append("id required")
    if not spec.type: errors.append("type required")
    if not spec.format: errors.append("format required")
    return {"valid": len(errors)==0, "errors": errors}
