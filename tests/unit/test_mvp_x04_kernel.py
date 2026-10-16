"""X04 — miniConcierge kernel promotion: kernel API surface tests.

Every test exercises the PROVEN contracts through the canonical
``mini_concierge.kernel`` re-export surface (never ``mini_concierge.mvp``
directly). Positive + negative split.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from mini_concierge import kernel
from mini_concierge.cli.core.crypto import generate_keypair


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


def _grant_args(priv, **kw):
    now = datetime.now(timezone.utc)
    args = dict(
        principal="runner", capability="test.noop", scope="M-1:s1",
        not_before=(now - timedelta(minutes=5)).isoformat(),
        not_after=(now + timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
    args.update(kw)
    return args


# ---------------------------------------------------------------------------
# POSITIVE: the surface is complete and honest (re-exports, not copies)
# ---------------------------------------------------------------------------

def test_surface_every_all_name_resolves():
    """Every name in kernel.__all__ resolves to a real object."""
    missing = [n for n in kernel.__all__ if not hasattr(kernel, n)]
    assert missing == []


def test_surface_names_are_the_proven_objects():
    """Spot-check identity: kernel names ARE the underlying mvp/ objects."""
    import mini_concierge.mvp.admission as m_adm
    import mini_concierge.mvp.grants as m_grants
    import mini_concierge.mvp.invoke as m_invoke
    import mini_concierge.mvp.miniqueue as m_mq
    import mini_concierge.mvp.mission as m_mis
    import mini_concierge.mvp.reference as m_ref
    import mini_concierge.mvp.verify as m_ver

    assert kernel.MissionRecord is m_mis.MissionRecord
    assert kernel.admit is m_adm.admit
    assert kernel.issue_grant is m_grants.issue_grant
    assert kernel.GrantLedger is m_grants.GrantLedger
    assert kernel.MiniQueue is m_mq.MiniQueue
    assert kernel.invoke_admitted is m_invoke.invoke_admitted
    assert kernel.verify_evidence is m_ver.verify_evidence
    assert kernel.run_reference_mission is m_ref.run_reference_mission


def test_surface_disambiguates_the_two_lifecycles():
    """MISSION_TRANSITIONS / QUEUE_TRANSITIONS are distinct, correct tables."""
    import mini_concierge.mvp.miniqueue as m_mq
    import mini_concierge.mvp.mission as m_mis

    assert kernel.MISSION_TRANSITIONS is m_mis.TRANSITIONS
    assert kernel.QUEUE_TRANSITIONS is m_mq.TRANSITIONS
    assert kernel.MISSION_TRANSITIONS is not kernel.QUEUE_TRANSITIONS
    assert kernel.MissionState.CREATED in kernel.MISSION_TRANSITIONS
    assert "QUEUED" in kernel.QUEUE_TRANSITIONS


def test_surface_env_keys_alias():
    """env_keys is the public alias of the grants key-delivery helper."""
    import mini_concierge.mvp.grants as m_grants

    assert kernel.env_keys is m_grants._env_keys


def _record(mission_id):
    return kernel.MissionRecord(
        mission_id=mission_id, title="kernel test", scope="s",
        success_criteria=["done"], operator="op",
        state=kernel.MissionState.CREATED,
    )


def test_kernel_mission_lifecycle_transition():
    """Mission lifecycle works through the kernel: legal passes, guarded."""
    rec = _record("MC-X04-1")
    before = len(rec.history)
    moved = kernel.transition_mission(
        rec, kernel.MissionState.PLANNED, actor="op", reason="test")
    assert moved.state == kernel.MissionState.PLANNED
    assert len(moved.history) == before + 1
    assert moved.history[-1]["to"] == "PLANNED"


def test_kernel_grant_issue_and_verify():
    """Grant issuance + signature verification through the kernel."""
    priv, pub = _keys()
    grant = kernel.issue_grant(**_grant_args(priv))
    assert kernel.verify_grant_signature(grant, public_key_pem=pub) is True


def test_kernel_admit_allow(tmp_path):
    """Admit returns signed ALLOW for a valid grant, through the kernel."""
    priv, pub = _keys()
    grant = kernel.issue_grant(**_grant_args(priv))
    ledger = kernel.GrantLedger(tmp_path / "allow.jsonl")
    ledger.add(grant)
    rec = kernel.admit(
        grant.grant_id, grant.capability, grant.scope, ledger,
        grant_public_key_pem=pub, signer_key_pem=priv,
    )
    assert rec.decision == kernel.AdmissionDecision.ALLOW
    assert rec.signature  # signed ALLOW receipt


def test_cli_imports_only_the_kernel_api():
    """Plan acceptance: the CLI has no direct mvp.* import statements left
    (a prose mention in the module docstring is fine)."""
    cli_file = Path(kernel.__file__).parent / "cli" / "commands" / "mvp.py"
    direct = [ln for ln in cli_file.read_text().splitlines()
              if ln.strip().startswith(("from mini_concierge.mvp",
                                        "import mini_concierge.mvp"))]
    assert direct == []


# ---------------------------------------------------------------------------
# NEGATIVE: denials and guards hold through the kernel surface
# ---------------------------------------------------------------------------

def test_kernel_mission_illegal_transition_rejected():
    """Illegal lifecycle transition raises through the kernel."""
    rec = _record("MC-X04-2")
    with pytest.raises(kernel.InvalidMissionTransition):
        kernel.transition_mission(
            rec, kernel.MissionState.CLOSED, actor="op", reason="skip")


def test_kernel_grant_tamper_fails_verification():
    """A tampered grant fails signature verification through the kernel."""
    priv, pub = _keys()
    grant = kernel.issue_grant(**_grant_args(priv))
    tampered = grant.model_copy(update={"scope": "OTHER:s9"})
    assert kernel.verify_grant_signature(tampered, public_key_pem=pub) is False


def test_kernel_admit_denies_revoked_grant(tmp_path):
    """Revoked grant → signed DENY at admit, through the kernel."""
    priv, pub = _keys()
    grant = kernel.issue_grant(**_grant_args(priv))
    ledger = kernel.GrantLedger(tmp_path / "deny.jsonl")
    ledger.add(grant)
    ledger.revoke(grant.grant_id, reason="test", issuer="op",
                  private_key_pem=priv)
    rec = kernel.admit(
        grant.grant_id, grant.capability, grant.scope, ledger,
        grant_public_key_pem=pub, signer_key_pem=priv,
    )
    assert rec.decision == kernel.AdmissionDecision.DENY
    assert rec.signature  # DENY is a signed receipt
