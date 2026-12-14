import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import mini_concierge
from mini_concierge.cli.core.hdc import ChronologicalLedger, FileLock


def test_file_lock_mutual_exclusion(tmp_path):
    lock_file = tmp_path / "manifest.json"

    # We can acquire the lock
    with FileLock(lock_file):
        pass

    # We can acquire the lock again immediately after release
    with FileLock(lock_file):
        pass


# ---------------------------------------------------------------------------
# FLOCK slice regression tests (reentrant FileLock).
# Pre-fix, the re-entrancy tests hang on POSIX (self-deadlock) and fail via
# subprocess timeout; the cross-thread / cross-process tests are exclusion
# falsifiers that must hold both pre- and post-fix.
# ---------------------------------------------------------------------------


def test_filelock_reentrant_same_thread(tmp_path):
    lock_file = tmp_path / "manifest.json"

    with FileLock(lock_file):
        with FileLock(lock_file):
            with FileLock(lock_file):
                pass

    # Fully released after the outermost exit: a fresh acquire succeeds.
    with FileLock(lock_file):
        pass


def test_filelock_inner_release_keeps_outer_lock(tmp_path):
    lock_file = tmp_path / "manifest.json"
    acquired = threading.Event()

    def contender():
        with FileLock(lock_file):
            acquired.set()

    with FileLock(lock_file):
        with FileLock(lock_file):
            pass
        # Inner release must not drop the outer lock (refcount > 0).
        t = threading.Thread(target=contender)
        t.start()
        assert not acquired.wait(timeout=2)

    assert acquired.wait(timeout=15)
    t.join(timeout=15)
    assert not t.is_alive()


def test_filelock_cross_thread_still_blocks(tmp_path):
    lock_file = tmp_path / "manifest.json"
    attempting = threading.Event()
    acquired = threading.Event()

    def contender():
        attempting.set()
        with FileLock(lock_file):
            acquired.set()

    with FileLock(lock_file):
        t = threading.Thread(target=contender)
        t.start()
        assert attempting.wait(timeout=10)
        # Bounded wait: the contender must still be blocked. 2 s is far
        # below the Windows msvcrt retry window (~10 s), so this holds on
        # both platforms.
        assert not acquired.wait(timeout=2)

    assert acquired.wait(timeout=15)
    t.join(timeout=15)
    assert not t.is_alive()


_CHILD_SRC = textwrap.dedent(
    """
    import sys
    from pathlib import Path

    sys.path.insert(0, sys.argv[4])
    from mini_concierge.cli.core.hdc import FileLock

    lock_file = Path(sys.argv[1])
    attempting = Path(sys.argv[2])
    acquired = Path(sys.argv[3])
    attempting.write_text("1")
    with FileLock(lock_file):
        acquired.write_text("1")
    """
)


def test_filelock_cross_process_serializes(tmp_path):
    lock_file = tmp_path / "manifest.json"
    attempting = tmp_path / "attempting"
    acquired = tmp_path / "acquired"
    src_dir = str(Path(mini_concierge.__file__).resolve().parents[1])

    with FileLock(lock_file):
        proc = subprocess.Popen(
            [
                sys.executable,
                "-c",
                _CHILD_SRC,
                str(lock_file),
                str(attempting),
                str(acquired),
                src_dir,
            ]
        )
        try:
            deadline = time.monotonic() + 30
            while not attempting.exists():
                assert time.monotonic() < deadline, "child never attempted"
                time.sleep(0.05)
            # Bounded wait: the child must still be blocked on the OS lock.
            time.sleep(2)
            assert not acquired.exists()
        finally:
            pass

    assert proc.wait(timeout=30) == 0
    assert acquired.exists()


def test_record_execution_completes(tmp_path):
    ledger = ChronologicalLedger(ledger_path=str(tmp_path / "ledger.json"))

    ledger.record_execution("plugin.tubz", {"a.py": "content"})

    chain = ledger._read_ledger()
    assert len(chain) == 2
    assert ledger.verify_chain() is True
