"""Unified verify-evidence procedure (Mission 02 / C7).

Composes the four §6 checks for a mission run — outcome, receipt integrity,
authorization context, audit continuity — and emits a signed verification
receipt. Wired to the mission record: the VERIFIED lifecycle transition
carries the verification receipt ref.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import uuid4

from pydantic import BaseModel, Field

from mini_concierge.cli.core import crypto as _crypto
from mini_concierge.cli.core.event_log import EventLog

from .admission import AdmissionDecision, AdmissionRecord, verify_admission_signature
from .grants import GrantLedger, _env_keys, verify_grant_signature
from .miniqueue.service import MiniQueue


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class VerificationReport(BaseModel):
    """Signed result of the four §6 evidence checks."""

    verification_id: str = Field(..., min_length=1)
    run_id: str = Field(..., min_length=1)
    mission_id: str = Field(..., min_length=1)
    checks: dict[str, dict[str, Any]] = Field(
        ..., description="outcome / receipt_integrity / authz_context / audit_continuity (+ data_integrity / build_integrity when receipts are provided)"
    )
    all_ok: bool
    verified_at: str = Field(default_factory=_utcnow)
    verifier: str = Field(default="miniConcierge-verify")
    signature: str = Field(..., min_length=1)


def canonical_verification_bytes(rep: VerificationReport) -> bytes:
    payload = rep.model_dump(exclude={"signature"})
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _check_outcome(outcome: dict[str, Any]) -> dict[str, Any]:
    ok = outcome.get("ok") is True
    return {"ok": ok, "detail": outcome.get("detail", "")}


def _check_receipt_integrity(
    queue: MiniQueue, grant_ledger: GrantLedger, grant_id: str,
    grant_public_key_pem: Optional[str],
) -> dict[str, Any]:
    chain_ok = queue.verify_ledger_chain()
    try:
        grant = grant_ledger.get(grant_id)
        sig_ok = verify_grant_signature(grant, grant_public_key_pem)
    except KeyError:
        sig_ok = False
    ok = chain_ok and sig_ok
    return {"ok": ok, "detail": {"queue_ledger_chain_ok": chain_ok, "grant_signature_ok": sig_ok}}


def _check_authz_context(
    grant_ledger: GrantLedger,
    grant_id: str,
    admission: AdmissionRecord,
    grant_public_key_pem: Optional[str],
    admission_public_key_pem: Optional[str],
) -> dict[str, Any]:
    reasons: list[str] = []
    try:
        grant = grant_ledger.get(grant_id)
    except KeyError:
        return {"ok": False, "detail": "grant not in ledger"}
    if not verify_grant_signature(grant, grant_public_key_pem):
        reasons.append("grant signature invalid")
    if grant_ledger.is_revoked(grant_id):
        reasons.append("grant revoked")
    if admission.decision != AdmissionDecision.ALLOW:
        reasons.append(f"admission decision is {admission.decision.value}")
    if admission.grant_id != grant_id:
        reasons.append("admission references a different grant")
    if not verify_admission_signature(admission, admission_public_key_pem):
        reasons.append("admission signature invalid")
    ok = not reasons
    return {"ok": ok, "detail": "; ".join(reasons) if reasons else "grant+admission valid"}


def _check_audit_continuity(event_log: EventLog, expected_run_hash: Optional[str]) -> dict[str, Any]:
    seqs = [e.seq for e in event_log]
    contiguous = seqs == list(range(seqs[0], seqs[0] + len(seqs))) if seqs else True
    run_hash = event_log.compute_run_hash() if seqs else ""
    hash_ok = (expected_run_hash is None) or (run_hash == expected_run_hash)
    ok = contiguous and hash_ok
    return {
        "ok": ok,
        "detail": {"seq_contiguous": contiguous, "run_hash": run_hash, "hash_match": hash_ok},
    }


def _check_data_integrity(data_receipts: list[dict[str, Any]], data_adapter: Any) -> dict[str, Any]:
    """X05 (miniData): content-hash integrity of data-operation receipts.

    Local import keeps verify.py decoupled from minidata at import time.
    Each receipt's content hash is recomputed from the live adapter store
    (delete receipts verify by tombstone absence).
    """
    from .minidata import verify_data_integrity

    if data_adapter is None:
        return {"ok": False, "detail": "data receipts provided without a data adapter to verify against"}
    results = [verify_data_integrity(r, data_adapter) for r in data_receipts]
    failures = [r["detail"] for r in results if not r["ok"]]
    return {
        "ok": not failures,
        "detail": {"receipts_checked": len(results), "failures": failures},
    }


def _check_build_integrity(
    build_receipts: list[dict[str, Any]], build_sources: dict[str, str] | None
) -> dict[str, Any]:
    """X06 (miniBuild): content-hash integrity of build-operation receipts.

    Local import keeps verify.py decoupled from minibuild at import time.
    Each receipt's geometry hash is recomputed from its target's live source
    tree (source drift after the build fails verification). ``build_sources``
    maps receipt target -> source directory.
    """
    from .minibuild import verify_build_integrity

    if not build_sources:
        return {"ok": False, "detail": "build receipts provided without source dirs to verify against"}
    results = []
    for r in build_receipts:
        src = build_sources.get(r.get("target", ""))
        if src is None:
            results.append({"ok": False, "detail": f"no source dir for target {r.get('target')!r}"})
        else:
            results.append(verify_build_integrity(r, src))
    failures = [r["detail"] for r in results if not r["ok"]]
    return {
        "ok": not failures,
        "detail": {"receipts_checked": len(results), "failures": failures},
    }


def _check_forge_integrity(
    forge_receipts: list[dict[str, Any]], forge_artifacts: dict[str, bytes] | None
) -> dict[str, Any]:
    """X07 (miniForge): content-hash integrity of forge-operation receipts.

    Local import keeps verify.py decoupled from miniforge at import time.
    Each receipt's output hash is recomputed from the artifact's forged
    bytes (tampered bytes after forging fail verification).
    ``forge_artifacts`` maps receipt artifact_id -> forged bytes.
    """
    from .miniforge import verify_forge_integrity

    if not forge_artifacts:
        return {"ok": False, "detail": "forge receipts provided without artifacts to verify against"}
    results = []
    for r in forge_receipts:
        data = forge_artifacts.get(r.get("artifact_id", ""))
        if data is None:
            results.append({"ok": False, "detail": f"no forged bytes for artifact {r.get('artifact_id')!r}"})
        else:
            results.append(verify_forge_integrity(r, data))
    failures = [r["detail"] for r in results if not r["ok"]]
    return {
        "ok": not failures,
        "detail": {"receipts_checked": len(results), "failures": failures},
    }


def _check_provenance_integrity(
    git_receipts: list[dict[str, Any]],
    public_key_pem: Optional[str] = None,
    *,
    ledger_path: Optional[str] = None,
    authority_receipts: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """X08 (miniGit): provenance integrity of git-operation receipts.

    Local import keeps verify.py decoupled from minigit at import time.
    Each receipt is verified WITH execution binding (R2, Q-A form (a)
    BIND): its Ed25519 signature must verify and its
    `authority_receipt_hash` must hash-match a receipt the authority
    actually emitted into the configured receipt source (``ledger_path``
    — the governed seam's MiniGitLedger — and/or ``authority_receipts``),
    in terminal VERIFIED state, whose post-state HEAD equals the claimed
    commit SHA. With NO receipt source configured the check FAILS:
    a provenance claim cannot verify on signature + existence alone.
    """
    from .minigit import verify_provenance_integrity

    results = [
        verify_provenance_integrity(
            r, public_key_pem,
            ledger_path=ledger_path, authority_receipts=authority_receipts,
        )
        for r in git_receipts
    ]
    failures = [r["detail"] for r in results if not r["ok"]]
    return {
        "ok": not failures,
        "detail": {"receipts_checked": len(results), "failures": failures},
    }


def _check_transfer_integrity(
    transfer_receipts: list[dict[str, Any]],
    public_key_pem: Optional[str] = None,
) -> dict[str, Any]:
    """X09 (miniTransfer): landed-bytes integrity of transfer receipts.

    Local import keeps verify.py decoupled from minitransfer at import time.
    Each receipt's Ed25519 signature is verified and its content hash is
    recomputed from the live destination file — binding the receipt to REAL
    bytes on disk, never a claim about bytes that aren't there.
    """
    from .minitransfer import verify_transfer_integrity

    results = [verify_transfer_integrity(r, public_key_pem) for r in transfer_receipts]
    failures = [r["detail"] for r in results if not r["ok"]]
    return {
        "ok": not failures,
        "detail": {"receipts_checked": len(results), "failures": failures},
    }


def _check_organize_integrity(
    organize_receipts: list[dict[str, Any]],
    public_key_pem: Optional[str] = None,
) -> dict[str, Any]:
    """X10 (miniOrganize): receipt integrity of organize receipts.

    Local import keeps verify.py decoupled from miniorganize at import time.
    Each receipt's Ed25519 signature is verified, its policy and placement
    hashes recomputed, and placement deterministically re-classified from
    the receipt's carried policy + artifacts. The live-registry agreement
    check is skipped here (it needs the adapter instance) — the result's
    ``checks`` list says exactly what ran.
    """
    from .miniorganize import verify_organize_integrity

    results = [verify_organize_integrity(r, public_key_pem) for r in organize_receipts]
    failures = [r["detail"] for r in results if not r["ok"]]
    return {
        "ok": not failures,
        "detail": {"receipts_checked": len(results), "failures": failures},
    }


def verify_evidence(
    *,
    run_id: str,
    mission_id: str,
    outcome: dict[str, Any],
    grant_id: str,
    admission: AdmissionRecord,
    queue: MiniQueue,
    event_log: EventLog,
    grant_ledger: GrantLedger,
    expected_run_hash: Optional[str] = None,
    grant_public_key_pem: Optional[str] = None,
    admission_public_key_pem: Optional[str] = None,
    signer_key_pem: Optional[str] = None,
    data_receipts: Optional[list[dict[str, Any]]] = None,
    data_adapter: Any = None,
    build_receipts: Optional[list[dict[str, Any]]] = None,
    build_sources: Optional[dict[str, str]] = None,
    forge_receipts: Optional[list[dict[str, Any]]] = None,
    forge_artifacts: Optional[dict[str, bytes]] = None,
    git_receipts: Optional[list[dict[str, Any]]] = None,
    git_ledger_path: Optional[str] = None,
    git_authority_receipts: Optional[list[dict[str, Any]]] = None,
    transfer_receipts: Optional[list[dict[str, Any]]] = None,
    organize_receipts: Optional[list[dict[str, Any]]] = None,
) -> VerificationReport:
    """Run the four §6 checks and emit a signed verification receipt.

    X05 (miniData): when ``data_receipts`` is provided, a fifth
    ``data_integrity`` check recomputes each receipt's content hash against
    the live ``data_adapter`` store.

    X06 (miniBuild): when ``build_receipts`` is provided, a sixth
    ``build_integrity`` check recomputes each receipt's geometry hash
    against its target's live source tree (``build_sources`` maps
    target -> source dir).

    X07 (miniForge): when ``forge_receipts`` is provided, a seventh
    ``forge_integrity`` check recomputes each receipt's output hash
    against the artifact's forged bytes (``forge_artifacts`` maps
    artifact_id -> bytes).

    X08 (miniGit): when ``git_receipts`` is provided, an eighth
    ``provenance_integrity`` check verifies each receipt WITH execution
    binding (R2): signature + hash-match against a receipt the authority
    actually emitted into the configured receipt source —
    ``git_ledger_path`` (the governed seam's MiniGitLedger) and/or
    ``git_authority_receipts``. With no source configured the check
    fails closed: provenance never verifies on existence alone.

    X09 (miniTransfer): when ``transfer_receipts`` is provided, a ninth
    ``transfer_integrity`` check recomputes each receipt's content hash
    against its live destination file — binding receipts to REAL bytes
    on disk.

    X10 (miniOrganize): when ``organize_receipts`` is provided, a tenth
    ``organize_integrity`` check verifies each receipt's signature,
    policy/placement hashes, and deterministic re-classification from the
    receipt's carried policy + artifacts — binding receipts to REAL
    organization state.

    All optional checks are omitted by default — existing callers see
    byte-identical behavior (exactly the four §6 checks).
    """
    checks = {
        "outcome": _check_outcome(outcome),
        "receipt_integrity": _check_receipt_integrity(queue, grant_ledger, grant_id, grant_public_key_pem),
        "authz_context": _check_authz_context(
            grant_ledger, grant_id, admission, grant_public_key_pem, admission_public_key_pem
        ),
        "audit_continuity": _check_audit_continuity(event_log, expected_run_hash),
    }
    if data_receipts is not None:
        checks["data_integrity"] = _check_data_integrity(data_receipts, data_adapter)
    if build_receipts is not None:
        checks["build_integrity"] = _check_build_integrity(build_receipts, build_sources)
    if forge_receipts is not None:
        checks["forge_integrity"] = _check_forge_integrity(forge_receipts, forge_artifacts)
    if git_receipts is not None:
        checks["provenance_integrity"] = _check_provenance_integrity(
            git_receipts, grant_public_key_pem,
            ledger_path=git_ledger_path, authority_receipts=git_authority_receipts,
        )
    if transfer_receipts is not None:
        checks["transfer_integrity"] = _check_transfer_integrity(transfer_receipts, grant_public_key_pem)
    if organize_receipts is not None:
        checks["organize_integrity"] = _check_organize_integrity(organize_receipts, grant_public_key_pem)
    all_ok = all(c["ok"] for c in checks.values())
    fields: dict[str, Any] = {
        "verification_id": f"VER-{uuid4().hex[:12]}",
        "run_id": run_id,
        "mission_id": mission_id,
        "checks": checks,
        "all_ok": all_ok,
        "verified_at": _utcnow(),
        "verifier": "miniConcierge-verify",
    }
    with _env_keys(signer_key_pem, None):
        sig = _crypto.sign_payload(
            json.dumps(fields, sort_keys=True, separators=(",", ":")).encode("utf-8")
        )
    return VerificationReport(**fields, signature=sig)


def verify_report_signature(rep: VerificationReport, public_key_pem: Optional[str] = None) -> bool:
    with _env_keys(None, public_key_pem):
        return _crypto.verify_payload(canonical_verification_bytes(rep), rep.signature)
