"""IntakeV2 validation pipeline.

Raw Intake -> Parse -> Schema Validation -> Semantic Validation
-> Policy Validation -> Canonical Normalization -> Canonical Hash
-> Validation Receipt.

Fail-closed at every stage: a stage that fails stops the pipeline and the
intake is rejected with machine-readable errors. No stage is skipped, no
fallback is attempted, no stub is substituted.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone

from mini_concierge.intakev2.schema import (
    SCHEMA_ID,
    SCHEMA_VERSION,
    schema_hash,
    validate_schema,
)

MISSION_ID = "MC-GAME-PRODUCTION-001-P1-INTAKEV2-001"

STAGE_ORDER = ("parse", "schema", "semantic", "policy")

# Game-intake vocabulary (program blueprint, P1). These are semantic/policy
# rules layered over the docx schema contract, not schema redesign.
GAME_ENGINES = ("unity", "unreal", "godot", "engine_neutral")

# Deterministic, fixed phrase list for detecting explicit requests to
# reproduce prohibited assets. Scanned against command + interpreted_goal
# only (never against the rights declaration itself). Negations such as
# "Do NOT copy ... 1:1" do not match these phrases.
REPRODUCTION_PHRASES = (
    "exact reproduction",
    "reproduce exactly",
    "pixel-perfect",
    "identical reproduction",
    "1:1 reproduction",
    "copy it exactly",
    "replicate exactly",
)

_resolver = None


def get_default_resolver():
    """Lazily build the P0/P2 CapabilityResolver. Read-only use: only
    .resolve() is ever called on it; lifecycle/resolver semantics are never
    mutated by this module."""
    global _resolver
    if _resolver is None:
        from mini_concierge.forge import create_default_forge

        _resolver = create_default_forge()["capability_resolver"]
    return _resolver


def _utcnow():
    return datetime.now(timezone.utc).isoformat()


def canonical_bytes(doc) -> bytes:
    """Canonical normalization: sorted keys, compact separators, UTF-8."""
    return json.dumps(doc, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def canonical_hash(doc) -> str:
    return hashlib.sha256(canonical_bytes(doc)).hexdigest()


def parse_intake_bytes(raw: bytes):
    """Parse stage. Returns (doc, errors)."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        return None, [{"path": "$", "stage": "parse",
                       "message": f"Body is not valid UTF-8: {e}"}]
    try:
        return json.loads(text), []
    except json.JSONDecodeError as e:
        return None, [{"path": "$", "stage": "parse",
                       "message": f"Malformed JSON body: {e}"}]


def _payload_data(doc):
    try:
        data = doc["payload"]["data"]
    except (KeyError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def is_game_intake(doc) -> bool:
    """An intake declares game production when payload.data carries a
    game_scope block or a project block with type == 'game'."""
    data = _payload_data(doc)
    if not data:
        return False
    if "game_scope" in data:
        return True
    project = data.get("project")
    return isinstance(project, dict) and project.get("type") == "game"


def semantic_validate(doc):
    """Semantic stage: game-intake rules over a schema-valid document.

    Returns (errors, game_info). Only runs when schema validation passed.
    """
    errors = []
    game_info = {"is_game_intake": False}
    if not is_game_intake(doc):
        return errors, game_info
    data = _payload_data(doc)
    game_info["is_game_intake"] = True

    rights = data.get("rights") or data.get("ip_policy")
    if not isinstance(rights, str) or not rights.strip():
        errors.append({
            "path": "$.payload.data.rights", "stage": "semantic",
            "message": "Game intake requires a rights declaration "
                       "(rights or ip_policy)",
        })
        game_info["rights_declared"] = False
    else:
        game_info["rights_declared"] = True
        game_info["prohibits_reproduction"] = "prohibit" in rights.lower()

    engine = data.get("engine")
    game_scope = data.get("game_scope")
    if engine is None and isinstance(game_scope, dict):
        engine = game_scope.get("engine")
    if engine is None:
        game_info["engine"] = "engine_neutral"
    elif engine in GAME_ENGINES:
        game_info["engine"] = engine
    else:
        errors.append({
            "path": "$.payload.data.game_scope.engine", "stage": "semantic",
            "message": f"Value {engine!r} not in enum {list(GAME_ENGINES)}",
        })

    game_info["determinism"] = doc["constraints"]["deterministic_policy"]
    game_info["target_platform"] = (
        game_scope.get("target_platform")
        if isinstance(game_scope, dict) else None
    )
    return errors, game_info


def policy_validate(doc, game_info, resolver=None):
    """Policy stage: rights enforcement + capability admission.

    - rights.prohibited_reproduction: an explicit request to reproduce
      prohibited assets fails the intake closed.
    - required_capabilities: each production=true entry is resolved through
      the P0/P2 CapabilityResolver (read-only). Anything but ADMISSIBLE
      fails closed; there is no fallback to a stub or token adapter.
    """
    errors = []
    data = _payload_data(doc) or {}

    rights = data.get("rights") or data.get("ip_policy")
    if isinstance(rights, str) and "prohibit" in rights.lower():
        request_text = (
            f"{doc.get('command', '')}\n{doc.get('interpreted_goal', '')}"
        ).lower()
        hits = [p for p in REPRODUCTION_PHRASES if p in request_text]
        if hits:
            errors.append({
                "path": "$.policy.rights", "stage": "policy",
                "message": "Prohibited reproduction requested "
                           f"({hits[0]!r}) while rights prohibit reproduction",
            })

    caps = data.get("required_capabilities")
    if caps is not None:
        if not isinstance(caps, list):
            errors.append({
                "path": "$.payload.data.required_capabilities",
                "stage": "policy",
                "message": f"Expected array, got {type(caps).__name__}",
            })
        else:
            from mini_concierge.forge.types import CapabilityRequirement

            res = resolver if resolver is not None else get_default_resolver()
            for i, entry in enumerate(caps):
                q = f"$.payload.data.required_capabilities[{i}]"
                if not isinstance(entry, dict):
                    errors.append({
                        "path": q, "stage": "policy",
                        "message": f"Expected object, got {type(entry).__name__}",
                    })
                    continue
                cap_id = entry.get("capability")
                if not isinstance(cap_id, str) or not cap_id:
                    errors.append({
                        "path": q, "stage": "policy",
                        "message": "Missing required field: capability",
                    })
                    continue
                production = entry.get("production", False)
                if not isinstance(production, bool):
                    errors.append({
                        "path": q, "stage": "policy",
                        "message": f"Expected boolean, got {type(production).__name__}",
                    })
                    continue
                if production:
                    result = res.resolve(
                        CapabilityRequirement(adapter_id=cap_id, production=True))
                    if result.status != "ADMISSIBLE":
                        errors.append({
                            "path": q, "stage": "policy",
                            "message": f"Capability {cap_id!r} cannot satisfy "
                                       f"production requirement (state={result.state}: "
                                       f"{result.reason})",
                        })
    return errors


def validate_intake_doc(doc, source="<inline>", resolver=None):
    """Run the full pipeline over an already-parsed document."""
    stages = {}
    errors = []

    schema_errors = validate_schema(doc)
    stages["schema"] = "failed" if schema_errors else "passed"
    errors.extend({"path": e["path"], "message": e["message"], "stage": "schema"}
                  for e in schema_errors)

    game_info = {"is_game_intake": False}
    if not schema_errors:
        sem_errors, game_info = semantic_validate(doc)
        stages["semantic"] = "failed" if sem_errors else "passed"
        errors.extend(sem_errors)
        if not sem_errors:
            pol_errors = policy_validate(doc, game_info, resolver=resolver)
            stages["policy"] = "failed" if pol_errors else "passed"
            errors.extend(pol_errors)
        else:
            stages["policy"] = "skipped"
    else:
        stages["semantic"] = "skipped"
        stages["policy"] = "skipped"

    valid = not errors
    canon = canonical_bytes(doc) if valid else None
    report = {
        "valid": valid,
        "mission": MISSION_ID,
        "schema": {
            "id": SCHEMA_ID,
            "version": SCHEMA_VERSION,
            "hash": schema_hash(),
        },
        "subject": {
            "sigil": doc.get("sigil") if isinstance(doc, dict) else None,
            "intake_type": doc.get("intake_type") if isinstance(doc, dict) else None,
            "source": source,
        },
        "stages": stages,
        "errors": errors,
        "warnings": [],
        "game": game_info,
        "hash": ({
            "algorithm": "sha256",
            "digest": hashlib.sha256(canon).hexdigest(),
            "canonical_bytes": len(canon),
        } if valid else None),
        "validated_utc": _utcnow(),
    }
    return report


def validate_intake_bytes(raw: bytes, source="<bytes>", resolver=None):
    """Run the full pipeline over raw intake bytes (parse + all stages)."""
    doc, parse_errors = parse_intake_bytes(raw)
    if parse_errors:
        return {
            "valid": False,
            "mission": MISSION_ID,
            "schema": {"id": SCHEMA_ID, "version": SCHEMA_VERSION,
                       "hash": schema_hash()},
            "subject": {"sigil": None, "intake_type": None, "source": source},
            "stages": {"parse": "failed", "schema": "skipped",
                       "semantic": "skipped", "policy": "skipped"},
            "errors": parse_errors,
            "warnings": [],
            "game": {"is_game_intake": False},
            "hash": None,
            "validated_utc": _utcnow(),
        }
    report = validate_intake_doc(doc, source=source, resolver=resolver)
    report["stages"] = {"parse": "passed", **report["stages"]}
    return report


def validate_intake_file(path, resolver=None):
    with open(path, "rb") as f:
        raw = f.read()
    return validate_intake_bytes(raw, source=str(path), resolver=resolver)


def hash_intake_file(path, resolver=None):
    """Canonical hash. Fail-closed: requires parse + schema validity."""
    report = validate_intake_file(path, resolver=resolver)
    if report["stages"].get("parse") != "passed":
        return {"ok": False, "errors": report["errors"]}
    if report["stages"].get("schema") != "passed":
        return {"ok": False, "errors": report["errors"]}
    h = report["hash"]
    return {
        "ok": True,
        "algorithm": h["algorithm"],
        "hash": h["digest"],
        "canonical_bytes": h["canonical_bytes"],
        "sigil": report["subject"]["sigil"],
        "schema": report["schema"],
    }


def seal_report(report, key_path=None):
    """Seal a validation report with the repo's Ed25519 infrastructure.

    Sealing is attested, not assumed: when no signing key is available the
    report is returned with sealed=false and an explicit note.
    """
    from mini_concierge.cli.core.crypto import sign_payload

    body = {k: v for k, v in report.items()
            if k not in ("signature", "sealed", "signer", "seal_note")}
    payload = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sealed = dict(report)
    last_error = None
    candidates = [p for p in (key_path, "private.pem") if p]
    tried_default = False
    for candidate in candidates + [None]:
        if candidate is None and tried_default:
            continue
        if candidate is not None and not os.path.exists(candidate):
            continue
        try:
            if candidate is None:
                tried_default = True
                sig = sign_payload(payload)
            else:
                sig = sign_payload(payload, key_path=candidate)
        except Exception as e:  # noqa: BLE001 - attested fallback
            last_error = e
            continue
        sealed.update({
            "sealed": True,
            "signer": "miniConcierge-cli repo dev key (private.pem; verify with public.pem)",
            "signature": sig,
        })
        return sealed
    sealed.update({
        "sealed": False,
        "seal_note": f"signing unavailable: {last_error}",
    })
    return sealed
