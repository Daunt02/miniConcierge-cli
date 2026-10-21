"""Forge canonical tests — FORGE-01..10 verification."""
from __future__ import annotations
import asyncio
import json
import pytest
from mini_concierge.forge import create_default_forge
from mini_concierge.forge.types import ArtifactSpec, ArtifactSource, ArtifactTarget, ArtifactDependency, DeliverableSpec
from mini_concierge.forge.hash_utils import stable_stringify, canonical_hash, content_hash

def _forge():
    return create_default_forge()

# 1. canonical identity deterministic
def test_canonical_identity_deterministic():
    f=_forge()
    spec=ArtifactSpec(id="a1", type="Dataset", category="data", format="csv", version="1.0.0", source=ArtifactSource(kind="inline", inlineData=[{"x":1}]), target=ArtifactTarget(format="csv"), dependencies=[], config={"columns":["x"]}, metadata={}, createdAt=123)
    h1=canonical_hash({"id": spec.id, "type": spec.type, "config": spec.config})
    h2=canonical_hash({"config": spec.config, "type": spec.type, "id": spec.id})
    assert h1==h2, "canonical hash must be deterministic regardless of key order"
    s1=stable_stringify({"b":2,"a":1})
    s2=stable_stringify({"a":1,"b":2})
    assert s1==s2

# 2. artifact hashes stable
def test_artifact_hashes_stable():
    spec=ArtifactSpec(id="a2", type="Table", category="data", format="json", version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"hello":"world"}), target=ArtifactTarget(format="json"), dependencies=[], config={}, metadata={}, createdAt=0)
    h1=canonical_hash(spec.__dict__)
    h2=canonical_hash(spec.__dict__)
    assert h1==h2

# 3. manifests serialize deterministically (modulo wall-clock createdAt)
def test_manifests_deterministic():
    f=_forge()
    async def run():
        spec=ArtifactSpec(id="m1", type="Dataset", category="data", format="json", version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"x": 1}), target=ArtifactTarget(format="json"), dependencies=[], config={}, metadata={}, createdAt=0)
        adapter=f["adapters"].resolve(spec.type, spec.format)
        r1=await adapter.execute(spec, {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode":"portable","dryRun":False, "permissions":[]})
        r2=await adapter.execute(spec, {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode":"portable","dryRun":False, "permissions":[]})
        assert r1["manifest"].outputHash==r2["manifest"].outputHash
        def _norm(m):
            d=dict(m.__dict__); d.pop("createdAt", None); return d
        assert stable_stringify(_norm(r1["manifest"]))==stable_stringify(_norm(r2["manifest"]))
    asyncio.run(run())

# 4. unsupported combination fails explicitly
def test_unsupported_combination_fails():
    f=_forge()
    spec=ArtifactSpec(id="bad", type="Dataset", category="data", format="mp4", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="mp4"), dependencies=[], config={}, metadata={}, createdAt=0)
    from mini_concierge.forge.types import UnsupportedCombinationError
    # planner should raise
    with pytest.raises(Exception):
        f["planner"].plan(spec, f["adapters"].resolve("Video","mp4"))  # mismatched
    # direct registry check
    assert not f["artifact_registry"].is_supported("Dataset","mp4")
    with pytest.raises(UnsupportedCombinationError):
        f["artifact_registry"].assert_supported("Dataset","mp4")

# 5. every successful build produces receipt
def test_every_build_produces_receipt():
    f=_forge()
    async def run():
        for fmt, typ in [("csv","Dataset"),("json","Dataset"),("svg","VectorScene"),("png","RasterImage"),("pdf","Report"),("mp4","Video"),("glb","Scene"),("step","Part"),("dxf","Drawing")]:
            spec=ArtifactSpec(id=f"rcpt-{fmt}", type=typ, category="data", format=fmt, version="1.0.0", source=ArtifactSource(kind="inline", inlineData=[{"a":1}] if fmt in ("csv","json") else {"name":"demo"}), target=ArtifactTarget(format=fmt), dependencies=[], config={"title": fmt}, metadata={}, createdAt=0)
            # adjust scene/vector
            if typ=="Scene":
                spec=ArtifactSpec(id=f"rcpt-{fmt}", type=typ, category="three_d", format=fmt, version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"name":"demo"}), target=ArtifactTarget(format=fmt), dependencies=[], config={}, metadata={}, createdAt=0)
            if typ=="VectorScene":
                spec=ArtifactSpec(id=f"rcpt-{fmt}", type=typ, category="vector", format=fmt, version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"width":100,"height":100,"primitives":[]}), target=ArtifactTarget(format=fmt), dependencies=[], config={}, metadata={}, createdAt=0)
            if typ=="RasterImage":
                spec=ArtifactSpec(id=f"rcpt-{fmt}", type=typ, category="raster", format=fmt, version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format=fmt), dependencies=[], config={"width":64,"height":64}, metadata={}, createdAt=0)
            if typ=="Report":
                spec=ArtifactSpec(id=f"rcpt-{fmt}", type=typ, category="document", format=fmt, version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format=fmt), dependencies=[], config={"title":"R","body":"B"}, metadata={}, createdAt=0)
            if typ=="Video":
                spec=ArtifactSpec(id=f"rcpt-{fmt}", type=typ, category="video", format=fmt, version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format=fmt), dependencies=[], config={"duration":1}, metadata={}, createdAt=0)
            if typ in ("Part","Drawing"):
                cat="cad"; spec=ArtifactSpec(id=f"rcpt-{fmt}", type=typ, category=cat, format=fmt, version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format=fmt), dependencies=[], config={}, metadata={}, createdAt=0)
            adapter=f["adapters"].resolve(spec.type, spec.format)
            assert adapter is not None, f"no adapter for {typ}->{fmt}"
            result=await adapter.execute(spec, {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode":"portable","dryRun":False, "permissions":["read","write"]})
            assert result["receipt"] is not None
            assert result["receipt"].receiptId.startswith("rcpt-")
            assert result["verification"].status=="passed"
    asyncio.run(run())

# Adapter contract: lifecycle, dry-run, idempotency, version pinning
def test_adapter_lifecycle_and_idempotency():
    f=_forge()
    async def run():
        spec=ArtifactSpec(id="idem", type="Dataset", category="data", format="json", version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"x":42}), target=ArtifactTarget(format="json"), dependencies=[], config={}, metadata={}, createdAt=0)
        adapter=f["adapters"].resolve(spec.type, spec.format)
        # discover
        d=await adapter.discover(); assert d["available"]
        # validate
        v=await adapter.validate(spec); assert v["valid"]
        # dry-run
        dr=await adapter.dry_run(spec, {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode":"portable","dryRun":True, "permissions":[]})
        assert dr["wouldSucceed"]
        # execute twice -> same hash (idempotency)
        r1=await adapter.execute(spec, {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode":"portable","dryRun":False, "permissions":[]})
        r2=await adapter.execute(spec, {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode":"portable","dryRun":False, "permissions":[]})
        assert r1["manifest"].outputHash==r2["manifest"].outputHash
        assert r1["receipt"].outputHash==r2["receipt"].outputHash
    asyncio.run(run())

def test_capability_negotiation_and_pinning():
    f=_forge()
    # capability required fields
    for cap in f["adapters"].list():
        assert cap.adapterId and cap.version and cap.schemaHash and cap.inputArtifacts and cap.supportedFormats and cap.executionModes
    # pinning
    h1=f["adapters"].hash(); h2=f["adapters"].hash()
    assert h1==h2
    # resolve failure
    assert f["adapters"].resolve("Dataset","mp4") is None

def test_format_registry_and_matrix():
    f=_forge()
    fm=f["format_registry"].list(); assert len(fm) > 20
    matrix=f["format_registry"].matrix()
    assert len(matrix) > 0
    # ensure implemented entries have adapter
    for e in fm:
        if e.status in ("implemented","verified"):
            assert e.adapterId is not None

def test_deliverable_compiler_end_to_end():
    f=_forge()
    async def run():
        specs=[
            ArtifactSpec(id="cat", type="Dataset", category="data", format="csv", version="1.0.0", source=ArtifactSource(kind="inline", inlineData=[{"id":1,"name":"a"},{"id":2,"name":"b"}]), target=ArtifactTarget(format="csv"), dependencies=[], config={}, metadata={}, createdAt=0),
            ArtifactSpec(id="rep", type="Report", category="document", format="pdf", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="pdf"), dependencies=[ArtifactDependency(artifactId="cat", type="Dataset", optional=False)], config={"title":"Catalog","body":"Hello"}, metadata={}, createdAt=0),
        ]
        deliverable=DeliverableSpec(deliverableId="deliv-1", name="test", artifacts=specs, permissions=["read","write"])
        result=await f["compiler"].compile(deliverable, f["resolve_adapter"])
        m=result["manifest"]
        assert m.deliverableId=="deliv-1"
        assert set(m.artifactIds)=={"cat","rep"}
        # No tubzPath requested -> unsealed by default (no false "sealed" claim).
        assert m.sealed is False
        assert m.tubzPath is None
        assert len(result["outputs"])==2
        assert all(o["verification"].status=="passed" for o in result["outputs"])
        assert len(m.receiptIds)==2
        # bundle deterministic
        b1=result["bundle"]; r2=await f["compiler"].compile(deliverable, f["resolve_adapter"])
        assert b1==r2["bundle"]
        # replay
        rep=await f["compiler"].replay(deliverable, f["resolve_adapter"], m.outputHashes)
        assert rep["reproduced"]
    asyncio.run(run())

def test_deliverable_compiler_sealed_tubz(tmp_path):
    # With tubzPath + a real Ed25519 key, compile produces a real signed
    # .tubz; without a key, sealing fails closed instead of emitting an
    # unsigned "sealed" package.
    import os
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from cryptography.hazmat.primitives import serialization
    f=_forge()
    async def run():
        specs=[
            ArtifactSpec(id="cat", type="Dataset", category="data", format="csv", version="1.0.0", source=ArtifactSource(kind="inline", inlineData=[{"id":1}]), target=ArtifactTarget(format="csv"), dependencies=[], config={}, metadata={}, createdAt=0),
        ]
        deliverable=DeliverableSpec(deliverableId="deliv-seal", name="test", artifacts=specs, permissions=["read","write"])
        key=ed25519.Ed25519PrivateKey.generate()
        pem=key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        pub=key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
        tubz_path=str(tmp_path/"deliv.tubz")
        old_priv=os.environ.get("MINICONCIERGE_PRIVATE_KEY_PEM"); old_pub=os.environ.get("MINICONCIERGE_PUBLIC_KEY_PEM")
        os.environ["MINICONCIERGE_PRIVATE_KEY_PEM"]=pem; os.environ["MINICONCIERGE_PUBLIC_KEY_PEM"]=pub
        try:
            result=await f["compiler"].compile(deliverable, f["resolve_adapter"], options={"tubzPath": tubz_path})
        finally:
            if old_priv is None: os.environ.pop("MINICONCIERGE_PRIVATE_KEY_PEM", None)
            else: os.environ["MINICONCIERGE_PRIVATE_KEY_PEM"]=old_priv
            if old_pub is None: os.environ.pop("MINICONCIERGE_PUBLIC_KEY_PEM", None)
            else: os.environ["MINICONCIERGE_PUBLIC_KEY_PEM"]=old_pub
        m=result["manifest"]
        assert m.sealed is True
        assert m.tubzPath==tubz_path
        assert os.path.exists(tubz_path)
        # Missing key -> seal failure, not an unsigned "sealed" package.
        # Simulate a genuinely keyless environment: empty keystore dir via
        # the documented env override (env takes precedence over the fixture
        # keystore), no PEM env vars.
        empty_ks = tmp_path / "empty_keystore"
        empty_ks.mkdir()
        os.environ["MINICONCIERGE_KEYSTORE"] = str(empty_ks)
        os.environ.pop("MINICONCIERGE_PRIVATE_KEY_PEM", None)
        os.environ.pop("MINICONCIERGE_PUBLIC_KEY_PEM", None)
        from mini_concierge.forge.types import ForgeError
        try:
            with pytest.raises(ForgeError) as exc:
                await f["compiler"].compile(deliverable, f["resolve_adapter"], options={"tubzPath": str(tmp_path/"deliv2.tubz")})
        finally:
            os.environ.pop("MINICONCIERGE_KEYSTORE", None)
        assert exc.value.code=="SEAL_FAILED"
    asyncio.run(run())

def test_graphics_media_3d_cad_game():
    f=_forge()
    async def run():
        cases=[
            ArtifactSpec(id="vec", type="VectorScene", category="vector", format="svg", version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"width":200,"height":100,"primitives":[{"type":"rect","x":10,"y":10,"w":50,"h":50,"fill":"#f00"}]}), target=ArtifactTarget(format="svg"), dependencies=[], config={}, metadata={}, createdAt=0),
            ArtifactSpec(id="rast", type="RasterImage", category="raster", format="png", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="png"), dependencies=[], config={"width":32,"height":32}, metadata={}, createdAt=0),
            ArtifactSpec(id="aud", type="Audio", category="audio", format="wav", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="wav"), dependencies=[], config={"duration":2}, metadata={}, createdAt=0),
            ArtifactSpec(id="vid", type="Video", category="video", format="mp4", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="mp4"), dependencies=[], config={"width":640,"height":480,"fps":24,"duration":3}, metadata={}, createdAt=0),
            ArtifactSpec(id="mesh", type="Scene", category="three_d", format="glb", version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"name":"cube","objects":[{"name":"Cube","vertices":8,"faces":12}]}), target=ArtifactTarget(format="glb"), dependencies=[], config={}, metadata={}, createdAt=0),
            ArtifactSpec(id="part", type="Part", category="cad", format="step", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="step"), dependencies=[], config={"units":"mm"}, metadata={}, createdAt=0),
            ArtifactSpec(id="draw", type="Drawing", category="cad", format="dxf", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="dxf"), dependencies=[], config={}, metadata={}, createdAt=0),
        ]
        for spec in cases:
            adapter=f["adapters"].resolve(spec.type, spec.format)
            assert adapter, f"missing {spec.type}->{spec.format}"
            result=await adapter.execute(spec, {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode":"portable","dryRun":False, "permissions":[]})
            assert result["verification"].status=="passed"
        # game adapters portable: prefab has a real portable writer; uasset does
        # not (requires the Unreal Engine) and must fail closed, not fabricate.
        from mini_concierge.forge.types import ForgeError
        spec=ArtifactSpec(id="game-prefab", type="UnityAsset", category="game_unity", format="prefab", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="prefab"), dependencies=[], config={}, metadata={}, createdAt=0)
        adapter=f["adapters"].resolve("UnityAsset", "prefab")
        assert adapter
        result=await adapter.execute(spec, {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode":"portable","dryRun":False, "permissions":[]})
        assert result["bytes"]
        spec=ArtifactSpec(id="game-uasset", type="UnrealAsset", category="game_unreal", format="uasset", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="uasset"), dependencies=[], config={}, metadata={}, createdAt=0)
        adapter=f["adapters"].resolve("UnrealAsset", "uasset")
        assert adapter
        with pytest.raises(ForgeError) as exc:
            await adapter.execute(spec, {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode":"portable","dryRun":False, "permissions":[]})
        assert exc.value.code=="FORMAT_WRITER_UNAVAILABLE"
        # blender native vs portable: native needs the Blender engine (absent ->
        # explicit failure); portable has no .blend writer (requires Blender).
        spec=ArtifactSpec(id="blend", type="Scene", category="three_d", format="blend", version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"name":"scene"}), target=ArtifactTarget(format="blend"), dependencies=[], config={}, metadata={}, createdAt=0)
        adapter=f["adapters"].get("forge.blender.native")
        with pytest.raises(ForgeError):
            await adapter.execute(spec, {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode":"native","dryRun":False, "permissions":[]})
        with pytest.raises(ForgeError) as exc2:
            await adapter.execute(spec, {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode":"portable","dryRun":False, "permissions":[]})
        assert exc2.value.code=="FORMAT_WRITER_UNAVAILABLE"
    asyncio.run(run())
