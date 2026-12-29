"""How long Whisper's computing threads wait for each other, on a free and on a busy computer."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from reel_lens import transcribe as tr
from reel_lens import waiting
from reel_lens.config import Settings

LINUX = pytest.mark.skipif(sys.platform != "linux", reason="only Linux builds of CTranslate2 wait with GNU OpenMP")


@pytest.fixture
def linux(monkeypatch, tmp_path):
    """A Linux computer of four cores that can switch, whatever this one is, with nothing set."""
    environment: dict[str, str] = {}
    monkeypatch.setattr(waiting, "os", SimpleNamespace(environ=environment, cpu_count=lambda: 4))
    monkeypatch.setattr(waiting, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(waiting, "_library", lambda: tmp_path / "libgomp.so")
    monkeypatch.setattr(waiting, "PRESSURE", tmp_path / "cpu")
    waiting.PRESSURE.write_text("some avg10=0.00 avg60=1.00 avg300=1.66 total=9885207\nfull avg10=0.00 total=5\n")
    return environment


def test_the_threads_wait_long_where_that_can_be_switched_off(linux):
    assert waiting._waited() == pytest.approx(9.885207)
    waiting.prepare()
    assert linux == {"OMP_WAIT_POLICY": "ACTIVE", "GOMP_SPINCOUNT": "20000"}


@pytest.mark.parametrize("lacks", ["the file", "its content", "few cores", "the library"])
def test_the_threads_wait_briefly_where_it_cannot(linux, monkeypatch, lacks):
    """Old kernels and some containers don't say how busy the computer is, and nobody would switch it off next to others."""
    if lacks == "the file":
        waiting.PRESSURE.unlink()
    elif lacks == "its content":
        waiting.PRESSURE.write_text("")
    elif lacks == "few cores":
        waiting.os.cpu_count = lambda: 17
    else:
        monkeypatch.setattr(waiting, "_library", lambda: None)
    waiting.prepare()
    assert linux == {"OMP_WAIT_POLICY": "ACTIVE", "GOMP_SPINCOUNT": "1000"}


@pytest.mark.parametrize("given", [{"OMP_WAIT_POLICY": "PASSIVE"}, {"GOMP_SPINCOUNT": "7"}])
def test_what_the_user_set_stays(linux, given):
    linux.update(given)
    waiting.prepare()
    assert linux == given


def test_other_systems_are_left_alone(linux):
    waiting.sys.platform = "win32"
    waiting.prepare()
    assert linux == {}


@LINUX
def test_the_threads_that_switch_it_come_and_go():
    """The library waits briefly for as long as it has more threads than there are cores."""
    code = """
import os
from reel_lens import waiting
waiting.prepare()
count = lambda: len(os.listdir("/proc/self/task"))
def settled(least, most):
    import time
    for _ in range(200):
        if least <= count() <= most:
            return True
        time.sleep(0.01)
before = count()
for _ in range(3):
    with waiting._short():
        assert settled(before + os.cpu_count() + 1, before + os.cpu_count() + 1), (before, count())
    assert settled(before, before), (before, count())
print("good")
"""
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "good", done.stderr


class Computer:
    """One where threads wait for a core during a given share of each moment between two looks. None: it doesn't say."""

    def __init__(self, monkeypatch, shares):
        self.shares, self.now, self.waited, self.is_short, self.seen = iter(shares), 50.0, 7.0, False, []
        monkeypatch.setattr(waiting, "time", SimpleNamespace(monotonic=lambda: self.now))
        monkeypatch.setattr(waiting, "_waited", lambda: self.waited)
        monkeypatch.setattr(waiting, "_short", self._short)

    @contextmanager
    def _short(self):
        self.is_short = True
        yield
        self.is_short = False

    # What _switch asks of the event that ends it
    def is_set(self):
        return False

    def wait(self, seconds):
        share = next(self.shares, "end")
        if share == "end":
            return True
        self.seen.append("short" if self.is_short else "long")
        self.now += seconds
        self.waited = None if share is None else (self.waited or 0) + share * seconds
        return False


@pytest.mark.parametrize(
    "shares,seen",
    [
        ([0.01] * 6, "short short short long long long"),
        ([0.01, 0.01, 0.2, 0.01, 0.01, 0.01, 0.01], "short short short short short short long"),
        ([0.2, 0.01, 0.01, 0.01, 0.01], "short short short short long"),
        ([0.01, 0.01, 0.01, 0.05, 0.15, 0.01, 0.01, 0.01, 0.01], "short short short long long short short short long"),
        ([0.25] * 5, "short short short short short"),
        ([None] * 5, "short short short short short"),
        ([0.01, 0.01, 0.01, 0.01, None, 0.01], "short short short long long short"),
    ],
    ids=["free", "free after a moment", "busy at first", "busy for a moment", "busy", "says nothing", "stops to say it"],
)
def test_the_threads_wait_briefly_while_others_need_the_cores(monkeypatch, shares, seen):
    computer = Computer(monkeypatch, shares)
    waiting._switch(computer)
    assert computer.seen == seen.split() and not computer.is_short


@pytest.fixture
def watched(monkeypatch):
    """The watches that run: each is there until the last transcription has ended."""
    monkeypatch.setattr(waiting, "os", SimpleNamespace(environ={"OMP_WAIT_POLICY": "ACTIVE", "GOMP_SPINCOUNT": "20000"}))
    running, began = [], threading.Semaphore(0)

    def switch(done):
        running.append(done)
        began.release()
        assert done.wait(20)
        running.remove(done)
        began.release()

    monkeypatch.setattr(waiting, "_switch", switch)
    return SimpleNamespace(running=running, changed=lambda: began.acquire(timeout=20))


def test_several_transcriptions_share_a_watch(watched):
    with waiting.as_the_computer_allows():
        assert watched.changed() and len(watched.running) == 1
        with waiting.as_the_computer_allows():
            assert len(watched.running) == 1
        assert not watched.running[0].is_set(), "one still goes on"
    assert watched.changed() and not watched.running
    with pytest.raises(ValueError), waiting.as_the_computer_allows():
        assert watched.changed() and len(watched.running) == 1
        raise ValueError("no sound")
    assert watched.changed() and not watched.running


@pytest.mark.parametrize("given", [{}, {"OMP_WAIT_POLICY": "ACTIVE", "GOMP_SPINCOUNT": "1000"}, {"GOMP_SPINCOUNT": "20000"}])
def test_nobody_watches_where_nothing_can_be_switched(watched, given):
    waiting.os.environ = given
    with waiting.as_the_computer_allows():
        assert waiting._transcriptions == 0 and not watched.running


def test_a_watch_that_fails_costs_no_transcript(monkeypatch, capsys):
    ended = threading.Event()

    def fail():
        ended.set()
        raise OSError("no such library")

    monkeypatch.setattr(waiting, "os", SimpleNamespace(environ={"OMP_WAIT_POLICY": "ACTIVE", "GOMP_SPINCOUNT": "20000"}))
    monkeypatch.setattr(waiting, "_short", fail)
    before = set(threading.enumerate())
    with waiting.as_the_computer_allows():
        assert ended.wait(20)
        for thread in set(threading.enumerate()) - before:
            thread.join(20)
    captured = capsys.readouterr()
    assert "no such library" in captured.err and captured.out == ""


def test_a_transcription_is_watched(monkeypatch, tmp_path):
    open_now = []

    @contextmanager
    def watch():
        open_now.append(True)
        yield
        open_now.clear()

    def transcribe(*_):
        assert open_now
        return tr.Transcript("en", 1.0, "tiny", [])

    (tmp_path / "a.wav").write_bytes(b"")
    monkeypatch.setattr(waiting, "as_the_computer_allows", watch)
    monkeypatch.setattr(tr, "_transcribe", transcribe)
    assert tr.transcribe(tmp_path / "a.wav", Settings(cache_dir=tmp_path / "cache")).language == "en"
    assert not open_now


def test_the_library_is_found_without_loading_it():
    code = "import sys; from reel_lens import waiting; print(waiting._library()); assert 'ctranslate2' not in sys.modules"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert ("libgomp" in done.stdout) is (sys.platform == "linux")
