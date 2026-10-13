"""Mission 02 / C4 wiring tests: SENTINEL-canonical gate sequence (ruled Q3).

Gate-specific POSITIVE and NEGATIVE evidence for the admission check, per
the recorded disposition (mission-02/DISPOSITION-Q3-CLOSED.md):

- POSITIVE: an ALLOW admission proceeds through the protected gate
  (C0 → C1 → ADMISSION all PASS → the adapter executes).
- NEGATIVE: a DENY (failed admission) does NOT permit progression past C1
  (the sequence stops at ADMISSION; the adapter never executes).

The admission check is slotted after C1, before execution, in the
SENTINEL C0–C5 canonical order. ADMISSION is a named stage, not a C-number:
no collision with the deferred miniCube C0–C7 series.
"""

from datetime import datetime, timedelta, timezone

import pytest

from mini_concierge.adapter_registry import get_adapter
from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.mvp.admission import AdmissionDecision, admit
from mini_concierge.mvp.grants import GrantLedger, issue_grant
from mini_concierge.mvp.invoke import UnadmittedInvocation, invoke_admitted
from mini_concierge.mvp.sentinel_gates import (
    SENTINEL_SEQUENCE,
    GateDenied,
    describe_sequence,
    pre_execution_hook,
)


class SpyAdapter:
    """Records execute() calls; delegates metadata to the wrapped adapter."""

    def __init__(self, delegate):
        self._delegate = delegate
        self.calls = []

    @property
    def metadata(self):
        return self._delegate.metadata

    def execute(self, capability_id, payload):
        self.calls.append((capability_id, payload))
        return self._delegate.execute(capability_id, payload)


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


def _setup(tmp_path, **kw):
    priv, pub = _keys()
    now = datetime.now(timezone.utc)
    args = dict(
        principal="runner", capability="test.noop", scope="M-1:s1",
        not_before=(now - timedelta(minutes=5)).isoformat(),
        not_after=(now + timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
    args.update(kw)
    grant = issue_grant(**args)
    ledger = GrantLedger(tmp_path / "g.jsonl")
    ledger.add(grant)
    admission = admit(
        grant.grant_id, grant.capability, grant.scope, ledger,
        grant_public_key_pem=pub, signer_key_pem=priv,
    )
    assert admission.decision == AdmissionDecision.ALLOW
    adapter = SpyAdapter(get_adapter("test_adapter")())
    return dict(priv=priv, pub=pub, ledger=ledger, adapter=adapter,
                admission=admission, now=now)


def _hook_kwargs(call, **kw):
    args = dict(
        now=call["now"],
        grant_public_key_pem=call["pub"],
        admission_public_key_pem=call["pub"],
        signer_key_pem=call["priv"],
    )
    args.update(kw)
    return args


# ---------------------------------------------------------------------------
# POSITIVE: ALLOW proceeds through the protected gate
# ---------------------------------------------------------------------------

def test_positive_allow_proceeds_through_gates(tmp_path):
    """ALLOW admission: C0 → C1 → ADMISSION all PASS, in canonical order."""
    call = _setup(tmp_path)
    record, trace = pre_execution_hook(
        call["adapter"], "test.noop", {}, call["admission"], call["ledger"],
        **_hook_kwargs(call),
    )
    assert [t["stage"] for t in trace] == ["C0", "C1", "ADMISSION"]
    assert [t["status"] for t in trace] == ["PASS", "PASS", "PASS"]
    assert all(t["allowed"] for t in trace)
    assert record.decision == AdmissionDecision.ALLOW
    assert record.signature  # signed ALLOW receipt


def test_positive_invoke_admitted_executes_after_gates(tmp_path):
    """End-to-end through the seam: gates pass, then the adapter executes."""
    call = _setup(tmp_path)
    out = invoke_admitted(
        call["adapter"], "test.noop", {}, call["admission"], call["ledger"],
        **_hook_kwargs(call),
    )
    assert out["ok"] is True
    assert out["capability"] == "test.noop"
    assert len(call["adapter"].calls) == 1  # exactly one protected execution


# ---------------------------------------------------------------------------
# NEGATIVE: DENY does not permit progression past C1
# ---------------------------------------------------------------------------

def test_negative_revoked_deny_stops_at_admission(tmp_path):
    """Revoked grant: sequence stops at ADMISSION; adapter never executes."""
    call = _setup(tmp_path)
    call["ledger"].revoke(call["admission"].grant_id, "r", "op",
                           private_key_pem=call["priv"])
    with pytest.raises(GateDenied) as exc:
        pre_execution_hook(
            call["adapter"], "test.noop", {}, call["admission"], call["ledger"],
            **_hook_kwargs(call, now=call["now"] + timedelta(minutes=1)),
        )
    trace = exc.value.trace
    assert [t["stage"] for t in trace] == ["C0", "C1", "ADMISSION"]
    assert [t["status"] for t in trace] == ["PASS", "PASS", "FAIL"]
    assert trace[2]["allowed"] is False
    deny = exc.value.deny_record
    assert deny is not None
    assert deny.decision == AdmissionDecision.DENY
    assert "revoked" in deny.reason
    assert deny.signature  # signed DENY receipt
    assert call["adapter"].calls == []  # no progression past C1


def test_negative_expired_grant_stops_at_admission(tmp_path):
    """Expired grant: same shape — stops at ADMISSION, no execution."""
    call = _setup(tmp_path)
    later = call["now"] + timedelta(hours=2)  # past grant not_after
    with pytest.raises(GateDenied) as exc:
        pre_execution_hook(
            call["adapter"], "test.noop", {}, call["admission"], call["ledger"],
            **_hook_kwargs(call, now=later),
        )
    trace = exc.value.trace
    assert [t["stage"] for t in trace] == ["C0", "C1", "ADMISSION"]
    assert trace[2]["status"] == "FAIL"
    assert "expired" in exc.value.deny_record.reason
    assert call["adapter"].calls == []


def test_negative_presented_deny_record_never_proceeds(tmp_path):
    """A presented DENY verdict stands: it never proceeds, carried as receipt."""
    call = _setup(tmp_path)
    denied = admit(
        call["admission"].grant_id, "other.cap", call["admission"].scope,
        call["ledger"], grant_public_key_pem=call["pub"], signer_key_pem=call["priv"],
    )
    assert denied.decision == AdmissionDecision.DENY
    with pytest.raises(GateDenied) as exc:
        pre_execution_hook(
            call["adapter"], "test.noop", {}, denied, call["ledger"],
            **_hook_kwargs(call),
        )
    assert exc.value.deny_record is denied  # presented verdict stands
    assert call["adapter"].calls == []


def test_negative_invoke_admitted_denies_with_signed_record(tmp_path):
    """The seam converts gate denial to UnadmittedInvocation; no execution."""
    call = _setup(tmp_path)
    call["ledger"].revoke(call["admission"].grant_id, "r", "op",
                           private_key_pem=call["priv"])
    with pytest.raises(UnadmittedInvocation) as exc:
        invoke_admitted(
            call["adapter"], "test.noop", {}, call["admission"], call["ledger"],
            **_hook_kwargs(call, now=call["now"] + timedelta(minutes=1)),
        )
    assert exc.value.deny_record.decision == AdmissionDecision.DENY
    assert exc.value.deny_record.signature
    assert call["adapter"].calls == []


# ---------------------------------------------------------------------------
# Gate ordering and boundaries
# ---------------------------------------------------------------------------

def test_c1_unknown_capability_fails_before_admission(tmp_path):
    """Unknown CapabilityID fails at C1 (spec §4); admission never evaluated."""
    call = _setup(tmp_path)
    with pytest.raises(GateDenied) as exc:
        pre_execution_hook(
            call["adapter"], "nope.unknown", {}, call["admission"], call["ledger"],
            **_hook_kwargs(call),
        )
    trace = exc.value.trace
    assert [t["stage"] for t in trace] == ["C0", "C1"]
    assert trace[1]["status"] == "FAIL"
    assert "unknown CapabilityID" in trace[1]["reason"]
    assert exc.value.deny_record is None  # C1 failure carries no admission record
    assert call["adapter"].calls == []


def test_c0_schema_violation_fails(tmp_path):
    """Payload violating the declared input schema fails at C0."""
    call = _setup(tmp_path)
    with pytest.raises(GateDenied) as exc:
        pre_execution_hook(
            call["adapter"], "test.noop", ["not", "a", "dict"],
            call["admission"], call["ledger"], **_hook_kwargs(call),
        )
    trace = exc.value.trace
    assert [t["stage"] for t in trace] == ["C0"]
    assert trace[0]["status"] == "FAIL"
    assert call["adapter"].calls == []


def test_admission_slotted_after_c1_without_c_number_collision():
    """Ruled Q3 slot: ADMISSION after C1; named stage, not a C-number, so no
    collision with the deferred miniCube C0–C7 series."""
    stages = [stage for stage, _ in SENTINEL_SEQUENCE]
    assert stages.index("ADMISSION") > stages.index("C1")
    assert stages.index("ADMISSION") < stages.index("C2")
    assert "ADMISSION" not in {"C0", "C1", "C2", "C3", "C4", "C5", "C6", "C7"}


def test_canonical_sequence_marks_unimplemented_gates_explicitly():
    """C2–C5 are explicit NOT_IMPLEMENTED (accepted §5) — recorded, never
    fabricated as passing."""
    desc = {d["stage"]: d for d in describe_sequence()}
    assert [s for s, _ in SENTINEL_SEQUENCE] == list(desc.keys())
    for stage in ("C0", "C1", "ADMISSION"):
        assert desc[stage]["mvp_status"] == "IMPLEMENTED"
    for stage in ("C2", "C3", "C4", "C5"):
        assert desc[stage]["mvp_status"] == "NOT_IMPLEMENTED"
