import pytest
import json
import zipfile
from pathlib import Path
from mini_concierge.cli.core.minitest_engine import run_minitest_pipeline, compile_minitest_tub

def test_minitest_pipeline_execution():
    report = run_minitest_pipeline("3.0.0-test", target="auth-module")
    assert report["version"] == "3.0.0-test"
    assert "results" in report
    
    # Assert all sub-pipelines exist in report
    assert "vault" in report["results"]
    assert "gates" in report["results"]
    assert "telemetry" in report["results"]
    assert "ledger" in report["results"]
    
    # Assert statuses are either PASS or FAIL
    for key, val in report["results"].items():
        assert val["status"] in ("PASS", "FAIL")

def test_compile_minitest_tub_creates_valid_sealed_worm(tmp_path, monkeypatch):
    # Mock output destination directory inside tmp_path
    monkeypatch.chdir(tmp_path)
    
    report = run_minitest_pipeline("1.2.3")
    tubz_file = compile_minitest_tub(report, "1.2.3")
    
    out_path = Path(tubz_file)
    assert out_path.exists()
    assert out_path.suffix == ".tubz"
    
    # Check contents
    with zipfile.ZipFile(out_path, 'r') as zf:
        namelist = zf.namelist()
        assert "TUB_MANIFEST.json" in namelist
        assert "payload/minitest_report.json" in namelist
        
        # Verify JSON content
        report_data = json.loads(zf.read("payload/minitest_report.json").decode("utf-8"))
        assert report_data["version"] == "1.2.3"
