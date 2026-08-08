import json
from pathlib import Path
from mini_concierge.cli.core.minitest_engine import run_minitest_pipeline, compile_minitest_tub
from mini_concierge.cli.core.build_engine import inspect_tubz_geometry

def test_minitest_pipeline_execution(tmp_path):
    # Use default suite or create a temporary suite
    suite_file = Path("tests/minitest_suite.json")
    assert suite_file.exists()

    report = run_minitest_pipeline("2.0.0-test", target="all", suite_path=str(suite_file))
    
    assert "results" in report
    assert "telemetry" in report
    
    results = report["results"]
    assert results["kairos"]["status"] == "PASS"
    assert results["inverse_artifact"]["status"] == "PASS"
    assert results["python_sentinel"]["status"] == "PASS"
    assert results["vault"]["status"] == "PASS"
    assert results["gates"]["status"] == "PASS"
    assert results["ledger"]["status"] == "PASS"

    # Verify we collected telemetry envelopes from both C# and Python
    telemetry = report["telemetry"]
    assert len(telemetry) > 0
    
    # Check shape of envelopes
    for env in telemetry:
        assert "sequence" in env
        assert "source_id" in env
        assert "timestamp" in env
        assert "signature" in env
        assert "payload" in env
        assert "payload_type" in env

    # Seal report
    tubz_path = compile_minitest_tub(report, "2.0.0-test")
    assert Path(tubz_path).exists()

    # Inspect capsule geometry
    geom = inspect_tubz_geometry(tubz_path)
    assert geom["manifest"]["version"] == "2.0.0-test"
    assert "payload/minitest_report.json" in geom["geometry"]

    # Cleanup
    Path(tubz_path).unlink(missing_ok=True)
