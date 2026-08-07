"""Typer testing suite for the CLI application."""
from __future__ import annotations

import pathlib
import os
import json
import pytest
from typer.testing import CliRunner
from mini_concierge_cli import app

runner = CliRunner()

def test_app_help() -> None:
    """Test that the application help command runs successfully."""
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "Typed CLI for AI orchestration & governance" in result.stdout

def test_init_status_health() -> None:
    """Test root CLI commands."""
    res_init = runner.invoke(app, ["init"])
    assert res_init.exit_code == 0
    assert "Initializing local vaults" in res_init.stdout
    assert pathlib.Path("prompt_vault").exists()
    assert pathlib.Path("miniHDC_vault").exists()
    
    res_status = runner.invoke(app, ["status"])
    assert res_status.exit_code == 0
    assert "System status: OK" in res_status.stdout
    
    res_health = runner.invoke(app, ["health"])
    assert res_health.exit_code == 0
    assert "Running baseline diagnostics..." in res_health.stdout

def test_pack_lifecycle() -> None:
    """Test pack commands end-to-end."""
    # Create template
    res_create = runner.invoke(app, ["pack", "template-create", "test_pack"])
    assert res_create.exit_code == 0
    assert "Scaffolding prompt pack" in res_create.stdout
    
    # Hash
    res_hash = runner.invoke(app, ["pack", "hash", "test_pack"])
    assert res_hash.exit_code == 0
    assert "Blake3 digest" in res_hash.stdout
    
    # Verify
    res_verify = runner.invoke(app, ["pack", "verify", "test_pack"])
    assert res_verify.exit_code == 0
    assert "Verification successful" in res_verify.stdout
    
    # Run
    res_run = runner.invoke(app, ["pack", "run", "test_pack"])
    assert res_run.exit_code == 0
    assert "Executing" in res_run.stdout
    
    # Publish
    res_pub = runner.invoke(app, ["pack", "publish", "test_pack"])
    assert res_pub.exit_code == 0
    assert "Published pack" in res_pub.stdout
    
    # Template publish
    res_tpl_pub = runner.invoke(app, ["pack", "template-publish", "test_pack"])
    assert res_tpl_pub.exit_code == 0
    assert "Template 'test_pack' published" in res_tpl_pub.stdout
    
    # CI Init
    res_ci = runner.invoke(app, ["pack", "ci-pipeline-init"])
    assert res_ci.exit_code == 0
    assert "GitHub Actions workflow initialized" in res_ci.stdout

def test_vault_commands() -> None:
    """Test vault commands."""
    res_build = runner.invoke(app, ["vault", "build"])
    assert res_build.exit_code == 0
    assert "Building vault..." in res_build.stdout
    
    res_view = runner.invoke(app, ["vault", "view"])
    assert res_view.exit_code == 0
    assert "Vault Credentials" in res_view.stdout
    
    # Sync & Query
    ing_path = pathlib.Path("prompt_vault/test_pack/prompts")
    ing_path.mkdir(parents=True, exist_ok=True)
    (ing_path / "hello.txt").write_text("Secret API keys: my@email.com and phone: 123-456-7890")
    
    res_sync = runner.invoke(app, ["vault", "sync", "prompt_vault/test_pack/prompts", "miniHDC_vault/vector_store"])
    assert res_sync.exit_code == 0
    assert "Synced" in res_sync.stdout
    
    res_query = runner.invoke(app, ["vault", "query", "miniHDC_vault/vector_store", "Secret API keys"])
    assert res_query.exit_code == 0
    assert "Vector Query Results" in res_query.stdout

def test_worker_and_audit() -> None:
    """Test worker scaling and auditing."""
    res_scale = runner.invoke(app, ["worker", "pool-scale", "up", "8"])
    assert res_scale.exit_code == 0
    assert "Successfully scaled worker pool" in res_scale.stdout
    
    res_audit = runner.invoke(app, ["audit", "run"])
    assert res_audit.exit_code == 0
    assert "Audit Summary" in res_audit.stdout
    
    res_drift = runner.invoke(app, ["audit", "zero-drift"])
    assert res_drift.exit_code == 0
    assert "Zero-drift check passed" in res_drift.stdout or "No WORM ledger found" in res_drift.stdout
    
    res_log = runner.invoke(app, ["worker", "audit-log", "--tail", "5"])
    assert res_log.exit_code == 0

def test_civ_docs_execution_ledger() -> None:
    """Test civ, docs, execution, and ledger commands."""
    res_civ_verify = runner.invoke(app, ["civ", "verify", "test_run_123"])
    assert res_civ_verify.exit_code == 0
    assert "Verification PASS" in res_civ_verify.stdout
    
    res_civ_export = runner.invoke(app, ["civ", "audit-export", "test_run_123"])
    assert res_civ_export.exit_code == 0
    assert "Compliance receipt successfully written" in res_civ_export.stdout
    
    res_docs = runner.invoke(app, ["docs", "process"])
    assert res_docs.exit_code == 0
    assert "Documentation processed successfully" in res_docs.stdout
    
    res_rewind = runner.invoke(app, ["execution", "rewind", "test_run_123"])
    assert res_rewind.exit_code == 0
    assert "Temporal state successfully reverted" in res_rewind.stdout
    
    res_ledger = runner.invoke(app, ["ledger", "validate"])
    assert res_ledger.exit_code == 0
    assert "Ledger validation successful" in res_ledger.stdout or "No miniHDC_vault/ledger.json found" in res_ledger.stdout

def test_minibuild_reports_ui_system() -> None:
    """Test minibuild, reports, ui, and system commands."""
    res_build_start = runner.invoke(app, ["minibuild", "engine-start", "--daemon"])
    assert res_build_start.exit_code == 0
    assert "Daemon started successfully" in res_build_start.stdout
    
    res_build_run = runner.invoke(app, ["minibuild", "run", "test_pack"])
    assert res_build_run.exit_code == 0
    assert "Successfully compiled deterministic build" in res_build_run.stdout
    
    res_build_status = runner.invoke(app, ["minibuild", "status", "test_pack"])
    assert res_build_status.exit_code == 0
    assert "COMPILED" in res_build_status.stdout
    
    res_build_view = runner.invoke(app, ["minibuild", "view-tubz", "test_pack"])
    assert res_build_view.exit_code == 0
    assert "Archive contains" in res_build_view.stdout
    
    res_matrix = runner.invoke(app, ["reports", "compliance-matrix"])
    assert res_matrix.exit_code == 0
    assert "WORM Compliance & Governance Matrix" in res_matrix.stdout
    
    res_export = runner.invoke(app, ["reports", "ledger-export", "--format", "json"])
    assert res_export.exit_code == 0
    assert "Export completed successfully" in res_export.stdout
    
    res_profile = runner.invoke(app, ["reports", "alpomega-profile-export"])
    assert res_profile.exit_code == 0
    assert "Aggregated ALPOmega profile exported" in res_profile.stdout
    
    res_ui = runner.invoke(app, ["ui", "sync-state"])
    assert res_ui.exit_code == 0
    assert "UI sync payload written" in res_ui.stdout
    
    res_sys_health = runner.invoke(app, ["system", "health-alert"])
    assert res_sys_health.exit_code == 0
    
    res_sys_backup = runner.invoke(app, ["system", "backup"])
    assert res_sys_backup.exit_code == 0
    assert "Backup created successfully" in res_sys_backup.stdout
    
    res_sys_restore = runner.invoke(app, ["system", "restore", "backups/miniconcierge_backup.tar.gz"])
    assert res_sys_restore.exit_code == 0
    assert "System reconstitution complete" in res_sys_restore.stdout
    
    res_sys_pipe = runner.invoke(app, ["system", "build-pipeline"])
    assert res_sys_pipe.exit_code == 0
    assert "All build pipeline phases executed successfully" in res_sys_pipe.stdout

