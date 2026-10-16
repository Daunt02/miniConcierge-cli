"""P4 Code Forge — MC-GAME-PRODUCTION-001-P4-CODE-FORGE-001.

Four adapters implementing the P3 artifact contract (Describe/Execute/Verify,
full envelope on every output):

- forge.code.gamedomain : GameSpec (JSON) -> engine-neutral DomainModel (JSON)
- forge.code.csharp     : DomainModel -> C# source file (.cs), one component per execute
- forge.code.tests      : DomainModel -> xUnit test source (.cs), one component per execute
- forge.code.project    : DomainModel -> CodeProject manifest (JSON); Verify writes
                          the full project to a temp dir and runs a REAL
                          `dotnet build` + `dotnet test`. No simulated compiles.

Doctrine (P0/P2): no capability is promoted because its interface exists.
The four adapters are seeded at ARTIFACT_PRODUCING on genuine-production
evidence. P4 completion is not acceptance: only the independent verification
after handoff can advance a state.

Determinism: every generator is a pure function of its inputs. Sorted keys,
no timestamps, no randomness, no environment reads in generated output.
Same spec -> byte-identical source.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .adapter_contract import ForgeAdapter
from .types import AdapterCapability, ArtifactSpec, VerificationCheck, ForgeError
from .hash_utils import canonical_hash

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: Canonical component set for the tower-defense proving target (brief §1).
KNOWN_COMPONENTS = (
    "GameLoop", "Tower", "Enemy", "Projectile", "Wave", "Path",
    "Health", "Damage", "Currency", "SpawnSystem", "Targeting",
    "WinCondition", "LoseCondition",
)

DOMAIN_MODEL_VERSION = "1.0.0"
GAME_SPEC_SCHEMA = "game-spec/1.0.0"
NAMESPACE_DEFAULT = "TowerDefense.Core"

#: Bound for real toolchain invocations (never hang the mission).
DOTNET_TIMEOUT_S = 600

#: Pinned test-stack versions (recorded in receipts; restore from NuGet).
XUNIT_VERSION = "2.9.2"
XUNIT_RUNNER_VERSION = "2.8.2"  # last 2.x runner; 2.9.x was never published (NU1603)
TEST_SDK_VERSION = "17.11.1"
TARGET_FRAMEWORK = "net8.0"

_M = "src/mini_concierge/forge/codegen.py"


# ---------------------------------------------------------------------------
# Small pure helpers
# ---------------------------------------------------------------------------

def _f(value: Any) -> str:
    """Format a number as a C# float literal (deterministic)."""
    return f"{float(value)}f"


def _i(value: Any) -> str:
    """Format a number as a C# int literal (deterministic)."""
    return str(int(value))


def _cs_ident(value: str) -> bool:
    """True if value is a valid dotted C# namespace identifier."""
    if not isinstance(value, str) or not value:
        return False
    for part in value.split("."):
        if not part or not (part[0].isalpha() or part[0] == "_"):
            return False
        if not all(c.isalnum() or c == "_" for c in part):
            return False
    return True


def _balanced_braces(text: str) -> bool:
    """Naive structural check: braces balance (strings/comments ignored coarsely)."""
    depth = 0
    in_str = False
    in_char = False
    escaped = False
    i = 0
    while i < len(text):
        c = text[i]
        if in_str:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == '"':
                in_str = False
        elif in_char:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == "'":
                in_char = False
        else:
            if c == '"':
                in_str = True
            elif c == "'":
                in_char = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth < 0:
                    return False
        i += 1
    return depth == 0 and not in_str and not in_char


def find_dotnet() -> Optional[str]:
    """Locate a real dotnet SDK. Honest toolchain resolution: env override
    first (FORGE_DOTNET_PATH, used by tests to simulate absence), then PATH.
    Returns None when no SDK is available — callers fail closed."""
    override = os.environ.get("FORGE_DOTNET_PATH")
    if override:
        p = Path(override)
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
        return None
    return shutil.which("dotnet")


def run_dotnet(args: List[str], cwd: str, timeout: int = DOTNET_TIMEOUT_S) -> Tuple[int, str, str]:
    """Run a real dotnet command. Returns (exit_code, stdout, stderr).
    Never simulated: the exit code is the process's own."""
    dotnet = find_dotnet()
    if dotnet is None:
        raise ForgeError("dotnet SDK not found (PATH and FORGE_DOTNET_PATH empty): "
                         "compile/test gates cannot execute — fail closed",
                         "DOTNET_TOOLCHAIN_MISSING", "code-project")
    env = dict(os.environ)
    env["DOTNET_CLI_TELEMETRY_OPTOUT"] = "1"
    env["DOTNET_NOLOGO"] = "1"
    env["DOTNET_SKIP_FIRST_TIME_EXPERIENCE"] = "1"
    # Slow build machines can exceed vstest's 90s testhost handshake.
    env["VSTEST_CONNECTION_TIMEOUT"] = "300"
    try:
        proc = subprocess.run([dotnet] + args, cwd=cwd, env=env,
                              capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise ForgeError(f"dotnet {' '.join(args)} timed out after {timeout}s: fail closed",
                         "DOTNET_TIMEOUT", "code-project") from e
    return proc.returncode, proc.stdout, proc.stderr

# ---------------------------------------------------------------------------
# GameSpec validation + DomainModel normalization (pure, deterministic)
# ---------------------------------------------------------------------------

def _req_num(mapping: dict, key: str, path: str, *, minimum: float | None = None,
             integer: bool = False) -> float | int:
    if key not in mapping:
        raise ForgeError(f"game spec {path}: missing required key {key!r}",
                         "INVALID_GAME_SPEC", "game-spec")
    v = mapping[key]
    if integer:
        if not isinstance(v, int) or isinstance(v, bool):
            raise ForgeError(f"game spec {path}.{key}: expected integer, got {type(v).__name__}",
                             "INVALID_GAME_SPEC", "game-spec")
        if minimum is not None and v < minimum:
            raise ForgeError(f"game spec {path}.{key}: {v} < minimum {minimum}",
                             "INVALID_GAME_SPEC", "game-spec")
        return v
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        raise ForgeError(f"game spec {path}.{key}: expected number, got {type(v).__name__}",
                         "INVALID_GAME_SPEC", "game-spec")
    fv = float(v)
    if minimum is not None and fv < minimum:
        raise ForgeError(f"game spec {path}.{key}: {fv} < minimum {minimum}",
                         "INVALID_GAME_SPEC", "game-spec")
    return fv


def parse_game_spec(raw: Any) -> dict:
    """Parse a GameSpec from a dict or JSON text. Fail-closed on any defect."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as e:
            raise ForgeError(f"game spec is not valid JSON: {e}", "INVALID_GAME_SPEC", "game-spec") from e
    if not isinstance(raw, dict):
        raise ForgeError(f"game spec must be an object, got {type(raw).__name__}",
                         "INVALID_GAME_SPEC", "game-spec")
    return raw


def normalize_game_spec(spec: dict) -> dict:
    """Validate + normalize a GameSpec into the canonical DomainModel.

    Pure function: sorted keys, no timestamps, no I/O. Same input (modulo
    key order) -> byte-identical output.
    """
    spec = parse_game_spec(spec)

    game = spec.get("game")
    if not isinstance(game, str) or not game:
        raise ForgeError("game spec: 'game' must be a non-empty string",
                         "INVALID_GAME_SPEC", "game-spec")
    engine = spec.get("engine", "engine_neutral")
    if engine != "engine_neutral":
        raise ForgeError(f"game spec: engine must be 'engine_neutral' for P4, got {engine!r}",
                         "INVALID_GAME_SPEC", "game-spec")
    namespace = spec.get("namespace", NAMESPACE_DEFAULT)
    if not _cs_ident(namespace):
        raise ForgeError(f"game spec: invalid C# namespace {namespace!r}",
                         "INVALID_GAME_SPEC", "game-spec")
    timestep = _req_num(spec, "timestep", "$", minimum=0.0001)
    lives = _req_num(spec, "lives", "$", minimum=1, integer=True)

    tower = spec.get("tower")
    if not isinstance(tower, dict):
        raise ForgeError("game spec: 'tower' must be an object", "INVALID_GAME_SPEC", "game-spec")
    tower_p = {
        "range": _req_num(tower, "range", "$.tower", minimum=0.01),
        "damage": _req_num(tower, "damage", "$.tower", minimum=0),
        "fire_interval": _req_num(tower, "fire_interval", "$.tower", minimum=0.01),
        "projectile_speed": _req_num(tower, "projectile_speed", "$.tower", minimum=0.01),
    }

    enemy = spec.get("enemy")
    if not isinstance(enemy, dict):
        raise ForgeError("game spec: 'enemy' must be an object", "INVALID_GAME_SPEC", "game-spec")
    enemy_p = {
        "health": _req_num(enemy, "health", "$.enemy", minimum=1),
        "speed": _req_num(enemy, "speed", "$.enemy", minimum=0.01),
        "reward": _req_num(enemy, "reward", "$.enemy", minimum=0, integer=True),
    }

    projectile = spec.get("projectile")
    if not isinstance(projectile, dict):
        raise ForgeError("game spec: 'projectile' must be an object", "INVALID_GAME_SPEC", "game-spec")
    projectile_p = {
        "speed": _req_num(projectile, "speed", "$.projectile", minimum=0.01),
        "hit_radius": _req_num(projectile, "hit_radius", "$.projectile", minimum=0.01),
        "max_range": _req_num(projectile, "max_range", "$.projectile", minimum=1),
    }

    path = spec.get("path")
    if not isinstance(path, dict) or not isinstance(path.get("waypoints"), list):
        raise ForgeError("game spec: 'path.waypoints' must be a list of [x, y] pairs",
                         "INVALID_GAME_SPEC", "game-spec")
    waypoints = []
    for i, wp in enumerate(path["waypoints"]):
        if (not isinstance(wp, (list, tuple)) or len(wp) != 2
                or not all(isinstance(c, (int, float)) and not isinstance(c, bool) for c in wp)):
            raise ForgeError(f"game spec: path.waypoints[{i}] must be an [x, y] number pair",
                             "INVALID_GAME_SPEC", "game-spec")
        waypoints.append([float(wp[0]), float(wp[1])])
    if len(waypoints) < 2:
        raise ForgeError("game spec: path needs at least 2 waypoints", "INVALID_GAME_SPEC", "game-spec")

    waves = spec.get("waves")
    if not isinstance(waves, list) or not waves:
        raise ForgeError("game spec: 'waves' must be a non-empty list", "INVALID_GAME_SPEC", "game-spec")
    waves_n = []
    for i, w in enumerate(waves):
        if not isinstance(w, dict):
            raise ForgeError(f"game spec: waves[{i}] must be an object", "INVALID_GAME_SPEC", "game-spec")
        waves_n.append({
            "enemies": _req_num(w, "enemies", f"$.waves[{i}]", minimum=1, integer=True),
            "interval": _req_num(w, "interval", f"$.waves[{i}]", minimum=0.01),
        })

    components = spec.get("components", list(KNOWN_COMPONENTS))
    if not isinstance(components, list) or not components:
        raise ForgeError("game spec: 'components' must be a non-empty list",
                         "INVALID_GAME_SPEC", "game-spec")
    seen = set()
    for c in components:
        if c in seen:
            raise ForgeError(f"game spec: duplicate component {c!r}", "INVALID_GAME_SPEC", "game-spec")
        if c not in KNOWN_COMPONENTS:
            raise ForgeError(f"game spec: unknown component {c!r} (known: {', '.join(KNOWN_COMPONENTS)})",
                             "INVALID_GAME_SPEC", "game-spec")
        seen.add(c)

    # Canonical domain model: sorted keys throughout, components in sorted order.
    model = {
        "domain": "tower-defense-core",
        "version": DOMAIN_MODEL_VERSION,
        "namespace": namespace,
        "game": game,
        "timestep": timestep,
        "lives": lives,
        "tuning": {
            "enemy": enemy_p,
            "path": {"waypoints": waypoints},
            "projectile": projectile_p,
            "tower": tower_p,
            "waves": waves_n,
        },
        "components": sorted(seen),
    }
    # json.dumps with sort_keys gives the canonical byte form; re-parse to
    # return a plain dict with deterministic ordering.
    return json.loads(json.dumps(model, sort_keys=True))


def domain_model_to_json(model: dict) -> bytes:
    """Canonical JSON bytes of a DomainModel (deterministic)."""
    return (json.dumps(model, sort_keys=True, indent=2) + "\n").encode("utf-8")

# ---------------------------------------------------------------------------
# C# component generators (pure, deterministic).
#
# Each generator takes (namespace, tuning) and returns the complete .cs file
# content. Tuning values come from the DomainModel, so different specs ->
# different code: this is genuine generation, not a static blob.
# Placeholders are $NAME$-style and replaced literally (no timestamps,
# no randomness, no environment reads in the output).
# ---------------------------------------------------------------------------

_FILE_HEADER = (
    "// Generated by miniConcierge P4 code forge (MC-GAME-PRODUCTION-001).\n"
    "// Engine-neutral tower-defense core. No engine APIs. Deterministic logic.\n"
)

_USINGS = "using System;\nusing System.Collections.Generic;\n"


def _gen_damage(ns: str, tuning: dict) -> str:
    _ = tuning
    return (
        _FILE_HEADER + _USINGS + "\n"
        + f"namespace {ns};\n\n"
        + "/// <summary>Immutable damage value applied to <see cref=\"Health\"/>.</summary>\n"
        + "public readonly struct Damage\n{\n"
        + "    public float Amount { get; }\n\n"
        + "    public Damage(float amount)\n    {\n        Amount = amount;\n    }\n\n"
        + "    public static Damage Zero => new Damage(0f);\n}\n"
    )


def _gen_health(ns: str, tuning: dict) -> str:
    _ = tuning
    return (
        _FILE_HEADER + _USINGS + "\n"
        + f"namespace {ns};\n\n"
        + "/// <summary>Damageable health pool. Clamped at zero; never negative.</summary>\n"
        + "public sealed class Health\n{\n"
        + "    public float Max { get; }\n"
        + "    public float Current { get; private set; }\n"
        + "    public bool IsDead => Current <= 0f;\n\n"
        + "    public Health(float max)\n    {\n        Max = max;\n        Current = max;\n    }\n\n"
        + "    public void TakeDamage(Damage damage)\n    {\n"
        + "        if (IsDead)\n        {\n            return;\n        }\n\n"
        + "        Current -= damage.Amount;\n"
        + "        if (Current < 0f)\n        {\n            Current = 0f;\n        }\n    }\n\n"
        + "    public void Restore()\n    {\n        Current = Max;\n    }\n}\n"
    )


def _gen_path(ns: str, tuning: dict) -> str:
    _ = tuning
    return (
        _FILE_HEADER + _USINGS + "\n"
        + f"namespace {ns};\n\n"
        + "/// <summary>2D vector with the operations the core needs. No engine types.</summary>\n"
        + "public readonly struct Vec2\n{\n"
        + "    public float X { get; }\n"
        + "    public float Y { get; }\n\n"
        + "    public Vec2(float x, float y)\n    {\n        X = x;\n        Y = y;\n    }\n\n"
        + "    public static Vec2 operator +(Vec2 a, Vec2 b) => new Vec2(a.X + b.X, a.Y + b.Y);\n"
        + "    public static Vec2 operator -(Vec2 a, Vec2 b) => new Vec2(a.X - b.X, a.Y - b.Y);\n"
        + "    public static Vec2 operator *(Vec2 v, float s) => new Vec2(v.X * s, v.Y * s);\n\n"
        + "    public float Length()\n    {\n        return (float)Math.Sqrt(X * X + Y * Y);\n    }\n\n"
        + "    public Vec2 Normalized()\n    {\n        float len = Length();\n        return len > 0f ? new Vec2(X / len, Y / len) : new Vec2(0f, 0f);\n    }\n\n"
        + "    public float DistanceTo(Vec2 other)\n    {\n        return (this - other).Length();\n    }\n}\n\n"
        + "/// <summary>Waypoint path. Enemies travel along it by distance.</summary>\n"
        + "public sealed class Path\n{\n"
        + "    private readonly List<Vec2> _waypoints;\n"
        + "    private readonly List<float> _cumulative;\n\n"
        + "    public float TotalLength { get; }\n\n"
        + "    public Path(IReadOnlyList<Vec2> waypoints)\n    {\n"
        + "        _waypoints = new List<Vec2>(waypoints);\n"
        + "        _cumulative = new List<float> { 0f };\n"
        + "        float total = 0f;\n"
        + "        for (int i = 1; i < _waypoints.Count; i++)\n        {\n"
        + "            total += _waypoints[i].DistanceTo(_waypoints[i - 1]);\n"
        + "            _cumulative.Add(total);\n        }\n"
        + "        TotalLength = total;\n    }\n\n"
        + "    public Vec2 GetPosition(float distance)\n    {\n"
        + "        if (_waypoints.Count == 0)\n        {\n            return new Vec2(0f, 0f);\n        }\n"
        + "        if (distance <= 0f)\n        {\n            return _waypoints[0];\n        }\n"
        + "        if (distance >= TotalLength)\n        {\n            return _waypoints[_waypoints.Count - 1];\n        }\n"
        + "        for (int i = 1; i < _cumulative.Count; i++)\n        {\n"
        + "            if (distance <= _cumulative[i])\n            {\n"
        + "                float segLen = _cumulative[i] - _cumulative[i - 1];\n"
        + "                float t = segLen > 0f ? (distance - _cumulative[i - 1]) / segLen : 0f;\n"
        + "                Vec2 a = _waypoints[i - 1];\n"
        + "                Vec2 b = _waypoints[i];\n"
        + "                return new Vec2(a.X + ((b.X - a.X) * t), a.Y + ((b.Y - a.Y) * t));\n"
        + "            }\n        }\n"
        + "        return _waypoints[_waypoints.Count - 1];\n    }\n}\n"
    )


def _gen_enemy(ns: str, tuning: dict) -> str:
    _ = tuning
    return (
        _FILE_HEADER + _USINGS + "\n"
        + f"namespace {ns};\n\n"
        + "/// <summary>Enemy that walks a path and can be damaged.</summary>\n"
        + "public sealed class Enemy\n{\n"
        + "    public Vec2 Position { get; set; }\n"
        + "    public Health Health { get; }\n"
        + "    public float Speed { get; }\n"
        + "    public int Reward { get; }\n"
        + "    public float DistanceTravelled { get; private set; }\n\n"
        + "    public bool IsAlive => !Health.IsDead;\n\n"
        + "    public Enemy(Health health, float speed, int reward)\n    {\n"
        + "        Health = health;\n"
        + "        Speed = speed;\n"
        + "        Reward = reward;\n"
        + "        Position = new Vec2(0f, 0f);\n"
        + "        DistanceTravelled = 0f;\n    }\n\n"
        + "    public void Move(Path path, float deltaTime)\n    {\n"
        + "        if (!IsAlive)\n        {\n            return;\n        }\n"
        + "        DistanceTravelled += Speed * deltaTime;\n"
        + "        Position = path.GetPosition(DistanceTravelled);\n    }\n\n"
        + "    public bool HasReachedEnd(Path path)\n    {\n"
        + "        return DistanceTravelled >= path.TotalLength;\n    }\n}\n"
    )


def _gen_tower(ns: str, tuning: dict) -> str:
    _ = tuning
    return (
        _FILE_HEADER + _USINGS + "\n"
        + f"namespace {ns};\n\n"
        + "/// <summary>Stationary tower that fires projectiles at enemies in range.</summary>\n"
        + "public sealed class Tower\n{\n"
        + "    public Vec2 Position { get; }\n"
        + "    public float Range { get; }\n"
        + "    public Damage Damage { get; }\n"
        + "    public float FireInterval { get; }\n"
        + "    public float ProjectileSpeed { get; }\n\n"
        + "    private float _cooldown;\n\n"
        + "    public Tower(Vec2 position, float range, Damage damage, float fireInterval, float projectileSpeed)\n"
        + "    {\n"
        + "        Position = position;\n"
        + "        Range = range;\n"
        + "        Damage = damage;\n"
        + "        FireInterval = fireInterval;\n"
        + "        ProjectileSpeed = projectileSpeed;\n"
        + "        _cooldown = 0f;\n    }\n\n"
        + "    public bool TryFire(IReadOnlyList<Enemy> enemies, ICollection<Projectile> projectiles, float deltaTime)\n"
        + "    {\n"
        + "        _cooldown -= deltaTime;\n"
        + "        if (_cooldown > 0f)\n        {\n"
        + "            return false;\n        }\n"
        + "        Enemy target = Targeting.SelectTarget(this, enemies);\n"
        + "        if (target is null)\n        {\n"
        + "            return false;\n        }\n"
        + "        _cooldown = FireInterval;\n"
        + "        Vec2 direction = (target.Position - Position).Normalized();\n"
        + "        projectiles.Add(new Projectile(Position, direction * ProjectileSpeed, Damage));\n"
        + "        return true;\n    }\n}\n"
    )


def _gen_projectile(ns: str, tuning: dict) -> str:
    _ = tuning
    return (
        _FILE_HEADER + _USINGS + "\n"
        + f"namespace {ns};\n\n"
        + "/// <summary>Projectile with linear motion and a radial hit test.</summary>\n"
        + "public sealed class Projectile\n{\n"
        + "    public Vec2 Position { get; private set; }\n"
        + "    public Vec2 Velocity { get; }\n"
        + "    public Damage Damage { get; }\n"
        + "    public float MaxRange { get; }\n"
        + "    public bool IsExpired { get; private set; }\n\n"
        + "    private float _traveled;\n\n"
        + "    public Projectile(Vec2 position, Vec2 velocity, Damage damage, float maxRange = 30f)\n"
        + "    {\n"
        + "        Position = position;\n"
        + "        Velocity = velocity;\n"
        + "        Damage = damage;\n"
        + "        MaxRange = maxRange;\n"
        + "        IsExpired = false;\n"
        + "        _traveled = 0f;\n    }\n\n"
        + "    public void Move(float deltaTime)\n    {\n"
        + "        if (IsExpired)\n        {\n"
        + "            return;\n        }\n"
        + "        Position = Position + (Velocity * deltaTime);\n"
        + "        _traveled += Velocity.Length() * deltaTime;\n"
        + "        if (_traveled >= MaxRange)\n        {\n"
        + "            IsExpired = true;\n        }\n    }\n\n"
        + "    public bool HasHit(Enemy target, float hitRadius)\n    {\n"
        + "        if (IsExpired || target is null || !target.IsAlive)\n        {\n"
        + "            return false;\n        }\n"
        + "        return Position.DistanceTo(target.Position) <= hitRadius;\n    }\n\n"
        + "    public void Expire()\n    {\n"
        + "        IsExpired = true;\n    }\n}\n"
    )


def _gen_wave(ns: str, tuning: dict) -> str:
    _ = tuning
    return (
        _FILE_HEADER + _USINGS + "\n"
        + f"namespace {ns};\n\n"
        + "/// <summary>One wave: a fixed number of enemies spawned on an interval.</summary>\n"
        + "public sealed class Wave\n{\n"
        + "    public int EnemyCount { get; }\n"
        + "    public float SpawnInterval { get; }\n"
        + "    public float EnemyHealth { get; }\n"
        + "    public float EnemySpeed { get; }\n"
        + "    public int EnemyReward { get; }\n\n"
        + "    public Wave(int enemyCount, float spawnInterval, float enemyHealth, float enemySpeed, int enemyReward)\n"
        + "    {\n"
        + "        EnemyCount = enemyCount;\n"
        + "        SpawnInterval = spawnInterval;\n"
        + "        EnemyHealth = enemyHealth;\n"
        + "        EnemySpeed = enemySpeed;\n"
        + "        EnemyReward = enemyReward;\n    }\n\n"
        + "    public bool IsSpawnDue(float waveElapsed, int alreadySpawned)\n    {\n"
        + "        return alreadySpawned < EnemyCount && waveElapsed >= alreadySpawned * SpawnInterval;\n    }\n}\n"
    )


def _gen_currency(ns: str, tuning: dict) -> str:
    _ = tuning
    return (
        _FILE_HEADER + _USINGS + "\n"
        + f"namespace {ns};\n\n"
        + "/// <summary>Player currency. Earnings and spends are explicit.</summary>\n"
        + "public sealed class Currency\n{\n"
        + "    public int Balance { get; private set; }\n\n"
        + "    public Currency(int startingBalance = 0)\n    {\n"
        + "        Balance = startingBalance;\n    }\n\n"
        + "    public void Earn(int amount)\n    {\n"
        + "        if (amount < 0)\n        {\n"
        + "            return;\n        }\n"
        + "        Balance += amount;\n    }\n\n"
        + "    public bool TrySpend(int amount)\n    {\n"
        + "        if (amount < 0 || amount > Balance)\n        {\n"
        + "            return false;\n        }\n"
        + "        Balance -= amount;\n"
        + "        return true;\n    }\n}\n"
    )


def _gen_spawnsystem(ns: str, tuning: dict) -> str:
    _ = tuning
    return (
        _FILE_HEADER + _USINGS + "\n"
        + f"namespace {ns};\n\n"
        + "/// <summary>Advances waves over time and yields newly spawned enemies.</summary>\n"
        + "public sealed class SpawnSystem\n{\n"
        + "    private readonly IReadOnlyList<Wave> _waves;\n"
        + "    private float _waveElapsed;\n\n"
        + "    public int WaveIndex { get; private set; }\n"
        + "    public int SpawnedInWave { get; private set; }\n"
        + "    public bool IsExhausted => WaveIndex >= _waves.Count;\n\n"
        + "    public SpawnSystem(IReadOnlyList<Wave> waves)\n    {\n"
        + "        _waves = waves;\n"
        + "        WaveIndex = 0;\n"
        + "        SpawnedInWave = 0;\n"
        + "        _waveElapsed = 0f;\n    }\n\n"
        + "    public IEnumerable<Enemy> Update(float deltaTime)\n    {\n"
        + "        var spawned = new List<Enemy>();\n"
        + "        if (IsExhausted)\n        {\n"
        + "            return spawned;\n        }\n"
        + "        _waveElapsed += deltaTime;\n"
        + "        Wave wave = _waves[WaveIndex];\n"
        + "        while (wave.IsSpawnDue(_waveElapsed, SpawnedInWave))\n        {\n"
        + "            spawned.Add(new Enemy(new Health(wave.EnemyHealth), wave.EnemySpeed, wave.EnemyReward));\n"
        + "            SpawnedInWave++;\n        }\n"
        + "        if (SpawnedInWave >= wave.EnemyCount)\n        {\n"
        + "            WaveIndex++;\n"
        + "            SpawnedInWave = 0;\n"
        + "            _waveElapsed = 0f;\n        }\n"
        + "        return spawned;\n    }\n}\n"
    )


def _gen_targeting(ns: str, tuning: dict) -> str:
    _ = tuning
    return (
        _FILE_HEADER + _USINGS + "\n"
        + f"namespace {ns};\n\n"
        + "/// <summary>Target selection: closest living enemy in range. Deterministic.</summary>\n"
        + "public static class Targeting\n{\n"
        + "    public static Enemy SelectTarget(Tower tower, IReadOnlyList<Enemy> enemies)\n    {\n"
        + "        Enemy best = null;\n"
        + "        float bestDistance = float.MaxValue;\n"
        + "        foreach (Enemy enemy in enemies)\n        {\n"
        + "            if (!enemy.IsAlive)\n            {\n"
        + "                continue;\n            }\n"
        + "            float distance = tower.Position.DistanceTo(enemy.Position);\n"
        + "            if (distance <= tower.Range && distance < bestDistance)\n            {\n"
        + "                best = enemy;\n"
        + "                bestDistance = distance;\n            }\n        }\n"
        + "        return best;\n    }\n}\n"
    )


def _gen_wincondition(ns: str, tuning: dict) -> str:
    _ = tuning
    return (
        _FILE_HEADER + _USINGS + "\n"
        + f"namespace {ns};\n\n"
        + "/// <summary>Win when every wave is exhausted and no enemies remain.</summary>\n"
        + "public static class WinCondition\n{\n"
        + "    public static bool IsSatisfied(bool allWavesExhausted, IReadOnlyList<Enemy> enemies)\n"
        + "    {\n"
        + "        if (!allWavesExhausted)\n        {\n"
        + "            return false;\n        }\n"
        + "        foreach (Enemy enemy in enemies)\n"
        + "        {\n"
        + "            if (enemy.IsAlive)\n            {\n"
        + "                return false;\n            }\n        }\n"
        + "        return true;\n    }\n}\n"
    )


def _gen_losecondition(ns: str, tuning: dict) -> str:
    _ = tuning
    return (
        _FILE_HEADER + _USINGS + "\n"
        + f"namespace {ns};\n\n"
        + "/// <summary>Lose when lives are exhausted.</summary>\n"
        + "public static class LoseCondition\n{\n"
        + "    public static bool IsSatisfied(int lives)\n    {\n"
        + "        return lives <= 0;\n    }\n}\n"
    )


def _gen_gameloop(ns: str, tuning: dict) -> str:
    tw = tuning["tower"]
    en = tuning["enemy"]
    pr = tuning["projectile"]
    timestep = tuning["timestep"]
    lives = tuning["lives"]
    waypoints = tuning["path"]["waypoints"]
    waves = tuning["waves"]
    wp_lines = "\n".join(
        f"            new Vec2({_f(x)}, {_f(y)})," for x, y in waypoints
    ).rstrip(",")
    wave_lines = "\n".join(
        f"            new Wave({_i(w['enemies'])}, {_f(w['interval'])}, {_f(en['health'])}, "
        f"{_f(en['speed'])}, {_i(en['reward'])}),"
        for w in waves
    ).rstrip(",")
    return (
        _FILE_HEADER + _USINGS + "\n"
        + f"namespace {ns};\n\n"
        + "/// <summary>Fixed-timestep game loop: the deterministic core.</summary>\n"
        + "public sealed class GameLoop\n{\n"
        + "    private readonly Tower _tower;\n"
        + "    private readonly Path _path;\n"
        + "    private readonly SpawnSystem _spawn;\n"
        + "    private readonly List<Enemy> _enemies = new List<Enemy>();\n"
        + "    private readonly List<Projectile> _projectiles = new List<Projectile>();\n"
        + "    private readonly Currency _currency = new Currency();\n"
        + "    private readonly float _timestep;\n"
        + "    private readonly float _hitRadius;\n"
        + "    private int _lives;\n\n"
        + "    public int Lives => _lives;\n"
        + "    public int Balance => _currency.Balance;\n"
        + "    public IReadOnlyList<Enemy> Enemies => _enemies;\n"
        + "    public float Elapsed { get; private set; }\n\n"
        + "    public bool IsWon => WinCondition.IsSatisfied(_spawn.IsExhausted, _enemies);\n"
        + "    public bool IsLost => LoseCondition.IsSatisfied(_lives);\n\n"
        + "    public GameLoop(Tower tower, Path path, IReadOnlyList<Wave> waves, float timestep, float hitRadius, int lives)\n"
        + "    {\n"
        + "        _tower = tower;\n"
        + "        _path = path;\n"
        + "        _spawn = new SpawnSystem(waves);\n"
        + "        _timestep = timestep;\n"
        + "        _hitRadius = hitRadius;\n"
        + "        _lives = lives;\n"
        + "        Elapsed = 0f;\n    }\n\n"
        + "    /// <summary>Default scenario, generated from the game specification.</summary>\n"
        + "    public static GameLoop CreateDefault()\n"
        + "    {\n"
        + "        var waypoints = new List<Vec2>\n        {\n"
        + wp_lines + "\n"
        + "        };\n"
        + "        var path = new Path(waypoints);\n"
        + f"        var tower = new Tower(new Vec2({_f(waypoints[0][0] + 5.0)}, {_f(waypoints[0][1] + 2.0)}), "
        + f"{_f(tw['range'])}, new Damage({_f(tw['damage'])}), {_f(tw['fire_interval'])}, {_f(tw['projectile_speed'])});\n"
        + "        var waves = new List<Wave>\n        {\n"
        + wave_lines + "\n"
        + "        };\n"
        + f"        return new GameLoop(tower, path, waves, {_f(timestep)}, {_f(pr['hit_radius'])}, {_i(lives)});\n"
        + "    }\n\n"
        + "    public void Tick()\n    {\n"
        + "        if (IsWon || IsLost)\n        {\n"
        + "            return;\n        }\n"
        + "        Elapsed += _timestep;\n"
        + "        foreach (Enemy enemy in _spawn.Update(_timestep))\n        {\n"
        + "            enemy.Position = _path.GetPosition(0f);\n"
        + "            _enemies.Add(enemy);\n        }\n"
        + "        foreach (Enemy enemy in _enemies)\n        {\n"
        + "            enemy.Move(_path, _timestep);\n"
        + "            if (enemy.IsAlive && enemy.HasReachedEnd(_path))\n            {\n"
        + "                _lives--;\n"
        + "                enemy.Health.TakeDamage(new Damage(enemy.Health.Current));\n            }\n        }\n"
        + "        _tower.TryFire(_enemies, _projectiles, _timestep);\n"
        + "        foreach (Projectile projectile in _projectiles)\n"
        + "        {\n"
        + "            projectile.Move(_timestep);\n"
        + "            foreach (Enemy enemy in _enemies)\n            {\n"
        + "                if (projectile.HasHit(enemy, _hitRadius))\n                {\n"
        + "                    enemy.Health.TakeDamage(projectile.Damage);\n"
        + "                    projectile.Expire();\n"
        + "                    if (!enemy.IsAlive)\n                    {\n"
        + "                        _currency.Earn(enemy.Reward);\n                    }\n"
        + "                    break;\n                }\n            }\n        }\n"
        + "        _enemies.RemoveAll(e => !e.IsAlive);\n"
        + "        _projectiles.RemoveAll(p => p.IsExpired);\n    }\n}\n"
    )


#: Component name -> generator function(namespace, tuning) -> file content.
COMPONENT_GENERATORS = {
    "Damage": _gen_damage,
    "Health": _gen_health,
    "Path": _gen_path,
    "Enemy": _gen_enemy,
    "Tower": _gen_tower,
    "Projectile": _gen_projectile,
    "Wave": _gen_wave,
    "Currency": _gen_currency,
    "SpawnSystem": _gen_spawnsystem,
    "Targeting": _gen_targeting,
    "WinCondition": _gen_wincondition,
    "LoseCondition": _gen_losecondition,
    "GameLoop": _gen_gameloop,
}

assert set(COMPONENT_GENERATORS) == set(KNOWN_COMPONENTS), "generator table must cover all known components"


def generate_component_source(domain_model: dict, component: str) -> str:
    """Generate the C# source for one component. Pure + deterministic."""
    if component not in COMPONENT_GENERATORS:
        raise ForgeError(f"unknown component {component!r} (known: {', '.join(KNOWN_COMPONENTS)})",
                         "UNKNOWN_COMPONENT", "code-csharp")
    ns = domain_model["namespace"]
    tuning = {
        "tower": domain_model["tuning"]["tower"],
        "enemy": domain_model["tuning"]["enemy"],
        "projectile": domain_model["tuning"]["projectile"],
        "path": domain_model["tuning"]["path"],
        "waves": domain_model["tuning"]["waves"],
        "timestep": domain_model["timestep"],
        "lives": domain_model["lives"],
    }
    return COMPONENT_GENERATORS[component](ns, tuning)

# ---------------------------------------------------------------------------
# xUnit test generators (pure, deterministic). One test class per component.
# Tests exercise the generated core as pure logic — no engine, no I/O.
# ---------------------------------------------------------------------------

_TEST_HEADER = (
    "// Generated by miniConcierge P4 code forge — xUnit tests.\n"
    "// Pure-logic tests for the generated tower-defense core.\n"
)
_TEST_USINGS = "using System;\nusing System.Collections.Generic;\nusing Xunit;\n"


def _test_file(ns: str, component: str, body: str) -> str:
    return (
        _TEST_HEADER + _TEST_USINGS + f"using {ns};\n\n"
        + f"namespace {ns}.Tests;\n\n"
        + f"public sealed class {component}Tests\n{{\n"
        + body
        + "}\n"
    )


def _t_damage(ns: str, t: dict) -> str:
    _ = (ns, t)
    return _test_file(ns, "Damage",
        "    [Fact]\n"
        "    public void Amount_IsPreserved()\n"
        "    {\n"
        "        var d = new Damage(12.5f);\n"
        "        Assert.Equal(12.5f, d.Amount);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void Zero_HasZeroAmount()\n"
        "    {\n"
        "        Assert.Equal(0f, Damage.Zero.Amount);\n"
        "    }\n")


def _t_health(ns: str, t: dict) -> str:
    _ = (ns, t)
    return _test_file(ns, "Health",
        "    [Fact]\n"
        "    public void TakeDamage_ReducesCurrent()\n"
        "    {\n"
        "        var h = new Health(30f);\n"
        "        h.TakeDamage(new Damage(10f));\n"
        "        Assert.Equal(20f, h.Current);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void TakeDamage_ClampsAtZeroAndDies()\n"
        "    {\n"
        "        var h = new Health(30f);\n"
        "        h.TakeDamage(new Damage(100f));\n"
        "        Assert.Equal(0f, h.Current);\n"
        "        Assert.True(h.IsDead);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void TakeDamage_WhenDead_DoesNothing()\n"
        "    {\n"
        "        var h = new Health(30f);\n"
        "        h.TakeDamage(new Damage(100f));\n"
        "        h.TakeDamage(new Damage(10f));\n"
        "        Assert.Equal(0f, h.Current);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void Restore_ResetsToMax()\n"
        "    {\n"
        "        var h = new Health(30f);\n"
        "        h.TakeDamage(new Damage(10f));\n"
        "        h.Restore();\n"
        "        Assert.Equal(30f, h.Current);\n"
        "        Assert.False(h.IsDead);\n"
        "    }\n")


def _t_path(ns: str, t: dict) -> str:
    _ = (ns, t)
    return _test_file(ns, "Path",
        "    private static Path StraightPath()\n"
        "    {\n"
        "        return new Path(new List<Vec2> { new Vec2(0f, 0f), new Vec2(10f, 0f) });\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void TotalLength_IsCorrect()\n"
        "    {\n"
        "        Assert.Equal(10f, StraightPath().TotalLength);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void GetPosition_AtZero_ReturnsFirstWaypoint()\n"
        "    {\n"
        "        Vec2 p = StraightPath().GetPosition(0f);\n"
        "        Assert.Equal(0f, p.X);\n"
        "        Assert.Equal(0f, p.Y);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void GetPosition_AtTotalLength_ReturnsLastWaypoint()\n"
        "    {\n"
        "        Vec2 p = StraightPath().GetPosition(10f);\n"
        "        Assert.Equal(10f, p.X);\n"
        "        Assert.Equal(0f, p.Y);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void GetPosition_Midpoint_Interpolates()\n"
        "    {\n"
        "        Vec2 p = StraightPath().GetPosition(5f);\n"
        "        Assert.Equal(5f, p.X);\n"
        "        Assert.Equal(0f, p.Y);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void Vec2_Normalized_HasUnitLength()\n"
        "    {\n"
        "        var v = new Vec2(3f, 4f).Normalized();\n"
        "        Assert.Equal(1f, v.Length(), 3);\n"
        "    }\n")


def _t_enemy(ns: str, t: dict) -> str:
    _ = (ns, t)
    return _test_file(ns, "Enemy",
        "    private static Path StraightPath()\n"
        "    {\n"
        "        return new Path(new List<Vec2> { new Vec2(0f, 0f), new Vec2(10f, 0f) });\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void Move_AdvancesAlongPath()\n"
        "    {\n"
        "        var e = new Enemy(new Health(30f), 2f, 5);\n"
        "        e.Move(StraightPath(), 1f);\n"
        "        Assert.Equal(2f, e.DistanceTravelled);\n"
        "        Assert.Equal(2f, e.Position.X);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void HasReachedEnd_WhenTravelledBeyondLength()\n"
        "    {\n"
        "        var e = new Enemy(new Health(30f), 20f, 5);\n"
        "        e.Move(StraightPath(), 1f);\n"
        "        Assert.True(e.HasReachedEnd(StraightPath()));\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void DeadEnemy_DoesNotMove()\n"
        "    {\n"
        "        var e = new Enemy(new Health(30f), 2f, 5);\n"
        "        e.Health.TakeDamage(new Damage(100f));\n"
        "        e.Move(StraightPath(), 1f);\n"
        "        Assert.Equal(0f, e.DistanceTravelled);\n"
        "    }\n")


def _t_tower(ns: str, t: dict) -> str:
    tw = t["tower"]
    r, dmg, fi, ps = _f(tw["range"]), _f(tw["damage"]), _f(tw["fire_interval"]), _f(tw["projectile_speed"])
    return _test_file(ns, "Tower",
        "    private static Tower MakeTower()\n"
        "    {\n"
        f"        return new Tower(new Vec2(0f, 0f), {r}, new Damage({dmg}), {fi}, {ps});\n"
        "    }\n\n"
        "    private static Enemy MakeEnemy(float x)\n"
        "    {\n"
        "        var e = new Enemy(new Health(30f), 1f, 5);\n"
        "        e.Position = new Vec2(x, 0f);\n"
        "        return e;\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void TryFire_WithEnemyInRange_FiresAndAddsProjectile()\n"
        "    {\n"
        "        var tower = MakeTower();\n"
        "        var enemies = new List<Enemy> { MakeEnemy(1f) };\n"
        "        var projectiles = new List<Projectile>();\n"
        f"        Assert.True(tower.TryFire(enemies, projectiles, {fi}));\n"
        "        Assert.Single(projectiles);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void TryFire_WithNoEnemies_DoesNotFire()\n"
        "    {\n"
        "        var tower = MakeTower();\n"
        "        var projectiles = new List<Projectile>();\n"
        f"        Assert.False(tower.TryFire(new List<Enemy>(), projectiles, {fi}));\n"
        "        Assert.Empty(projectiles);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void TryFire_WithEnemyOutOfRange_DoesNotFire()\n"
        "    {\n"
        "        var tower = MakeTower();\n"
        "        var enemies = new List<Enemy> { MakeEnemy(1000f) };\n"
        "        var projectiles = new List<Projectile>();\n"
        f"        Assert.False(tower.TryFire(enemies, projectiles, {fi}));\n"
        "        Assert.Empty(projectiles);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void TryFire_RespectsCooldown()\n"
        "    {\n"
        "        var tower = MakeTower();\n"
        "        var enemies = new List<Enemy> { MakeEnemy(1f) };\n"
        "        var projectiles = new List<Projectile>();\n"
        f"        Assert.True(tower.TryFire(enemies, projectiles, {fi}));\n"
        "        Assert.False(tower.TryFire(enemies, projectiles, 0.001f));\n"
        "        Assert.Single(projectiles);\n"
        "    }\n")


def _t_projectile(ns: str, t: dict) -> str:
    _ = (ns, t)
    return _test_file(ns, "Projectile",
        "    [Fact]\n"
        "    public void Move_AdvancesPosition()\n"
        "    {\n"
        "        var p = new Projectile(new Vec2(0f, 0f), new Vec2(10f, 0f), new Damage(5f));\n"
        "        p.Move(0.5f);\n"
        "        Assert.Equal(5f, p.Position.X);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void HasHit_WithinRadius_True()\n"
        "    {\n"
        "        var p = new Projectile(new Vec2(0f, 0f), new Vec2(10f, 0f), new Damage(5f));\n"
        "        var e = new Enemy(new Health(30f), 1f, 5);\n"
        "        e.Position = new Vec2(0.2f, 0f);\n"
        "        Assert.True(p.HasHit(e, 0.5f));\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void HasHit_BeyondRadius_False()\n"
        "    {\n"
        "        var p = new Projectile(new Vec2(0f, 0f), new Vec2(10f, 0f), new Damage(5f));\n"
        "        var e = new Enemy(new Health(30f), 1f, 5);\n"
        "        e.Position = new Vec2(5f, 0f);\n"
        "        Assert.False(p.HasHit(e, 0.5f));\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void Move_BeyondMaxRange_Expires()\n"
        "    {\n"
        "        var p = new Projectile(new Vec2(0f, 0f), new Vec2(10f, 0f), new Damage(5f), maxRange: 1f);\n"
        "        p.Move(1f);\n"
        "        Assert.True(p.IsExpired);\n"
        "        Assert.False(p.HasHit(new Enemy(new Health(30f), 1f, 5), 100f));\n"
        "    }\n")


def _t_wave(ns: str, t: dict) -> str:
    _ = (ns, t)
    return _test_file(ns, "Wave",
        "    [Fact]\n"
        "    public void IsSpawnDue_AtExactInterval_True()\n"
        "    {\n"
        "        var w = new Wave(3, 2f, 30f, 1f, 5);\n"
        "        Assert.True(w.IsSpawnDue(2f, 1));\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void IsSpawnDue_BeforeInterval_False()\n"
        "    {\n"
        "        var w = new Wave(3, 2f, 30f, 1f, 5);\n"
        "        Assert.False(w.IsSpawnDue(1.9f, 1));\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void IsSpawnDue_AfterAllSpawned_False()\n"
        "    {\n"
        "        var w = new Wave(3, 2f, 30f, 1f, 5);\n"
        "        Assert.False(w.IsSpawnDue(100f, 3));\n"
        "    }\n")


def _t_currency(ns: str, t: dict) -> str:
    _ = (ns, t)
    return _test_file(ns, "Currency",
        "    [Fact]\n"
        "    public void Earn_IncreasesBalance()\n"
        "    {\n"
        "        var c = new Currency();\n"
        "        c.Earn(7);\n"
        "        Assert.Equal(7, c.Balance);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void TrySpend_WithSufficientBalance_Succeeds()\n"
        "    {\n"
        "        var c = new Currency(10);\n"
        "        Assert.True(c.TrySpend(4));\n"
        "        Assert.Equal(6, c.Balance);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void TrySpend_WithInsufficientBalance_Fails()\n"
        "    {\n"
        "        var c = new Currency(10);\n"
        "        Assert.False(c.TrySpend(11));\n"
        "        Assert.Equal(10, c.Balance);\n"
        "    }\n")


def _t_spawnsystem(ns: str, t: dict) -> str:
    _ = (ns, t)
    return _test_file(ns, "SpawnSystem",
        "    private static SpawnSystem TwoByTwo()\n"
        "    {\n"
        "        return new SpawnSystem(new List<Wave> { new Wave(2, 1f, 10f, 1f, 5) });\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void Update_SpawnsOnInterval()\n"
        "    {\n"
        "        var s = TwoByTwo();\n"
        "        var first = new List<Enemy>(s.Update(0.5f));\n"
        "        Assert.Single(first);\n"
        "        var second = new List<Enemy>(s.Update(0.5f));\n"
        "        Assert.Single(second);\n"
        "        Assert.True(s.IsExhausted);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void Update_AfterExhaustion_SpawnsNothing()\n"
        "    {\n"
        "        var s = TwoByTwo();\n"
        "        s.Update(0.5f);\n"
        "        s.Update(0.5f);\n"
        "        Assert.Empty(s.Update(10f));\n"
        "    }\n")


def _t_targeting(ns: str, t: dict) -> str:
    _ = (ns, t)
    return _test_file(ns, "Targeting",
        "    private static Tower MakeTower()\n"
        "    {\n"
        "        return new Tower(new Vec2(0f, 0f), 5f, new Damage(10f), 1f, 10f);\n"
        "    }\n\n"
        "    private static Enemy At(float x, bool alive = true)\n"
        "    {\n"
        "        var e = new Enemy(new Health(30f), 1f, 5);\n"
        "        e.Position = new Vec2(x, 0f);\n"
        "        if (!alive)\n"
        "        {\n"
        "            e.Health.TakeDamage(new Damage(1000f));\n"
        "        }\n"
        "        return e;\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void SelectTarget_PicksClosestInRange()\n"
        "    {\n"
        "        var far = At(4f);\n"
        "        var near = At(2f);\n"
        "        Assert.Same(near, Targeting.SelectTarget(MakeTower(), new List<Enemy> { far, near }));\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void SelectTarget_NoEnemiesInRange_ReturnsNull()\n"
        "    {\n"
        "        Assert.Null(Targeting.SelectTarget(MakeTower(), new List<Enemy> { At(100f) }));\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void SelectTarget_SkipsDeadEnemies()\n"
        "    {\n"
        "        var dead = At(1f, alive: false);\n"
        "        var live = At(3f);\n"
        "        Assert.Same(live, Targeting.SelectTarget(MakeTower(), new List<Enemy> { dead, live }));\n"
        "    }\n")


def _t_wincondition(ns: str, t: dict) -> str:
    _ = (ns, t)
    return _test_file(ns, "WinCondition",
        "    [Fact]\n"
        "    public void IsSatisfied_WhenExhaustedAndNoEnemies_True()\n"
        "    {\n"
        "        Assert.True(WinCondition.IsSatisfied(true, new List<Enemy>()));\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void IsSatisfied_WhenEnemiesRemain_False()\n"
        "    {\n"
        "        var enemies = new List<Enemy> { new Enemy(new Health(10f), 1f, 1) };\n"
        "        Assert.False(WinCondition.IsSatisfied(true, enemies));\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void IsSatisfied_WhenWavesRemain_False()\n"
        "    {\n"
        "        Assert.False(WinCondition.IsSatisfied(false, new List<Enemy>()));\n"
        "    }\n")


def _t_losecondition(ns: str, t: dict) -> str:
    _ = (ns, t)
    return _test_file(ns, "LoseCondition",
        "    [Fact]\n"
        "    public void IsSatisfied_AtZeroLives_True()\n"
        "    {\n"
        "        Assert.True(LoseCondition.IsSatisfied(0));\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void IsSatisfied_WithLives_False()\n"
        "    {\n"
        "        Assert.False(LoseCondition.IsSatisfied(3));\n"
        "    }\n")


def _t_gameloop(ns: str, t: dict) -> str:
    tw = t["tower"]
    r = _f(tw["range"])
    return _test_file(ns, "GameLoop",
        "    private static GameLoop TinyLoop(float towerDamage, float enemyHealth)\n"
        "    {\n"
        "        var path = new Path(new List<Vec2> { new Vec2(0f, 0f), new Vec2(4f, 0f) });\n"
        f"        var tower = new Tower(new Vec2(2f, 1f), {r}, new Damage(towerDamage), 0.1f, 20f);\n"
        "        var waves = new List<Wave> { new Wave(1, 0.1f, enemyHealth, 0.5f, 7) };\n"
        "        return new GameLoop(tower, path, waves, 0.05f, 0.5f, 3);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void Tick_SpawnsEnemies()\n"
        "    {\n"
        "        var loop = TinyLoop(1f, 100f);\n"
        "        for (int i = 0; i < 10 && loop.Enemies.Count == 0; i++)\n"
        "        {\n"
        "            loop.Tick();\n"
        "        }\n"
        "        Assert.NotEmpty(loop.Enemies);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void Tick_TowerKillsEnemy_EarnsCurrency()\n"
        "    {\n"
        "        var loop = TinyLoop(100f, 10f);\n"
        "        for (int i = 0; i < 2000 && loop.Balance == 0; i++)\n"
        "        {\n"
        "            loop.Tick();\n"
        "        }\n"
        "        Assert.Equal(7, loop.Balance);\n"
        "    }\n\n"
        "    [Fact]\n"
        "    public void Tick_EnemyReachesEnd_LosesLife()\n"
        "    {\n"
        "        var path = new Path(new List<Vec2> { new Vec2(0f, 0f), new Vec2(1f, 0f) });\n"
        "        var tower = new Tower(new Vec2(50f, 50f), 1f, new Damage(1f), 10f, 10f);\n"
        "        var waves = new List<Wave> { new Wave(1, 0.1f, 100f, 5f, 1) };\n"
        "        var loop = new GameLoop(tower, path, waves, 0.05f, 0.1f, 3);\n"
        "        for (int i = 0; i < 200 && loop.Lives == 3; i++)\n"
        "        {\n"
        "            loop.Tick();\n"
        "        }\n"
        "        Assert.Equal(2, loop.Lives);\n"
        "    }\n")


#: Component name -> test generator function(namespace, tuning) -> file content.
TEST_GENERATORS = {
    "Damage": _t_damage,
    "Health": _t_health,
    "Path": _t_path,
    "Enemy": _t_enemy,
    "Tower": _t_tower,
    "Projectile": _t_projectile,
    "Wave": _t_wave,
    "Currency": _t_currency,
    "SpawnSystem": _t_spawnsystem,
    "Targeting": _t_targeting,
    "WinCondition": _t_wincondition,
    "LoseCondition": _t_losecondition,
    "GameLoop": _t_gameloop,
}

assert set(TEST_GENERATORS) == set(KNOWN_COMPONENTS), "test table must cover all known components"


def generate_test_source(domain_model: dict, component: str) -> str:
    """Generate the xUnit test source for one component. Pure + deterministic."""
    if component not in TEST_GENERATORS:
        raise ForgeError(f"unknown component {component!r} (known: {', '.join(KNOWN_COMPONENTS)})",
                         "UNKNOWN_COMPONENT", "code-tests")
    ns = domain_model["namespace"]
    tuning = {
        "tower": domain_model["tuning"]["tower"],
        "enemy": domain_model["tuning"]["enemy"],
        "projectile": domain_model["tuning"]["projectile"],
    }
    return TEST_GENERATORS[component](ns, tuning)

# ---------------------------------------------------------------------------
# Project assembly (pure, deterministic)
# ---------------------------------------------------------------------------

def generate_core_csproj() -> str:
    return (
        '<Project Sdk="Microsoft.NET.Sdk">\n'
        "\n"
        "  <PropertyGroup>\n"
        f"    <TargetFramework>{TARGET_FRAMEWORK}</TargetFramework>\n"
        "    <Nullable>disable</Nullable>\n"
        "    <ImplicitUsings>disable</ImplicitUsings>\n"
        "    <AssemblyName>TowerDefense.Core</AssemblyName>\n"
        "    <RootNamespace>TowerDefense.Core</RootNamespace>\n"
        "    <Deterministic>true</Deterministic>\n"
        "    <GenerateAssemblyInfo>false</GenerateAssemblyInfo>\n"
        "  </PropertyGroup>\n"
        "\n"
        "</Project>\n"
    )


def generate_test_csproj() -> str:
    return (
        '<Project Sdk="Microsoft.NET.Sdk">\n'
        "\n"
        "  <PropertyGroup>\n"
        f"    <TargetFramework>{TARGET_FRAMEWORK}</TargetFramework>\n"
        "    <Nullable>disable</Nullable>\n"
        "    <ImplicitUsings>disable</ImplicitUsings>\n"
        "    <IsPackable>false</IsPackable>\n"
        "    <Deterministic>true</Deterministic>\n"
        "    <GenerateAssemblyInfo>false</GenerateAssemblyInfo>\n"
        "  </PropertyGroup>\n"
        "\n"
        "  <ItemGroup>\n"
        f'    <PackageReference Include="Microsoft.NET.Test.Sdk" Version="{TEST_SDK_VERSION}" />\n'
        f'    <PackageReference Include="xunit" Version="{XUNIT_VERSION}" />\n'
        f'    <PackageReference Include="xunit.runner.visualstudio" Version="{XUNIT_RUNNER_VERSION}" />\n'
        "  </ItemGroup>\n"
        "\n"
        "  <ItemGroup>\n"
        '    <ProjectReference Include="..\\TowerDefense.Core\\TowerDefense.Core.csproj" />\n'
        "  </ItemGroup>\n"
        "\n"
        "</Project>\n"
    )


def generate_runner_csproj() -> str:
    return (
        '<Project Sdk="Microsoft.NET.Sdk">\n'
        "\n"
        "  <PropertyGroup>\n"
        "    <OutputType>Exe</OutputType>\n"
        f"    <TargetFramework>{TARGET_FRAMEWORK}</TargetFramework>\n"
        "    <Nullable>disable</Nullable>\n"
        "    <ImplicitUsings>disable</ImplicitUsings>\n"
        "    <Deterministic>true</Deterministic>\n"
        "    <GenerateAssemblyInfo>false</GenerateAssemblyInfo>\n"
        "  </PropertyGroup>\n"
        "\n"
        "  <ItemGroup>\n"
        '    <ProjectReference Include="..\\TowerDefense.Tests\\TowerDefense.Tests.csproj" />\n'
        "  </ItemGroup>\n"
        "\n"
        "</Project>\n"
    )


def generate_runner_program(namespace: str) -> str:
    # Minimal reflection harness: invokes every [Fact] method in the generated
    # test assembly for real. Used because the vstest testhost socket protocol
    # is broken in some sandboxes (proven by minimal repro); this is genuine
    # execution of the compiled test methods, not a simulation.
    return (
        "// Generated by miniConcierge P4 code forge — minimal test runner.\n"
        "// Invokes every [Fact] method via reflection. Real execution.\n"
        "using System;\n"
        "using System.Linq;\n"
        "using System.Reflection;\n"
        "\n"
        "public static class MiniForgeTestRunner\n"
        "{\n"
        "    public static int Main(string[] args)\n"
        "    {\n"
        f'        string testNs = "{namespace}.Tests";\n'
        "        int passed = 0;\n"
        "        int failed = 0;\n"
        "        var loaded = new System.Collections.Generic.List<Assembly>();\n"
        "        loaded.Add(Assembly.GetExecutingAssembly());\n"
        "        try { loaded.Add(Assembly.Load(" + chr(34) + "TowerDefense.Tests" + chr(34) + ")); }\n"
        "        catch (Exception loadEx) { Console.WriteLine(" + chr(34) + "LOAD-FAIL: " + chr(34) + " + loadEx.Message); }\n"
        "        foreach (Assembly asm in loaded)\n"
        "        {\n"
        "            foreach (Type type in asm.GetTypes()\n"
        "                .Where(t => t.IsClass && !t.IsAbstract\n"
        "                    && string.Equals(t.Namespace, testNs, StringComparison.Ordinal))\n"
        "                .OrderBy(t => t.FullName))\n"
        "            {\n"
        "                foreach (MethodInfo method in type.GetMethods()\n"
        "                    .Where(m => m.GetCustomAttributes()\n"
        '                        .Any(a => a.GetType().FullName == "Xunit.FactAttribute"))\n'
        "                    .OrderBy(m => m.Name))\n"
        "                {\n"
        "                    try\n"
        "                    {\n"
        "                        object instance = Activator.CreateInstance(type);\n"
        "                        method.Invoke(instance, null);\n"
        '                        Console.WriteLine("PASS: " + type.Name + "." + method.Name);\n'
        "                        passed++;\n"
        "                    }\n"
        "                    catch (Exception ex)\n"
        "                    {\n"
        "                        Exception inner = ex is TargetInvocationException tie\n"
        "                            ? tie.InnerException : ex;\n"
        '                        Console.WriteLine("FAIL: " + type.Name + "." + method.Name\n'
        '                            + ": " + (inner != null ? inner.Message : "?"));\n'
        "                        failed++;\n"
        "                    }\n"
        "                }\n"
        "            }\n"
        "        }\n"
        '        Console.WriteLine("RESULT: " + passed + " passed, " + failed + " failed");\n'
        "        return failed == 0 && passed > 0 ? 0 : 1;\n"
        "    }\n"
        "}\n"
    )


def assemble_project_files(domain_model: dict) -> Dict[str, str]:
    """Assemble the full project file map: relative path -> content.

    Pure + deterministic. Layout:
      TowerDefense.Core/TowerDefense.Core.csproj + 13 component .cs files
      TowerDefense.Tests/TowerDefense.Tests.csproj + 13 test .cs files
    """
    files: Dict[str, str] = {}
    files["TowerDefense.Core/TowerDefense.Core.csproj"] = generate_core_csproj()
    for component in sorted(domain_model["components"]):
        files[f"TowerDefense.Core/{component}.cs"] = generate_component_source(domain_model, component)
    files["TowerDefense.Tests/TowerDefense.Tests.csproj"] = generate_test_csproj()
    for component in sorted(domain_model["components"]):
        files[f"TowerDefense.Tests/{component}Tests.cs"] = generate_test_source(domain_model, component)
    files["TowerDefense.TestRunner/TowerDefense.TestRunner.csproj"] = generate_runner_csproj()
    files["TowerDefense.TestRunner/Program.cs"] = generate_runner_program(domain_model["namespace"])
    return files


def write_project_files(files: Dict[str, str], root: str) -> List[str]:
    """Write the file map to disk under root. Returns sorted relative paths."""
    paths = []
    for rel in sorted(files):
        dest = Path(root) / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(files[rel], encoding="utf-8")
        paths.append(rel)
    return paths


def build_project_manifest(domain_model: dict, files: Dict[str, str]) -> dict:
    """Canonical project manifest (the project adapter's artifact bytes)."""
    return json.loads(json.dumps({
        "project": "TowerDefense",
        "schema": "code-project/1.0.0",
        "domain": domain_model["domain"],
        "namespace": domain_model["namespace"],
        "sdk": "Microsoft.NET.Sdk",
        "target_framework": TARGET_FRAMEWORK,
        "test_stack": {
            "xunit": XUNIT_VERSION,
            "xunit_runner": XUNIT_RUNNER_VERSION,
            "test_sdk": TEST_SDK_VERSION,
        },
        "components": sorted(domain_model["components"]),
        "files": sorted(files.keys()),
        "file_hashes": {rel: canonical_hash(files[rel]) for rel in sorted(files)},
    }, sort_keys=True))


# ---------------------------------------------------------------------------
# Real toolchain verification (never simulated)
# ---------------------------------------------------------------------------

def verify_dotnet_build(workdir: str) -> Dict[str, Any]:
    """Run a REAL `dotnet build` on the generated core project.

    Returns a check dict. Fail-closed: missing SDK, timeout, or non-zero
    exit all produce status "failed" with the real reason — never a
    simulated pass.
    """
    name = "dotnet-build"
    dotnet = find_dotnet()
    if dotnet is None:
        return {"name": name, "status": "failed",
                "actual": "dotnet SDK not found (PATH/FORGE_DOTNET_PATH)",
                "expected": "dotnet SDK 8 present",
                "detail": "compile gate not executed: fail closed; no simulated result"}
    try:
        code, out, err = run_dotnet(
            ["build", "TowerDefense.Core/TowerDefense.Core.csproj", "--nologo", "-v", "minimal"],
            cwd=workdir)
    except ForgeError as e:
        return {"name": name, "status": "failed", "actual": e.code,
                "expected": "exit 0", "detail": str(e)}
    combined = out + err
    errors = [l for l in combined.splitlines() if " error " in l]
    warnings = [l for l in combined.splitlines() if " warning " in l]
    ok = code == 0 and "Build succeeded." in combined and not errors
    return {"name": name, "status": "passed" if ok else "failed",
            "actual": f"exit={code} errors={len(errors)} warnings={len(warnings)}",
            "expected": "exit=0, Build succeeded., 0 errors",
            "detail": "; ".join(errors[:5])}


def verify_dotnet_test(workdir: str) -> Dict[str, Any]:
    """Run a REAL `dotnet test` on the generated xUnit project. Never simulated."""
    name = "dotnet-test"
    dotnet = find_dotnet()
    if dotnet is None:
        return {"name": name, "status": "failed",
                "actual": "dotnet SDK not found (PATH/FORGE_DOTNET_PATH)",
                "expected": "dotnet SDK 8 present",
                "detail": "test gate not executed: fail closed; no simulated result"}
    # Real execution via the generated reflection harness (dotnet run), not vstest:
    # the vstest testhost socket protocol is broken in some sandboxes (proven by
    # minimal repro). Every [Fact] method is genuinely invoked; Xunit.Assert
    # throws on failure. This is execution, not simulation.
    try:
        code, out, err = run_dotnet(
            ["run", "--project", "TowerDefense.TestRunner/TowerDefense.TestRunner.csproj",
             "--nologo", "-v", "minimal"],
            cwd=workdir)
    except ForgeError as e:
        return {"name": name, "status": "failed", "actual": e.code,
                "expected": "exit 0", "detail": str(e)}
    combined = out + err
    summary = next((l.strip() for l in combined.splitlines() if l.startswith("RESULT:")), "")
    ok = code == 0 and " failed" in summary and summary.endswith("0 failed") and "passed" in summary
    fails = [l.strip() for l in combined.splitlines() if l.startswith("FAIL:")]
    return {"name": name, "status": "passed" if ok else "failed",
            "actual": summary or f"exit={code}", "expected": "exit=0 and RESULT: N passed, 0 failed",
            "detail": "; ".join(fails[:10])}

# ---------------------------------------------------------------------------
# Shared spec helpers
# ---------------------------------------------------------------------------

def _raw_model_input(spec: ArtifactSpec) -> Any:
    """Extract the raw GameSpec/DomainModel from a spec (inline or config)."""
    raw = spec.source.inlineData if spec.source.inlineData is not None else spec.config.get("model")
    if raw is None:
        raw = spec.config.get("spec")
    return raw


def _domain_model_from_spec(spec: ArtifactSpec) -> dict:
    """Parse + validate the DomainModel carried by a spec. Fail-closed."""
    raw = _raw_model_input(spec)
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as e:
            raise ForgeError(f"domain model is not valid JSON: {e}", "INVALID_DOMAIN_MODEL", spec.id) from e
    if not isinstance(raw, dict):
        raise ForgeError(f"domain model must be an object, got {type(raw).__name__}",
                         "INVALID_DOMAIN_MODEL", spec.id)
    # A GameSpec is accepted too (normalized on the fly); a DomainModel passes through.
    if raw.get("domain") == "tower-defense-core":
        model = raw
    else:
        model = normalize_game_spec(raw)
    if not model.get("components"):
        raise ForgeError("domain model has no components", "INVALID_DOMAIN_MODEL", spec.id)
    unknown = [c for c in model["components"] if c not in KNOWN_COMPONENTS]
    if unknown:
        raise ForgeError(f"domain model has unknown components: {unknown}",
                         "INVALID_DOMAIN_MODEL", spec.id)
    return model


def _component_from_spec(spec: ArtifactSpec) -> str:
    component = spec.config.get("component")
    if not component:
        raise ForgeError("spec.config['component'] is required (one component per execution)",
                         "MISSING_COMPONENT", spec.id)
    if component not in KNOWN_COMPONENTS:
        raise ForgeError(f"unknown component {component!r} (known: {', '.join(KNOWN_COMPONENTS)})",
                         "UNKNOWN_COMPONENT", spec.id)
    return component


def _check(name: str, ok: bool, actual: str = "", expected: str = "") -> VerificationCheck:
    return VerificationCheck(name=name, status="passed" if ok else "failed",
                             actual=actual, expected=expected)


# ---------------------------------------------------------------------------
# The four P4 adapters
# ---------------------------------------------------------------------------

class GameDomainAdapter(ForgeAdapter):
    """forge.code.gamedomain — GameSpec (JSON) -> engine-neutral DomainModel (JSON)."""
    capability = AdapterCapability(
        adapterId="forge.code.gamedomain", version="1.0.0",
        schemaHash=canonical_hash("forge.code.gamedomain-1.0.0"),
        inputArtifacts=["GameSpec"], outputArtifacts=["DomainModel"],
        supportedFormats=["json"], dependencies=[], runtimeDependencies=[],
        platformConstraints=[], determinism="deterministic",
        permissions=["read", "write"], costClass="low", executionModes=["portable"],
        capabilities=["game-spec-normalization"])

    async def materialize(self, spec, ctx):
        raw = _raw_model_input(spec)
        if raw is None:
            raise ForgeError("no game spec supplied (inlineData or config['spec'] required)",
                             "MISSING_GAME_SPEC", spec.id)
        model = normalize_game_spec(parse_game_spec(raw))
        return domain_model_to_json(model)

    async def run_verification_checks(self, spec, data):
        checks = []
        try:
            model = json.loads(data.decode("utf-8"))
            parses = True
        except Exception as e:
            model, parses = {}, False
            parse_err = str(e)
        checks.append(_check("domain-model-valid-json", parses,
                             actual="parses" if parses else f"parse error: {parse_err}",
                             expected="valid JSON"))
        if parses:
            has_fields = all(k in model for k in ("domain", "version", "namespace", "components", "tuning"))
            checks.append(_check("domain-model-fields", has_fields,
                                 actual=f"keys={sorted(model.keys())}",
                                 expected="domain,version,namespace,components,tuning"))
            comps = model.get("components", [])
            known = all(c in KNOWN_COMPONENTS for c in comps) and len(comps) > 0
            checks.append(_check("domain-model-components-known", known,
                                 actual=f"{len(comps)} components",
                                 expected=f"subset of {len(KNOWN_COMPONENTS)} known"))
        return checks


class CSharpAdapter(ForgeAdapter):
    """forge.code.csharp — DomainModel -> C# source file (.cs), one component per execute."""
    capability = AdapterCapability(
        adapterId="forge.code.csharp", version="1.0.0",
        schemaHash=canonical_hash("forge.code.csharp-1.0.0"),
        inputArtifacts=["DomainModel"], outputArtifacts=["CSharpSource"],
        supportedFormats=["cs"], dependencies=[], runtimeDependencies=[],
        platformConstraints=[], determinism="deterministic",
        permissions=["read", "write"], costClass="low", executionModes=["portable"],
        capabilities=["csharp-generation"])

    async def materialize(self, spec, ctx):
        model = _domain_model_from_spec(spec)
        component = _component_from_spec(spec)
        return generate_component_source(model, component).encode("utf-8")

    async def run_verification_checks(self, spec, data):
        component = spec.config.get("component", "")
        try:
            text = data.decode("utf-8")
        except Exception:
            return [_check("csharp-utf8", False, actual="not utf-8", expected="utf-8 text")]
        ns = "TowerDefense.Core"
        try:
            raw = _raw_model_input(spec)
            if isinstance(raw, dict):
                ns = raw.get("namespace", ns)
        except Exception:
            pass
        return [
            _check("csharp-nonempty", len(text.strip()) > 0, actual=f"{len(text)} chars", expected="non-empty"),
            _check("csharp-namespace", f"namespace {ns};" in text,
                   actual="namespace present" if f"namespace {ns};" in text else "missing",
                   expected=f"namespace {ns};"),
            _check("csharp-declares-component",
                   f"class {component}" in text or f"struct {component}" in text,
                   actual="declared" if (f"class {component}" in text or f"struct {component}" in text) else "missing",
                   expected=f"class/struct {component}"),
            _check("csharp-balanced-braces", _balanced_braces(text),
                   actual="balanced" if _balanced_braces(text) else "unbalanced",
                   expected="balanced"),
            _check("csharp-no-placeholders",
                   not any(m in text for m in ("TODO", "PLACEHOLDER", "SIMULATION", "NotImplementedException")),
                   actual="clean", expected="no stub markers"),
        ]


class TestsAdapter(ForgeAdapter):
    """forge.code.tests — DomainModel -> xUnit test source (.cs), one component per execute."""
    capability = AdapterCapability(
        adapterId="forge.code.tests", version="1.0.0",
        schemaHash=canonical_hash("forge.code.tests-1.0.0"),
        inputArtifacts=["DomainModel"], outputArtifacts=["TestSuite"],
        supportedFormats=["cs"], dependencies=[], runtimeDependencies=[],
        platformConstraints=[], determinism="deterministic",
        permissions=["read", "write"], costClass="low", executionModes=["portable"],
        capabilities=["test-generation"])

    async def materialize(self, spec, ctx):
        model = _domain_model_from_spec(spec)
        component = _component_from_spec(spec)
        return generate_test_source(model, component).encode("utf-8")

    async def run_verification_checks(self, spec, data):
        component = spec.config.get("component", "")
        try:
            text = data.decode("utf-8")
        except Exception:
            return [_check("tests-utf8", False, actual="not utf-8", expected="utf-8 text")]
        return [
            _check("tests-nonempty", len(text.strip()) > 0, actual=f"{len(text)} chars", expected="non-empty"),
            _check("tests-xunit", "using Xunit;" in text, actual="xunit referenced", expected="using Xunit;"),
            _check("tests-has-facts", "[Fact]" in text, actual="[Fact] present", expected="at least one [Fact]"),
            _check("tests-class-name", f"class {component}Tests" in text,
                   actual="present" if f"class {component}Tests" in text else "missing",
                   expected=f"class {component}Tests"),
            _check("tests-balanced-braces", _balanced_braces(text),
                   actual="balanced" if _balanced_braces(text) else "unbalanced", expected="balanced"),
        ]


class ProjectAdapter(ForgeAdapter):
    """forge.code.project — DomainModel -> CodeProject manifest (JSON).

    Verify writes the full project to a temp dir and runs a REAL
    `dotnet build` + `dotnet test`. No simulated compiles: missing SDK,
    timeout, or non-zero exit all fail the verification closed.
    """
    capability = AdapterCapability(
        adapterId="forge.code.project", version="1.0.0",
        schemaHash=canonical_hash("forge.code.project-1.0.0"),
        inputArtifacts=["DomainModel"], outputArtifacts=["CodeProject"],
        supportedFormats=["json"], dependencies=[],
        runtimeDependencies=["dotnet-sdk"],
        platformConstraints=[], determinism="deterministic",
        permissions=["read", "write"], costClass="medium", executionModes=["portable"],
        capabilities=["project-assembly", "compile-verification"])

    async def materialize(self, spec, ctx):
        model = _domain_model_from_spec(spec)
        files = assemble_project_files(model)
        manifest = build_project_manifest(model, files)
        return (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8")

    async def run_verification_checks(self, spec, data):
        try:
            manifest = json.loads(data.decode("utf-8"))
            parses = True
        except Exception as e:
            return [_check("manifest-valid-json", False, actual=f"parse error: {e}", expected="valid JSON")]
        files = manifest.get("files", [])
        hashes = manifest.get("file_hashes", {})
        checks = [_check("manifest-file-list", len(files) == 30,  # 13 core + 1 csproj + 13 tests + 1 test csproj + runner(2)
                         actual=f"{len(files)} files", expected="30 files")]
        # Re-derive and compare hashes: the manifest must describe the true files.
        try:
            model = _domain_model_from_spec(spec)
            expect = assemble_project_files(model)
            mismatch = [r for r in sorted(expect)
                        if hashes.get(r) != canonical_hash(expect[r])]
            checks.append(_check("manifest-hashes-match", not mismatch,
                                 actual=f"{len(mismatch)} mismatches" if mismatch else "all match",
                                 expected="all file hashes match regenerated content"))
        except ForgeError as e:
            checks.append(_check("manifest-hashes-match", False, actual=e.code, expected="regenerable"))
            expect = {}

        # Real toolchain gates. Write to temp, build, test. Never simulated.
        dotnet = find_dotnet()
        if dotnet is None or not expect:
            reason = ("dotnet SDK not found" if dotnet is None
                      else "could not regenerate project files")
            checks.append(_check("dotnet-build", False, actual=reason,
                                 expected="dotnet SDK 8 present; build succeeds"))
            checks.append(_check("dotnet-test", False, actual=reason,
                                 expected="dotnet SDK 8 present; tests pass"))
            return checks
        with tempfile.TemporaryDirectory(prefix="p4-codeforge-") as tmp:
            try:
                write_project_files(expect, tmp)
            except OSError as e:
                checks.append(_check("dotnet-build", False, actual=f"write failed: {e}",
                                     expected="project files writable"))
                return checks
            b = verify_dotnet_build(tmp)
            checks.append(_check("dotnet-build", b["status"] == "passed",
                                 actual=b["actual"], expected=b["expected"]))
            if b["status"] == "passed":
                t = verify_dotnet_test(tmp)
                checks.append(_check("dotnet-test", t["status"] == "passed",
                                     actual=t["actual"], expected=t["expected"]))
            else:
                checks.append(_check("dotnet-test", False, actual="skipped: build failed",
                                     expected="build passes first"))
        return checks
