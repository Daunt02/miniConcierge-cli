"""
miniSLM Telemetry Translator (miniSLM-v0.3 Simulation)
A deterministic local interpreter mapping Kairos events and Inverse-Artifact deviations
into natural language comments using a greedy temperature=0.0 strategy.

Safety-net fix (GBUF Quick-Start):
  - MINICONCIERGE_REDACT_DEBUG: set to '1' or 'true' to replace sensitive telemetry
    values (observed_pattern hashes, deviation magnitudes, state-vector excerpts) with
    [REDACTED] in translated output, preventing data leakage through log pipelines.
"""
from __future__ import annotations

import os
from typing import Any, Dict


def _redact_enabled() -> bool:
    """Return True if the redaction switch is active."""
    val = os.environ.get("MINICONCIERGE_REDACT_DEBUG", "").strip().lower()
    return val in ("1", "true", "yes", "on")


class MiniSLMTranslator:
    """
    Simulates a 3M parameter frozen transformer trained on synthetic telemetry data.
    """

    @staticmethod
    def translate(event: Dict[str, Any], payload_type: str) -> str:
        """
        Translates a telemetry event payload into a deterministic natural language sentence.

        Sensitive fields are replaced with [REDACTED] when MINICONCIERGE_REDACT_DEBUG
        is set to a truthy value ('1', 'true', 'yes', 'on').
        """
        redact = _redact_enabled()

        if payload_type == "kairos":
            component = event.get("component", "unknown")
            operation = event.get("operation", "unknown")
            potential = "[REDACTED]" if redact else f"{event.get('potential', 0.0):.4f}"
            threshold = "[REDACTED]" if redact else f"{event.get('threshold', 0.0):.4f}"

            # Deterministic, rule-based mapping simulating frozen LLM outputs
            if "lock" in operation.lower():
                return (
                    f"PROBABLE DEAD-LOCK ALERT: Component {component} executed "
                    f"{operation} with potential {potential} exceeding threshold {threshold}."
                )
            elif "memory" in operation.lower() or "cache" in operation.lower():
                return (
                    f"MEMORY INFLATION WARNING: Potential growth rate is "
                    f"{potential} vs threshold {threshold}."
                )
            else:
                return (
                    f"SYSTEM TRANSITION OBSERVED: Component {component} executed "
                    f"{operation} with potential {potential} exceeding threshold {threshold}."
                )

        elif payload_type == "artifact":
            component = event.get("component", "unknown")
            expected_artifact = event.get("expected_artifact", "unknown")
            deviation = "[REDACTED]" if redact else f"{event.get('deviation', 0.0):.4f}"
            # observed_pattern is a SHA-256 hash — redact if switch is on
            pattern_note = (
                " Observed pattern: [REDACTED]." if redact else ""
            )

            if "release" in expected_artifact.lower():
                return (
                    f"RESOURCE LEAK ALERT: Expected lock release '{expected_artifact}' is "
                    f"missing in component {component}. Cosine similarity deviation is "
                    f"{deviation}.{pattern_note}"
                )
            else:
                return (
                    f"NEGATIVE-SPACE ANOMALY: Missing expected artifact "
                    f"'{expected_artifact}' in component {component} "
                    f"(deviation = {deviation}).{pattern_note}"
                )

        return "TELEMETRY METRIC STABLE: No anomalous activity detected."
