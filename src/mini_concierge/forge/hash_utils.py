"""Deterministic hashing & canonical serialization for Forge."""
from __future__ import annotations

import hashlib
import json
from typing import Any


def stable_stringify(value: Any) -> str:
    # dataclass support
    if hasattr(value, "__dataclass_fields__"):
        try:
            from dataclasses import asdict
            return stable_stringify(asdict(value))
        except Exception:
            pass
    if value is None or isinstance(value, (str, int, float, bool)):
        return json.dumps(value, sort_keys=True, separators=(",", ":"))
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(stable_stringify(v) for v in value) + "]"
    if isinstance(value, dict):
        keys = sorted(value.keys())
        parts = [json.dumps(k) + ":" + stable_stringify(value[k]) for k in keys]
        return "{" + ",".join(parts) + "}"
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"))
    except TypeError:
        return json.dumps(str(value), sort_keys=True, separators=(",", ":"))

def fnv1a32(text: str) -> str:
    h = 0x811c9dc5
    for ch in text:
        h ^= ord(ch)
        h = (h * 0x01000193) & 0xFFFFFFFF
    return format(h, "08x")

def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def canonical_hash(value: Any) -> str:
    return sha256_hex(stable_stringify(value))

def content_hash(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()

def artifact_identity_hash(spec: Any) -> str:
    return canonical_hash(spec)
