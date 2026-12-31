"""A file is transcribed by one reel-lens call at a time; a second call for it waits and takes the cached result.

Two calls for one file come from parallel tool calls, from the second server Claude Desktop starts, from
another app, and from the same request asked again after the app stopped waiting while the first call runs on.
"""

import subprocess
import sys
import threading
import time

import pytest
from conftest import computing, in_good_time, time_files, without_standstills

from reel_lens import locks
from reel_lens import transcribe as tr
from reel_lens.config import Settings
from reel_lens.locks import LockTimeout, file_lock


class FakeSegment:
    def __init__(self, start, end, text):
        self.start, self.end, self.text = start, end, text


class FakeInfo:
    language = "en"
    language_probability = 0.9


class SlowModel:
    """Takes a while, like Whisper on a long video, and counts how often it runs."""

    def __init__(self, seconds=0.5):
        self.seconds = seconds
        self.runs = 0
        self.lock = threading.Lock()

    def transcribe(self, *_args, **_kwargs):
        with self.lock:
            self.runs += 1
        time.sleep(self.seconds)
        return iter([FakeSegment(0.0, 1.0, "hello")]), FakeInfo()


@pytest.fixture
def model(monkeypatch):
    slow = SlowModel()
    monkeypatch.setattr(tr, "_model", lambda _settings: slow)
    monkeypatch.setattr(tr, "_checked", lambda _audio: False)  # no second pass: only the first run counts
    return slow


def _in_parallel(calls):
    results, errors = [None] * len(calls), []

    def run(index, call):
        try:
            results[index] = call()
        except Exception as exc:  # reported below
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(i, call)) for i, call in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert not errors, errors
    return results


def test_two_calls_for_one_file_transcribe_it_once(tmp_path, clip, model):
    """Regression: both calls ran Whisper on the same file at the same time, each slowing the other down."""
    settings = Settings(cache_dir=tmp_path / "cache")
    first, second = _in_parallel([lambda: tr.transcribe(clip, settings), lambda: tr.transcribe(clip, settings)])

    assert model.runs == 1
    assert first == second
    assert [s.text for s in first.segments] == ["hello"]


def test_the_waiting_call_returns_soon_after_the_first(tmp_path, clip, model, monkeypatch, machine):
    """What a slow computer needs for the sound, the model and to close a small file doesn't count: in CI on a Mac all of it
    once took longer than three runs of this model, although only one ran."""
    tr.transcribe(clip, Settings(cache_dir=tmp_path / "before"))  # loads the libraries, which takes long the first time
    model.runs, worked = 0, []

    def timed(work):
        def run(*args, **options):
            began = without_standstills(machine)
            try:
                return work(*args, **options)
            finally:
                worked.append(without_standstills(machine) - began)

        return run

    monkeypatch.setattr(tr, "load_audio", timed(tr.load_audio))
    monkeypatch.setattr(model, "transcribe", timed(model.transcribe))
    time_files(machine, monkeypatch, clock=lambda: without_standstills(machine))
    settings = Settings(cache_dir=tmp_path / "cache")
    started = without_standstills(machine)
    _in_parallel([lambda: tr.transcribe(clip, settings) for _ in range(3)])
    waited = without_standstills(machine) - started - sum(worked) - sum(seconds for _, seconds in machine.file_waits)

    assert model.runs == 1 and len(worked) == 2
    assert waited < model.seconds, "a run of its own would not take the waiting call much longer"


def test_the_sound_of_a_short_clip_is_there_at_once(clip):
    """The test above takes this time off. The quickest of five: a slow computer holds up one or the other."""
    took = []
    for _ in range(5):
        began, worked = time.perf_counter(), computing()
        assert len(tr.load_audio(clip))
        took.append((time.perf_counter() - began, computing() - worked))
    assert in_good_time(*min(took), 1.0), took


def test_different_files_do_not_wait_for_each_other(tmp_path, clip, model, monkeypatch):
    settings = Settings(cache_dir=tmp_path / "cache")
    other = tmp_path / "other.mp4"
    other.write_bytes(clip.read_bytes() + b"\0")  # another file, so another transcript
    lock = settings.cache_dir / "locks" / f"{tr.cache_path(settings, other, None).name}.lock"
    lock.parent.mkdir(parents=True)
    monkeypatch.setattr(tr, "TRANSCRIPT_LOCK_WAIT_S", 0.2)

    with file_lock(lock, 1, "a test"):  # another call is busy with the other file
        result = tr.transcribe(clip, settings)
    assert [s.text for s in result.segments] == ["hello"]


def test_a_call_that_waited_too_long_says_another_call_is_busy(tmp_path, clip, model, monkeypatch):
    settings = Settings(cache_dir=tmp_path / "cache")
    lock = settings.cache_dir / "locks" / f"{tr.cache_path(settings, clip, None).name}.lock"
    lock.parent.mkdir(parents=True)
    monkeypatch.setattr(tr, "TRANSCRIPT_LOCK_WAIT_S", 0.2)

    with file_lock(lock, 1, "a test"), pytest.raises(LockTimeout, match="busy with transcribing this file; try again in"):
        tr.transcribe(clip, settings)
    assert model.runs == 0


def test_the_lock_files_stay_out_of_the_transcripts_folder(tmp_path, clip, model):
    settings = Settings(cache_dir=tmp_path / "cache")
    tr.transcribe(clip, settings)
    assert [p.name for p in (settings.cache_dir / "transcripts").iterdir()] == [
        tr.cache_path(settings, clip, None).name
    ]


def test_a_cache_folder_that_cannot_be_written_still_gives_a_transcript(tmp_path, clip, model, monkeypatch):
    settings = Settings(cache_dir=tmp_path / "cache")
    original = type(tmp_path).touch

    def refuse(self, *args, **kwargs):
        if self.suffix == ".lock":
            raise PermissionError(13, "Permission denied", str(self))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(type(tmp_path), "touch", refuse)
    result = tr.transcribe(clip, settings)
    assert [s.text for s in result.segments] == ["hello"]
    assert model.runs == 1


def test_a_cached_transcript_needs_no_lock(tmp_path, clip, model, monkeypatch):
    settings = Settings(cache_dir=tmp_path / "cache")
    tr.transcribe(clip, settings)

    def no_lock(*_args, **_kwargs):
        raise AssertionError("a cached transcript is read without waiting for anyone")

    monkeypatch.setattr(tr, "file_lock", no_lock)
    assert [s.text for s in tr.transcribe(clip, settings).segments] == ["hello"]
    assert model.runs == 1


def test_a_drive_without_file_locks_still_gives_a_transcript(tmp_path, clip, model, monkeypatch, machine):
    """Regression: every error of the lock call counted as "busy", so on such a drive each call waited the
    whole time for a holder that cannot exist, and no transcript was ever made."""
    def no_locks(_fd):
        raise OSError(min(locks._NO_LOCKS), "No locks available")

    monkeypatch.setattr(locks, "_lock_now", no_locks)
    monkeypatch.setattr(tr, "TRANSCRIPT_LOCK_WAIT_S", 25)
    settings = Settings(cache_dir=tmp_path / "cache")
    calls = [lambda: tr.transcribe(clip, settings).segments[0].text] * 2
    began, worked = without_standstills(machine), computing()
    assert _in_parallel(calls) == ["hello", "hello"]
    assert model.runs == 1  # threads of one server still wait for each other
    time.sleep(0.05)  # the heartbeat's turn, should the computer have stood still at the very end
    assert in_good_time(without_standstills(machine) - began, computing() - worked, 5), "nobody has to be waited for"


def test_a_lock_file_that_cannot_be_opened_still_gives_a_transcript(tmp_path, clip, model):
    settings = Settings(cache_dir=tmp_path / "cache")
    lock = settings.cache_dir / "locks" / f"{tr.cache_path(settings, clip, None).name}.lock"
    lock.mkdir(parents=True)  # a folder in its place cannot be opened for writing
    assert [s.text for s in tr.transcribe(clip, settings).segments] == ["hello"]


SERVER = """
import sys, time
from pathlib import Path
from reel_lens import transcribe as tr
from reel_lens.config import Settings

class Segment:
    start, end, text = 0.0, 1.0, "hello"

class Info:
    language, language_probability = "en", 0.9

class Model:
    def transcribe(self, *_args, **_kwargs):
        print("run", flush=True)
        time.sleep(3)
        return iter([Segment()]), Info()

tr._model = lambda _settings: Model()
tr._checked = lambda _audio: False
print([s.text for s in tr.transcribe(Path(sys.argv[1]), Settings(cache_dir=Path(sys.argv[2]))).segments])
"""


def test_two_servers_transcribe_one_file_once(tmp_path, clip):
    """Claude Desktop starts every server twice."""
    command = [sys.executable, "-c", SERVER, str(clip), str(tmp_path / "cache")]
    servers = [subprocess.Popen(command, stdout=subprocess.PIPE, text=True) for _ in range(2)]
    out = [server.communicate(timeout=120)[0] for server in servers]
    assert [server.returncode for server in servers] == [0, 0]
    assert sorted("".join(out).split("\n")) == ["", "['hello']", "['hello']", "run"]
