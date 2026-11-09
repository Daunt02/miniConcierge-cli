"""Governed forge operations (Expansion X07 / miniForge).

The gap this closes: forge invocations (materializing real artifacts via
the miniForge engine) had no access-control layer and no integrity story.
`admit()` matches capability + scope exactly, but nothing bound the
*forge operation's actual target* (the artifact id inside the payload) to
the *admitted scope*. A grant scoped to `forge:report-q3` could have its
payload retargeted at `forge:other` after a passing admission — the seam
below closes that binding gap (X05/X06 binding precedent).

Contracts:
- Canonical forge scope form: ``forge:<artifact_id>`` (exact-match with
  `admit()`'s scope semantics; artifact ids may not contain `:`).
- `bind_forge_operation()`: binds (admission, capability, payload-artifact)
  — the access-control check. Any mismatch denies with zero executions.
- `ForgeReceipt`: signed (Ed25519), content-hashed receipt per forge
  operation. NOTE: this is the MVP's governed receipt — it is NOT the
  forge engine's own `ArtifactReceipt` (which carries a non-cryptographic
  "sig-"+hash placeholder). The governed receipt signs the forged
  artifact's content hash with a real key.
- `execute_forge_operation()`: the composed governed path —
  bind → idempotency → `invoke_admitted` (admission re-checked at invoke,
  C5b) → signed receipt → ledgered effect (event log, TOOL_RESULT).
- `verify_forge_integrity()`: recompute the output hash from the forged
  bytes and confirm the receipt's claims; tampered bytes fail honestly.

Real forging, never theater (the Q5 rule): the adapter really runs a
deterministic forge materializer. No receipt is ever manufactured for an
artifact that was not forged. Forge operations that cannot be made real
and deterministic in this slice are out of scope, not silently fixtured —
see the module docstring of `adapters/forge_adapter.py`.

Determinism honesty: forged artifacts are CONTENT-HASH verifiable.
Determinism of the BYTES themselves is guaranteed only for forge
adapters declaring `determinism="deterministic"` (enforced at the
adapter); nondeterministic adapters are refused.

Mission linkage (X12): every governed forge operation must carry
`mission_id` / `node_id` in its payload. `execute_forge_operation`
validates presence fail-fast (`ForgeLinkageMissing`) before the adapter
ever runs; the adapter binds both onto the forge `ArtifactSpec`, which
the hardened forge engine admits fail-closed (`ENVELOPE_INCOMPLETE`
when absent). `mission_id` is the authorizing mission (the MVP's own
concept: the queue entry's `mission_id`, or the operator's current
mission). `node_id` is caller-supplied; the recommended convention is
the executing queue `slice_id` — documented, not defaulted.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import uuid4

from mini_concierge.cli.core import crypto as _crypto
from mini_concierge.cli.core.event_log import EventLog

from .admission import AdmissionDecision, AdmissionRecord
from .grants import GrantLedger, _env_keys
from .idempotency import IdempotencyStore, duplicate_rejection_receipt
from .invoke import UnadmittedInvocation, invoke_admitted


FORGE_SCOPE_PREFIX = "forge:"
FORGE_ISSUER = "miniConcierge-miniforge"


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ForgeAccessDenied(Exception):
    """Base: a forge operation was denied before execution. Zero side effects."""


class ForgeScopeMismatch(ForgeAccessDenied):
    """The payload's artifact id does not match the admitted scope."""


class ForgeCapabilityMismatch(ForgeAccessDenied):
    """The invoked capability does not match the admitted capability."""


class ForgeLinkageMissing(ForgeAccessDenied):
    """The payload lacks the mission linkage the governed forge path requires.

    X12: `mission_id` / `node_id` must be present and non-empty in the
    payload. This fails fast at the MVP seam so callers get the MVP's
    typed signal instead of the forge engine's `ENVELOPE_INCOMPLETE`
    (which would fire later, inside the engine's contract admission).
    Zero side effects on denial, like every `ForgeAccessDenied`.
    """


def forge_scope(artifact_id: str) -> str:
    """Canonical scope string for a forged artifact: ``forge:<artifact_id>``."""
    if not isinstance(artifact_id, str) or not artifact_id:
        raise ValueError("artifact_id must be a non-empty string")
    if ":" in artifact_id:
        raise ValueError("artifact_id must not contain ':' (scope form is forge:<artifact_id>)")
    return f"{FORGE_SCOPE_PREFIX}{artifact_id}"


def bind_forge_operation(
    admission: AdmissionRecord,
    capability_id: str,
    payload: dict[str, Any],
) -> str:
    """Bind an admitted forge operation to its actual artifact target.

    Returns the bound artifact id. Raises `ForgeAccessDenied` (with the
    specific subclass) on ANY mismatch — the caller must not execute.
    This is defense-in-depth behind `admit()`: admission validated the
    grant; this validates that the payload forges what was admitted.

    Deliberately does NOT check the admission decision: a DENY admission
    binds (or mismatches) on its carried capability/scope, and the denial
    itself is enforced at the invoke seam — `invoke_admitted` raises
    `UnadmittedInvocation` carrying the signed DENY record, so the denial
    evidence is preserved instead of being shadowed by a binding error.
    (X05 D-X05-3 / X06 D-X06-4 precedent.)
    """
    artifact_id = payload.get("artifact_id")
    if not isinstance(artifact_id, str) or not artifact_id:
        raise ForgeAccessDenied("forge operation payload missing non-empty 'artifact_id'")
    if admission.capability != capability_id:
        raise ForgeCapabilityMismatch(
            f"capability mismatch: invoked {capability_id!r}, admitted {admission.capability!r}"
        )
    expected = forge_scope(artifact_id)
    if admission.scope != expected:
        raise ForgeScopeMismatch(
            f"scope mismatch: payload targets {artifact_id!r} "
            f"(scope {expected!r}), admitted scope {admission.scope!r}"
        )
    return artifact_id


def _validate_mission_linkage(payload: dict[str, Any]) -> tuple[str, str]:
    """Fail fast when the payload lacks mission linkage (X12).

    Returns `(mission_id, node_id)`. Raises `ForgeLinkageMissing` on any
    absence — the governed path never forwards an unlinked spec to the
    forge engine.

    Convention (per miniJudge J2, mapping confirmed by his ruling):
    `mission_id` is the authorizing mission — the MVP's own concept, as
    carried by the queue entry (`QueueEntry.mission_id`, X03) or the
    operator's current mission. `node_id` is caller-supplied; the
    recommended convention is the executing queue `slice_id`. The mapping
    is DOCUMENTED, not defaulted — the caller must supply both values
    explicitly; silently deriving `node_id` would be gap-filling.
    """
    mission_id = payload.get("mission_id")
    if not isinstance(mission_id, str) or not mission_id:
        raise ForgeLinkageMissing(
            "forge operation payload missing non-empty 'mission_id' "
            "(mission linkage required: thread the authorizing mission's id)"
        )
    node_id = payload.get("node_id")
    if not isinstance(node_id, str) or not node_id:
        raise ForgeLinkageMissing(
            "forge operation payload missing non-empty 'node_id' "
            "(mission linkage required: caller-supplied; recommended "
            "convention is the executing queue slice_id)"
        )
    return mission_id, node_id


def content_hash(
    artifact_id: str, artifact_type: str, artifact_format: str, version: str, output_hash: str
) -> str:
    """Deterministic content hash for a forged artifact."""
    return _sha256_hex(
        _canonical(
            {
                "artifact_id": artifact_id,
                "type": artifact_type,
                "format": artifact_format,
                "version": version,
                "output_hash": output_hash,
            }
        )
    )


@dataclass
class ForgeReceipt:
    """Signed, content-hashed receipt for one governed forge operation.

    This is the MVP's governed receipt (Ed25519-signed), distinct from the
    forge engine's own `ArtifactReceipt` (non-cryptographic placeholder
    signature). It attests that the artifact was REALLY forged through the
    governed path: the output hash is the sha256 of the actual forged
    bytes.
    """

    receipt_id: str = field(default_factory=lambda: f"FRG-{uuid4().hex[:12]}")
    type: str = "forge-operation"
    operation: str = ""
    artifact_id: str = ""
    artifact_type: str = ""
    artifact_format: str = ""
    version: str = ""
    forge_adapter_id: str = ""
    adapter_version: str = ""
    schema_hash: str = ""
    input_hash: str = ""
    config_hash: str = ""
    output_hash: str = ""
    manifest_id: str = ""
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
            "artifact_id": self.artifact_id,
            "artifact_type": self.artifact_type,
            "artifact_format": self.artifact_format,
            "version": self.version,
            "forge_adapter_id": self.forge_adapter_id,
            "adapter_version": self.adapter_version,
            "schema_hash": self.schema_hash,
            "input_hash": self.input_hash,
            "config_hash": self.config_hash,
            "output_hash": self.output_hash,
            "manifest_id": self.manifest_id,
            "content_hash": self.content_hash,
            "admission_id": self.admission_id,
            "grant_id": self.grant_id,
            "timestamp": self.timestamp,
        }
        if include_signature:
            d["signature"] = self.signature
        return d

    def sign(self, signer_key_pem: Optional[str] = None) -> "ForgeReceipt":
        with _env_keys(signer_key_pem, None):
            self.signature = _crypto.sign_payload(_canonical(self.to_dict(include_signature=False)))
        return self


def verify_forge_receipt_signature(
    receipt: dict[str, Any], public_key_pem: Optional[str] = None
) -> bool:
    """Verify a forge receipt's Ed25519 signature."""
    sig = receipt.get("signature")
    if not sig:
        return False
    body = {k: v for k, v in receipt.items() if k != "signature"}
    with _env_keys(None, public_key_pem):
        return _crypto.verify_payload(_canonical(body), sig)


def verify_forge_integrity(
    receipt: dict[str, Any], forged_bytes: bytes | None
) -> dict[str, Any]:
    """Recompute a forge receipt's output hash against the forged bytes.

    Returns ``{"ok", "detail"}`` — never raises on a bad receipt. Checks:
    1. forged bytes are present,
    2. sha256(bytes) == receipt's output_hash (tampered bytes fail),
    3. the receipt's content_hash recomputes from its own fields
       (tampered receipt fields fail).

    This verifies CONTENT integrity of a real forgery — it cannot conjure
    integrity for bytes that were never forged.
    """
    try:
        artifact_id = receipt.get("artifact_id", "")
        if not isinstance(forged_bytes, (bytes, bytearray)) or not forged_bytes:
            return {"ok": False, "detail": f"forged bytes missing for {artifact_id!r}"}
        live_hash = _sha256_hex(bytes(forged_bytes))
        if live_hash != receipt.get("output_hash"):
            return {
                "ok": False,
                "detail": f"byte tamper: live output hash {live_hash[:12]}… != receipt {str(receipt.get('output_hash'))[:12]}…",
            }
        recomputed = content_hash(
            receipt.get("artifact_id", ""),
            receipt.get("artifact_type", ""),
            receipt.get("artifact_format", ""),
            receipt.get("version", ""),
            receipt.get("output_hash", ""),
        )
        if recomputed != receipt.get("content_hash"):
            return {"ok": False, "detail": "receipt content_hash does not recompute from receipt fields"}
        return {"ok": True, "detail": {"artifact_id": artifact_id, "output_hash": live_hash[:16]}}
    except Exception as e:  # never raise on a bad receipt
        return {"ok": False, "detail": f"integrity check error: {e}"}


def record_forge_effect(event_log: EventLog, receipt: dict[str, Any]) -> Any:
    """Ledger a forge-operation effect in the mission event log.

    Uses the existing TOOL_RESULT event type (actor miniConcierge-miniforge);
    no EventType enum change, no verified component touched. The receipt is
    carried in `extra` (retrievable) and its id in the hashed payload.
    """
    return event_log.append(
        "TOOL_RESULT",
        FORGE_ISSUER,
        {"forge_receipt_id": receipt["receipt_id"], "operation": receipt["operation"]},
        deterministic=True,
        extra={"forge_receipt": receipt},
    )


def forge_receipts_from_log(event_log: EventLog) -> list[dict[str, Any]]:
    """Recover forge-operation receipts previously recorded in an event log."""
    return [
        e.extra["forge_receipt"]
        for e in event_log.events
        if e.extra.get("forge_receipt", {}).get("type") == "forge-operation"
    ]


def derive_idempotency_key(capability_id: str, payload: dict[str, Any]) -> str:
    """Deterministic idempotency key for a forge operation.

    An explicit `payload["idempotency_key"]` wins (caller-assigned). Otherwise
    derived from (capability, artifact_id, type, format, version, source,
    config) — forging the same artifact from the same inputs IS a duplicate
    delivery.
    """
    explicit = payload.get("idempotency_key")
    if isinstance(explicit, str) and explicit:
        return f"forge:{explicit}"
    digest = _sha256_hex(
        _canonical(
            {
                "capability": capability_id,
                "artifact_id": payload.get("artifact_id", ""),
                "type": payload.get("type", ""),
                "format": payload.get("format", ""),
                "version": payload.get("version", ""),
                "source": payload.get("source") or {},
                "config": payload.get("config") or {},
            }
        )
    )
    return f"forge:{digest[:32]}"


def _preflight_resolve_forge_adapter(payload: dict[str, Any]) -> None:
    """FP20 DRIFT-1: resolve the payload's forge adapter at the MVP seam.

    Under the composed invoke (FP12 lifecycle delegation), a `ValueError`
    raised by the adapter's own pre-engine validation inside execution is
    contained by the canonical lifecycle and surfaces only as a sealed
    failure (`LifecycleDelegationDenied`) — the stack generation propagated
    it verbatim. Resolving here, before invocation, restores the seam-level
    refusal semantics for the two pre-execution validation failures (unknown
    forge adapter id; nondeterministic adapter refused), reusing the adapter
    module's own resolver so the refusal messages stay single-sourced. This
    forges nothing: it is a registry lookup plus a determinism-declaration
    check. The adapter's in-execution checks remain as defense in depth.
    Payloads without a `forge_adapter_id` skip the pre-flight — the adapter
    raises its own error for those, as before.

    FP20 completion (item C-1): the resolver's signature is the X13 form
    `(forge_adapter_id, factory)` — the pre-flight builds the factory via
    the real `create_default_forge()` and passes it through, exactly as
    the resolver's own X07 form built it internally; the registry read is
    the same object and the refusal messages stay single-sourced.
    """
    forge_adapter_id = payload.get("forge_adapter_id")
    if isinstance(forge_adapter_id, str) and forge_adapter_id:
        from mini_concierge.adapters.forge_adapter import _resolve_forge_adapter
        from mini_concierge.forge import create_default_forge

        _resolve_forge_adapter(forge_adapter_id, create_default_forge())


def execute_forge_operation(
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
    """The governed forge-operation path.

    bind (access control) → mission-linkage validation (fail fast, X12) →
    adapter pre-flight resolution (FP20 DRIFT-1:
    unknown / nondeterministic forge adapters refuse here, at the seam) →
    idempotency → `invoke_admitted` (admission
    re-checked at invoke, C5b) → signed content-hashed receipt → ledgered
    effect. Returns (result, receipt). A duplicate delivery returns
    (None, signed duplicate-rejection receipt) with zero re-execution.
    Raises `ForgeAccessDenied` on binding mismatch and `UnadmittedInvocation`
    (carrying the signed DENY) when admission fails at invoke time — in both
    cases the adapter never executes.
    """
    artifact_id = bind_forge_operation(admission, capability_id, payload)
    _validate_mission_linkage(payload)
    _preflight_resolve_forge_adapter(payload)

    idem_key = derive_idempotency_key(capability_id, payload)
    if idempotency_store.seen(idem_key):
        return None, duplicate_rejection_receipt(idem_key, f"forge:{capability_id}",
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

    idempotency_store.check_and_record(idem_key, f"forge:{capability_id}")

    # Receipt fields: forge.forge reports them from the real forgery result;
    # forge.verify (read-only) reports them from the verification result.
    # Either way the receipt describes a real forgery, never a claim about
    # an artifact that was not forged.
    manifest = result.get("manifest", {})
    output_hash = result.get("output_hash", "")
    artifact_type = payload.get("type", "")
    artifact_format = payload.get("format", "")
    version = payload.get("version", "")
    receipt = (
        ForgeReceipt(
            operation=capability_id,
            artifact_id=artifact_id,
            artifact_type=artifact_type,
            artifact_format=artifact_format,
            version=version,
            forge_adapter_id=result.get("forge_adapter_id", ""),
            adapter_version=result.get("adapter_version", ""),
            schema_hash=result.get("schema_hash", ""),
            input_hash=manifest.get("inputHash", ""),
            config_hash=manifest.get("configHash", ""),
            output_hash=output_hash,
            manifest_id=manifest.get("manifestId", ""),
            content_hash=content_hash(artifact_id, artifact_type, artifact_format, version, output_hash),
            admission_id=admission.admission_id,
            grant_id=admission.grant_id,
        )
        .sign(signer_key_pem)
        .to_dict()
    )
    record_forge_effect(event_log, receipt)
    return result, receipt
