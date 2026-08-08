"""
CI Lint test enforcing deprecation of inline JSON tubz fields in DAG manifests.
"""

import os
import glob
import json
import pytest


def test_no_deprecated_json_tubz_in_manifests():
    root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
    json_files = glob.glob(os.path.join(root_dir, "**/*.json"), recursive=True)

    violations = []
    for filepath in json_files:
        if ".pytest_cache" in filepath or ".venv" in filepath or "node_modules" in filepath:
            continue
        try:
            with open(filepath, "r") as f:
                content = json.load(f)
                if isinstance(content, dict) and "tubz" in content and isinstance(content["tubz"], dict):
                    violations.append(filepath)
        except Exception:
            continue

    assert len(violations) == 0, f"Found deprecated inline JSON 'tubz' field in manifests: {violations}"
