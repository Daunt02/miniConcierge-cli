"""R-2 — claim-path atomic revalidation (expansion X03).

Closes the open R-2 from MINIQUEUE-AUTHORITY-FRESHNESS-001
(~/workspace/miniQueue/slice-1/miniqueue/authority.py: "The claim-path
revalidation (atomicity mechanism, test 4) is a later slice; R-2 stays
open").

THE GAP: the vendored claim path (`claim_entry` -> `core.transition` ->
`gate.validate_authorization`) validates the *caller-supplied*
AuthorizationRecord's own fields (granter, source, expiry, scope). It never
consults the live grant state. Between admission and claim, the underlying
grant can be REVOKED or EXPIRE — and a record's fields can be stale or
forged (e.g. expires_at pushed forward) — yet the claim would still
succeed. That is a TOCTOU gap on the authority boundary.

THE CLOSE: at claim time (and, by the same mechanism, at authorize time),
re-validate against the LIVE GrantLedger by running a fresh `admit()` —
grant lookup, signature, time window, revocation, capability/scope match.
The revalidation runs inside the queue lock, atomically with the
AUTHORIZED -> CLAIMED transition, so no check-then-claim gap remains. A
DENY maps to a named sentinel predicate; the entry moves to BLOCKED with
the reason recorded (mirroring `authority.invalidate()`'s
AUTHORIZED -> BLOCKED on supersession), and the refusal is annotated in
the entry history. The queue never mints authority: revalidation only
ever DENIES on a dead grant; it cannot approve anything the ledger does
not already authorize.

The ledger is the truth; the record is a claim about the ledger.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from ..admission import AdmissionDecision, admit
from ..grants import GrantLedger
from .core import SentinelViolation


# R-2 predicates (naming follows the vendored PRED_* scheme in core.py).
PRED_REVOKED_AUTHORIZATION = "PRED_REVOKED_AUTHORIZATION"
PRED_INVALID_AUTHORIZATION = "PRED_INVALID_AUTHORIZATION"


def revalidate_grant_for_claim(
    grant_id: str,
    capability: str,
    scope: str,
    grant_ledger: GrantLedger,
    *,
    now: Optional[datetime] = None,
    grant_public_key_pem: Optional[str] = None,
    signer_key_pem: Optional[str] = None,
) -> None:
    """Fresh-admit the grant against the live ledger (R-2).

    Raises SentinelViolation with a named predicate when the live grant
    no longer authorizes this claim. Returns None on ALLOW.

    Predicate mapping from the fresh-admission DENY reason (reason strings
    are admission.py's; matched on stable prefixes):
      grant revoked        -> PRED_REVOKED_AUTHORIZATION
      grant expired / not-yet-valid -> PRED_EXPIRED_AUTHORIZATION
      capability/scope mismatch -> PRED_AUTH_SCOPE_DRIFT
      unknown grant / bad signature / policy deny -> PRED_INVALID_AUTHORIZATION
    """
    record = admit(
        grant_id, capability, scope, grant_ledger,
        now=now, grant_public_key_pem=grant_public_key_pem,
        signer_key_pem=signer_key_pem,
    )
    if record.decision == AdmissionDecision.ALLOW:
        return None
    reason = record.reason or "admission denied"
    if reason.startswith("grant revoked"):
        predicate = PRED_REVOKED_AUTHORIZATION
    elif reason.startswith("grant expired") or reason.startswith("grant not yet valid"):
        predicate = "PRED_EXPIRED_AUTHORIZATION"
    elif "mismatch" in reason:
        predicate = "PRED_AUTH_SCOPE_DRIFT"
    else:
        predicate = PRED_INVALID_AUTHORIZATION
    raise SentinelViolation(
        predicate,
        f"R-2 claim-path revalidation failed for grant {grant_id}: {reason} "
        f"(live-ledger fresh admit DENY; the caller-supplied record is stale, "
        f"forged, or superseded)",
    )
