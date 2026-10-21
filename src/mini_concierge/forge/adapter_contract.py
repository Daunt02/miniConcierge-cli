"""Universal Forge Adapter Contract — FORGE-02"""
from __future__ import annotations
import importlib.util
import shutil
import time
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Any
from .types import ArtifactSpec, ArtifactManifest, ArtifactVerification, VerificationCheck, ArtifactReceipt, AdapterCapability, ForgeError
from .hash_utils import canonical_hash, stable_stringify, content_hash

AdapterContext = Dict[str, Any]

# Binary names for well-known runtime dependencies. A dependency not listed
# here is probed verbatim via shutil.which (binary) or importlib (module).
_DEP_BINARY_ALIASES = {
    "unreal-engine": "UnrealEditor",
    "unity-editor": "Unity",
    "blender": "blender",
    "ffmpeg": "ffmpeg",
    "fbx-sdk": "fbx",
    "usd-core": "usd",
    "parquet-tools": "parquet-tools",
    "sqlite3": "sqlite3",  # stdlib module, probed via importlib
}

_DEP_MODULE_ALIASES = {
    "sqlite3": "sqlite3",  # stdlib module, probed via importlib
    "pillow": "PIL",       # Pillow imaging library, probed via importlib
}


def find_binary(name: str) -> Optional[str]:
    """Locate an executable on PATH; None when absent."""
    return shutil.which(_DEP_BINARY_ALIASES.get(name, name))


def dep_satisfied(dep: str) -> bool:
    """True when a runtime dependency is satisfiable in this environment."""
    if dep in _DEP_MODULE_ALIASES:
        return importlib.util.find_spec(_DEP_MODULE_ALIASES[dep]) is not None
    return find_binary(dep) is not None


def _mode_dependencies(capability: AdapterCapability, mode: Optional[str]) -> List[str]:
    """Runtime dependencies that apply to one execution mode.

    Adapters that declare ``modeDependencies`` get per-mode gating (a native
    engine is required for native/headless modes but must not block portable
    operation). Adapters without the mapping keep the legacy behavior: the
    global ``runtimeDependencies`` apply to every mode.
    """
    mode = mode or "portable"
    if capability.modeDependencies:
        return list(capability.modeDependencies.get(mode, []))
    return list(capability.runtimeDependencies or [])


def missing_dependencies(capability: AdapterCapability, mode: Optional[str] = None) -> List[str]:
    return [d for d in _mode_dependencies(capability, mode) if not dep_satisfied(d)]

class ForgeAdapter(ABC):
    capability: AdapterCapability
    # Set True only by adapters that hold a REAL, recovered engine-invocation
    # contract (a documented way to invoke the native engine and observe its
    # output). Without one, native/headless modes must report ENGINE_UNAVAILABLE
    # instead of fabricating engine output -- including in dry runs.
    native_invocation_contract: bool = False

    @property
    def id(self): return self.capability.adapterId
    @property
    def version(self): return self.capability.version
    @property
    def schema_hash(self): return self.capability.schemaHash

    async def discover(self, mode: Optional[str] = None):
        """Probe the adapter's runtime dependencies and report actual availability.

        Never claims ``available: True`` unconditionally: an adapter whose
        engine/binary/module dependencies are absent reports exactly that.
        Availability is evaluated per execution mode (default ``portable``):
        a missing native engine blocks ``native``/``headless`` modes but not
        portable operation when the adapter declares per-mode dependencies.
        """
        mode = mode or "portable"
        missing = missing_dependencies(self.capability, mode)
        return {
            "adapterId": self.id,
            "mode": mode,
            "available": len(missing) == 0,
            "missingDependencies": missing,
            "runtimeDependencies": list(self.capability.runtimeDependencies or []),
            "modeDependencies": {m: list(ds) for m, ds in (self.capability.modeDependencies or {}).items()},
        }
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
        # Provenance must reflect OBSERVED governance outcomes only. A sentinel
        # decision is recorded here only if one was actually observed during
        # execution and passed in via the adapter context; otherwise it is
        # None ("not evaluated") -- never a fabricated "approved".
        sentinel_decision = ctx.get("sentinelDecision")
        provenance = {"sourceHash": input_hash, "buildPlanId": f"plan-{spec.id}", "parentArtifacts": [d.artifactId for d in spec.dependencies], "toolVersions": {self.id: self.version}, "permissions": list(ctx.get("permissions",[])), "sentinelDecision": sentinel_decision}
        sig_payload = stable_stringify({"artifactId": spec.id, "outputHash": output_hash, "adapterId": self.id, "version": self.version, "schemaHash": self.schema_hash, "verificationStatus": verification.status, "sentinelDecision": sentinel_decision})
        rid = "rcpt-" + canonical_hash(sig_payload)[:16]
        # Real Ed25519 signature when a key is available. A missing key is an
        # honest unsigned receipt (signature=None). Any *unexpected* signing
        # failure (corrupt key, serialization error, I/O error) must remain a
        # failure and propagate -- it is never silently downgraded to unsigned.
        try:
            from mini_concierge.cli.core.crypto import sign_payload
            sig = sign_payload(sig_payload.encode("utf-8"))
        except FileNotFoundError:
            sig = None
        return ArtifactReceipt(receiptId=rid, artifactId=spec.id, adapterId=self.id, adapterVersion=self.version, schemaHash=self.schema_hash, inputHash=input_hash, outputHash=output_hash, configHash=config_hash, verificationStatus=verification.status, provenance=provenance, lineage=lineage, timestamp=int(time.time()*1000), signature=sig)

    async def rollback(self, spec: ArtifactSpec): pass
    async def dry_run(self, spec: ArtifactSpec, ctx: AdapterContext):
        """Estimate whether the build would succeed and approximate output size.

        Runs validation and dependency discovery for real. For deterministic
        portable adapters the estimate is exact: the adapter materializes the
        bytes in-memory (no writes, no engine invocation) and reports the
        true length. Native/engine modes are never invoked during a dry run;
        their size is reported as unknown.
        """
        v = await self.validate(spec)
        if not v["valid"]:
            return {"wouldSucceed": False, "estimatedBytes": 0, "errors": v["errors"]}
        mode = ctx.get("executionMode") or "portable"
        d = await self.discover(mode)
        if not d["available"]:
            return {
                "wouldSucceed": False,
                "estimatedBytes": 0,
                "errors": [f"missing runtime dependencies for mode '{mode}': {', '.join(d['missingDependencies'])}"],
                "discover": d,
            }
        if mode in ("native", "headless"):
            if not self.native_invocation_contract:
                # Even with the engine binary present, this adapter has no
                # recovered invocation contract: dry run must not claim a
                # native build would succeed.
                return {
                    "wouldSucceed": False,
                    "estimatedBytes": None,
                    "errors": [f"ENGINE_UNAVAILABLE: no engine invocation contract for {self.id} in mode '{mode}'"],
                    "discover": d,
                }
            return {
                "wouldSucceed": True,
                "estimatedBytes": None,
                "errors": [],
                "note": "engine invocation not performed in dry run; output size unknown",
                "discover": d,
            }
        try:
            data = await self.materialize(spec, ctx)
        except ForgeError as e:
            return {"wouldSucceed": False, "estimatedBytes": 0, "errors": [f"{e.code}: {e}"]}
        except Exception as e:  # noqa: BLE001 - dry run must report, not raise
            return {"wouldSucceed": False, "estimatedBytes": 0, "errors": [f"MATERIALIZE_FAILED: {e}"]}
        return {"wouldSucceed": True, "estimatedBytes": len(data), "errors": [], "exact": self.capability.determinism == "deterministic"}

    async def execute(self, spec: ArtifactSpec, ctx: AdapterContext):
        v=await self.validate(spec)
        if not v["valid"]: raise ForgeError(f"Validation failed: {'; '.join(v['errors'])}", "VALIDATION_FAILED", spec.id)
        # Fail closed on runtime dependencies BEFORE any materialization: a
        # native engine mode without its engine, or a format whose encoder
        # library is absent, raises DEPENDENCY_UNAVAILABLE instead of
        # fabricating bytes.
        mode = ctx.get("executionMode") or "portable"
        d = await self.discover(mode)
        if not d["available"]:
            raise ForgeError(
                f"Adapter {self.id} unavailable in mode '{mode}': missing runtime dependencies: {', '.join(d['missingDependencies'])}",
                "DEPENDENCY_UNAVAILABLE",
                spec.id,
            )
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
