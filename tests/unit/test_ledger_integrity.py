"""Unit tests for tamper-evident ledger records."""
from __future__ import annotations

from mini_concierge.cli.core.ledger_integrity import (
    compute_ledger_hash,
    seal_ledger_record,
    verify_ledger_record,
)


def test_seal_ledger_record_adds_integrity_metadata():
    record = {"run_id": "run-abc12345", "status": "COMPLETED"}

    sealed = seal_ledger_record(record)

    assert sealed["trace_hash"] == compute_ledger_hash(record)
    assert sealed["trace_signature"]
    assert sealed["integrity_algorithm"] == "sha256+ed25519-v1"


def test_verify_ledger_record_accepts_valid_sealed_record():
    sealed = seal_ledger_record({"run_id": "run-abc12345", "status": "COMPLETED"})

    assert verify_ledger_record(sealed) is True


def test_verify_ledger_record_rejects_tampered_record():
    sealed = seal_ledger_record({"run_id": "run-abc12345", "status": "COMPLETED"})
    sealed["status"] = "FAILED"

    assert verify_ledger_record(sealed) is False


def test_verify_ledger_record_allows_legacy_unsealed_record():
    assert verify_ledger_record({"run_id": "run-abc12345", "status": "COMPLETED"}) is True
