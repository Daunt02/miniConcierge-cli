"""Shared S2-03 test authority for the Muse-side test suites.

A single hermetic Ed25519 keypair stands in for the governance authority
(``miniconcierge.governor``) across the adapter/bridge/e2e suites, plus
helpers that build S1-shaped signed decisions and adapter-facing verdict
projections embedding them.

Not a test module (leading underscore): imported by the suites above.
Pin it with ``authority_keyring=KEYRING`` (or monkeypatch the adapter's
``resolve_governance_keyring``) so V8 verifies against exactly this key.
"""
import json
import os

from cryptography.hazmat.primitives import serialization

from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.cli.core.governance_verify import (
    canonical_decision_bytes,
    fingerprint_of_pem,
)
from mini_concierge.muse_adapter import sha

AUTHORITY_ID = "miniconcierge.governor"
POLICY_ID = "pol-test-authority"

_PRIV_PEM, _PUB_PEM = generate_keypair()
_PRIV = serialization.load_pem_private_key(_PRIV_PEM, password=None)
FINGERPRINT = fingerprint_of_pem(_PUB_PEM)
KEYRING = {FINGERPRINT: _PUB_PEM}


def signed_decision(decision_id, verdict, decided_at_iso,
                    requested_ceiling="READ", policy_id=POLICY_ID):
    """S1-shaped GovernanceDecision; decision_id IS the run_id (S2-01)."""
    record = {
        "run_id": decision_id,
        "decision": verdict,
        "requested_effect_ceiling": requested_ceiling,
        "granted_effect_ceiling": requested_ceiling,
        "policy_id": policy_id,
        "gates": [{"gate": "test-harness", "result": "pass",
                   "detail": "signed fixture for the Muse-side suites"}],
        "civ_preflight_ref": None,
        "decided_at": decided_at_iso,
        "decider": AUTHORITY_ID,
    }
    record["signature"] = _PRIV.sign(
        canonical_decision_bytes(record)).hex()  # the exact bytes S1 signs
    return record


def write_signed_verdict(verdicts_dir, decision_id, verdict, request_id,
                         operation, scope, issued_at_iso, mutate=None):
    """Adapter-facing projection embedding the signed decision.

    ``mutate``: None | "tamper-after-hash" (flip the top-level verdict after
    hashing, the legacy adapter tamper case) | dict merged before hashing |
    callable applied to the body after hashing.
    """
    decision = signed_decision(decision_id, verdict, issued_at_iso)
    body = {
        "decision_id": decision_id,
        "verdict": verdict,
        "request_id": request_id,
        "operation": operation,
        "scope": scope,
        "constraints": {"time_bound_s": 60},
        "issued_by": AUTHORITY_ID,
        "issued_at": issued_at_iso,
        "authority_id": AUTHORITY_ID,
        "key_fingerprint": FINGERPRINT,
        "decision": decision,
    }
    if isinstance(mutate, dict):
        body.update(mutate)
    body["decision_hash"] = sha(
        {k: v for k, v in body.items() if k != "decision_hash"})
    if mutate == "tamper-after-hash":
        body["verdict"] = "ALLOW" if verdict == "DENY" else "DENY"
    elif callable(mutate):
        mutate(body)
    path = os.path.join(verdicts_dir, f"{decision_id}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(body, fh)
    return body


def governance_context_for(body):
    """Boundary reference fields for a signed projection."""
    return {
        "decision_id": body["decision_id"],
        "decision_hash": body["decision_hash"],
        "authority_id": body["authority_id"],
        "key_fingerprint": body["key_fingerprint"],
        "signature": body["decision"]["signature"],
    }
