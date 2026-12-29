"""Two reel-lens calls that fetch the same video at the same time.

Regression for December 2026: Claude Desktop starts every server twice (chat, and Cowork or the
Code tab), other apps may run reel-lens next to it, and the MCP SDK runs tool calls in parallel
threads. All of them share one cache. Two downloads of one link wrote the same partial file, and
one failed with "Unable to rename file ... .part" (6 of 6 runs with two processes).
"""

import errno
import functools
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from reel_lens import download as dl
from reel_lens import locks
from reel_lens.config import Settings
from reel_lens.locks import LockTimeout, NoFileLocks, file_lock

SPREAD_S = 0.8  # how long the slow site takes to send the whole file


class SlowHandler(http.server.SimpleHTTPRequestHandler):
    """Sends a file in small pieces over SPREAD_S, so two downloads surely overlap."""

    def copyfile(self, source, outputfile):
        data = source.read()
        pieces = 20
        step = max(1, len(data) // pieces + 1)
        for start in range(0, len(data), step):
            outputfile.write(data[start : start + step])
            outputfile.flush()
            time.sleep(SPREAD_S / pieces)

    def log_message(self, *args):
        pass


@pytest.fixture
def slow_site(clip, tmp_path, monkeypatch):
    root = tmp_path / "site"
    root.mkdir()
    shutil.copy(clip, root / "reel.mp4")
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(SlowHandler, directory=str(root)))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    yield f"http://127.0.0.1:{httpd.server_address[1]}/reel.mp4"
    httpd.shutdown()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_parallel_tool_calls_download_one_link_once(slow_site, clip, tmp_path):
    """The MCP SDK runs tool calls in threads; two calls for one link must both get the video."""
    settings = Settings(cache_dir=tmp_path / "cache")
    start = threading.Barrier(2)
    results: list[object] = [None, None]

    def call(index):
        start.wait()
        try:
            results[index] = dl.download(slow_site, settings)
        except Exception as exc:  # collected and checked below
            results[index] = exc

    threads = [threading.Thread(target=call, args=(i,)) for i in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)

    errors = [r for r in results if isinstance(r, Exception)]
    assert not errors, errors
    paths = {r.path for r in results}
    assert len(paths) == 1
    assert _sha256(paths.pop()) == _sha256(clip)
    assert not list((tmp_path / "cache" / "videos").glob("*.part"))


DOWNLOAD_ONCE = """
import sys
from pathlib import Path
from reel_lens import download as dl
from reel_lens.config import Settings

meta = dl.download(sys.argv[1], Settings(cache_dir=Path(sys.argv[2])))
print(meta.path)
"""


def test_two_servers_download_one_link(slow_site, clip, tmp_path):
    """Two reel-lens processes, like the two that Claude Desktop starts, share one cache."""
    cache = tmp_path / "cache"
    env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
    runs = [
        subprocess.Popen(
            [sys.executable, "-c", DOWNLOAD_ONCE, slow_site, str(cache)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(2)
    ]
    outcomes = [run.communicate(timeout=120) for run in runs]
    for run, (out, err) in zip(runs, outcomes):
        assert run.returncode == 0, err[-2000:]
    paths = {Path(out.strip()) for out, _ in outcomes}
    assert len(paths) == 1
    assert _sha256(paths.pop()) == _sha256(clip)


def test_waiting_too_long_for_the_same_video_is_explained(slow_site, tmp_path, monkeypatch):
    settings = Settings(cache_dir=tmp_path / "cache")
    videos = tmp_path / "cache" / "videos"
    videos.mkdir(parents=True)
    monkeypatch.setattr(dl, "VIDEO_LOCK_WAIT_S", 0.3)
    outcome: list[object] = []

    def call():
        try:
            outcome.append(dl.download(slow_site, settings))
        except Exception as exc:  # checked below
            outcome.append(exc)

    key = json.dumps([slow_site, slow_site, "reel"])
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
    expected = videos / f"Generic.{digest}.mp4"
    with file_lock(videos / f"{expected.name}.lock", 1, "a test"):
        thread = threading.Thread(target=call, daemon=True)
        thread.start()
        thread.join(30)
        assert not thread.is_alive(), "the download ignored the wait limit"
    assert isinstance(outcome[0], dl.DownloadError)
    assert "busy with downloading this video. Try again in a minute." in str(outcome[0])
    assert not expected.exists()
    assert not list(videos.glob("*.mp4"))
    assert dl.download(slow_site, settings).path == expected


def _attempt(path: Path, timeout_s: float) -> object:
    """Try the lock in another thread; fail fast instead of hanging if the wait has no end."""
    outcome: list[object] = []

    def attempt():
        try:
            with file_lock(path, timeout_s, "the other work"):
                outcome.append("acquired")
        except LockTimeout as exc:
            outcome.append(exc)

    thread = threading.Thread(target=attempt, daemon=True)
    thread.start()
    thread.join(10)
    assert not thread.is_alive(), "the wait ignored its timeout"
    return outcome[0]


@pytest.mark.parametrize("interrupted", [False, True])
def test_unused_thread_locks_are_released(tmp_path, interrupted):
    import gc
    import weakref

    def use(path):
        with file_lock(path, 1, "a test"):
            reference = weakref.ref(locks._thread_lock(path))
            assert reference() is not None and reference().locked()
            references.append(reference)
            if interrupted:
                raise InterruptedError

    references = []
    for i in range(12):
        path = tmp_path / f"work-{i}.lock"
        if interrupted:
            with pytest.raises(InterruptedError):
                use(path)
        else:
            use(path)
        assert path.is_file()  # The OS lock file stays for other processes.
    gc.collect()
    assert all(reference() is None for reference in references)


def test_lock_excludes_other_threads_until_released(tmp_path):
    path = tmp_path / "work.lock"
    with file_lock(path, 1, "a test"):
        started = time.monotonic()
        outcome = _attempt(path, 0.3)
        assert isinstance(outcome, LockTimeout)
        assert "busy with the other work" in str(outcome)
        # Windows before Python 3.13 reads time.monotonic() in steps of about 16 ms, and a lock
        # wait there may end one step early (CI measured 0.297 s); it must not end at once.
        assert time.monotonic() - started >= 0.25
    assert _attempt(path, 0) == "acquired"


HOLD = """
import sys, time
from pathlib import Path
from reel_lens.locks import file_lock

with file_lock(Path(sys.argv[1]), 10, "a test"):
    print("held", flush=True)
    time.sleep(60)
"""


def test_lock_of_another_process_ends_with_it(tmp_path):
    """A crashed or killed server must not leave a lock behind."""
    path = tmp_path / "work.lock"
    holder = subprocess.Popen([sys.executable, "-c", HOLD, str(path)], stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        assert isinstance(_attempt(path, 0.3), LockTimeout)
    finally:
        holder.kill()
        holder.wait(10)
    # Windows frees the locks of an ended process soon, but not at a fixed moment (LockFile docs).
    assert _attempt(path, 9) == "acquired"


ATTEMPT = """
import sys
from pathlib import Path
from reel_lens.locks import LockTimeout, file_lock

try:
    with file_lock(Path(sys.argv[1]), float(sys.argv[2]), "the other work"):
        print("acquired")
except LockTimeout:
    print("timeout")
"""


def _attempt_elsewhere(path: Path, timeout_s: float) -> str:
    """Try the lock from another process, which the per-process thread lock does not cover."""
    run = subprocess.run(
        [sys.executable, "-c", ATTEMPT, str(path), str(timeout_s)], capture_output=True, text=True, timeout=60
    )
    assert run.returncode == 0, run.stderr[-2000:]
    return run.stdout.strip()


def test_a_released_lock_still_excludes_the_next_caller(tmp_path):
    """Deleting the lock file on release would let a third process in while the waiter holds it."""
    path = tmp_path / "work.lock"
    with file_lock(path, 1, "a test"):
        waiter = subprocess.Popen([sys.executable, "-c", HOLD, str(path)], stdout=subprocess.PIPE, text=True)
        time.sleep(1.0)  # the waiter has opened the file and polls for the lock
        assert waiter.poll() is None
    try:
        assert waiter.stdout.readline().strip() == "held"
        assert _attempt_elsewhere(path, 0.3) == "timeout", "a third caller got the lock while the waiter held it"
    finally:
        waiter.kill()
        waiter.wait(10)


@pytest.mark.parametrize("recreated", [False, True], ids=["deleted", "deleted-and-recreated"])
def test_a_lock_file_removed_by_the_cleanup_is_not_trusted(tmp_path, monkeypatch, recreated):
    """The cleanup of another call may delete an unused lock file between open and lock.

    Whoever locked the deleted file must not count as holder, or another process could lock the
    new file at the same path (perhaps already created by a third call) and download at once.
    """
    videos = tmp_path / "cache" / "videos"
    videos.mkdir(parents=True)
    lock = videos / "Generic-reel.mp4.lock"
    lock.write_bytes(dl._proof(videos / "Generic-reel.mp4"))
    old = time.time() - 48 * 3600
    os.utime(lock, (old, old))
    real_try = locks._try_lock
    removed = []

    def cleanup_first(fd):
        monkeypatch.setattr(locks, "_try_lock", real_try)
        removed.append(dl.cleanup_videos(Settings(cache_dir=tmp_path / "cache", keep_hours=24)))
        if recreated:
            lock.touch()
        return real_try(fd)

    monkeypatch.setattr(locks, "_try_lock", cleanup_first)
    with file_lock(lock, 1, "a test"):
        assert lock.exists()
        assert _attempt_elsewhere(lock, 0.3) == "timeout"
    assert removed == ([0] if os.name == "nt" else [1])  # Windows cannot delete an open file
    assert _attempt_elsewhere(lock, 2) == "acquired"


def test_threads_wait_for_each_other_where_the_os_lock_is_per_process(tmp_path, monkeypatch):
    """On a network drive Linux may turn flock into a lock per process, so threads don't rely on it."""
    monkeypatch.setattr(locks, "_try_lock", lambda fd: True)
    monkeypatch.setattr(locks, "_unlock", lambda fd: None)
    path = tmp_path / "work.lock"
    with file_lock(path, 1, "a test"):
        assert isinstance(_attempt(path, 0.3), LockTimeout)
    assert _attempt(path, 0) == "acquired"


def test_a_passing_error_while_waiting_does_not_count_as_a_drive_without_locks(tmp_path, monkeypatch):
    """Windows reports a network drive that dropped out for a moment with the same error (EINVAL). A lock
    that was busy before shows that the drive has locks, so the call goes on waiting for its holder."""
    answers = iter([False, NoFileLocks(errno.EINVAL, "no locks"), False, True])
    asked = []

    def answer(_fd):
        asked.append(next(answers))
        if isinstance(asked[-1], OSError):
            raise asked[-1]
        return asked[-1]

    monkeypatch.setattr(locks, "_try_lock", answer)
    monkeypatch.setattr(locks, "_unlock", lambda _fd: None)
    monkeypatch.setattr(locks, "POLL_S", 0.001)
    with file_lock(tmp_path / "work.lock", 5, "a test"):
        assert len(asked) == 4


# Written out, so that a code that goes missing in locks.py is noticed here.
NO_LOCKS = {errno.EINVAL} if os.name == "nt" else {errno.ENOLCK, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS}


@pytest.mark.parametrize("code", sorted(NO_LOCKS))
def test_a_drive_without_file_locks_does_not_count_as_busy(tmp_path, monkeypatch, capsys, code):
    """Regression: every error of the lock call counted as "busy", so on such a drive (some network drives)
    every call waited its whole time for a holder that cannot exist, and then failed."""
    def no_locks(_fd):
        raise OSError(code, "no locks")

    monkeypatch.setattr(locks, "_lock_now", no_locks)
    path = tmp_path / "work.lock"
    with file_lock(path, 1, "a test"):
        assert isinstance(_attempt(path, 0.3), LockTimeout)  # threads still wait for each other
    assert "this drive has no file locks" in capsys.readouterr().err
    with pytest.raises(LockTimeout), file_lock(path, 0, "a test", without_file_locks=False):
        pytest.fail("entered without a lock")


def test_a_video_is_downloaded_on_a_drive_without_file_locks(slow_site, clip, tmp_path, monkeypatch):
    def no_locks(_fd):
        raise OSError(min(locks._NO_LOCKS), "no locks")

    monkeypatch.setattr(locks, "_lock_now", no_locks)
    monkeypatch.setattr(dl, "VIDEO_LOCK_WAIT_S", 1)
    meta = dl.download(slow_site, Settings(cache_dir=tmp_path / "cache"))
    assert _sha256(meta.path) == _sha256(clip)


def test_used_lock_files_survive_the_cache_cleanup(tmp_path):
    """The lock file is touched on every use; the cleanup removes it only once it is unused."""
    videos = tmp_path / "cache" / "videos"
    videos.mkdir(parents=True)
    lock = videos / "Generic-reel.mp4.lock"
    lock.write_bytes(dl._proof(videos / "Generic-reel.mp4"))
    old = time.time() - 48 * 3600
    os.utime(lock, (old, old))
    with file_lock(lock, 1, "a test"):
        assert dl.cleanup_videos(Settings(cache_dir=tmp_path / "cache", keep_hours=24)) == 0
        assert lock.exists()


def test_a_failed_download_releases_the_lock(tmp_path):
    """Otherwise one failed download would block every server for up to 15 minutes."""
    path = tmp_path / "work.lock"
    with pytest.raises(RuntimeError):
        with file_lock(path, 1, "a test"):
            raise RuntimeError("the download failed")
    assert _attempt(path, 0) == "acquired"
    assert _attempt_elsewhere(path, 0.5) == "acquired"
