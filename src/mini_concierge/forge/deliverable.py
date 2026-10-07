"""Deliverable Compiler + replay."""
from __future__ import annotations
import time
import json
from typing import Dict, List, Optional
from .types import ArtifactSpec, DeliverableSpec, DeliverableManifest
from .registry import artifact_registry
from .adapter_contract import build_execution_context
from .hash_utils import canonical_hash, stable_stringify, content_hash

class DeliverableCompiler:
    def __init__(self):
        from .planner import ForgePlanner
        self._planner = ForgePlanner()

    async def compile(self, deliverable: DeliverableSpec, resolve_adapter, options: dict | None = None,
                      capability_registry=None, simulation: bool = False):
        """Compile a deliverable. P3: capability_registry is required — the
        contract admission check inside adapter.execute() fails closed without
        it. Pass simulation=True to explicitly accept SIMULATION_TOKEN output
        (non-production); otherwise SIMULATION_TOKEN artifacts are refused."""
        options = options or {}
        simulation = bool(simulation or options.get("simulation", False))
        registry = capability_registry if capability_registry is not None else options.get("capabilityRegistry")
        ordered = self._planner.order(list(deliverable.artifacts))
        outputs = []
        input_hashes: Dict[str,str] = {}; output_hashes: Dict[str,str] = {}
        adapter_ids: List[str] = []; adapter_versions: Dict[str,str]={}; schema_hashes: Dict[str,str]={}
        dependencies: Dict[str,List[str]]={}; build_graph: Dict[str,List[str]]={}
        verification_results: Dict[str, object]={}; receipt_ids: List[str]=[]
        for spec in ordered:
            artifact_registry.assert_supported(spec.type, spec.format)
            adapter = resolve_adapter(spec)
            if adapter is None: raise KeyError(f"No adapter for {spec.type} -> {spec.format}")
            v = await adapter.validate(spec)
            if not v["valid"]: raise ValueError(f"Validation failed for {spec.id}: {v['errors']}")
            ctx = build_execution_context(
                adapter, registry, simulation=simulation,
                execution_mode=options.get("executionMode", "portable"),
                dry_run=bool(options.get("dryRun", False)),
                permissions=options.get("permissions", ["read", "write"]))
            result = await adapter.execute(spec, ctx)
            outputs.append({"spec": spec, "bytes": result["bytes"], "manifest": result["manifest"], "verification": result["verification"], "receipt": result["receipt"]})
            input_hashes[spec.id]= result["manifest"].inputHash
            output_hashes[spec.id]= result["manifest"].outputHash
            if adapter.id not in adapter_ids: adapter_ids.append(adapter.id)
            adapter_versions[adapter.id]=adapter.version
            schema_hashes[adapter.id]=adapter.schema_hash
            dependencies[spec.id]=[d.artifactId for d in spec.dependencies]
            build_graph[spec.id]=[d.artifactId for d in spec.dependencies]
            verification_results[spec.id]=result["verification"]
            receipt_ids.append(result["receipt"].receiptId)
        manifest = DeliverableManifest(
            deliverableId=deliverable.deliverableId, artifactIds=[s.id for s in ordered],
            adapterIds=adapter_ids, adapterVersions=adapter_versions, schemaHashes=schema_hashes,
            inputHashes=input_hashes, outputHashes=output_hashes, dependencies=dependencies,
            permissions=list(deliverable.permissions), buildGraph=build_graph,
            verificationResults=verification_results, receiptIds=receipt_ids,
            createdAt=int(time.time()*1000), sealed=True, tubzPath=f"tubz://{deliverable.deliverableId}.tubz"
        )
        bundle_payload={"deliverableId": deliverable.deliverableId, "manifest": {"deliverableId": manifest.deliverableId, "artifactIds": manifest.artifactIds, "sealed": manifest.sealed}, "artifacts": [{"id": o["spec"].id, "type": o["spec"].type, "format": o["spec"].format, "outputHash": o["manifest"].outputHash, "bytesLength": len(o["bytes"])} for o in outputs]}
        bundle = stable_stringify(bundle_payload).encode("utf-8")
        return {"manifest": manifest, "outputs": outputs, "bundle": bundle}

    async def replay(self, deliverable: DeliverableSpec, resolve_adapter, expected_output_hashes: Dict[str,str],
                     capability_registry=None, simulation: bool = False):
        # P3: thread the registry/simulation context through (compile fails
        # closed without the registry).
        result = await self.compile(deliverable, resolve_adapter,
                                    capability_registry=capability_registry,
                                    simulation=simulation)
        mismatches=[]
        nondet=[]
        for o in result["outputs"]:
            exp = expected_output_hashes.get(o["spec"].id)
            if exp and exp != o["manifest"].outputHash:
                mismatches.append({"id": o["spec"].id, "expected": exp, "actual": o["manifest"].outputHash})
            adapter = resolve_adapter(o["spec"])
            if adapter and adapter.capability.determinism=="nondeterministic":
                nondet.append(o["spec"].id)
        return {"reproduced": len(mismatches)==0, "mismatches": mismatches, "nondeterministic": nondet}
