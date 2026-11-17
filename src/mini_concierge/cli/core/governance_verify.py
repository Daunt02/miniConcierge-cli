"""Governance decision verification at trust boundaries (S2-03).

A GovernanceDecision is authored by the miniConcierge governance authority
(S2-01: ``miniconcierge.governor``) and signed with the authority's Ed25519
key.  This module verifies such decisions when they cross from one
component/process into another -- e.g. when the Muse membrane consumes a
decision produced by the governance authority.

Invariant: NO VERIFIED GOVERNANCE -> NO EXECUTION.

The module is consumer-side: it never signs, never governs, never executes.
It reuses the kernel's Ed25519 primitives but resolves keys explicitly from a
caller-supplied keyring (fingerprint -> public key bytes) -- there is no
ambient key resolution, so verification cannot silently succeed against an
unpinned key.

The canonical payload reconstruction below MUST match the authority's
signing bytes exactly (S1 ``lifecycle.canonical_json_bytes``: compact
separators, declaration-ordered keys, UTF-8).  The payload is rebuilt in the
fixed field order rather than trusting document order, so a reordered (but
otherwise identical) record still verifies -- while any altered field,
added field, or removed field fails.

SCOPE (fate ruling 2026-10-15, MS-MEGA-001): this module is the S2-track
Muse-membrane verifier. Its GovernanceDecision / requested-effect-ceiling
vocabulary is distinct from the canonical grants / capabilities / scopes
model. It is NOT the MVP admission boundary -- MVP authorization decisions
go through ``mvp/admission.py`` + ``mvp/sentinel_gates.py``. The two
enforcement points are complementary (defense in depth), not substitutes:
this module answers "is the membrane crossing trusted?" (pinned governor
keyring, NO-VERIFIED-GOVERNANCE invariant); ``admit()`` answers "does a
valid grant permit this operation right now?" at the backend seam.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

#: The nine pre-signature fields of a GovernanceDecision, in the exact
#: declaration order the authority signs (frozen S1 contract).
DECISION_FIELD_ORDER: Tuple[str, ...] = (
    "run_id",
    "decision",
    "requested_effect_ceiling",
    "granted_effect_ceiling",
    "policy_id",
    "gates",
    "civ_preflight_ref",
    "decided_at",
    "decider",
)

#: Ceilings the verifier will accept. WRITE/TRANSACT are vocabulary, not
#: capability: a decision requesting them is rejected here.
SUPPORTED_CEILINGS: Tuple[str, ...] = ("READ",)

#: Key family in the kernel keystore holding the governance authority keys.
GOVERNANCE_KEY_ID = "governance"

#: Stable identifier of the governance authority (S2-01).
GOVERNANCE_AUTHORITY_ID = "miniconcierge.governor"


# ---------------------------------------------------------------------------
# Canonical bytes + fingerprints
# ---------------------------------------------------------------------------

def canonical_decision_bytes(decision: Mapping[str, Any]) -> bytes:
    """Rebuild the exact bytes the authority signed.

    Raises ``ValueError`` on missing fields, unknown fields, or a present
    ``signature`` field (the signature is never part of its own payload).
    """
    if not isinstance(decision, Mapping):
        raise ValueError("decision must be a mapping")
    if "signature" in decision:
        raise ValueError("signature must be stripped before canonicalization")
    missing = [f for f in DECISION_FIELD_ORDER if f not in decision]
    if missing:
        raise ValueError(f"decision missing fields: {missing}")
    unknown = [k for k in decision.keys() if k not in DECISION_FIELD_ORDER]
    if unknown:
        raise ValueError(f"decision has unknown fields: {unknown}")
    ordered = {f: decision[f] for f in DECISION_FIELD_ORDER}
    return json.dumps(ordered, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def fingerprint_of_pem(public_pem: bytes) -> str:
    """Key fingerprint: sha256 over the stored public-PEM bytes.

    Mirrors the S1 receipt's ``_key_fingerprint`` so the fingerprint cited in
    adapter references and receipts names the same key the verifier pins.
    """
    return hashlib.sha256(public_pem).hexdigest()


def public_pem_for_private_key(private_pem: bytes) -> bytes:
    """Derive the public PEM for a private PEM (test/provisioning helper)."""
    priv = serialization.load_pem_private_key(private_pem, password=None)
    if not isinstance(priv, Ed25519PrivateKey):
        raise TypeError("not an Ed25519 private key")
    return priv.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CheckOutcome:
    name: str
    ok: bool
    detail: str = ""


@dataclass(frozen=True)
class DecisionVerification:
    ok: bool
    failure_code: Optional[str]
    checks: Tuple[CheckOutcome, ...] = field(default_factory=tuple)
    verified_fingerprint: Optional[str] = None


def _check(name: str, ok: bool, detail: str = "") -> CheckOutcome:
    return CheckOutcome(name=name, ok=ok, detail=detail)


def verify_decision(
    decision: Mapping[str, Any],
    *,
    expected_run_id: str,
    expected_requested_ceiling: str = "READ",
    expected_policy_id: Optional[str] = None,
    expected_authority_id: str = GOVERNANCE_AUTHORITY_ID,
    claimed_key_fingerprint: Optional[str] = None,
    pinned_keys: Mapping[str, bytes],
) -> DecisionVerification:
    """Verify a GovernanceDecision against pinned authority keys.

    ``pinned_keys`` maps fingerprint -> public-PEM bytes for keys the caller
    trusts for ``expected_authority_id``.  An empty mapping fails closed.

    Every check below must pass; the first failure determines
    ``failure_code``.  Presence of a signature, a governance reference, or a
    decision hash is never treated as successful verification -- only a valid
    Ed25519 signature from a pinned key over the reconstructed canonical
    payload, plus all bindings, counts.

    The reference's ``signature`` and ``key_fingerprint`` are consistency
    hints, not trust roots: when present they must match the embedded
    decision's signature and the actual verifying key's fingerprint, but the
    trust decision rests on the embedded signature verified against the
    pinned keyring.  Omitting a hint never weakens verification; contradicting
    one fails closed.
    """
    checks = []

    # -- material completeness (fail closed on anything missing) -----------
    if not isinstance(decision, Mapping):
        checks.append(_check("material-complete", False, "decision is not a mapping"))
        return DecisionVerification(False, "MISSING_DECISION", tuple(checks))
    checks.append(_check("material-complete", True))

    signature_hex = decision.get("signature")
    if not isinstance(signature_hex, str) or not signature_hex:
        checks.append(_check("signature-present", False, "no signature field"))
        return DecisionVerification(False, "MISSING_SIGNATURE", tuple(checks))
    try:
        signature_bytes = bytes.fromhex(signature_hex)
    except ValueError:
        signature_bytes = b""
    if len(signature_bytes) != 64:
        checks.append(_check("signature-present", False, "malformed signature hex"))
        return DecisionVerification(False, "MALFORMED_SIGNATURE", tuple(checks))
    checks.append(_check("signature-present", True))

    # -- canonical payload reconstruction ----------------------------------
    # The signature is over the nine pre-signature fields in declaration
    # order; strip exactly that key, reject every other unknown field.
    try:
        unsigned = dict(decision)
        del unsigned["signature"]
        payload_bytes = canonical_decision_bytes(unsigned)
    except (ValueError, KeyError) as exc:
        checks.append(_check("payload-canonical", False, str(exc)))
        return DecisionVerification(False, "PAYLOAD_NOT_CANONICAL", tuple(checks))
    checks.append(_check("payload-canonical", True,
                         f"{len(payload_bytes)} bytes, 9 fields"))

    # -- signature validity against pinned keys only ------------------------
    if not pinned_keys:
        checks.append(_check("signature-valid", False, "no pinned keys (fail closed)"))
        return DecisionVerification(False, "NO_PINNED_KEYS", tuple(checks))
    verified_fp: Optional[str] = None
    for fingerprint, public_pem in pinned_keys.items():
        try:
            public_key = serialization.load_pem_public_key(public_pem)
        except Exception:
            continue
        if not isinstance(public_key, Ed25519PublicKey):
            continue
        try:
            public_key.verify(signature_bytes, payload_bytes)
        except InvalidSignature:
            continue
        verified_fp = fingerprint
        break
    if verified_fp is None:
        checks.append(_check("signature-valid", False,
                             "no pinned key verifies the signature"))
        return DecisionVerification(False, "BAD_SIGNATURE", tuple(checks))
    checks.append(_check("signature-valid", True, f"key {verified_fp[:16]}..."))

    # -- key identity: pinned set + claimed fingerprint consistency ---------
    if claimed_key_fingerprint and claimed_key_fingerprint != verified_fp:
        checks.append(_check("key-known", False,
                             f"claimed fingerprint {claimed_key_fingerprint[:16]}... "
                             f"!= verifying key {verified_fp[:16]}..."))
        return DecisionVerification(False, "KEY_FINGERPRINT_MISMATCH",
                                    tuple(checks))
    checks.append(_check("key-known", True,
                         f"verifying key is pinned ({verified_fp[:16]}...)"))

    # -- run_id / request identity binding -----------------------------------
    if decision.get("run_id") != expected_run_id:
        checks.append(_check("run-binding", False,
                             f"decision.run_id={decision.get('run_id')!r} "
                             f"!= expected {expected_run_id!r}"))
        return DecisionVerification(False, "RUN_ID_MISMATCH", tuple(checks))
    checks.append(_check("run-binding", True))

    # -- requested ceiling binding (no WRITE/TRANSACT enablement) -----------
    requested = decision.get("requested_effect_ceiling")
    if requested != expected_requested_ceiling:
        checks.append(_check("ceiling-binding", False,
                             f"decision requests {requested!r}, "
                             f"expected {expected_requested_ceiling!r}"))
        return DecisionVerification(False, "CEILING_MISMATCH", tuple(checks))
    if requested not in SUPPORTED_CEILINGS:
        checks.append(_check("ceiling-binding", False,
                             f"ceiling {requested!r} not in supported {SUPPORTED_CEILINGS}"))
        return DecisionVerification(False, "CEILING_UNSUPPORTED", tuple(checks))
    checks.append(_check("ceiling-binding", True, f"ceiling={requested}"))

    # -- policy_id binding ----------------------------------------------------
    policy_id = decision.get("policy_id")
    if expected_policy_id is not None:
        if policy_id != expected_policy_id:
            checks.append(_check("policy-binding", False,
                                 f"decision policy {policy_id!r} != expected "
                                 f"{expected_policy_id!r}"))
            return DecisionVerification(False, "POLICY_MISMATCH", tuple(checks))
    elif not policy_id:
        checks.append(_check("policy-binding", False, "decision has no policy_id"))
        return DecisionVerification(False, "POLICY_MISSING", tuple(checks))
    checks.append(_check("policy-binding", True, f"policy_id={policy_id}"))

    # -- decision field validity ----------------------------------------------
    verdict = decision.get("decision")
    if verdict not in ("ALLOW", "DENY"):
        checks.append(_check("decision-valid", False, f"decision={verdict!r}"))
        return DecisionVerification(False, "BAD_DECISION_VALUE", tuple(checks))
    try:
        datetime.fromisoformat(str(decision.get("decided_at")))
    except (ValueError, TypeError):
        checks.append(_check("decision-valid", False, "bad decided_at"))
        return DecisionVerification(False, "BAD_TIMESTAMP", tuple(checks))
    if not decision.get("decider"):
        checks.append(_check("decision-valid", False, "empty decider"))
        return DecisionVerification(False, "BAD_DECIDER", tuple(checks))
    if not isinstance(decision.get("gates"), list):
        checks.append(_check("decision-valid", False, "gates is not a list"))
        return DecisionVerification(False, "BAD_GATES", tuple(checks))
    checks.append(_check("decision-valid", True, f"decision={verdict}"))

    # -- authority binding ----------------------------------------------------
    # Authority identity is established by key pinning (the pinned keyring is
    # resolved per authority_id by the caller), AND the signed decider label
    # must name that same authority: a pinned key signing as someone else is
    # a mismatch, not a delegation.
    if expected_authority_id != GOVERNANCE_AUTHORITY_ID:
        checks.append(_check("authority", False,
                             f"unexpected authority {expected_authority_id!r}"))
        return DecisionVerification(False, "UNKNOWN_AUTHORITY", tuple(checks))
    decider = decision.get("decider")
    if decider != expected_authority_id:
        checks.append(_check("authority", False,
                             f"signed decider {decider!r} != "
                             f"authority {expected_authority_id!r}"))
        return DecisionVerification(False, "AUTHORITY_MISMATCH", tuple(checks))
    checks.append(_check("authority", True, f"authority={expected_authority_id}"))

    return DecisionVerification(True, None, tuple(checks), verified_fp)


# ---------------------------------------------------------------------------
# Keyring resolution (production default)
# ---------------------------------------------------------------------------

def resolve_governance_keyring(
    key_id: str = GOVERNANCE_KEY_ID,
) -> Dict[str, bytes]:
    """Resolve pinned public keys for a governance key family.

    Reads the kernel keystore registry; only key versions usable for
    verification are pinned.  Returns fingerprint -> public-PEM bytes.
    Empty when the family is not provisioned -- callers fail closed.
    """
    from mini_concierge.cli.core.key_lifecycle import (  # lazy: avoid import cycles
        get_version_paths,
        load_registry,
    )

    keyring: Dict[str, bytes] = {}
    try:
        registry = load_registry()
    except Exception:
        return keyring
    for version in registry.get_versions_for_key_id(key_id):
        try:
            if not version.is_usable_for_verification():
                continue
            _priv, pub_path = get_version_paths(version.version_id)
            if not pub_path:
                continue
            pem = Path(str(pub_path)).read_bytes()
            # Only pin keys we can actually parse as Ed25519.
            public_key = serialization.load_pem_public_key(pem)
            if not isinstance(public_key, Ed25519PublicKey):
                continue
            keyring[fingerprint_of_pem(pem)] = pem
        except Exception:
            continue
    return keyring
