"""Mission 02 / C5b tests: admission-bound adapter invocation seam."""

from datetime import datetime, timedelta, timezone

import pytest

from mini_concierge.adapter_registry import get_adapter
from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.mvp.admission import AdmissionDecision, admit
from mini_concierge.mvp.grants import GrantLedger, issue_grant
from mini_concierge.mvp.invoke import UnadmittedInvocation, invoke_admitted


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
    adapter = get_adapter("test_adapter")()
    call = dict(priv=priv, pub=pub, ledger=ledger, adapter=adapter,
                admission=admission, now=now)
    return call


def _invoke(call, capability="test.noop", **kw):
    args = dict(
        grant_public_key_pem=call["pub"],
        admission_public_key_pem=call["pub"],
        signer_key_pem=call["priv"],
        now=call["now"],
    )
    args.update(kw)
    return invoke_admitted(call["adapter"], capability, {}, call["admission"],
                           call["ledger"], **args)


def test_admitted_invocation_executes(tmp_path):
    call = _setup(tmp_path)
    out = _invoke(call)
    assert out["ok"] is True
    assert out["capability"] == "test.noop"


def test_revoked_grant_denies_with_signed_record(tmp_path):
    call = _setup(tmp_path)
    call["ledger"].revoke(call["admission"].grant_id, "r", "op",
                           private_key_pem=call["priv"])
    with pytest.raises(UnadmittedInvocation) as exc:
        _invoke(call, now=call["now"] + timedelta(minutes=1))
    assert exc.value.deny_record.decision == AdmissionDecision.DENY
    assert "revoked" in exc.value.deny_record.reason
    assert exc.value.deny_record.signature


def test_expired_grant_denies_at_invoke(tmp_path):
    call = _setup(tmp_path)
    later = call["now"] + timedelta(hours=2)  # past grant not_after
    with pytest.raises(UnadmittedInvocation) as exc:
        _invoke(call, now=later)
    assert exc.value.deny_record.decision == AdmissionDecision.DENY


def test_capability_mismatch_denies(tmp_path):
    call = _setup(tmp_path)
    with pytest.raises(UnadmittedInvocation) as exc:
        _invoke(call, capability="test.echo")
    assert exc.value.deny_record.decision == AdmissionDecision.DENY
    assert "capability mismatch" in exc.value.deny_record.reason


def test_deny_admission_record_never_executes(tmp_path):
    call = _setup(tmp_path)
    denied = admit(call["admission"].grant_id, "other.cap",
                   call["admission"].scope, call["ledger"],
                   grant_public_key_pem=call["pub"], signer_key_pem=call["priv"])
    assert denied.decision == AdmissionDecision.DENY
    with pytest.raises(UnadmittedInvocation):
        invoke_admitted(call["adapter"], "test.noop", {}, denied, call["ledger"],
                        grant_public_key_pem=call["pub"],
                        admission_public_key_pem=call["pub"],
                        signer_key_pem=call["priv"], now=call["now"])
