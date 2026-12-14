import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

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


# ---------------------------------------------------------------------------
# FLOCK-CARRIED-1 regression tests (unlink-on-exit race).
# Pre-fix, releasing the lock unlinks the lock file: a waiter already
# blocked on the unlinked inode and a newcomer that creates a fresh
# inode at the same path can both hold the "lock". The fix stops
# unlinking, so every contender opens the same inode.
# ---------------------------------------------------------------------------


def test_filelock_lock_file_persists_after_exit(tmp_path):
    lock_file = tmp_path / "manifest.json"
    lock_path = tmp_path / "manifest.json.lock"

    with FileLock(lock_file):
        pass

    # The lock file persists (empty) after release; it is never
    # unlinked. Pre-fix it is absent here.
    assert lock_path.exists()
    assert lock_path.stat().st_size == 0

    # A subsequent acquire on the persisted file succeeds.
    with FileLock(lock_file):
        pass
    assert lock_path.exists()


_RACE_CHILD_SRC = textwrap.dedent(
    """
    import os
    import sys
    import time
    from pathlib import Path

    sys.path.insert(0, sys.argv[3])
    from mini_concierge.cli.core.hdc import FileLock

    role = sys.argv[1]
    work = Path(sys.argv[2])
    lock_file = work / "manifest.json"


    def atomic_write(name):
        target = work / name
        tmp = work / (name + ".tmp")
        tmp.write_text(f"{time.monotonic():.6f}")
        os.replace(tmp, target)


    def wait_for(name, timeout=30):
        deadline = time.monotonic() + timeout
        while not (work / name).exists():
            if time.monotonic() > deadline:
                raise TimeoutError(f"timed out waiting for {name}")
            time.sleep(0.01)


    if role == "A":
        with FileLock(lock_file):
            atomic_write("A_IN")
            wait_for("B_BLOCKING")
        atomic_write("A_OUT")
    elif role == "B":
        import fcntl

        real_flock = fcntl.flock

        def signalling_flock(fd, op):
            if op == fcntl.LOCK_EX:
                atomic_write("B_BLOCKING")
            return real_flock(fd, op)

        fcntl.flock = signalling_flock
        with FileLock(lock_file):
            atomic_write("B_IN")
            time.sleep(1.5)
            atomic_write("B_RELEASE")
    elif role == "C":
        with FileLock(lock_file):
            atomic_write("C_IN")
            time.sleep(0.2)
        atomic_write("C_OUT")
    """
)


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="POSIX flock race; Windows exclusion is bounded by R-2 fail-open",
)
def test_filelock_unlink_race_no_overlap(tmp_path):
    src_dir = str(Path(mini_concierge.__file__).resolve().parents[1])
    procs = []

    def start(role):
        proc = subprocess.Popen(
            [sys.executable, "-c", _RACE_CHILD_SRC, role, str(tmp_path), src_dir]
        )
        procs.append(proc)
        return proc

    def wait_for(name, timeout=30):
        deadline = time.monotonic() + timeout
        while not (tmp_path / name).exists():
            assert time.monotonic() < deadline, f"timed out waiting for {name}"
            time.sleep(0.01)

    try:
        start("A")
        wait_for("A_IN")
        start("B")
        # A's __exit__ has fully completed (pre-fix: unlink done) and B
        # is blocked on (or has taken) the lock A held.
        wait_for("A_OUT")
        start("C")
        for proc in procs:
            assert proc.wait(timeout=30) == 0
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.kill()

    def stamp(name):
        return float((tmp_path / name).read_text())

    b_in = stamp("B_IN")
    b_release = stamp("B_RELEASE")
    c_in = stamp("C_IN")
    c_out = stamp("C_OUT")

    # No overlap: C acquires only after B's hold ends. Pre-fix, C
    # acquires a fresh inode while B still holds the unlinked one.
    assert c_in >= b_release, (
        f"dual hold: B held [{b_in:.3f}, {b_release:.3f}] "
        f"while C acquired at {c_in:.3f}"
    )
    assert c_out > c_in
