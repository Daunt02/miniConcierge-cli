"""miniMuse Gmail observation receiver (metadata-only, non-authorizing).

Validates the shared v1 contract and projects an observation into a stable,
deduplicable intake record. It does not call Gmail, retain message content,
write to miniQueue, invoke the lifecycle, or authorize/execute work.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import jsonschema


DEFAULT_CONTRACT = (
    Path(__file__).resolve().parents[2]
    / "contracts" / "gmail" / "mini-muse-gmail-observation.v1.schema.json"
)


class GmailIntakeContractError(ValueError):
    """An inbound observation failed contract or trust-boundary validation."""


@dataclass(frozen=True)
class GmailIntakeRecord:
    record_id: str
    source: str
    message_id: str
    thread_id: str
    history_id: str
    content_sha256: str
    labels: Tuple[str, ...]
    state: str = "DISCOVERED"
    authorization_ref: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def load_gmail_contract(path: Optional[Path] = None) -> Dict[str, Any]:
    contract_path = path or DEFAULT_CONTRACT
    try:
        with contract_path.open("r", encoding="utf-8") as stream:
            schema = json.load(stream)
        jsonschema.Draft202012Validator.check_schema(schema)
        return schema
    except (OSError, json.JSONDecodeError, jsonschema.SchemaError) as exc:
        raise GmailIntakeContractError("shared Gmail contract unavailable or invalid") from exc


def receive_gmail_observation(
    observation: Dict[str, Any], *, account_subject: str,
    contract_path: Optional[Path] = None,
) -> GmailIntakeRecord:
    """Validate and project one observation; account_subject is hashed, not stored."""
    if not isinstance(observation, dict):
        raise GmailIntakeContractError("observation must be a JSON object")
    if not isinstance(account_subject, str) or not account_subject.strip():
        raise GmailIntakeContractError("opaque account_subject is required for deduplication")
    schema = load_gmail_contract(contract_path)
    errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(observation),
                    key=lambda error: list(error.path))
    if errors:
        raise GmailIntakeContractError("observation violates v1 contract: " + errors[0].message)
    if observation.get("source") != "gmail.readonly":
        raise GmailIntakeContractError("only gmail.readonly observations are accepted")
    actual_digest = hashlib.sha256(observation["text_body"].encode("utf-8")).hexdigest()
    if actual_digest != observation["content_sha256"]:
        raise GmailIntakeContractError("content_sha256 does not match text_body")

    account_key = hashlib.sha256(account_subject.encode("utf-8")).hexdigest()
    material = account_key + "\0" + observation["message_id"]
    record_id = "gmail-intake:" + hashlib.sha256(material.encode("utf-8")).hexdigest()
    return GmailIntakeRecord(
        record_id=record_id,
        source="gmail.readonly",
        message_id=observation["message_id"],
        thread_id=observation["thread_id"],
        history_id=observation["history_id"],
        content_sha256=observation["content_sha256"],
        labels=tuple(observation["labels"]),
        state="DISCOVERED",
        authorization_ref=None,
    )
