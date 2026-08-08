import json
from pathlib import Path

SNAPSHOT_DIR = Path.home() / ".miniTest" / "snapshots"

class SnapshotTestHarness:
    """Snapshot testing engine for CLI outputs and structured state."""

    def __init__(self, suite_name: str):
        self.suite_dir = SNAPSHOT_DIR / suite_name
        self.suite_dir.mkdir(parents=True, exist_ok=True)

    def assert_snapshot(self, test_name: str, actual_output: str | dict, update: bool = False) -> bool:
        snapshot_file = self.suite_dir / f"{test_name}.snap"
        content = json.dumps(actual_output, indent=2) if isinstance(actual_output, dict) else str(actual_output)

        if update or not snapshot_file.exists():
            with open(snapshot_file, "w", encoding="utf-8") as f:
                f.write(content)
            return True

        with open(snapshot_file, "r", encoding="utf-8") as f:
            expected = f.read()

        if expected != content:
            raise AssertionError(f"Snapshot mismatch for {test_name}.\nExpected:\n{expected}\nGot:\n{content}")
        return True
