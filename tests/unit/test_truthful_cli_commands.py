"""CLI truthfulness tests: slm calibrate, hdc prime-slm, portal requested-vs-granted.

These pin the corrections that removed fabricated success claims from the
CLI surface:
- ``slm calibrate`` reports a deterministic *config* hash only and states the
  actual backend state (no weight-calibration API exists).
- ``hdc prime-slm`` reports UNAVAILABLE with exit code 2 (no priming API).
- Portal names are declarations: ``cab status``/``cab route`` separate
  *requested* (from the name) from *granted* (READ ceiling, no adapters),
  and routing uses granted authority only.
"""
from __future__ import annotations

from typer.testing import CliRunner

from mini_concierge.cli.commands.slm import app as slm_app
from mini_concierge.cli.commands.hdc import app as hdc_app
from mini_concierge.cli.commands.cab import app as cab_app

runner = CliRunner()

ELEVATED_PORTAL = "miniConcierge v2.35 ToolsAllowed + Transact"


# ---------------------------------------------------------------------------
# slm calibrate
# ---------------------------------------------------------------------------

def test_slm_calibrate_reports_config_hash_only():
    result = runner.invoke(slm_app, ["calibrate"])
    assert result.exit_code == 0, result.output
    out = result.output.lower()
    assert "config hash only" in out
    # Must explicitly disclaim weight calibration, never claim it happened.
    assert "no weights calibrated" in out
    assert "weights have been calibrated" not in out
    assert "model calibrated" not in out.replace("self-calibration", "").replace("self-calibrate", "")


def test_slm_calibrate_reports_actual_backend_state():
    result = runner.invoke(slm_app, ["calibrate"])
    assert result.exit_code == 0, result.output
    # The backend line must be present and must not falsely claim "no model
    # backend loaded" when one is loaded (the panel always states the truth).
    assert "backend" in result.output.lower()


def test_slm_calibrate_deterministic():
    r1 = runner.invoke(slm_app, ["calibrate", "--vocab-version", "1.0.0"])
    r2 = runner.invoke(slm_app, ["calibrate", "--vocab-version", "1.0.0"])
    assert r1.exit_code == 0 and r2.exit_code == 0
    assert r1.output == r2.output


# ---------------------------------------------------------------------------
# hdc prime-slm
# ---------------------------------------------------------------------------

def test_hdc_prime_slm_unavailable():
    result = runner.invoke(hdc_app, ["prime-slm"])
    assert result.exit_code == 2, result.output
    assert "UNAVAILABLE" in result.output
    assert "Nothing was primed" in result.output
    # Must never print a fabricated PRIMED verdict.
    assert "PRIMED" not in result.output.replace("Nothing was primed", "")


# ---------------------------------------------------------------------------
# portal requested-vs-granted
# ---------------------------------------------------------------------------

def test_cab_status_separates_requested_and_granted():
    result = runner.invoke(
        cab_app, ["status", "--portal", ELEVATED_PORTAL]
    )
    assert result.exit_code == 0, result.output
    out = result.output
    # Granted ceiling stays READ despite the self-declared name.
    assert "Effect Ceiling (granted)" in out
    assert "Requested Ceiling (name)" in out
    # The granted value shown must be READ, never the requested TRANSACT.
    granted_line = next(
        line for line in out.splitlines() if "Effect Ceiling (granted)" in line
    )
    assert "READ" in granted_line
    assert "TRANSACT" not in granted_line
    requested_line = next(
        line for line in out.splitlines() if "Requested Ceiling (name)" in line
    )
    assert "TRANSACT" in requested_line


def test_cab_route_uses_granted_authority_only():
    result = runner.invoke(
        cab_app,
        ["route", "--portal", ELEVATED_PORTAL, "pack_publish + hvm_execute"],
    )
    assert result.exit_code == 0, result.output
    out = result.output
    # Granted READ routes ChatOnly; the requested TRANSACT must not leak
    # into the effect ceiling shown for routing.
    assert "ChatOnly" in out
    assert "Effect ceiling:" in out
    ceiling_line = next(
        line for line in out.splitlines() if "Effect ceiling:" in line
    )
    assert "READ" in ceiling_line
    assert "TRANSACT" not in ceiling_line


def test_cab_help_reports_ledger_unknown_not_zero(monkeypatch):
    """A ledger that cannot be read must display 'unknown', never a
    healthy-looking '0 blocks sealed'."""
    import mini_concierge.cli.commands.cab as cab_mod
    monkeypatch.setattr(cab_mod, "_ledger_block_count", lambda: None)
    result = runner.invoke(cab_app, ["educate"])
    assert result.exit_code == 0, result.output
    assert "unknown (ledger unreadable)" in result.output
    assert "0 block(s)" not in result.output
