"""Forge canonical tests — FORGE-01..10 verification."""
from __future__ import annotations

import asyncio

import pytest

from mini_concierge.forge import create_default_forge
from mini_concierge.forge.adapter_contract import build_execution_context, envelope_identity_hash
from mini_concierge.forge.hash_utils import canonical_hash, stable_stringify
from mini_concierge.forge.types import ArtifactDependency, ArtifactSource, ArtifactSpec, ArtifactTarget, DeliverableSpec


def _forge():
    return create_default_forge()

# P3 migration (explicit, per breaking-change record): every spec carries
# mission linkage, and every execution context is built through the contract
# choke point build_execution_context (hand-built ctx dicts are a bypass
# vector and are refused by ForgeAdapter.execute).
def _spec(**kw):
    kw.setdefault("mission_id", "test-mission")
    kw.setdefault("node_id", "test-node")
    return ArtifactSpec(**kw)

def _ctx(f, adapter, **kw):
    return build_execution_context(adapter, f["capability_states"], **kw)

# P3: adapter ids whose P0/P2 state is SIMULATION_TOKEN. Direct execute() in
# production mode is refused for these; the tests below pass
# simulation=True explicitly (non-production, honestly marked).
_SIMULATION_TOKEN_FORMATS = {"png", "jpeg", "webp", "wav", "mp4", "webm",
                             "gltf", "glb", "step", "prefab", "uasset",
                             "umap", "blend", "pdf", "xlsx", "docx", "pptx"}

# 1. canonical identity deterministic
def test_canonical_identity_deterministic():
    spec=_spec(id="a1", type="Dataset", category="data", format="csv", version="1.0.0", source=ArtifactSource(kind="inline", inlineData=[{"x":1}]), target=ArtifactTarget(format="csv"), dependencies=[], config={"columns":["x"]}, metadata={}, createdAt=123)
    h1=canonical_hash({"id": spec.id, "type": spec.type, "config": spec.config})
    h2=canonical_hash({"config": spec.config, "type": spec.type, "id": spec.id})
    assert h1==h2, "canonical hash must be deterministic regardless of key order"
    s1=stable_stringify({"b":2,"a":1})
    s2=stable_stringify({"a":1,"b":2})
    assert s1==s2

# 2. artifact hashes stable
def test_artifact_hashes_stable():
    spec=_spec(id="a2", type="Table", category="data", format="json", version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"hello":"world"}), target=ArtifactTarget(format="json"), dependencies=[], config={}, metadata={}, createdAt=0)
    h1=canonical_hash(spec.__dict__)
    h2=canonical_hash(spec.__dict__)
    assert h1==h2

# 3. manifests serialize deterministically
def test_manifests_deterministic():
    f=_forge()
    async def run():
        spec=_spec(id="m1", type="Dataset", category="data", format="json", version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"x": 1}), target=ArtifactTarget(format="json"), dependencies=[], config={}, metadata={}, createdAt=0)
        adapter=f["adapters"].resolve(spec.type, spec.format)
        r1=await adapter.execute(spec, _ctx(f, adapter))
        r2=await adapter.execute(spec, _ctx(f, adapter))
        assert r1["manifest"].outputHash==r2["manifest"].outputHash
        # P3 fix: determinism excludes wall-clock. Comparing createdAt was
        # always wrong (P3 §5.6: timestamps recorded, never hashed into
        # identity); the added envelope work only made the pre-existing
        # ms-boundary flake more visible. The envelope identity hash is the
        # canonical determinism measure.
        m1={k: v for k, v in r1["manifest"].__dict__.items() if k != "createdAt"}
        m2={k: v for k, v in r2["manifest"].__dict__.items() if k != "createdAt"}
        assert stable_stringify(m1)==stable_stringify(m2)
        assert envelope_identity_hash(r1["envelope"])==envelope_identity_hash(r2["envelope"])
    asyncio.run(run())

# 4. unsupported combination fails explicitly
def test_unsupported_combination_fails():
    f=_forge()
    spec=_spec(id="bad", type="Dataset", category="data", format="mp4", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="mp4"), dependencies=[], config={}, metadata={}, createdAt=0)
    from mini_concierge.forge.types import UnsupportedCombinationError
    # planner should raise
    with pytest.raises(UnsupportedCombinationError):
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
            spec=_spec(id=f"rcpt-{fmt}", type=typ, category="data", format=fmt, version="1.0.0", source=ArtifactSource(kind="inline", inlineData=[{"a":1}] if fmt in ("csv","json") else {"name":"demo"}), target=ArtifactTarget(format=fmt), dependencies=[], config={"title": fmt}, metadata={}, createdAt=0)
            # adjust scene/vector
            if typ=="Scene":
                spec=_spec(id=f"rcpt-{fmt}", type=typ, category="three_d", format=fmt, version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"name":"demo"}), target=ArtifactTarget(format=fmt), dependencies=[], config={}, metadata={}, createdAt=0)
            if typ=="VectorScene":
                spec=_spec(id=f"rcpt-{fmt}", type=typ, category="vector", format=fmt, version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"width":100,"height":100,"primitives":[]}), target=ArtifactTarget(format=fmt), dependencies=[], config={}, metadata={}, createdAt=0)
            if typ=="RasterImage":
                # P5: the png adapter is genuine (SVG -> raster); it fails closed
                # on missing input, so supply a minimal SVG scene.
                spec=_spec(id=f"rcpt-{fmt}", type=typ, category="raster", format=fmt, version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"width":64,"height":64,"primitives":[{"type":"circle","x":32,"y":32,"r":24,"fill":"#123456"}]}), target=ArtifactTarget(format=fmt), dependencies=[], config={"width":64,"height":64}, metadata={}, createdAt=0)
            if typ=="Report":
                spec=_spec(id=f"rcpt-{fmt}", type=typ, category="document", format=fmt, version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format=fmt), dependencies=[], config={"title":"R","body":"B"}, metadata={}, createdAt=0)
            if typ=="Video":
                spec=_spec(id=f"rcpt-{fmt}", type=typ, category="video", format=fmt, version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format=fmt), dependencies=[], config={"duration":1}, metadata={}, createdAt=0)
            if typ in ("Part","Drawing"):
                cat="cad"
                spec=_spec(id=f"rcpt-{fmt}", type=typ, category=cat, format=fmt, version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format=fmt), dependencies=[], config={}, metadata={}, createdAt=0)
            adapter=f["adapters"].resolve(spec.type, spec.format)
            assert adapter is not None, f"no adapter for {typ}->{fmt}"
            # P3: png/mp4 adapters are SIMULATION_TOKEN — explicit simulation
            # context (non-production, honestly marked).
            result=await adapter.execute(spec, _ctx(f, adapter, permissions=["read", "write"],
                                                   simulation=(fmt in _SIMULATION_TOKEN_FORMATS)))
            assert result["receipt"] is not None
            assert result["receipt"].receiptId.startswith("rcpt-")
            assert result["verification"].status=="passed"
    asyncio.run(run())

# Adapter contract: lifecycle, dry-run, idempotency, version pinning
def test_adapter_lifecycle_and_idempotency():
    f=_forge()
    async def run():
        spec=_spec(id="idem", type="Dataset", category="data", format="json", version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"x":42}), target=ArtifactTarget(format="json"), dependencies=[], config={}, metadata={}, createdAt=0)
        adapter=f["adapters"].resolve(spec.type, spec.format)
        # discover
        d=await adapter.discover()
        assert d["available"]
        # validate
        v=await adapter.validate(spec)
        assert v["valid"]
        # dry-run
        dr=await adapter.dry_run(spec, {"adapterId": adapter.id, "version": adapter.version, "schemaHash": adapter.schema_hash, "executionMode":"portable","dryRun":True, "permissions":[]})
        assert dr["wouldSucceed"]
        # execute twice -> same hash (idempotency)
        r1=await adapter.execute(spec, _ctx(f, adapter))
        r2=await adapter.execute(spec, _ctx(f, adapter))
        assert r1["manifest"].outputHash==r2["manifest"].outputHash
        assert r1["receipt"].outputHash==r2["receipt"].outputHash
    asyncio.run(run())

def test_capability_negotiation_and_pinning():
    f=_forge()
    # capability required fields
    for cap in f["adapters"].list():
        assert cap.adapterId and cap.version and cap.schemaHash and cap.inputArtifacts and cap.supportedFormats and cap.executionModes
    # pinning
    h1=f["adapters"].hash()
    h2=f["adapters"].hash()
    assert h1==h2
    # resolve failure
    assert f["adapters"].resolve("Dataset","mp4") is None

def test_format_registry_and_matrix():
    f=_forge()
    fm=f["format_registry"].list()
    assert len(fm) > 20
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
            _spec(id="cat", type="Dataset", category="data", format="csv", version="1.0.0", source=ArtifactSource(kind="inline", inlineData=[{"id":1,"name":"a"},{"id":2,"name":"b"}]), target=ArtifactTarget(format="csv"), dependencies=[], config={}, metadata={}, createdAt=0),
            _spec(id="rep", type="Report", category="document", format="pdf", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="pdf"), dependencies=[ArtifactDependency(artifactId="cat", type="Dataset", optional=False)], config={"title":"Catalog","body":"Hello"}, metadata={}, createdAt=0),
        ]
        deliverable=DeliverableSpec(deliverableId="deliv-1", name="test", artifacts=specs, permissions=["read","write"])
        # P3: the compiler now requires the capability registry (fail-closed
        # without it); pdf is SIMULATION_TOKEN → explicit simulation context.
        result=await f["compiler"].compile(deliverable, f["resolve_adapter"],
                                           capability_registry=f["capability_states"],
                                           simulation=True)
        m=result["manifest"]
        assert m.deliverableId=="deliv-1"
        assert set(m.artifactIds)=={"cat","rep"}
        assert m.sealed is True
        assert len(result["outputs"])==2
        assert all(o["verification"].status=="passed" for o in result["outputs"])
        assert len(m.receiptIds)==2
        # bundle deterministic
        b1=result["bundle"]
        r2=await f["compiler"].compile(deliverable, f["resolve_adapter"],
                                                           capability_registry=f["capability_states"],
                                                           simulation=True)
        assert b1==r2["bundle"]
        # replay
        rep=await f["compiler"].replay(deliverable, f["resolve_adapter"], m.outputHashes,
                                      capability_registry=f["capability_states"],
                                      simulation=True)
        assert rep["reproduced"]
    asyncio.run(run())

def test_graphics_media_3d_cad_game():
    f=_forge()
    async def run():
        cases=[
            _spec(id="vec", type="VectorScene", category="vector", format="svg", version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"width":200,"height":100,"primitives":[{"type":"rect","x":10,"y":10,"w":50,"h":50,"fill":"#f00"}]}), target=ArtifactTarget(format="svg"), dependencies=[], config={}, metadata={}, createdAt=0),
            _spec(id="rast", type="RasterImage", category="raster", format="png", version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"width":32,"height":32,"primitives":[{"type":"circle","x":16,"y":16,"r":12,"fill":"#123456"}]}), target=ArtifactTarget(format="png"), dependencies=[], config={"width":32,"height":32}, metadata={}, createdAt=0),
            _spec(id="aud", type="Audio", category="audio", format="wav", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="wav"), dependencies=[], config={"duration":2}, metadata={}, createdAt=0),
            _spec(id="vid", type="Video", category="video", format="mp4", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="mp4"), dependencies=[], config={"width":640,"height":480,"fps":24,"duration":3}, metadata={}, createdAt=0),
            _spec(id="mesh", type="Scene", category="three_d", format="glb", version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"name":"cube","objects":[{"name":"Cube","vertices":8,"faces":12}]}), target=ArtifactTarget(format="glb"), dependencies=[], config={}, metadata={}, createdAt=0),
            _spec(id="part", type="Part", category="cad", format="step", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="step"), dependencies=[], config={"units":"mm"}, metadata={}, createdAt=0),
            _spec(id="draw", type="Drawing", category="cad", format="dxf", version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format="dxf"), dependencies=[], config={}, metadata={}, createdAt=0),
        ]
        for spec in cases:
            adapter=f["adapters"].resolve(spec.type, spec.format)
            assert adapter, f"missing {spec.type}->{spec.format}"
            result=await adapter.execute(spec, _ctx(f, adapter, simulation=(spec.id in {"rast", "aud", "vid", "mesh", "part"})))
            assert result["verification"].status=="passed"
        # game adapters portable
        for fmt, typ in [("prefab","UnityAsset"),("uasset","UnrealAsset")]:
            spec=_spec(id=f"game-{fmt}", type=typ, category="game_unity" if typ.startswith("Unity") else "game_unreal", format=fmt, version="1.0.0", source=ArtifactSource(kind="inline"), target=ArtifactTarget(format=fmt), dependencies=[], config={}, metadata={}, createdAt=0)
            adapter=f["adapters"].resolve(typ, fmt)
            assert adapter
            result=await adapter.execute(spec, _ctx(f, adapter, simulation=True))
            assert result["bytes"]
        # blender native vs portable
        spec=_spec(id="blend", type="Scene", category="three_d", format="blend", version="1.0.0", source=ArtifactSource(kind="inline", inlineData={"name":"scene"}), target=ArtifactTarget(format="blend"), dependencies=[], config={}, metadata={}, createdAt=0)
        adapter=f["adapters"].get("forge.blender.native")
        r_native=await adapter.execute(spec, _ctx(f, adapter, execution_mode="native", simulation=True))
        r_port=await adapter.execute(spec, _ctx(f, adapter, simulation=True))
        assert r_native["bytes"] != r_port["bytes"]
    asyncio.run(run())
