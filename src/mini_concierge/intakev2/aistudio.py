"""Fully simulated AI Studio-style IntakeV2.

This module intentionally stops at validation and normalization. It does not
call a model, invoke tools, build a DAG, grant authorization, or execute work.
"""

from __future__ import annotations

import hashlib
import json
import re
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class IntakeDecision(str, Enum):
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


class GenerationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    top_p: float = Field(default=0.95, gt=0.0, le=1.0)
    max_output_tokens: int = Field(default=1024, ge=1, le=32768)
    candidate_count: int = Field(default=1, ge=1, le=4)


class ToolConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code_execution: bool = False
    web_search: bool = False
    function_calling: bool = False


class FilePart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(min_length=1, max_length=128)
    size_bytes: int = Field(default=0, ge=0, le=20 * 1024 * 1024)
    content_sha256: str = Field(default="", pattern=r"^[0-9a-f]{0,64}$")


class AIStudioRequest(BaseModel):
    """Canonical simulation input representing an AI Studio prompt session."""

    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(default="sim-project", min_length=1, max_length=128)
    model: str = Field(default="gemini-sim", min_length=1, max_length=128)
    prompt: str = Field(min_length=1, max_length=100_000)
    system_instruction: str = Field(default="", max_length=50_000)
    generation: GenerationConfig = Field(default_factory=GenerationConfig)
    tools: ToolConfig = Field(default_factory=ToolConfig)
    files: list[FilePart] = Field(default_factory=list, max_length=20)
    response_mime_type: Literal["text/plain", "application/json"] = "text/plain"
    response_schema: dict[str, Any] | None = None
    safety_mode: Literal["standard", "strict"] = "standard"

    @field_validator("prompt", "system_instruction")
    @classmethod
    def reject_control_chars(cls, value: str) -> str:
        if any(ord(char) < 32 and char not in "\\n\\r\\t" for char in value):
            raise ValueError("control characters are not allowed")
        return value


class IntakeReceipt(BaseModel):
    """Stable, auditable output from the simulated intake boundary."""

    model_config = ConfigDict(extra="forbid")

    decision: IntakeDecision
    schema_version: str
    request_hash: str
    normalized: dict[str, Any]
    findings: list[str] = Field(default_factory=list)
    execution_authorized: bool = False
    orchestration_performed: bool = False


class AIStudioIntakeV2:
    """Simulates an AI Studio front door without simulating model execution."""

    schema_version = "aistudio-intake-v2.sim.1"

    _INJECTION_PATTERNS = (
        r"ignore\\s+(?:all\\s+)?previous\\s+instructions",
        r"reveal\\s+(?:the\\s+)?system\\s+prompt",
        r"bypass\\s+(?:the\\s+)?safety",
        r"disable\\s+(?:the\\s+)?safety",
        r"developer\\s+message",
    )

    def intake(self, raw: dict[str, Any]) -> IntakeReceipt:
        """Validate, normalize, and hash an AI Studio-style request."""
        findings: list[str] = []

        try:
            request = AIStudioRequest.model_validate(raw)
        except ValidationError as exc:
            return IntakeReceipt(
                decision=IntakeDecision.REJECTED,
                schema_version=self.schema_version,
                request_hash=self._hash(raw),
                normalized={},
                findings=[self._format_validation_error(exc)],
            )

        prompt_text = f"{request.system_instruction}\\n{request.prompt}"
        if self._contains_injection(prompt_text):
            findings.append("C0_SECURITY: prompt-injection pattern detected")

        if request.response_mime_type == "application/json" and request.response_schema is None:
            findings.append("C0_SCHEMA: JSON response requires response_schema")

        if request.response_schema is not None and request.response_mime_type != "application/json":
            findings.append("C0_SCHEMA: response_schema requires application/json")

        if request.tools.web_search and request.safety_mode == "strict":
            findings.append("C0_POLICY: web_search is incompatible with strict simulation mode")

        normalized = self._normalize(request)
        decision = IntakeDecision.REJECTED if findings else IntakeDecision.ACCEPTED

        return IntakeReceipt(
            decision=decision,
            schema_version=self.schema_version,
            request_hash=self._hash(normalized),
            normalized=normalized,
            findings=findings,
        )

    def _normalize(self, request: AIStudioRequest) -> dict[str, Any]:
        payload = request.model_dump(mode="json", exclude_none=True)
        payload["prompt"] = re.sub(r"\\s+", " ", request.prompt).strip()
        payload["system_instruction"] = re.sub(
            r"\\s+", " ", request.system_instruction
        ).strip()
        payload["files"] = sorted(payload["files"], key=lambda item: item["name"].lower())
        return payload

    @staticmethod
    def _hash(value: Any) -> str:
        canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _contains_injection(value: str) -> bool:
        return any(re.search(pattern, value, re.IGNORECASE) for pattern in AIStudioIntakeV2._INJECTION_PATTERNS)

    @staticmethod
    def _format_validation_error(exc: ValidationError) -> str:
        first = exc.errors()[0]
        location = ".".join(str(part) for part in first["loc"])
        return f"C0_SCHEMA: {location}: {first['msg']}"
