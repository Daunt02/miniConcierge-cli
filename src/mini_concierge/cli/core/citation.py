"""MC-A6 Citation Embedding & Confidence-Prefix Tagging.

Embeds ``<fact source=… confidence=…>`` tags and a ``【c=0.84】`` confidence
prefix into rendered artifacts. The confidence value is carried along with the
fact so that downstream SENTINEL C2 checks can verify that every fact tag maps
to an EvidenceMatrix claim within ±0.02.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, Optional

CONFIDENCE_TOLERANCE = 0.02

_FACT_TAG_RE = re.compile(r"<fact\s+source=(?P<quote>[\"'])(?P<source>.*?)(?P=quote)"
                          r"\s+confidence=(?P<quote2>[\"'])(?P<confidence>.*?)(?P=quote2)\s*/>")


@dataclass(frozen=True)
class Citation:
    """A single embedded citation fact.

    Attributes:
        source: Source reference (EvidenceMatrix claim id or URI).
        confidence: Confidence value in ``[0,1]``.
    """

    source: str
    confidence: float

    def to_dict(self) -> Dict[str, Any]:
        return {"source": self.source, "confidence": self.confidence}


def _clamp_conf(value: float) -> float:
    return max(0.0, min(1.0, round(value, 4)))


def embed_fact(
    text: str,
    source: str,
    confidence: float,
    prefix: bool = True,
) -> str:
    """Embed a citation fact into a text artifact.

    Args:
        text: The artifact text.
        source: Evidence source reference.
        confidence: Confidence in ``[0,1]``.
        prefix: If True, prepend ``【c=0.84】`` confidence-prefix tag.

    Returns:
        The text with an appended ``<fact source=… confidence=…/>`` tag and an
        optional leading confidence prefix.
    """
    conf = _clamp_conf(confidence)
    tag = f'<fact source="{source}" confidence="{conf:.2f}"/>'
    if prefix:
        return f"【c={conf:.2f}】{text} {tag}"
    return f"{text} {tag}"


def extract_facts(text: str) -> list[Dict[str, Any]]:
    """Parse all ``<fact .../>`` tags from a rendered artifact."""
    facts: list[Dict[str, Any]] = []
    for m in _FACT_TAG_RE.finditer(text):
        try:
            conf = float(m.group("confidence"))
        except ValueError:
            conf = 0.0
        facts.append({"source": m.group("source"), "confidence": conf})
    return facts


def verify_confidence(
    text: str,
    reference_confidence: float,
    tolerance: float = CONFIDENCE_TOLERANCE,
) -> bool:
    """Verify every embedded fact's confidence is within ``tolerance``.

    Args:
        text: Rendered artifact text.
        reference_confidence: Expected confidence value.
        tolerance: Allowed deviation (default ±0.02).

    Returns:
        True if all facts are within tolerance (or no facts exist).
    """
    facts = extract_facts(text)
    if not facts:
        return True
    return all(
        abs(f["confidence"] - reference_confidence) <= tolerance for f in facts
    )


def extract_confidence_prefix(text: str) -> Optional[float]:
    """Extract the leading ``【c=0.84】`` confidence-prefix value, if present."""
    m = re.match(r"\s*【c=([0-9.]+)】", text)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None
