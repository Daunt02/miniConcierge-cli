import subprocess
import sys

def run_with_coverage(test_dir: str = "tests", html: bool = True) -> int:
    """Executes pytest with pytest-cov integration."""
    cmd = [sys.executable, "-m", "pytest", f"--cov={test_dir}"]
    if html:
        cmd.append("--cov-report=html")
    else:
        cmd.append("--cov-report=term-missing")
    
    print(f"Running: {' '.join(cmd)}")
    try:
        res = subprocess.run(cmd, check=False)
        return res.returncode
    except FileNotFoundError:
        print("[Runner Warning] pytest or pytest-cov is not installed in the environment.")
        return 1

if __name__ == "__main__":
    run_with_coverage()
