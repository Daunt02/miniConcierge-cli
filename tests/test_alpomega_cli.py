"""
CLI tests for ALPOmega commands: civ chat, civ parse, civ eval, and execution sandbox with .alp scripts.
"""
import os
import pytest
from typer.testing import CliRunner
from mini_concierge.cli.main import app

runner = CliRunner()

def test_civ_chat_cli():
    # MUSE-COMPLETION-001: the legacy CheckpointGate path evaluates only
    # C0/C1 for real; C2-C4 are NOT_EVALUATED, so the plan is honestly
    # GATES_INCOMPLETE and the command refuses to proceed (exit 1) --
    # the old exit-0 assertion rested on a fabricated APPROVED.
    result = runner.invoke(app, ["civ", "chat", "⊙ pack_publish ⊙ ledger_verify"])
    assert result.exit_code == 1
    assert "GATES_INCOMPLETE" in result.output
    assert "PLAN NOT APPROVED" in result.output


def test_civ_parse_cli():
    result = runner.invoke(app, ["civ", "parse", "policy_stack { ALLOW pack_publish } ∇ stability < 0.05"])
    assert result.exit_code == 0
    assert "Lexical Family Tokens" in result.stdout or "AST Statements Parsed" in result.stdout


def test_civ_eval_cli():
    result = runner.invoke(app, ["civ", "eval", "⊙ hvm_execute ∇ drift < 0.1"])
    assert result.exit_code == 0
    assert "Execution Result" in result.stdout or "nodes" in result.stdout


def test_execution_sandbox_alp_script(tmp_path):
    alp_file = tmp_path / "test_intent.alp"
    alp_file.write_text("policy_stack { ALLOW pack_publish }\n⊙ pack_publish\n∇ stability < 0.05\n", encoding="utf-8")

    result = runner.invoke(app, ["execution", "sandbox", str(alp_file)])
    assert result.exit_code == 0
    assert "Sandbox execution complete" in result.stdout
