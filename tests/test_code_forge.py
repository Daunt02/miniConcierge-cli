"""P4 Code Forge tests — MC-GAME-PRODUCTION-001-P4-CODE-FORGE-001.

Proves the brief §6 acceptance criteria for the four adapters:
- forge.code.gamedomain: GameSpec -> engine-neutral DomainModel (genuine normalization)
- forge.code.csharp: DomainModel -> C# source (13/13 components, byte-deterministic)
- forge.code.tests: DomainModel -> xUnit test sources (13/13 components)
- forge.code.project: DomainModel -> project manifest; Verify runs a REAL
  dotnet build + dotnet test and fails closed when the SDK is absent
  (no simulated compiles, no fake passes).

Honest-toolchain rule (brief §5.4): the compile/test gates invoke the real
SDK through subprocess. DOTNET_TIMEOUT_S bounds each invocation.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from mini_concierge.forge import create_default_forge
from mini_concierge.forge.adapter_contract import (
    build_execution_context,
    check_contract_conformance,
    validate_envelope,
)
from mini_concierge.forge.codegen import (
    KNOWN_COMPONENTS,
    assemble_project_files,
    build_project_manifest,
    canonical_hash,
    find_dotnet,
    generate_component_source,
    generate_test_source,
    normalize_game_spec,
)
from mini_concierge.forge.types import ArtifactSource, ArtifactSpec, ArtifactTarget, ForgeError

MISSION = "p4-test-mission"
NODE = "p4-test-node"

GAME_SPEC = {
    "game": "tower-defense-vertical-slice",
    "engine": "engine_neutral",
    "namespace": "TowerDefense.Core",
    "timestep": 0.05,
    "lives": 10,
    "tower": {"range": 5.0, "damage": 10.0, "fire_interval": 1.0, "projectile_speed": 12.0},
    "enemy": {"health": 30.0, "speed": 1.5, "reward": 5},
    "projectile": {"speed": 12.0, "hit_radius": 0.35, "max_range": 30.0},
    "path": {"waypoints": [[0, 0], [10, 0], [10, 10]]},
    "waves": [{"enemies": 5, "interval": 2.0}, {"enemies": 8, "interval": 1.5}],
}


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="module")
def forge():
    return create_default_forge()


@pytest.fixture(scope="module")
def domain_model():
    return normalize_game_spec(GAME_SPEC)


def _spec(adapter_id, type_, format_, source_data=None, config=None, **kw):
    kw.setdefault("mission_id", MISSION)
    kw.setdefault("node_id", NODE)
    kw.setdefault("id", f"p4-{type_.lower()}-{adapter_id.split('.')[-1]}")
    return ArtifactSpec(
        type=type_, category="software", format=format_, version="1.0.0",
        source=ArtifactSource(kind="inline", inlineData=source_data),
        target=ArtifactTarget(format=format_),
        config=config or {}, **kw)


def _ctx(forge, adapter_id):
    adapter = forge["adapters"].get(adapter_id)
    return adapter, build_execution_context(adapter, forge["capability_states"])


# --- 1. The four adapters are registered, described, and seeded at ARTIFACT_PRODUCING ---

def test_four_adapters_registered_and_classified(forge):
    for aid in ("forge.code.gamedomain", "forge.code.csharp", "forge.code.tests", "forge.code.project"):
        assert forge["adapters"].get(aid) is not None, f"{aid} not registered"
        rec = forge["capability_states"].get(aid)
        assert rec is not None, f"{aid} has no capability record"
        # P4 completion is not acceptance: nothing may be promoted on "looks done".
        assert rec.state == "ARTIFACT_PRODUCING", f"{aid} state={rec.state}"
        assert rec.state != "VERIFIED", f"{aid} must not be self-promoted to VERIFIED"


def test_contract_conformance_four_adapters(forge):
    for aid in ("forge.code.gamedomain", "forge.code.csharp", "forge.code.tests", "forge.code.project"):
        report = check_contract_conformance(forge["adapters"].get(aid))
        assert report["valid"], f"{aid} conformance errors: {report['errors']}"


# --- 2. GameSpec validation: fail-closed normalization ---

def test_game_spec_normalizes_to_canonical_domain_model(domain_model):
    assert domain_model["domain"] == "tower-defense-core"
    assert domain_model["namespace"] == "TowerDefense.Core"
    assert sorted(domain_model["components"]) == sorted(KNOWN_COMPONENTS)
    assert len(KNOWN_COMPONENTS) == 13
    # Canonical form: sorted keys; engine is consumed by validation (must be
    # engine_neutral) and does not leak into the engine-neutral model.
    assert list(domain_model.keys()) == sorted(domain_model.keys())
    assert "engine" not in domain_model
    assert domain_model["game"] == "tower-defense-vertical-slice"


@pytest.mark.parametrize("mutate,code", [
    (lambda s: {k: v for k, v in s.items() if k != "tower"}, "INVALID_GAME_SPEC"),
    (lambda s: {**s, "engine": "unity"}, "INVALID_GAME_SPEC"),
    (lambda s: {**s, "path": {"waypoints": [[0, 0]]}}, "INVALID_GAME_SPEC"),
    (lambda s: {**s, "waves": []}, "INVALID_GAME_SPEC"),
    (lambda s: {**s, "lives": 0}, "INVALID_GAME_SPEC"),
    (lambda s: {**s, "timestep": -1.0}, "INVALID_GAME_SPEC"),
    (lambda s: {**s, "components": ["Tower", "Tower"]}, "INVALID_GAME_SPEC"),
    (lambda s: {**s, "components": ["Tower", "DeathStar"]}, "INVALID_GAME_SPEC"),
])
def test_game_spec_fail_closed(mutate, code):
    with pytest.raises(ForgeError) as ei:
        normalize_game_spec(mutate(dict(GAME_SPEC)))
    assert ei.value.code == code


# --- 3. Generation matrix: 13 components x (csharp + tests) ---

@pytest.mark.parametrize("component", sorted(KNOWN_COMPONENTS))
def test_component_source_generates(component, domain_model):
    src = generate_component_source(domain_model, component)
    assert len(src) > 200, f"{component}: suspiciously small"
    assert f"namespace {domain_model['namespace']};" in src
    assert f"class {component}" in src or f"struct {component}" in src
    assert src.count("{") == src.count("}"), f"{component}: unbalanced braces"
    for marker in ("TODO", "PLACEHOLDER", "SIMULATION", "NotImplementedException"):
        assert marker not in src, f"{component}: stub marker {marker}"


@pytest.mark.parametrize("component", sorted(KNOWN_COMPONENTS))
def test_test_source_generates(component, domain_model):
    src = generate_test_source(domain_model, component)
    assert "using Xunit;" in src
    assert "[Fact]" in src
    assert f"class {component}Tests" in src
    assert src.count("{") == src.count("}")


def test_unknown_component_fail_closed(domain_model):
    with pytest.raises(ForgeError) as ei:
        generate_component_source(domain_model, "DeathStar")
    assert ei.value.code == "UNKNOWN_COMPONENT"
    with pytest.raises(ForgeError) as ei2:
        generate_test_source(domain_model, "DeathStar")
    assert ei2.value.code == "UNKNOWN_COMPONENT"


# --- 4. Determinism: same spec -> byte-identical output ---

def test_generation_is_deterministic(domain_model):
    first = {c: generate_component_source(domain_model, c) for c in KNOWN_COMPONENTS}
    second = {c: generate_component_source(domain_model, c) for c in KNOWN_COMPONENTS}
    assert first == second
    first_t = {c: generate_test_source(domain_model, c) for c in KNOWN_COMPONENTS}
    second_t = {c: generate_test_source(domain_model, c) for c in KNOWN_COMPONENTS}
    assert first_t == second_t


def test_generation_ignores_spec_key_order():
    shuffled = json.loads(json.dumps(GAME_SPEC, sort_keys=False))
    keys = list(shuffled.keys())
    reordered = {k: shuffled[k] for k in reversed(keys)}
    a = assemble_project_files(normalize_game_spec(GAME_SPEC))
    b = assemble_project_files(normalize_game_spec(reordered))
    assert a == b, "key order must not affect generated output"


def test_project_assembly_complete(domain_model):
    files = assemble_project_files(domain_model)
    assert len(files) == 30  # 13 core + core csproj + 13 tests + test csproj + runner csproj + runner Program
    assert "TowerDefense.Core/TowerDefense.Core.csproj" in files
    assert "TowerDefense.Tests/TowerDefense.Tests.csproj" in files
    assert "TowerDefense.TestRunner/TowerDefense.TestRunner.csproj" in files
    assert "TowerDefense.TestRunner/Program.cs" in files
    for c in KNOWN_COMPONENTS:
        assert f"TowerDefense.Core/{c}.cs" in files
        assert f"TowerDefense.Tests/{c}Tests.cs" in files
    manifest = build_project_manifest(domain_model, files)
    assert len(manifest["files"]) == 30
    for rel in files:
        assert manifest["file_hashes"][rel] == canonical_hash(files[rel])


# --- 5. Adapter execution: full P3 envelope on every output ---

def test_gamedomain_execute_envelope(forge):
    adapter, ctx = _ctx(forge, "forge.code.gamedomain")
    spec = _spec("forge.code.gamedomain", "GameSpec", "json", source_data=GAME_SPEC)
    result = _run(adapter.execute(spec, ctx))
    envelope = result["envelope"]
    check = validate_envelope(envelope)
    assert check["valid"], check["errors"]
    model = json.loads(result["bytes"].decode("utf-8"))
    assert model["domain"] == "tower-defense-core"
    assert result["verification"].status == "passed"
    assert envelope.capability_state == "ARTIFACT_PRODUCING"


def test_csharp_execute_envelope_per_component(forge, domain_model):
    adapter, ctx = _ctx(forge, "forge.code.csharp")
    for component in sorted(KNOWN_COMPONENTS):
        spec = _spec("forge.code.csharp", "DomainModel", "cs",
                     source_data=domain_model,
                     config={"component": component},
                     id=f"p4-csharp-{component.lower()}")
        result = _run(adapter.execute(spec, ctx))
        check = validate_envelope(result["envelope"])
        assert check["valid"], f"{component}: {check['errors']}"
        text = result["bytes"].decode("utf-8")
        assert f"class {component}" in text or f"struct {component}" in text
        assert result["verification"].status == "passed"


def test_tests_execute_envelope_per_component(forge, domain_model):
    adapter, ctx = _ctx(forge, "forge.code.tests")
    for component in sorted(KNOWN_COMPONENTS):
        spec = _spec("forge.code.tests", "DomainModel", "cs",
                     source_data=domain_model,
                     config={"component": component},
                     id=f"p4-tests-{component.lower()}")
        result = _run(adapter.execute(spec, ctx))
        check = validate_envelope(result["envelope"])
        assert check["valid"], f"{component}: {check['errors']}"
        assert "[Fact]" in result["bytes"].decode("utf-8")
        assert result["verification"].status == "passed"


def test_csharp_missing_component_fail_closed(forge, domain_model):
    adapter, ctx = _ctx(forge, "forge.code.csharp")
    spec = _spec("forge.code.csharp", "DomainModel", "cs", source_data=domain_model, config={})
    with pytest.raises(ForgeError) as ei:
        _run(adapter.execute(spec, ctx))
    assert ei.value.code == "MISSING_COMPONENT"


def test_gamedomain_missing_spec_fail_closed(forge):
    adapter, ctx = _ctx(forge, "forge.code.gamedomain")
    spec = _spec("forge.code.gamedomain", "GameSpec", "json", source_data=None, config={})
    with pytest.raises(ForgeError) as ei:
        _run(adapter.execute(spec, ctx))
    assert ei.value.code == "MISSING_GAME_SPEC"


# --- 6. Project adapter: manifest + real toolchain gates ---

@pytest.mark.skipif(find_dotnet() is None, reason="dotnet SDK absent: real toolchain gate skipped")
def test_project_execute_manifest_envelope(forge, domain_model):
    adapter, ctx = _ctx(forge, "forge.code.project")
    spec = _spec("forge.code.project", "DomainModel", "json", source_data=domain_model)
    result = _run(adapter.execute(spec, ctx))
    check = validate_envelope(result["envelope"])
    assert check["valid"], check["errors"]
    manifest = json.loads(result["bytes"].decode("utf-8"))
    assert len(manifest["files"]) == 30
    assert result["verification"].status == "passed"
    names = {c.name for c in result["verification"].checks}
    assert "manifest-file-list" in names and "manifest-hashes-match" in names


def test_project_verify_toolchain_absent_fail_closed(forge, domain_model, monkeypatch):
    """FORGE_DOTNET_PATH -> nonexistent: gates fail honestly, never fake-pass."""
    monkeypatch.setenv("FORGE_DOTNET_PATH", "/nonexistent-p4/dotnet")
    assert find_dotnet() is None
    adapter, ctx = _ctx(forge, "forge.code.project")
    spec = _spec("forge.code.project", "DomainModel", "json", source_data=domain_model)
    with pytest.raises(ForgeError) as ei:
        _run(adapter.execute(spec, ctx))
    assert ei.value.code == "VERIFICATION_FAILED"
    # materialize() alone still produces the genuine manifest; only Verify gates fail.
    data = _run(adapter.materialize(spec, ctx))
    manifest = json.loads(data.decode("utf-8"))
    assert len(manifest["files"]) == 30


@pytest.mark.skipif(find_dotnet() is None, reason="dotnet SDK absent: real toolchain gate skipped")
def test_project_real_build_and_test(forge, domain_model):
    """Honest toolchain: REAL `dotnet build` + `dotnet test` on the generated project."""
    adapter, ctx = _ctx(forge, "forge.code.project")
    spec = _spec("forge.code.project", "DomainModel", "json", source_data=domain_model,
                 id="p4-codeproject-real-toolchain")
    result = _run(adapter.execute(spec, ctx))
    assert result["verification"].status == "passed"
    by_name = {c.name: c for c in result["verification"].checks}
    assert by_name["dotnet-build"].status == "passed", by_name["dotnet-build"].actual
    assert by_name["dotnet-test"].status == "passed", by_name["dotnet-test"].actual
    assert "0 failed" in by_name["dotnet-test"].actual, by_name["dotnet-test"].actual
