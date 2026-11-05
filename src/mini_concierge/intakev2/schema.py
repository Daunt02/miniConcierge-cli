"""Canonical IntakeV2 contract — single source of truth.

Ported from 'MiniConcierge_ IntakeV2.docx' (Cab Driver Suite, OpenAPI 3.1
section) via the hand-rolled reference validator
(~/workspace/intakes/tower-defense-ad-recreation/validate_intake_v2.py).

The LEVELS tables below are the contract. build_json_schema() renders the
machine-readable JSON Schema (draft 2020-12) from the same tables, so the
shipped intake_v2.schema.json cannot drift from the enforcing validator:
tests assert byte-equality of the shipped file and verdict parity between
this validator and the rendered schema.

Intentional deviations from the hand-rolled reference are listed in
DEVIATIONS with rationale. Everything else is a faithful port, including
error paths ($.a.b[0].c) and message wording.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = "2.0.0"
SCHEMA_ID = "intake_v2.schema.json"
SCHEMA_SOURCE = "MiniConcierge_ IntakeV2.docx (Cab Driver Suite, OpenAPI 3.1 section)"

DEVIATIONS = [
    "meta/app presence: the reference only validated these objects when they "
    "were dicts, silently ignoring wrong-typed values. The canonical contract "
    "requires object type when present (the docx declares them as objects).",
    "root non-object: the reference assumed a JSON object at $. The canonical "
    "validator fails closed with 'Expected object' instead of raising.",
    "deliverable id pattern normalized to ^[a-z0-9][a-z0-9._-]{2,63}$ (the "
    "reference built it via brace-unescaping indirection).",
]

# ---------------------------------------------------------------------------
# Rule DSL
# ---------------------------------------------------------------------------
# ("str", min_l, max_l, pattern)  ("enum", [...])  ("bool",)
# ("int", lo, hi)  ("datetime",)  ("obj", level)  ("arr", item, min_n, max_n, count_msg)
# ("anyobj",)


def S(min_l=None, max_l=None, pattern=None):
    return ("str", min_l, max_l, pattern)


def E(*vals):
    return ("enum", list(vals))


BOOL = ("bool",)


def IntRange(lo, hi):
    return ("int", lo, hi)


DT = ("datetime",)


def Obj(level):
    return ("obj", level)


def A(item, min_n=None, max_n=None, count_msg=None):
    return ("arr", item, min_n, max_n, count_msg)


ANYOBJ = ("anyobj",)

LEVELS = {
    "root": {
        "required": [
            "protocol_version", "sigil", "command", "intake_type",
            "constraints", "environment", "requested_deliverables", "payload",
        ],
        "fields": {
            "protocol_version": S(pattern=r"^v2(\.\d+){0,2}$"),
            "sigil": S(min_l=3, max_l=80, pattern=r"^[A-Z0-9][A-Z0-9._-]*$"),
            "command": S(min_l=1, max_l=2000),
            "intake_type": E("mission", "task", "prompt_pack", "analysis", "spec", "run_request"),
            "interpreted_goal": S(max_l=1200),
            "constraints": Obj("constraints"),
            "environment": Obj("environment"),
            "requested_deliverables": A(
                Obj("deliverable"), 1, 32, "Expected 1..32 deliverables"),
            "payload": Obj("payload"),
            "meta": Obj("meta"),
        },
    },
    "constraints": {
        "required": ["allow_web", "allow_tools", "max_nodes", "max_checkpoints",
                     "deterministic_policy"],
        "fields": {
            "allow_web": BOOL,
            "allow_tools": BOOL,
            "max_nodes": IntRange(1, 256),
            "max_checkpoints": IntRange(0, 16),
            "deterministic_policy": E("strict", "best_effort", "none"),
        },
    },
    "environment": {
        "required": ["runtime", "os", "timezone"],
        "fields": {
            "runtime": E("local", "ci", "cloud", "browser", "mobile"),
            "os": E("windows", "linux", "macos", "ios", "android", "unknown"),
            "timezone": S(),
            "locale": S(),
            "app": Obj("app"),
        },
    },
    "app": {
        "required": [],
        "fields": {
            "name": S(max_l=80),
            "version": S(max_l=32),
        },
    },
    "deliverable": {
        "required": ["id", "type"],
        "fields": {
            "id": S(pattern=r"^[a-z0-9][a-z0-9._-]{2,63}$"),
            "type": E("json", "yaml", "md", "pdf", "zip", "code", "diagram", "text"),
            "description": S(max_l=400),
            "required": BOOL,
        },
    },
    "payload": {
        "required": ["arena", "data"],
        "fields": {
            "arena": E("aistudio", "github_copilot", "chat_only", "wearables",
                       "api_only", "custom"),
            "data": ANYOBJ,
            "attachments": A(Obj("attachment"), None, 16,
                             "Expected at most 16 attachments"),
        },
    },
    "attachment": {
        "required": ["ref_type", "ref"],
        "fields": {
            "ref_type": E("url", "file_id", "doc_id", "sha256"),
            "ref": S(max_l=512),
            "note": S(max_l=200),
        },
    },
    "meta": {
        "required": [],
        "fields": {
            "request_id": S(max_l=80),
            "created_utc": DT,
            "source": E("user", "cabdriver", "import", "system"),
            "notes": S(max_l=600),
        },
    },
}


# ---------------------------------------------------------------------------
# Schema validator (enforcement engine)
# ---------------------------------------------------------------------------

def validate_schema(doc):
    """Validate a parsed intake document against the canonical contract.

    Returns a list of {"path", "message"} in deterministic traversal order.
    Empty list == schema-valid.
    """
    errors = []

    def err(path, msg):
        errors.append({"path": path, "message": msg})

    def check_no_extra(obj, allowed, path):
        for k in sorted(set(obj.keys()) - set(allowed)):
            err(path, f"Additional properties are not allowed: {k}")

    def check_value(v, rule, path):
        kind = rule[0]
        if kind == "str":
            _, min_l, max_l, pattern = rule
            if not isinstance(v, str):
                err(path, f"Expected string, got {type(v).__name__}")
                return
            if min_l is not None and len(v) < min_l:
                err(path, f"String shorter than minLength {min_l}")
            if max_l is not None and len(v) > max_l:
                err(path, f"String longer than maxLength {max_l}")
            if pattern and not re.match(pattern, v):
                err(path, f"String does not match pattern {pattern}")
        elif kind == "enum":
            if v not in rule[1]:
                err(path, f"Value {v!r} not in enum {rule[1]}")
        elif kind == "bool":
            if not isinstance(v, bool):
                err(path, f"Expected boolean, got {type(v).__name__}")
        elif kind == "int":
            _, lo, hi = rule
            if not isinstance(v, int) or isinstance(v, bool):
                err(path, f"Expected integer, got {type(v).__name__}")
                return
            if not (lo <= v <= hi):
                err(path, f"Expected integer {lo}..{hi}")
        elif kind == "datetime":
            if not isinstance(v, str):
                err(path, f"Expected string, got {type(v).__name__}")
                return
            try:
                datetime.fromisoformat(v.replace("Z", "+00:00"))
            except Exception:
                err(path, "Not a valid date-time")
        elif kind == "obj":
            check_obj(v, rule[1], path)
        elif kind == "arr":
            _, item_rule, min_n, max_n, count_msg = rule
            if not isinstance(v, list):
                err(path, f"Expected array, got {type(v).__name__}")
                return
            if count_msg and ((min_n is not None and len(v) < min_n)
                              or (max_n is not None and len(v) > max_n)):
                err(path, count_msg)
            for i, item in enumerate(v):
                check_value(item, item_rule, f"{path}[{i}]")
        elif kind == "anyobj":
            if not isinstance(v, dict):
                err(path, f"Expected object, got {type(v).__name__}")
        else:  # pragma: no cover - defensive
            err(path, f"Unknown rule kind: {kind}")

    def check_obj(obj, level_name, path):
        level = LEVELS[level_name]
        if not isinstance(obj, dict):
            err(path, f"Expected object, got {type(obj).__name__}")
            return
        check_no_extra(obj, level["fields"].keys(), path)
        for f in level["required"]:
            if f not in obj:
                err(path, f"Missing required field: {f}")
        for f, rule in level["fields"].items():
            if f in obj:
                check_value(obj[f], rule, f"{path}.{f}")

    if not isinstance(doc, dict):
        err("$", f"Expected object, got {type(doc).__name__}")
        return errors
    check_obj(doc, "root", "$")
    return errors


# ---------------------------------------------------------------------------
# JSON Schema rendering (canonical published contract)
# ---------------------------------------------------------------------------

def _rule_to_jsonschema(rule):
    kind = rule[0]
    if kind == "str":
        _, min_l, max_l, pattern = rule
        s = {"type": "string"}
        if min_l is not None:
            s["minLength"] = min_l
        if max_l is not None:
            s["maxLength"] = max_l
        if pattern:
            s["pattern"] = pattern
        return s
    if kind == "enum":
        return {"enum": rule[1]}
    if kind == "bool":
        return {"type": "boolean"}
    if kind == "int":
        return {"type": "integer", "minimum": rule[1], "maximum": rule[2]}
    if kind == "datetime":
        return {"type": "string", "format": "date-time"}
    if kind == "obj":
        return _level_to_jsonschema(rule[1])
    if kind == "arr":
        _, item, min_n, max_n, _msg = rule
        s = {"type": "array", "items": _rule_to_jsonschema(item)}
        if min_n is not None:
            s["minItems"] = min_n
        if max_n is not None:
            s["maxItems"] = max_n
        return s
    if kind == "anyobj":
        return {"type": "object"}
    raise ValueError(f"Unknown rule kind: {kind}")


def _level_to_jsonschema(level_name):
    level = LEVELS[level_name]
    return {
        "type": "object",
        "additionalProperties": False,
        "required": level["required"],
        "properties": {f: _rule_to_jsonschema(r) for f, r in level["fields"].items()},
    }


def build_json_schema():
    """Render the canonical JSON Schema (draft 2020-12) from the rule tables."""
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"https://miniConcierge.local/schemas/{SCHEMA_ID}",
        "title": "IntakeV2",
        "version": SCHEMA_VERSION,
        "description": f"Canonical IntakeV2 contract. Source: {SCHEMA_SOURCE}.",
    }
    schema.update(_level_to_jsonschema("root"))
    return schema


def schema_json_text():
    return json.dumps(build_json_schema(), indent=2, ensure_ascii=False) + "\n"


def schema_hash():
    return hashlib.sha256(schema_json_text().encode("utf-8")).hexdigest()


def main():
    out = Path(__file__).with_name(SCHEMA_ID)
    out.write_text(schema_json_text(), encoding="utf-8")
    print(f"wrote {out} sha256={schema_hash()}")


if __name__ == "__main__":
    main()
