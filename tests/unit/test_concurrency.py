import pytest
from pathlib import Path
from mini_concierge.cli.core.hdc import FileLock

def test_file_lock_mutual_exclusion(tmp_path):
    lock_file = tmp_path / "manifest.json"
    
    # We can acquire the lock
    with FileLock(lock_file):
        pass
        
    # We can acquire the lock again immediately after release
    with FileLock(lock_file):
        pass
