"""P3 Artifact Contract tests — MC-GAME-PRODUCTION-001-P3-ARTIFACT-CONTRACT-001.

Proves the brief §7 acceptance criteria:
- adapter.execute() returns a complete 11-field (+2 extension) envelope;
  the validator rejects incomplete envelopes (negative matrix).
- No bypass: direct adapter.execute() on SIMULATION_TOKEN in production
  mode is refused with a machine-readable reason.
- Explicit simulation context permits execution; the envelope is marked
  non-production (production_pathway=False), honestly carrying the
  SIMULATION_TOKEN state (no silent promotion).
- mission_id/node_id flow spec → manifest → receipt; verification ↔ receipt
  linkage validates in both directions.
- Envelope identity hashing is deterministic (timestamps excluded).
- Describe/Execute/Verify conformance is machine-checkable for all 33 adapters.
"""
from __future__ import annotations

import asyncio
from dataclasses import asdict, replace

import pytest

from mini_concierge.forge import create_default_forge
from mini_concierge.forge.adapter_contract import (
    build_execution_context,
    check_contract_conformance,
    describe_adapter,
    envelope_identity_hash,
    receipt_identity_hash,
    validate_envelope,
    validate_envelope_linkage,
)
from mini_concierge.forge.types import (
    ARTIFACT_ENVELOPE_CONTRACT_VERSION,
    ENVELOPE_REQUIRED_FIELDS,
    ArtifactEnvelope,
    ArtifactSource,
    ArtifactSpec,
    ArtifactTarget,
    ForgeError,
)


def _forge():
    return create_default_forge()


def _spec(**kw):
    kw.setdefault("mission_id", "p3-test-mission")
    kw.setdefault("node_id", "p3-test-node")
    return ArtifactSpec(**kw)


def _csv_spec(**kw):
    kw.setdefault("id", "env-csv")
    return _spec(type="Dataset", category="data", format="csv",
                 version="1.0.0",
                 source=ArtifactSource(kind="inline", inlineData=[{"x": 1}]),
                 target=ArtifactTarget(format="csv"),
                 config={"columns": ["x"]}, **kw)


def _run(coro):
    return asyncio.run(coro)


# 1. Envelope completeness: every field present and well-formed.
def test_envelope_complete_on_genuine_adapter():
    f = _forge()
    async def run():
        adapter = f["adapters"].resolve("Dataset", "csv")
        result = await adapter.execute(_csv_spec(), build_execution_context(adapter, f["capability_states"]))
        env = result["envelope"]
        assert isinstance(env, ArtifactEnvelope)
        check = validate_envelope(env)
        assert check["valid"], check["errors"]
        data = asdict(env)
        for field_name in ENVELOPE_REQUIRED_FIELDS:
            assert field_name in data, f"missing canonical field {field_name}"
        assert data["capability_state"] == "ARTIFACT_PRODUCING"
        assert data["production_pathway"] is True
        assert data["mission_id"] == "p3-test-mission"
        assert data["node_id"] == "p3-test-node"
        assert data["schema"]["contract_version"] == ARTIFACT_ENVELOPE_CONTRACT_VERSION
        assert set(data["input_hashes"]) == {"source", "config", "dependencies"}
    _run(run())


# 2. Negative matrix: each required field broken → validator rejects.
def test_envelope_validator_rejects_incomplete():
    f = _forge()
    async def run():
        adapter = f["adapters"].resolve("Dataset", "csv")
        result = await adapter.execute(_csv_spec(), build_execution_context(adapter, f["capability_states"]))
        good = asdict(result["envelope"])
        cases = []
        for field_name in ENVELOPE_REQUIRED_FIELDS:
            bad = dict(good)
            bad[field_name] = "" if isinstance(good[field_name], str) else {} if isinstance(good[field_name], dict) else 0
            cases.append((f"empty {field_name}", bad))
        bad_hash = dict(good)
        bad_hash["output_hash"] = "not-a-hash"
        cases.append(("malformed output_hash", bad_hash))
        bad_state = dict(good)
        bad_state["capability_state"] = "MAKE_BELIEVE"
        cases.append(("unknown capability_state", bad_state))
        bad_schema = dict(good)
        bad_schema["schema"] = dict(good["schema"])
        bad_schema["schema"]["contract_version"] = "0.0.0"
        cases.append(("wrong contract_version", bad_schema))
        bad_ts = dict(good)
        bad_ts["timestamp"] = 0
        cases.append(("zero timestamp", bad_ts))
        for label, bad in cases:
            env = ArtifactEnvelope(**bad)
            check = validate_envelope(env)
            assert not check["valid"], f"validator accepted {label}: {bad}"
            assert check["errors"], f"no errors reported for {label}"
        # non-envelope input fails closed too
        check = validate_envelope({"not": "an envelope"})
        assert not check["valid"]
    _run(run())


# 3. No-bypass proof: direct execute() on SIMULATION_TOKEN in production mode.
def test_no_bypass_simulation_token_blocked_direct():
    f = _forge()
    async def run():
        png = f["adapters"].resolve("RasterImage", "png")
        spec = _spec(id="nb-png", type="RasterImage", category="raster", format="png",
                     version="1.0.0", source=ArtifactSource(kind="inline"),
                     target=ArtifactTarget(format="png"), config={"width": 8, "height": 8})
        ctx = build_execution_context(png, f["capability_states"])  # production mode
        with pytest.raises(ForgeError) as exc:
            await png.execute(spec, ctx)
        assert exc.value.code == "SIMULATION_TOKEN_BLOCKED"
        assert "SIMULATION_TOKEN" in str(exc.value)  # machine-readable reason
    _run(run())


# 4. Simulation context: permitted, honestly marked non-production.
def test_simulation_context_permitted_and_marked():
    f = _forge()
    async def run():
        png = f["adapters"].resolve("RasterImage", "png")
        spec = _spec(id="sim-png", type="RasterImage", category="raster", format="png",
                     version="1.0.0",
                     source=ArtifactSource(kind="inline", inlineData={
                         "width": 8, "height": 8, "primitives": [
                             {"type": "circle", "x": 4, "y": 4, "r": 3,
                              "fill": "#123456"}]}),
                     target=ArtifactTarget(format="png"), config={"width": 8, "height": 8})
        ctx = build_execution_context(png, f["capability_states"], simulation=True)
        result = await png.execute(spec, ctx)
        env = result["envelope"]
        assert validate_envelope(env)["valid"]
        assert env.production_pathway is False, "simulation output must be marked non-production"
        assert env.capability_state == "SIMULATION_TOKEN", "no silent promotion"
        assert result["manifest"].production_pathway is False
    _run(run())


# 5. Missing mission linkage → fail closed (fail-closed defaults).
def test_missing_mission_linkage_fails_closed():
    f = _forge()
    async def run():
        adapter = f["adapters"].resolve("Dataset", "csv")
        ctx = build_execution_context(adapter, f["capability_states"])
        for kw in ({"mission_id": None}, {"node_id": None}, {"mission_id": "", "node_id": ""}):
            base = {"id": "m", "type": "Dataset", "category": "data", "format": "csv",
                    "version": "1.0.0", "source": ArtifactSource(kind="inline", inlineData=[1]),
                    "target": ArtifactTarget(format="csv")}
            spec = ArtifactSpec(**{**base, "mission_id": "x", "node_id": "y", **kw})
            with pytest.raises(ForgeError) as exc:
                await adapter.execute(spec, ctx)
            assert exc.value.code == "ENVELOPE_INCOMPLETE"
    _run(run())


# 6. No capability registry in context → fail closed (no bypass via hand-built ctx).
def test_no_registry_fails_closed():
    f = _forge()
    async def run():
        adapter = f["adapters"].resolve("Dataset", "csv")
        with pytest.raises(ForgeError) as exc:
            await adapter.execute(_csv_spec(), {"simulation": False})
        assert exc.value.code == "NO_CAPABILITY_REGISTRY"
    _run(run())


# 7. Adapter with no state record → fail closed.
def test_no_state_record_fails_closed():
    f = _forge()
    async def run():
        adapter = f["adapters"].resolve("Dataset", "csv")
        class EmptyRegistry:
            def get(self, _aid):
                return None
        ctx = build_execution_context(adapter, EmptyRegistry())
        with pytest.raises(ForgeError) as exc:
            await adapter.execute(_csv_spec(), ctx)
        assert exc.value.code == "NO_CAPABILITY_RECORD"
    _run(run())


# 8. Linkage validation, both directions + tamper cases.
def test_linkage_validates_both_directions():
    f = _forge()
    async def run():
        adapter = f["adapters"].resolve("Dataset", "csv")
        result = await adapter.execute(_csv_spec(), build_execution_context(adapter, f["capability_states"]))
        env, receipt, verification = result["envelope"], result["receipt"], result["verification"]
        ok = validate_envelope_linkage(env, receipt, verification)
        assert ok["valid"], ok["errors"]
        # tamper: receipt pointing at a different artifact
        bad_receipt = replace(receipt, artifactId="other-artifact")
        bad = validate_envelope_linkage(env, bad_receipt, verification)
        assert not bad["valid"]
        # tamper: envelope receipt reference rewritten
        bad_env_dict = asdict(env)
        bad_env_dict["verification_receipt"] = dict(bad_env_dict["verification_receipt"])
        bad_env_dict["verification_receipt"]["receipt_id"] = "rcpt-forged"
        bad_env = ArtifactEnvelope(**bad_env_dict)
        bad2 = validate_envelope_linkage(bad_env, receipt, verification)
        assert not bad2["valid"]
        # tamper: verification output hash mismatch
        bad_ver = replace(verification, outputHash="0" * 64)
        bad3 = validate_envelope_linkage(env, receipt, bad_ver)
        assert not bad3["valid"]
    _run(run())


# 9. mission_id/node_id flow spec → manifest → receipt.
def test_mission_linkage_flows_through():
    f = _forge()
    async def run():
        adapter = f["adapters"].resolve("Dataset", "csv")
        spec = _csv_spec(mission_id="mission-9", node_id="node-9")
        result = await adapter.execute(spec, build_execution_context(adapter, f["capability_states"]))
        assert result["manifest"].mission_id == "mission-9"
        assert result["manifest"].node_id == "node-9"
        assert result["receipt"].mission_id == "mission-9"
        assert result["receipt"].node_id == "node-9"
        assert result["envelope"].mission_id == "mission-9"
        assert result["envelope"].node_id == "node-9"
    _run(run())


# 10. Envelope identity hash determinism (timestamps excluded).
def test_envelope_identity_hash_deterministic():
    f = _forge()
    async def run():
        adapter = f["adapters"].resolve("Dataset", "csv")
        ctx = build_execution_context(adapter, f["capability_states"])
        r1 = await adapter.execute(_csv_spec(id="det"), ctx)
        r2 = await adapter.execute(_csv_spec(id="det"), ctx)
        h1 = envelope_identity_hash(r1["envelope"])
        h2 = envelope_identity_hash(r2["envelope"])
        assert h1 == h2, "identity hash must be deterministic across executions"
        assert len(h1) == 64
        # timestamps differ in wall-clock but never enter the hash
        d1, d2 = asdict(r1["envelope"]), asdict(r2["envelope"])
        d1.pop("timestamp")
        d2.pop("timestamp")
        assert d1 == d2
        # receipt identity hash likewise excludes timestamp+signature
        assert receipt_identity_hash(r1["receipt"]) == receipt_identity_hash(r2["receipt"])
    _run(run())


# 11. Describe/Execute/Verify conformance for all 29 registered adapters.
def test_contract_conformance_all_adapters():
    f = _forge()
    failures = []
    for aid in f["adapters"].adapter_ids():
        adapter = f["adapters"].get(aid)
        check = check_contract_conformance(adapter)
        if not check["valid"]:
            failures.append((aid, check["errors"]))
    assert not failures, f"non-conformant adapters: {failures}"
    assert len(f["adapters"].adapter_ids()) == 33  # 29 (P3) + 4 (P4 code forge)


# 12. describe_adapter returns the machine-readable contract description.
def test_describe_adapter():
    f = _forge()
    adapter = f["adapters"].resolve("Dataset", "csv")
    desc = describe_adapter(adapter)
    assert desc["adapter_id"] == "forge.data.csv"
    assert desc["stages"] == ["describe", "execute", "verify"]
    assert desc["contract_version"] == ARTIFACT_ENVELOPE_CONTRACT_VERSION


# 13. build_execution_context is the single choke point (shape test).
def test_build_execution_context_shape():
    f = _forge()
    adapter = f["adapters"].resolve("Dataset", "csv")
    ctx = build_execution_context(adapter, f["capability_states"])
    assert ctx["capabilityRegistry"] is f["capability_states"]
    assert ctx["simulation"] is False
    assert ctx["dryRun"] is False
    ctx2 = build_execution_context(adapter, f["capability_states"], simulation=True,
                                   execution_mode="native", permissions=["read"])
    assert ctx2["simulation"] is True
    assert ctx2["executionMode"] == "native"
    assert ctx2["permissions"] == ["read"]
