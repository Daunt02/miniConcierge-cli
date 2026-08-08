"""MC-A2 Gemma3 Prompt-Template Registry.

A static registry of frozen prompt templates tuned for local small-model
(Gemma3) execution. Templates are compact, avoid external tool-call grammar,
and are versioned so that the TUB config hash can pin the exact template used
for a given render. Rendering is deterministic: the same template + payload
always yields byte-identical output.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

# Immutable registry of frozen templates. Keys are payload types; each value is
# a PAC-pipe template string using ``{placeholders}`` for substitution.
FROZEN_TEMPLATES: Dict[str, str] = {
    "kairos": (
        "Component {component} executed operation {operation} with potential "
        "{potential} against threshold {threshold}."
    ),
    "artifact": (
        "Expected artifact '{expected_artifact}' in component {component} registered "
        "deviation {deviation}."
    ),
    "capsule": (
        "Render capsule '{capsule_id}' for topic '{topic}'. Confidence {confidence}."
    ),
    "dossier": (
        "Render dossier for topic '{topic}'. Deep-dive across {sections} sections. "
        "Confidence {confidence}."
    ),
    "default": "System event observed: {summary}.",
}

TEMPLATE_VERSION = "1.0.0"


@dataclass(frozen=True)
class RenderedPrompt:
    """Output of a frozen-template render.

    Attributes:
        text: The rendered prompt text (byte-deterministic).
        template_key: Which frozen template was used.
        version: Template registry version.
        template_hash: SHA-256 of the exact template text used.
    """

    text: str
    template_key: str
    version: str = TEMPLATE_VERSION
    template_hash: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "template_key": self.template_key,
            "version": self.version,
            "template_hash": self.template_hash,
        }


def _template_hash(template: str) -> str:
    return hashlib.sha256(template.encode("utf-8")).hexdigest()


def render_prompt(payload_type: str, fields: Dict[str, Any]) -> RenderedPrompt:
    """Deterministically render a frozen template for a payload type.

    Args:
        payload_type: One of the keys in :data:`FROZEN_TEMPLATES`.
        fields: Substitution values. Missing placeholders are replaced with the
            literal string ``<missing:{name}>`` to keep output deterministic.

    Returns:
        A :class:`RenderedPrompt` with byte-deterministic ``text``.
    """
    template_key = payload_type if payload_type in FROZEN_TEMPLATES else "default"
    template = FROZEN_TEMPLATES[template_key]

    safe_fields: Dict[str, str] = {}
    for name in fields:
        val = fields[name]
        safe_fields[name] = val if isinstance(val, str) else json.dumps(val, sort_keys=True)

    text = _substitute(template, safe_fields)
    return RenderedPrompt(
        text=text,
        template_key=template_key,
        template_hash=_template_hash(template),
    )


def _substitute(template: str, fields: Dict[str, str]) -> str:
    """Replace ``{name}`` placeholders, leaving unknown ones deterministic."""
    out = template
    for name, value in fields.items():
        out = out.replace("{" + name + "}", value)
    # Deterministic fallback for any remaining unknown placeholders.
    marker = "<missing:"
    while marker in out:
        start = out.index(marker)
        end = out.index("}", start)
        out = out[:start] + "<missing>" + out[end + 1:]
    return out


def registry_snapshot() -> Dict[str, Any]:
    """Snapshot of the template registry (version + per-key hashes)."""
    return {
        "version": TEMPLATE_VERSION,
        "templates": {
            key: _template_hash(tpl) for key, tpl in FROZEN_TEMPLATES.items()
        },
    }


def registry_hash() -> str:
    """Canonical hash of the whole template registry (for config hash)."""
    raw = json.dumps(registry_snapshot(), sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def load_templates_from_dir(path: str) -> None:
    """Load additional frozen templates from a directory (extension point).

    Args:
        path: Directory containing ``*.template.json`` files, each a dict mapping
            ``{payload_type: "template string"}``. This is a *static* load performed
            at build time; runtime use should prefer the frozen registry so that
            determinism is preserved. No-op if the directory is absent.
    """
    p = Path(path)
    if not p.is_dir():
        return
    for fp in sorted(p.glob("*.template.json")):
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for key, tpl in data.items():
            if isinstance(key, str) and isinstance(tpl, str):
                FROZEN_TEMPLATES.setdefault(key, tpl)
