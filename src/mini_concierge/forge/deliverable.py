"""Deliverable Compiler + replay."""
from __future__ import annotations
import hashlib
import json
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List
from .types import ArtifactSpec, DeliverableSpec, DeliverableManifest, ForgeError
from .registry import artifact_registry
from .hash_utils import canonical_hash, stable_stringify, content_hash

class DeliverableCompiler:
    def __init__(self):
        from .planner import ForgePlanner
        self._planner = ForgePlanner()

    async def compile(self, deliverable: DeliverableSpec, resolve_adapter, options: dict | None = None):
        """Build every artifact, then seal ONLY on observed evidence.

        ``options["tubzPath"]`` requests a real sealed ``.tubz``: the payload
        is staged, WORM-sealed (Ed25519-signed manifest + geometry hash),
        re-verified with the real capsule verifier, and only then is
        ``manifest.sealed`` set True. Without ``tubzPath`` -- or when sealing
        fails -- the manifest honestly reports ``sealed=False``.
        """
        options = options or {}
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
            ctx = {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode": options.get("executionMode","portable"), "dryRun": bool(options.get("dryRun", False)), "permissions": options.get("permissions", ["read","write"])}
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

        sealed = False
        tubz_path: str | None = None
        seal_error: str | None = None
        requested_tubz = options.get("tubzPath")
        if requested_tubz:
            seal = await self._seal_deliverable(deliverable, outputs, input_hashes, output_hashes, str(requested_tubz))
            if not seal["sealed"]:
                # A requested seal that cannot be produced and verified is a
                # failure, not a silent downgrade to unsealed.
                raise ForgeError(f"WORM seal failed for {deliverable.deliverableId}: {seal['reason']}", "SEAL_FAILED")
            sealed = True
            tubz_path = seal["tubzPath"]
        elif options.get("requireSeal"):
            raise ForgeError(f"Seal requested for {deliverable.deliverableId} but no tubzPath given", "SEAL_FAILED")

        manifest = DeliverableManifest(
            deliverableId=deliverable.deliverableId, artifactIds=[s.id for s in ordered],
            adapterIds=adapter_ids, adapterVersions=adapter_versions, schemaHashes=schema_hashes,
            inputHashes=input_hashes, outputHashes=output_hashes, dependencies=dependencies,
            permissions=list(deliverable.permissions), buildGraph=build_graph,
            verificationResults=verification_results, receiptIds=receipt_ids,
            createdAt=int(time.time()*1000), sealed=sealed, tubzPath=tubz_path,
        )
        bundle_payload={"deliverableId": deliverable.deliverableId, "manifest": {"deliverableId": manifest.deliverableId, "artifactIds": manifest.artifactIds, "sealed": manifest.sealed}, "artifacts": [{"id": o["spec"].id, "type": o["spec"].type, "format": o["spec"].format, "outputHash": o["manifest"].outputHash, "bytesLength": len(o["bytes"])} for o in outputs]}
        bundle = stable_stringify(bundle_payload).encode("utf-8")
        return {"manifest": manifest, "outputs": outputs, "bundle": bundle, "tubzPath": tubz_path, "sealError": seal_error}

    async def _seal_deliverable(self, deliverable: DeliverableSpec, outputs: list, input_hashes: dict, output_hashes: dict, tubz_path: str) -> dict:
        """WORM-seal the deliverable into a real .tubz and verify it.

        Reuses the repository's verified capsule envelope: TUB_MANIFEST.json
        carrying an Ed25519 signature over canonical manifest bytes plus a
        geometry hash, verified on read by fractal_manager.extract_tubz.
        Unsigned sealing is refused -- extract_tubz fails closed on a missing
        signature, so writing one would be a lie the verifier rejects.
        """
        from mini_concierge.cli.core.crypto import generate_geometry_hash, sign_payload, verify_payload
        from mini_concierge.cli.core.fractal_manager import extract_tubz

        out_path = Path(tubz_path)
        with tempfile.TemporaryDirectory() as stage:
            payload_dir = Path(stage) / "payload"
            payload_dir.mkdir(parents=True)
            for o in outputs:
                (payload_dir / f"{o['spec'].id}.{o['spec'].format}").write_bytes(o["bytes"])
            manifest_doc = {
                "deliverableId": deliverable.deliverableId,
                "artifactIds": [o["spec"].id for o in outputs],
                "adapterIds": sorted({o["manifest"].adapterId for o in outputs}),
                "inputHashes": input_hashes,
                "outputHashes": output_hashes,
                "receiptIds": [o["receipt"].receiptId for o in outputs],
                "sealed": False,
            }
            (payload_dir / "manifest.json").write_text(stable_stringify(manifest_doc), encoding="utf-8")
            receipts_dir = payload_dir / "receipts"
            receipts_dir.mkdir()
            for o in outputs:
                (receipts_dir / f"{o['receipt'].receiptId}.json").write_text(
                    stable_stringify(o["receipt"].__dict__), encoding="utf-8")

            geo = generate_geometry_hash(str(payload_dir))
            seal_manifest = {
                "deliverableId": deliverable.deliverableId,
                "artifactIds": [o["spec"].id for o in outputs],
                "outputHashes": output_hashes,
                "geometry_hash": geo,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "seal_algorithm": "Ed25519",
                "status": "SEALED_WORM",
            }
            manifest_bytes = json.dumps(seal_manifest, sort_keys=True).encode("utf-8")
            try:
                signature = sign_payload(manifest_bytes)
            except FileNotFoundError:
                return {"sealed": False, "reason": "no signing key registered; WORM seal requires an Ed25519 signature"}
            if not verify_payload(manifest_bytes, signature):
                return {"sealed": False, "reason": "seal signature self-verification failed"}
            seal_manifest["signature"] = signature

            out_path.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("TUB_MANIFEST.json", json.dumps(seal_manifest, indent=2))
                for fp in sorted(payload_dir.rglob("*")):
                    if fp.is_file():
                        zf.write(fp, "payload/" + fp.relative_to(payload_dir).as_posix())

        # Verify BEFORE claiming sealed: real WORM verifier + per-artifact hashes.
        with tempfile.TemporaryDirectory() as vdir:
            try:
                extract_tubz(str(out_path), vdir)
            except Exception as e:
                return {"sealed": False, "reason": f"capsule verification failed: {e}"}
            for o in outputs:
                data = Path(vdir, f"{o['spec'].id}.{o['spec'].format}").read_bytes()
                if hashlib.sha256(data).hexdigest() != o["manifest"].outputHash:
                    return {"sealed": False, "reason": f"post-seal hash mismatch for {o['spec'].id}"}
        return {"sealed": True, "tubzPath": str(out_path), "reason": "WORM-sealed and verified"}

    async def replay(self, deliverable: DeliverableSpec, resolve_adapter, expected_output_hashes: Dict[str,str]):
        result = await self.compile(deliverable, resolve_adapter)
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
