"""Offline contract tests for the miniMuse Gmail observation receiver."""
import hashlib
import json
from pathlib import Path

import pytest

from mini_concierge.gmail_intake_receiver import (
    GmailIntakeContractError,
    receive_gmail_observation,
)


CONTRACT = Path(__file__).resolve().parents[1] / "contracts/gmail/mini-muse-gmail-observation.v1.schema.json"


def observation():
    return {
        "schema_version": "1.0",
        "source": "gmail.readonly",
        "observation_id": "gmail:m-1",
        "message_id": "m-1",
        "thread_id": "t-1",
        "history_id": "h-1",
        "internal_date": 1730000000000,
        "headers": {"from": "sender@example.test", "subject": "hello"},
        "labels": ["INBOX"],
        "snippet": "preview",
        "text_body": "private message body",
        "content_sha256": hashlib.sha256(b"private message body").hexdigest(),
    }


def test_receiver_validates_and_projects_without_retaining_body():
    record = receive_gmail_observation(
        observation(), account_subject="opaque-account-subject", contract_path=CONTRACT
    )
    projected = record.to_dict()
    assert projected["state"] == "DISCOVERED"
    assert projected["authorization_ref"] is None
    assert "text_body" not in projected
    assert "headers" not in projected
    assert "private message body" not in json.dumps(projected)


def test_idempotency_key_is_stable_per_account_and_message():
    first = receive_gmail_observation(observation(), account_subject="account-A", contract_path=CONTRACT)
    replay = receive_gmail_observation(observation(), account_subject="account-A", contract_path=CONTRACT)
    other = receive_gmail_observation(observation(), account_subject="account-B", contract_path=CONTRACT)
    assert first.record_id == replay.record_id
    assert first.record_id != other.record_id


def test_extra_execution_or_authority_fields_are_rejected():
    packet = observation()
    packet["authorization_ref"] = "forged"
    with pytest.raises(GmailIntakeContractError):
        receive_gmail_observation(packet, account_subject="account-A", contract_path=CONTRACT)


def test_missing_account_subject_fails_closed():
    with pytest.raises(GmailIntakeContractError):
        receive_gmail_observation(observation(), account_subject="", contract_path=CONTRACT)


def test_contract_rejects_oversized_body():
    packet = observation()
    packet["text_body"] = "x" * 65537
    with pytest.raises(GmailIntakeContractError):
        receive_gmail_observation(packet, account_subject="account-A", contract_path=CONTRACT)


def test_receiver_recomputes_content_digest():
    packet = observation()
    packet["text_body"] = "tampered body"
    with pytest.raises(GmailIntakeContractError):
        receive_gmail_observation(packet, account_subject="account-A", contract_path=CONTRACT)
