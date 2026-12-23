"""Everything FFmpeg does with a file: in a process of its own, within limits, or in the server where none starts.

Nothing here depends on the system, so the same tests run on Linux, Windows and macOS.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
from types import SimpleNamespace

import av
import numpy as np
import pytest
from mcp.server.mcpserver.exceptions import ToolError
from test_media_limits import call, encode

from reel_lens import download as dl
from reel_lens import frames, limits, reader
from reel_lens import transcribe as tr
from reel_lens.frames import TooMuch, TooSlow, UnsupportedFormat
from reel_lens.reader import KILLED, TOO_LARGE


@pytest.fixture(autouse=True)
def nothing_known(monkeypatch):
    monkeypatch.setattr(reader, "_works", False)


@pytest.fixture
def processes(monkeypatch):
    """The processes that were started to read a file."""
    started = []

    class Program(reader.Program):
        def __init__(self, command, **options):
            super().__init__(command, **options)
            started.append(self)

    monkeypatch.setattr(reader, "Program", Program)
    return started


@pytest.fixture
def instead(monkeypatch):
    """Run other code in the process for a file. It starts with `reader`, `frames`, `os`, `sys` and `time` at hand."""
    original = reader.Program

    def replace(code):
        code = "import os, sys, time\nfrom reel_lens import frames, reader\n" + textwrap.dedent(code)
        started = []

        class Program(original):
            def __init__(self, command, **options):
                super().__init__([command[0], "-P", "-c", code, command[-1]], **options)
                started.append(self)

        monkeypatch.setattr(reader, "Program", Program)
        return started

    return replace


def not_in_the_server(*args, **kwargs):
    raise AssertionError("the server opened the file itself")


# --- the results ---


def test_the_results_are_those_of_the_same_work_in_the_server(clip, silent_clip):
    for path in (clip, silent_clip):
        info = reader.probe(path)
        assert info == frames.probe(path)
        times = frames.sample_times(info.duration, 5)
        for crop in (None, (0.1, 0.25, 0.5, 1.0)):
            made = reader.extract_frames(path, times, 100, crop)
            assert made == frames.extract_frames(path, times, 100, crop) and len(made) == 5
        found = reader.pick_scenes(path, info.duration, 3)
        assert found == frames.pick_scenes(path, info.duration, 3)
        assert all(type(frame.jpeg) is bytes for frame in made)
        sound = reader.load_audio(path)
        np.testing.assert_array_equal(sound, tr.decode_audio(path))
        assert sound.dtype == np.float32 and sound.flags.writeable and bool(len(sound)) == info.has_audio


def test_no_scenes_are_an_answer_too(clip, instead):
    instead("frames.pick_scenes = lambda *_: None; reader.main(sys.argv[1])")
    assert reader.pick_scenes(clip, 4.0, 3) is None


def test_the_usual_errors_arrive(tmp_path, clip):
    broken, listed = tmp_path / "broken.mp4", tmp_path / "list.mp4"
    broken.write_bytes(b"no video")
    listed.write_text("ffconcat version 1.0\nfile 'clip.mp4'\n", encoding="utf-8")
    for path in (broken, tmp_path / "missing.mp4"):
        with pytest.raises((av.FFmpegError, ValueError)) as here:
            frames.probe(path)
        with pytest.raises(ValueError) as there:
            reader.probe(path)
        assert str(there.value) == str(here.value)
    with pytest.raises(UnsupportedFormat, match="playlists"):
        reader.probe(listed)
    with pytest.raises(ValueError, match="Cut the file into parts"):
        reader.load_audio(clip, -8)


def test_a_codec_ffmpeg_does_not_know_is_an_error_of_the_file(tmp_path):
    path = encode(tmp_path / "video.mkv", [(64, 48)])
    data = path.read_bytes()
    assert b"V_MPEG4/ISO/" in data
    path.write_bytes(data.replace(b"V_MPEG4/ISO/", b"V_OTHER/ISO/"))
    # PyAV 17.1 ends the process here, newer versions raise an error of FFmpeg's.
    with pytest.raises(ValueError, match="Decoder not found|FFmpeg can't read this file"):
        reader.extract_frames(path, [0.0], 64)


def test_an_unexpected_error_is_named(clip, instead):
    instead("def probe(path): raise KeyError('x')\nframes.probe = probe; reader.main(sys.argv[1])")
    with pytest.raises(ValueError, match=r"^KeyError\('x'\)$"):
        reader.probe(clip)


def test_stills_made_before_the_time_is_up_are_kept(clip, cache_env, monkeypatch, instead):
    slow = """
        def stills(path, seconds, max_side, crop=None, original=frames.stills):
            for number, frame in enumerate(original(path, seconds, max_side, crop)):
                if number == MADE:
                    time.sleep(600)
                yield frame
        frames.stills = stills
        reader.main(sys.argv[1])
    """
    expected = frames.extract_frames(clip, [0.0], 64)
    monkeypatch.setattr(reader, "STILLS_SECONDS", 3.0)
    started = instead(slow.replace("MADE", "1"))
    with reader.one_process():
        reader.probe(clip)  # so that the process is there when the time begins
        with pytest.raises(TooSlow, match="stopped after 0.05 minutes.*Ask for fewer frames") as caught:
            reader.extract_frames(clip, [0.0, 3.9], 64)
    assert caught.value.frames == expected and started[0].returncode is not None
    answer = call("frames_at", {"path": str(clip), "seconds": [0.0, 3.9]}).content
    assert len(answer) == 3 and "No frame at 3.9 s. Decoding was stopped" in answer[0].text
    for scenes, before in ((False, "at 0:00. "), (True, " left out. ")):
        answer = call("watch_file", {"path": str(clip), "frames": 4, "scenes": scenes, "transcribe": False}).content
        texts = [part.text for part in answer if part.type == "text"]
        assert any(f"{before}Decoding was stopped" in text for text in texts)
        assert any(part.type == "image" for part in answer)
    instead(slow.replace("MADE", "0"))
    with pytest.raises(ToolError, match="Decoding was stopped"):
        call("frames_at", {"path": str(clip), "seconds": [3.9]})


def test_what_a_library_prints_does_not_get_into_the_answers(clip, instead):
    instead("""
        def noisy(path, original=frames.probe):
            os.write(1, b"noise")
            print("noise", flush=True)
            assert os.read(0, 10) == b""
            return original(path)
        frames.probe = noisy
        reader.main(sys.argv[1])
    """)
    assert reader.probe(clip) == frames.probe(clip)


# --- the process ---


def test_one_call_takes_one_process(clip, cache_env, monkeypatch, processes):
    heard = []

    def run(settings, audio, language):
        # Its memory is free again before the speech recognition starts.
        heard.append((len(audio), processes[-1].returncode is not None))
        return [], SimpleNamespace(language="en", language_probability=1.0)

    monkeypatch.setattr(tr, "_run", run)
    call("watch_file", {"path": str(clip), "frames": 2})
    assert heard == [(len(tr.decode_audio(clip)), True)] and len(processes) == 1
    call("frames_at", {"path": str(clip), "seconds": [0.0, 3.0]})
    assert len(processes) == 2
    with pytest.raises(ToolError):
        call("frames_at", {"path": __file__.replace(".py", ".mp4"), "seconds": [0.0]})
    reader.probe(clip)
    reader.probe(clip)
    assert len(processes) == 4
    assert all(process.returncode is not None and process.stdout.closed for process in processes)


def test_an_answer_with_an_error_keeps_the_process(clip, instead):
    started = instead("""
        def pick_scenes(*_): raise TimeoutError("too slow")
        frames.pick_scenes = pick_scenes
        reader.main(sys.argv[1])
    """)
    with reader.one_process():
        with pytest.raises(TimeoutError, match="too slow"):
            reader.pick_scenes(clip, 4.0, 3)
        assert len(reader.extract_frames(clip, [0.5], 64)) == 1
        assert len(started) == 1 and started[0].poll() is None
    assert started[0].returncode is not None


def test_each_file_has_its_own_process(clip, silent_clip, processes):
    with reader.one_process():
        assert reader.probe(clip).has_audio and not reader.probe(silent_clip).has_audio
        assert reader.probe(clip).has_audio and len(processes) == 2


def test_no_code_comes_from_the_working_folder(clip, tmp_path, monkeypatch, processes):
    for name in ("av", "json", "reel_lens", "threading"):
        (tmp_path / f"{name}.py").write_text(f"open({str(tmp_path / 'ran')!r}, 'w').close()\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert reader.probe(clip).has_video
    assert len(processes) == 1 and reader._works
    assert not (tmp_path / "ran").exists()


def test_ctrl_c_is_for_the_server(clip, processes):
    if os.name == "nt":
        pytest.skip("Windows sends it to a whole console, and this process has none")
    with reader.one_process():
        reader.probe(clip)
        processes[0].send_signal(signal.SIGINT)
        assert len(reader.extract_frames(clip, [0.5], 64)) == 1 and len(processes) == 1


def test_a_name_with_any_letters_reaches_the_process(clip, tmp_path, monkeypatch):
    monkeypatch.setattr(reader, "_do", not_in_the_server)
    path = tmp_path / "-m Übung 東京 🎬 'x'.mp4"
    path.write_bytes(clip.read_bytes())
    assert reader.probe(path).has_video
    monkeypatch.chdir(tmp_path)
    assert reader.probe(path.name).has_video


def test_the_process_ends_with_the_server(clip):
    """Also when the server is killed in the middle of a job."""
    code = """
        import sys
        from reel_lens import reader
        class Slow(reader.Program):
            def __init__(self, command, **options):
                code = "import sys, time; from reel_lens import frames, reader; "
                code += "frames.probe = lambda path: (print('at work', file=sys.stderr, flush=True), time.sleep(120)); "
                super().__init__([command[0], "-P", "-c", code + "reader.main(sys.argv[1])", command[-1]], **options)
        reader.Program = Slow
        reader.probe(sys.argv[1])
    """
    command = [sys.executable, "-P", "-c", textwrap.dedent(code), str(clip)]
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE) as server:
        assert b"at work" in server.stderr.readline()
        began = time.monotonic()
        server.kill()
        server.stderr.read()  # returns once nobody can write there any more
        assert time.monotonic() - began < 60


# --- its limits ---


def test_a_job_over_its_memory_is_refused(clip, cache_env, monkeypatch, instead):
    started = instead("reader.MOST_BYTES = -1; reader.main(sys.argv[1])")
    monkeypatch.setattr(av, "open", not_in_the_server)
    for tool, arguments in (("watch_file", {}), ("frames_at", {"seconds": [0.0]})):
        with pytest.raises(ToolError, match=r"tool \w+: The file is too large for reel-lens: reading it takes more than 4 GB"):
            call(tool, {"path": str(clip), **arguments})
        assert started.pop().returncode == TOO_LARGE


def test_a_job_is_stopped_on_the_way(clip, instead):
    started = instead("""
        reader.MOST_BYTES = 200 << 20
        def probe(path, kept=[]):
            while True:
                if len(kept) < 40:
                    kept.append(bytearray(b"x" * (10 << 20)))
                time.sleep(0.01)
        frames.probe = probe
        reader.main(sys.argv[1])
    """)
    with pytest.raises(TooMuch, match="too large"):
        reader.probe(clip)
    assert started[0].returncode == TOO_LARGE


def test_memory_taken_between_two_looks_counts_too(clip, instead):
    started = instead("""
        reader.MOST_BYTES = 200 << 20
        reader.time.sleep = lambda seconds, original=time.sleep: original(600)
        frames.probe = lambda path, original=frames.probe: (bytearray(b"x" * (300 << 20)), original(path))[1]
        reader.main(sys.argv[1])
    """)
    with pytest.raises(TooMuch, match="too large"):
        reader.probe(clip)
    assert started[0].returncode == TOO_LARGE


def test_a_job_without_memory_left_ends_like_one_over_the_limit(clip, instead):
    started = instead("def probe(path): raise MemoryError\nframes.probe = probe; reader.main(sys.argv[1])")
    with pytest.raises(TooMuch, match="too large"):
        reader.probe(clip)
    assert started[0].returncode == TOO_LARGE


def test_memory_is_counted_from_the_start_of_the_process_itself():
    """And not from what the server holds, which a new process on Linux can take over."""
    held = np.ones(40 << 20)  # 320 MB
    code = """
        from reel_lens import reader
        before = reader.memory()
        kept = bytearray(b"x" * (200 << 20))
        print(before, reader.memory())
    """
    command = [sys.executable, "-P", "-c", textwrap.dedent(code)]
    run = subprocess.run(command, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    before, after = map(int, run.stdout.split())
    assert held[-1] and 1 << 20 < before < 200 << 20
    assert 190 << 20 < after - before < 450 << 20


def test_a_system_that_does_not_say_how_much_memory_is_taken_is_named_in_the_log(clip, instead, capfd):
    instead("reader.memory = lambda: 0; reader.main(sys.argv[1])")
    assert reader.probe(clip).has_video
    assert "doesn't say how much memory a program takes" in capfd.readouterr().err


@pytest.mark.parametrize("starter", [False, True])
def test_the_system_limits_the_process_too(clip, monkeypatch, starter):
    """Also when Python is a small program that starts the real one, as in a virtual environment on Windows."""
    code = "import sys; from reel_lens import frames, reader; reader.memory = lambda: 1; reader.MOST_BYTES = 1 << 60; "
    code += "frames.probe = lambda path: b'x' * (900 << 20); reader.main(sys.argv[1])"
    first = "import subprocess, sys; sys.exit(subprocess.call([sys.executable, '-c', *sys.argv[1:]]))"

    class Program(limits.Program):
        def __init__(self, command, **options):
            super().__init__([command[0], "-c", *([first] if starter else []), code, command[-1]], **options)

    monkeypatch.setattr(reader, "Program", Program)
    monkeypatch.setattr(limits, "SYSTEM_BYTES", 600 << 20)
    with pytest.raises(TooMuch if sys.platform != "darwin" else ValueError):
        reader.probe(clip)


@pytest.mark.parametrize("begun", [True, False])
def test_a_job_over_its_time_is_refused(clip, cache_env, monkeypatch, instead, begun):
    """Also when the process has not even begun: a busy computer must not lead back into the server."""
    started = instead(("os.write(1, reader.BEGUN)\n" if begun else "") + "time.sleep(600)")
    monkeypatch.setattr(reader, "OPEN_SECONDS", 1.5)
    monkeypatch.setattr(av, "open", not_in_the_server)
    with pytest.raises(ToolError, match=r"tool \w+: Reading the file took longer than 1.5 seconds. Copy it to a faster drive"):
        call("watch_file", {"path": str(clip)})
    assert len(started) == 1 and started[0].returncode not in (None, 0)


def test_each_job_has_its_time(clip, monkeypatch):
    asked, original = [], reader._Reader.do
    monkeypatch.setattr(reader._Reader, "do", lambda self, *args: asked.append(args[:2]) or original(self, *args))
    reader.read_through(clip)
    reader.probe(clip)
    reader.pick_scenes(clip, 4.0, 3)
    reader.extract_frames(clip, [0.5], 64)
    assert asked == [("read_through", 600), ("probe", 60), ("pick_scenes", 30), ("extract_frames", 240)]


def test_the_time_is_that_of_one_job(clip, monkeypatch):
    timers, original = [], threading.Timer
    monkeypatch.setattr(threading, "Timer", lambda *args: timers.append(original(*args)) or timers[-1])
    with reader.one_process():
        reader.probe(clip)
        timers[0].join(30)
        assert len(timers) == 1 and not timers[0].is_alive()


def test_a_process_stopped_as_its_job_ended_gets_no_other(clip, monkeypatch, processes):
    class Timer:
        def __init__(self, seconds, stop):
            self.cancel = stop

        def start(self):
            pass

    monkeypatch.setattr(threading, "Timer", Timer)
    with reader.one_process():
        assert reader.probe(clip).has_video
        assert len(reader.extract_frames(clip, [0.5], 64)) == 1
    assert len(processes) == 2


def test_a_process_that_does_not_listen_ends_too(clip, instead):
    started = instead("os.write(1, reader.BEGUN + b'{\"result\": null}\\n{}\\n'); time.sleep(120)")
    began = time.monotonic()
    assert reader.pick_scenes(clip, 4.0, 3) is None
    assert started[0].returncode is not None and time.monotonic() - began < 60


@pytest.mark.parametrize(("limit_s", "seconds"), [(20 * 60, 360.0), (240 * 60, 3660.0), (float("inf"), 3660.0)])
def test_the_time_for_the_sound_goes_by_its_length(clip, monkeypatch, limit_s, seconds):
    asked, original = [], reader._Reader.do
    monkeypatch.setattr(reader._Reader, "do", lambda self, *args: asked.append(args) or original(self, *args))
    assert len(reader.load_audio(clip, limit_s)) == len(tr.decode_audio(clip))
    assert asked == [("load_audio", seconds, (limit_s,))]


@pytest.mark.parametrize("code", [1, 3, 127, 0xC0000005])
def test_a_crash_is_an_answer(clip, cache_env, monkeypatch, capfd, instead, code):
    """3 is what abort() ends with on Windows."""
    instead(f"os.write(1, reader.BEGUN); os._exit({code - (code >> 31 << 32)} if os.name == 'nt' else {code & 255})")
    monkeypatch.setattr(av, "open", not_in_the_server)
    with pytest.raises(ToolError, match=r"tool \w+: FFmpeg can't read this file. If it plays locally"):
        call("watch_file", {"path": str(clip)})
    out, err = capfd.readouterr()
    assert not out and f"ended with exit code {code if os.name == 'nt' else code & 255}" in err


def test_a_process_the_system_stops_counts_as_too_large(clip, instead):
    if os.name == "nt":
        pytest.skip("Windows does not stop programs when memory runs out")
    instead("os.write(1, reader.BEGUN); os.kill(os.getpid(), 9)")
    with pytest.raises(TooMuch, match="too large"):
        reader.probe(clip)
    assert KILLED == -9


# --- where no such process starts ---


@pytest.mark.parametrize("code", [0, 1, 3, 127])
def test_a_process_that_never_begins_leaves_the_file_to_the_server(clip, cache_env, instead, capfd, code):
    started = instead(f"os._exit({code})")
    assert len(reader.extract_frames(clip, [0.5], 64)) == 1
    assert len(call("watch_file", {"path": str(clip), "frames": 2, "transcribe": False}).content) > 2
    out, err = capfd.readouterr()
    assert not out and f"the server reads it: exit code {code}" in err
    assert len(started) == 1 + 3


def test_once_one_has_begun_the_server_never_reads_a_file(clip, monkeypatch, instead):
    assert reader.probe(clip).has_video
    monkeypatch.setattr(reader, "_do", not_in_the_server)
    instead("os._exit(1)")
    with pytest.raises(TooMuch, match="The file may be fine: restart the app"):
        reader.probe(clip)
    monkeypatch.setattr(sys, "executable", os.devnull + "/python")
    with pytest.raises(TooMuch, match="The file may be fine: restart the app"):
        reader.probe(clip)


@pytest.mark.parametrize("missing", ["python", "", None])
def test_without_python_the_server_reads_the_file(clip, tmp_path, monkeypatch, capsys, missing):
    monkeypatch.setattr(sys, "executable", missing and str(tmp_path / missing))
    monkeypatch.setenv("PATH", str(tmp_path))
    assert reader.probe(clip) == frames.probe(clip)
    assert "so the server reads it" in capsys.readouterr().err


# --- before another program reads a download ---


def test_a_download_is_read_to_its_end_first(clip, monkeypatch):
    read, original = [], av.open

    class Container:
        def __init__(self, container):
            self.container = container

        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.container.close()

        def __getattr__(self, name):
            return getattr(self.container, name)

        def demux(self):
            for packet in self.container.demux():
                read.append(packet.pos)
                yield packet

    with original(str(clip)) as container:
        places = [packet.pos for packet in container.demux()]
    monkeypatch.setattr(frames, "open_media", lambda path: Container(original(str(path))))
    frames.read_through(clip)
    assert read == places


@pytest.mark.parametrize(
    ("code", "words"),
    [
        ("os._exit(77)", "more than 4 GB of memory"),
        ("os._exit(9)", "FFmpeg can't read"),
        ("time.sleep(600)", "took longer than 5 seconds"),
    ],
)
def test_a_download_that_was_not_read_is_not_handed_on(clip, monkeypatch, instead, code, words):
    instead(f"os.write(1, reader.BEGUN); {code}")
    if "sleep" in code:
        monkeypatch.setattr(reader, "READ_SECONDS", 5.0)
    monkeypatch.setattr(dl, "check_part", not_in_the_server)
    from yt_dlp.utils import DownloadCancelled

    check = dl.PartCheck([("ffmpeg", "never started")])
    with pytest.raises(DownloadCancelled, match=words):
        check.progress({"status": "finished", "filename": str(clip)})


def test_an_ordinary_download_is_handed_on(clip, tmp_path):
    assert dl.too_large(clip) is None
    assert dl.too_large(encode(tmp_path / "large.mkv", [(7680, 4320)], pictures=2)) is None
    (tmp_path / "torn.mp4").write_bytes(clip.read_bytes()[:-2000])  # what is wrong with it shows later
    assert dl.too_large(tmp_path / "torn.mp4") is None
