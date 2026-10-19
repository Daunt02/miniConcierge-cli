"""Governed build operations (Expansion X06 / miniBuild).

The gap this closes: build invocations (sealing source trees into .tubz
artifacts) had no access-control layer and no integrity story. `admit()`
matches capability + scope exactly, but nothing bound the *build's actual
target* (the target name inside the payload) to the *admitted scope*. A
grant scoped to `build:pack-a` could have its payload retargeted at
`build:pack-b` after a passing admission — the seam below closes that
binding gap.

Contracts:
- Canonical build scope form: ``build:<target>`` (exact-match with
  `admit()`'s scope semantics; targets may not contain `:`).
- `bind_build_operation()`: binds (admission, capability, payload-target)
  — the access-control check. Any mismatch denies with zero executions.
- `BuildReceipt`: signed, content-hashed receipt per build operation.
- `execute_build_operation()`: the composed governed path —
  bind → idempotency → `invoke_admitted` (admission re-checked at invoke,
  C5b) → signed receipt → ledgered effect (event log, TOOL_RESULT).
- `verify_build_integrity()`: recompute the content hash from the live
  source tree and confirm the sealed artifact's manifest; a source tree
  that drifted after the build fails verification.

Determinism honesty: builds are CONTENT-HASH verifiable but NOT
byte-reproducible — the manifest embeds a timestamp and zip entries carry
mtimes. Receipts record the deterministic `geometry_hash` (sorted walk,
sha256 of rel paths + contents). No receipt is ever manufactured for a
build that did not run (the X05/Q5 verification-theater rule): the
adapter really invokes `compile_tubz_artifact`.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

from mini_concierge.cli.core import crypto as _crypto
from mini_concierge.cli.core.crypto import generate_geometry_hash
from mini_concierge.cli.core.event_log import EventLog

from .admission import AdmissionDecision, AdmissionRecord
from .grants import GrantLedger, _env_keys
from .idempotency import IdempotencyStore, duplicate_rejection_receipt
from .invoke import UnadmittedInvocation, invoke_admitted


BUILD_SCOPE_PREFIX = "build:"
BUILD_ISSUER = "miniConcierge-minibuild"


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


class BuildAccessDenied(Exception):
    """Base: a build operation was denied before execution. Zero side effects."""


class BuildScopeMismatch(BuildAccessDenied):
    """The payload's target does not match the admitted scope."""


class BuildCapabilityMismatch(BuildAccessDenied):
    """The invoked capability does not match the admitted capability."""


def build_scope(target: str) -> str:
    """Canonical scope string for a build target: ``build:<target>``."""
    if not isinstance(target, str) or not target:
        raise ValueError("target must be a non-empty string")
    if ":" in target:
        raise ValueError("target must not contain ':' (scope form is build:<target>)")
    return f"{BUILD_SCOPE_PREFIX}{target}"


def bind_build_operation(
    admission: AdmissionRecord,
    capability_id: str,
    payload: dict[str, Any],
) -> str:
    """Bind an admitted build operation to its actual target.

    Returns the bound target. Raises `BuildAccessDenied` (with the
    specific subclass) on ANY mismatch — the caller must not execute.
    This is defense-in-depth behind `admit()`: admission validated the
    grant; this validates that the payload targets what was admitted.

    Deliberately does NOT check the admission decision: a DENY admission
    binds (or mismatches) on its carried capability/scope, and the denial
    itself is enforced at the invoke seam — `invoke_admitted` raises
    `UnadmittedInvocation` carrying the signed DENY record, so the denial
    evidence is preserved instead of being shadowed by a binding error.
    (X05 D-X05-3 precedent.)
    """
    target = payload.get("target")
    if not isinstance(target, str) or not target:
        raise BuildAccessDenied("build operation payload missing non-empty 'target'")
    if admission.capability != capability_id:
        raise BuildCapabilityMismatch(
            f"capability mismatch: invoked {capability_id!r}, admitted {admission.capability!r}"
        )
    expected = build_scope(target)
    if admission.scope != expected:
        raise BuildScopeMismatch(
            f"scope mismatch: payload targets {target!r} "
            f"(scope {expected!r}), admitted scope {admission.scope!r}"
        )
    return target


def content_hash(target: str, version: str, geometry_hash: str) -> str:
    """Deterministic content hash for a built artifact."""
    return hashlib.sha256(
        _canonical({"target": target, "version": version, "geometry_hash": geometry_hash})
    ).hexdigest()


@dataclass
class BuildReceipt:
    """Signed, content-hashed receipt for one governed build operation."""

    receipt_id: str = field(default_factory=lambda: f"BLD-{uuid4().hex[:12]}")
    type: str = "build-operation"
    operation: str = ""
    target: str = ""
    version: str = ""
    geometry_hash: str = ""
    hypervector_hash: str = ""
    output_path: str = ""
    content_hash: str = ""
    admission_id: str = ""
    grant_id: str = ""
    timestamp: str = field(default_factory=_utcnow)
    signature: str = ""

    def to_dict(self, *, include_signature: bool = True) -> dict[str, Any]:
        d = {
            "receipt_id": self.receipt_id,
            "type": self.type,
            "operation": self.operation,
            "target": self.target,
            "version": self.version,
            "geometry_hash": self.geometry_hash,
            "hypervector_hash": self.hypervector_hash,
            "output_path": self.output_path,
            "content_hash": self.content_hash,
            "admission_id": self.admission_id,
            "grant_id": self.grant_id,
            "timestamp": self.timestamp,
        }
        if include_signature:
            d["signature"] = self.signature
        return d

    def sign(self, signer_key_pem: Optional[str] = None) -> "BuildReceipt":
        with _env_keys(signer_key_pem, None):
            self.signature = _crypto.sign_payload(_canonical(self.to_dict(include_signature=False)))
        return self


def verify_build_receipt_signature(
    receipt: dict[str, Any], public_key_pem: Optional[str] = None
) -> bool:
    """Verify a build receipt's Ed25519 signature."""
    sig = receipt.get("signature")
    if not sig:
        return False
    body = {k: v for k, v in receipt.items() if k != "signature"}
    with _env_keys(None, public_key_pem):
        return _crypto.verify_payload(_canonical(body), sig)


def verify_build_integrity(
    receipt: dict[str, Any], source_dir: str
) -> dict[str, Any]:
    """Recompute a build receipt's content hash against the live source tree.

    Returns ``{"ok", "detail"}`` — never raises on a bad receipt. Checks:
    1. the sealed artifact exists and carries a TUB_MANIFEST.json,
    2. the manifest's version and SEALED_WORM status match the receipt,
    3. the source tree's current geometry hash matches the receipt's
       (source drift after the build fails verification — honestly).

    This verifies CONTENT integrity, not byte reproducibility: the .tubz
    bytes embed timestamps and are not byte-stable across runs.
    """
    try:
        target = receipt.get("target", "")
        version = receipt.get("version", "")
        output_path = receipt.get("output_path", "")
        artifact = Path(output_path)
        if not artifact.is_file():
            return {"ok": False, "detail": f"artifact missing: {output_path!r}"}
        with zipfile.ZipFile(artifact, "r") as zf:
            if "TUB_MANIFEST.json" not in zf.namelist():
                return {"ok": False, "detail": "artifact missing TUB_MANIFEST.json"}
            manifest = json.loads(zf.read("TUB_MANIFEST.json"))
        if manifest.get("version") != version:
            return {
                "ok": False,
                "detail": f"manifest version {manifest.get('version')!r} != receipt {version!r}",
            }
        if manifest.get("status") != "SEALED_WORM":
            return {"ok": False, "detail": f"manifest status {manifest.get('status')!r} != SEALED_WORM"}
        if manifest.get("geometry_hash") != receipt.get("geometry_hash"):
            return {"ok": False, "detail": "manifest geometry_hash != receipt geometry_hash"}
        live_hash = generate_geometry_hash(source_dir)
        if live_hash != receipt.get("geometry_hash"):
            return {
                "ok": False,
                "detail": f"source drift: live geometry hash {live_hash[:12]}… != receipt {str(receipt.get('geometry_hash'))[:12]}…",
            }
        return {"ok": True, "detail": {"target": target, "geometry_hash": live_hash[:16]}}
    except Exception as e:  # never raise on a bad receipt
        return {"ok": False, "detail": f"integrity check error: {e}"}


def record_build_effect(event_log: EventLog, receipt: dict[str, Any]) -> Any:
    """Ledger a build-operation effect in the mission event log.

    Uses the existing TOOL_RESULT event type (actor miniConcierge-minibuild);
    no EventType enum change, no verified component touched. The receipt is
    carried in `extra` (retrievable) and its id in the hashed payload.
    """
    return event_log.append(
        "TOOL_RESULT",
        BUILD_ISSUER,
        {"build_receipt_id": receipt["receipt_id"], "operation": receipt["operation"]},
        deterministic=True,
        extra={"build_receipt": receipt},
    )


def build_receipts_from_log(event_log: EventLog) -> list[dict[str, Any]]:
    """Recover build-operation receipts previously recorded in an event log."""
    return [
        e.extra["build_receipt"]
        for e in event_log.events
        if e.extra.get("build_receipt", {}).get("type") == "build-operation"
    ]


def derive_idempotency_key(capability_id: str, payload: dict[str, Any]) -> str:
    """Deterministic idempotency key for a build operation.

    An explicit `payload["idempotency_key"]` wins (caller-assigned). Otherwise
    derived from (capability, target, version) — rebuilding the same target
    at the same version IS a duplicate delivery.
    """
    explicit = payload.get("idempotency_key")
    if isinstance(explicit, str) and explicit:
        return f"build:{explicit}"
    target = payload.get("target", "")
    version = payload.get("version", "")
    digest = hashlib.sha256(_canonical({"capability": capability_id, "target": target, "version": version})).hexdigest()
    return f"build:{digest[:32]}"


def execute_build_operation(
    *,
    adapter: Any,
    capability_id: str,
    payload: dict[str, Any],
    admission: AdmissionRecord,
    grant_ledger: GrantLedger,
    idempotency_store: IdempotencyStore,
    event_log: EventLog,
    now: Optional[datetime] = None,
    grant_public_key_pem: Optional[str] = None,
    admission_public_key_pem: Optional[str] = None,
    signer_key_pem: Optional[str] = None,
) -> tuple[Optional[dict[str, Any]], dict[str, Any]]:
    """The governed build-operation path.

    bind (access control) → idempotency → `invoke_admitted` (admission
    re-checked at invoke, C5b) → signed content-hashed receipt → ledgered
    effect. Returns (result, receipt). A duplicate delivery returns
    (None, signed duplicate-rejection receipt) with zero re-execution.
    Raises `BuildAccessDenied` on binding mismatch and `UnadmittedInvocation`
    (carrying the signed DENY) when admission fails at invoke time — in both
    cases the adapter never executes.
    """
    target = bind_build_operation(admission, capability_id, payload)

    idem_key = derive_idempotency_key(capability_id, payload)
    if idempotency_store.seen(idem_key):
        return None, duplicate_rejection_receipt(idem_key, f"build:{capability_id}",
                                                 signer_key_pem=signer_key_pem)

    result = invoke_admitted(
        adapter,
        capability_id,
        payload,
        admission,
        grant_ledger,
        now=now,
        grant_public_key_pem=grant_public_key_pem,
        admission_public_key_pem=admission_public_key_pem,
        signer_key_pem=signer_key_pem,
    )

    idempotency_store.check_and_record(idem_key, f"build:{capability_id}")

    # Receipt fields: compile reports them from the build result; inspect
    # (read-only) reports them from the inspected artifact's manifest.
    # Either way the receipt describes a real artifact, never a claim
    # about a build that did not run.
    if capability_id == "build.inspect":
        manifest = result.get("manifest", {})
        version = manifest.get("version", "")
        geometry_hash = manifest.get("geometry_hash", "")
        hypervector_hash = manifest.get("hypervector_hash", "")
        output_path = payload["tubz_path"]
    else:
        version = payload["version"]
        geometry_hash = result["geometry_hash"]
        hypervector_hash = result.get("hypervector_hash", "")
        output_path = result["output_path"]

    receipt = (
        BuildReceipt(
            operation=capability_id,
            target=target,
            version=version,
            geometry_hash=geometry_hash,
            hypervector_hash=hypervector_hash,
            output_path=output_path,
            content_hash=content_hash(target, version, geometry_hash),
            admission_id=admission.admission_id,
            grant_id=admission.grant_id,
        )
        .sign(signer_key_pem)
        .to_dict()
    )
    record_build_effect(event_log, receipt)
    return result, receipt
