"""X01 miniGovern consolidation tests: EffectivePolicy behind the admission
boundary + DualControlGate behind the invoke seam.

Positive + negative; regression guards that omitting the new optional inputs
leaves existing behavior unchanged. Grant issuance/verification and
revocation-at-admit/invoke are covered by test_mvp_c3_grants.py,
test_mvp_c4_admission.py, and test_mvp_c5b_invoke.py (cited, not duplicated);
DualControlGate's own mechanism is covered by
tests/test_sentinel_superstructure.py.
"""

from datetime import datetime, timedelta, timezone

import pytest

from mini_concierge.adapter_registry import get_adapter
from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.cli.core.policy_compiler import compile_policy
from mini_concierge.mvp.admission import AdmissionDecision, admit
from mini_concierge.mvp.grants import GrantLedger, issue_grant
from mini_concierge.mvp.invoke import (
    DualControlHalt,
    UnadmittedInvocation,
    invoke_admitted,
)
from mini_concierge.sentinel.epistemic_causal import DualControlGate


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


def _grant(tmp_path, **kw):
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
    return priv, pub, now, grant, ledger


def _admit(priv, pub, now, grant, ledger, **kw):
    return admit(
        grant.grant_id, grant.capability, grant.scope, ledger,
        grant_public_key_pem=pub, signer_key_pem=priv, now=now, **kw,
    )


def _policy(*adapters):
    return compile_policy({"adapters": list(adapters), "max_retries": 0})


class _Spy:
    """Counts adapter executions; delegates everything else."""

    def __init__(self, adapter):
        self._a = adapter
        self.calls = 0

    def execute(self, capability_id, payload):
        self.calls += 1
        return self._a.execute(capability_id, payload)

    def __getattr__(self, name):
        return getattr(self._a, name)


def _invoke(priv, pub, now, ledger, admission, spy, **kw):
    return invoke_admitted(
        spy, "test.noop", {}, admission, ledger,
        grant_public_key_pem=pub, admission_public_key_pem=pub,
        signer_key_pem=priv, now=now, **kw,
    )


# --- EffectivePolicy behind the admission boundary ---

def test_policy_allowlisted_adapter_admits(tmp_path):
    priv, pub, now, grant, ledger = _grant(tmp_path)
    rec = _admit(priv, pub, now, grant, ledger,
                 policy=_policy("test_adapter"), adapter_id="test_adapter")
    assert rec.decision == AdmissionDecision.ALLOW
    assert rec.signature


def test_policy_denies_non_allowlisted_adapter(tmp_path):
    priv, pub, now, grant, ledger = _grant(tmp_path)
    rec = _admit(priv, pub, now, grant, ledger,
                 policy=_policy("other_adapter"), adapter_id="test_adapter")
    assert rec.decision == AdmissionDecision.DENY
    assert "allow-list" in rec.reason
    assert rec.signature  # DENY is itself the signed receipt


def test_policy_denial_blocks_invoke(tmp_path):
    priv, pub, now, grant, ledger = _grant(tmp_path)
    admission = _admit(priv, pub, now, grant, ledger,
                       policy=_policy("other_adapter"), adapter_id="test_adapter")
    spy = _Spy(get_adapter("test_adapter")())
    with pytest.raises(UnadmittedInvocation):
        _invoke(priv, pub, now, ledger, admission, spy)
    assert spy.calls == 0


def test_admit_without_policy_unchanged(tmp_path):
    # Regression guard: existing callers see identical behavior.
    priv, pub, now, grant, ledger = _grant(tmp_path)
    rec = _admit(priv, pub, now, grant, ledger)
    assert rec.decision == AdmissionDecision.ALLOW


def test_policy_without_adapter_id_is_noop(tmp_path):
    # Policy given but no adapter to check against: no behavior change.
    priv, pub, now, grant, ledger = _grant(tmp_path)
    rec = _admit(priv, pub, now, grant, ledger, policy=_policy("other_adapter"))
    assert rec.decision == AdmissionDecision.ALLOW


# --- DualControlGate behind the invoke seam ---

def test_dual_control_approvals_execute(tmp_path):
    priv, pub, now, grant, ledger = _grant(tmp_path)
    admission = _admit(priv, pub, now, grant, ledger)
    gate = DualControlGate()
    gate.register_approval("tx-1", "a1")
    gate.register_approval("tx-1", "a2")
    spy = _Spy(get_adapter("test_adapter")())
    out = _invoke(priv, pub, now, ledger, admission, spy,
                  dual_control_gate=gate, dual_control_tx="tx-1")
    assert out["ok"] is True
    assert spy.calls == 1


def test_dual_control_halt_no_execution(tmp_path):
    priv, pub, now, grant, ledger = _grant(tmp_path)
    admission = _admit(priv, pub, now, grant, ledger)
    gate = DualControlGate()
    gate.register_approval("tx-1", "a1")  # only 1 of 2
    spy = _Spy(get_adapter("test_adapter")())
    with pytest.raises(DualControlHalt) as exc:
        _invoke(priv, pub, now, ledger, admission, spy,
                dual_control_gate=gate, dual_control_tx="tx-1")
    assert exc.value.gate_result["passed"] is False
    assert spy.calls == 0


def test_dual_control_missing_tx_halts(tmp_path):
    priv, pub, now, grant, ledger = _grant(tmp_path)
    admission = _admit(priv, pub, now, grant, ledger)
    spy = _Spy(get_adapter("test_adapter")())
    with pytest.raises(DualControlHalt):
        _invoke(priv, pub, now, ledger, admission, spy,
                dual_control_gate=DualControlGate())
    assert spy.calls == 0


def test_invoke_without_dual_control_unchanged(tmp_path):
    # Regression guard: omitting the gate leaves the seam untouched.
    priv, pub, now, grant, ledger = _grant(tmp_path)
    admission = _admit(priv, pub, now, grant, ledger)
    spy = _Spy(get_adapter("test_adapter")())
    out = _invoke(priv, pub, now, ledger, admission, spy)
    assert out["ok"] is True
    assert spy.calls == 1
