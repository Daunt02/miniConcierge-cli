"""
Module to check if any documentation files are currently modified or new in the git repository.
"""

import subprocess
import sys
from pathlib import Path


def main() -> int:
    try:
        # Run git status --porcelain docs/ to find modified/added files in the docs/ directory
        repo_root = Path(__file__).resolve().parent.parent.parent
        res = subprocess.run(
            ["git", "status", "--porcelain", "docs/"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=True
        )
        
        # Also check for root level markdown files that are documentation (e.g. task files or playbooks)
        res_root_md = subprocess.run(
            ["git", "status", "--porcelain", "v2.35_dag_implementation_task.md"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=True
        )

        output = res.stdout.strip() + "\n" + res_root_md.stdout.strip()
        output = output.strip()

        if not output:
            print("C0 Audit Failed: No modified or untracked documentation files found in docs/.")
            return 1

        print(f"C0 Audit Passed. Found documentation changes:\n{output}")
        return 0
    except Exception as e:
        print(f"C0 Audit Error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
