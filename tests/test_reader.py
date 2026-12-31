"""Everything FFmpeg does with a file: in a process of its own, within limits, or in the server where none starts.

Nothing here depends on the system, so the same tests run on Linux, Windows and macOS.
"""

from __future__ import annotations

import errno
import io
import json
import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
from base64 import b64encode
from dataclasses import replace
from types import SimpleNamespace

import av
import numpy as np
import pytest
from conftest import sound_of
from mcp.server.mcpserver.exceptions import ToolError
from test_media_limits import call, encode

from reel_lens import download as dl
from reel_lens import cut_short, frames, helper, limits, reader, sheets, streams
from reel_lens import server as srv
from reel_lens import transcribe as tr
from reel_lens.frames import TooMuch, TooSlow, UnsupportedFormat
from reel_lens.gaps import find_gap
from reel_lens.helper import KILLED, NO_MEMORY
from reel_lens.long_audio import Limit


@pytest.fixture(autouse=True)
def nothing_known(monkeypatch):
    monkeypatch.setattr(helper, "_begun", set())
    monkeypatch.setattr(limits, "_told", set())
    monkeypatch.setattr(reader, "_one_decoder", set())
    monkeypatch.setattr(streams, "room_for", lambda size: True)


@pytest.fixture
def processes(monkeypatch):
    """The processes that were started to read a file."""
    started = []

    class Program(limits.Program):
        def __init__(self, command, **options):
            super().__init__(command, **options)
            started.append(self)

    monkeypatch.setattr(limits, "Program", Program)
    return started


@pytest.fixture
def instead(monkeypatch):
    """Run other code in the process for a file. It starts with `reader`, `frames`, `sheets`, `helper`, `limits`, `os`,
    `sys` and `time` at hand."""
    original = limits.Program

    def replace(code):
        head = "import json, os, sys, time\nfrom reel_lens import frames, helper, limits, reader, sheets\n"
        code = f"{head}{BEGUN}\n{textwrap.dedent(code)}"
        started = []

        class Program(original):
            def __init__(self, command, **options):
                super().__init__([command[0], "-P", "-c", code, *command[4:]], **options)
                started.append(self)

        monkeypatch.setattr(limits, "Program", Program)
        return started

    return replace


# What a process says first, see helper.serve(). macOS wants to find that number in the list of the process's own group.
BEGUN = 'BEGUN = json.dumps({"process": os.getpid(), "looks": helper._held() > 0}).encode() + b"\\n"'
TOO_MUCH = (NO_MEMORY, KILLED)  # the exit codes; on Linux and macOS the process ends with its whole group


def not_in_the_server(*args, **kwargs):
    raise AssertionError("the server opened the file itself")


# --- the results ---


def test_the_results_are_those_of_the_same_work_in_the_server(clip, silent_clip, computers_time):
    for path in (clip, silent_clip):
        info = reader.probe(path)
        assert info == frames.probe(path)
        times = frames.sample_times(info.duration, 5)
        for crop in (None, (0.1, 0.25, 0.5, 1.0)):
            made = reader.extract_frames(path, times, 100, crop)
            assert made == frames.extract_frames(path, times, 100, crop) and len(made) == 5
        # With time enough: a computer can be so slow that one of the two sees only a part (in CI on a Mac once).
        found = reader.pick_scenes(path, info.duration, 3, 20.0)
        assert found == frames.pick_scenes(path, info.duration, 3, 20.0) and found.coarse is None
        for stated in (info.duration, 60.0):  # the second as if the file had been cut short
            ends = cut_short.data_ends(path, stated)
            assert reader.data_ends(path, stated) == ends and (ends is None) == (stated < 60)
        for total in (4, 10):
            assert reader.find_gap(path, "picture", [1, 3, total], total, None) == find_gap(path, "picture", [1, 3, total], total, None)
        assert all(type(frame.jpeg) is bytes for frame in made)
        sound = reader.load_audio(path)
        np.testing.assert_array_equal(sound, sound_of(path))
        assert sound.dtype == np.float32 and sound.flags.writeable and bool(len(sound)) == info.has_audio


def test_the_search_for_scenes_is_told_what_else_the_computer_does(clip, instead):
    instead("""
        frames.pick_scenes = lambda path, duration, count, slowed: frames.SceneSelection([duration, slowed], count)
        reader.main()
    """)
    assert reader.pick_scenes(clip, 4.0, 3, 1.75) == frames.SceneSelection([4.0, 1.75], 3)
    assert reader.pick_scenes(clip, 4.0, 3) == frames.SceneSelection([4.0, 1.0], 3)


def test_sheets_may_take_longer_where_the_computer_does_something_else(clip, monkeypatch):
    """Their looks, the search for short moments and its pictures take up to 24.5 of the 30 seconds then."""
    asked = []

    def ask(_path, _what, seconds, *arguments):
        asked.append((seconds, arguments[-2:]))
        yield {"gap": 1.0, "hole": None, "complete": True, "once": []}, b""

    monkeypatch.setattr(reader, "_ask", ask)
    reader.overview(clip, 0, 4, 1, 1024)
    reader.overview(clip, 0, 4, 1, 1024, short=True, slowed=1.75)
    assert asked == [(reader.SHEETS_SECONDS, (False, 1.0)), (reader.SHEETS_SECONDS * 1.75, (True, 1.75))]


def test_no_scenes_are_an_answer_too(clip, instead):
    instead("frames.pick_scenes = lambda *_: None; reader.main()")
    assert reader.pick_scenes(clip, 4.0, 3) is None


def test_the_usual_errors_arrive(tmp_path):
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
    with pytest.raises(ValueError, match=r"broken\.mp4"):
        reader.load_audio(broken)


def test_a_codec_ffmpeg_does_not_know_is_an_error_of_the_file(tmp_path):
    path = encode(tmp_path / "video.mkv", [(64, 48)])
    data = path.read_bytes()
    assert b"V_MPEG4/ISO/" in data
    path.write_bytes(data.replace(b"V_MPEG4/ISO/", b"V_OTHER/ISO/"))
    # PyAV 17.1 ends the process here, newer versions raise an error of FFmpeg's.
    with pytest.raises(ValueError, match="Decoder not found|The process that reads the file crashed"):
        reader.extract_frames(path, [0.0], 64)


def test_an_unexpected_error_is_named(clip, instead):
    instead("def probe(path): raise KeyError('x')\nframes.probe = probe; reader.main()")
    with pytest.raises(ValueError, match=r"^KeyError\('x'\)$"):
        reader.probe(clip)


def test_stills_made_before_the_time_is_up_are_kept(clip, cache_env, monkeypatch, instead, time_enough):
    slow = """
        def stills(path, seconds, max_side, crop=None, original=frames.stills):
            for number, frame in enumerate(original(path, seconds, max_side, crop)):
                if number == MADE:
                    time.sleep(600)
                yield frame
        frames.stills = stills
        reader.main()
    """
    expected = frames.extract_frames(clip, [0.0], 64)
    monkeypatch.setattr(reader, "STILLS_SECONDS", 3.0)
    started = instead(slow.replace("MADE", "1"))
    with helper.one_call():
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


@pytest.mark.parametrize("why", ["Decoding was stopped", ""], ids=["no time left", "nothing there"])
def test_a_late_first_picture_stays_when_the_others_do_not_come(clip, cache_env, monkeypatch, why):
    """Where the picture begins later than the sound, the first one comes alone, and the others in a second go."""
    first = replace(frames.extract_frames(clip, [2.0], 64)[0], first=True)
    asked = []

    def extract_frames(path, times, *_):
        asked.append(times)
        if len(asked) == 2 and why:
            raise TooSlow(why)
        return [first] if len(asked) == 1 else []

    monkeypatch.setattr(srv, "extract_frames", extract_frames)
    answer = call("watch_file", {"path": str(clip), "frames": 3, "transcribe": False}).content
    assert [part.data for part in answer if part.type == "image"] == [b64encode(first.jpeg).decode()]
    assert len(asked) == 2 and min(asked[1]) >= 2 and why in answer[0].text


def test_what_a_library_prints_does_not_get_into_the_answers(clip, instead):
    instead("""
        def noisy(path, original=frames.probe):
            os.write(1, b"noise")
            print("noise", flush=True)
            assert os.read(0, 10) == b""
            return original(path)
        frames.probe = noisy
        reader.main()
    """)
    assert reader.probe(clip) == frames.probe(clip)


# --- the process ---


def test_the_server_opens_no_file_itself(clip, cache_env, monkeypatch, processes):
    monkeypatch.setattr(tr, "_run", lambda *_, **__: ([], SimpleNamespace(language="en", language_probability=1.0)))
    monkeypatch.setattr(av, "open", not_in_the_server)
    assert "no speech" in call("watch_file", {"path": str(clip), "frames": 2}).content[0].text
    call("frames_at", {"path": str(clip), "seconds": [0.0, 3.0]})
    assert len(processes) == 3


def test_one_call_takes_one_process(clip, cache_env, monkeypatch, processes):
    """And one more for the sound, which another thread gets: it can outlast the call."""
    heard = []

    def run(settings, audio, language):
        # Its memory is free again before the speech recognition starts.
        heard.append((len(audio), processes[0].returncode is not None))  # it starts first, see reader.sound_process
        return [], SimpleNamespace(language="en", language_probability=1.0)

    monkeypatch.setattr(tr, "_run", run)
    call("watch_file", {"path": str(clip), "frames": 2})
    assert heard == [(len(sound_of(clip)), True)] and len(processes) == 2
    call("frames_at", {"path": str(clip), "seconds": [0.0, 3.0]})
    assert len(processes) == 3
    with pytest.raises(ToolError):
        call("frames_at", {"path": __file__.replace(".py", ".mp4"), "seconds": [0.0]})
    reader.probe(clip)
    reader.probe(clip)
    assert len(processes) == 5
    assert all(process.returncode is not None and process.stdout.closed for process in processes)


def test_an_answer_with_an_error_keeps_the_process(clip, instead):
    started = instead("""
        def pick_scenes(*_): raise TimeoutError("too slow")
        frames.pick_scenes = pick_scenes
        reader.main()
    """)
    with helper.one_call():
        with pytest.raises(TimeoutError, match="too slow"):
            reader.pick_scenes(clip, 4.0, 3)
        assert len(reader.extract_frames(clip, [0.5], 64)) == 1
        assert len(started) == 1 and started[0].poll() is None
    assert started[0].returncode is not None


def test_each_file_has_its_own_process(clip, silent_clip, processes):
    with helper.one_call():
        assert reader.probe(clip).has_audio and not reader.probe(silent_clip).has_audio
        assert reader.probe(clip).has_audio and len(processes) == 2


@pytest.mark.parametrize("job", [reader.load_audio, reader.read_through])
def test_a_process_that_has_read_the_whole_file_is_not_kept(clip, processes, job):
    """Another file or a long time without one comes next."""
    with helper.one_call():
        job(clip)
        assert [process.returncode is not None for process in processes] == [True]


def test_no_code_comes_from_the_working_folder(clip, tmp_path, monkeypatch, processes):
    for name in ("av", "json", "reel_lens", "threading"):
        (tmp_path / f"{name}.py").write_text(f"open({str(tmp_path / 'ran')!r}, 'w').close()\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert reader.probe(clip).has_video
    assert len(processes) == 1 and helper._begun
    assert not (tmp_path / "ran").exists()


def test_ctrl_c_is_for_the_server(clip, processes):
    if os.name == "nt":
        pytest.skip("Windows sends it to a whole console, and this process has none")
    with helper.one_call():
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
        from reel_lens import limits, reader
        class Slow(limits.Program):
            def __init__(self, command, **options):
                code = "import sys, time; from reel_lens import frames, reader; "
                code += "frames.probe = lambda path: (print('at work', file=sys.stderr, flush=True), time.sleep(120)); "
                super().__init__([command[0], "-P", "-c", code + "reader.main()", *command[4:]], **options)
        limits.Program = Slow
        reader.probe(sys.argv[1])
    """
    command = [sys.executable, "-P", "-c", textwrap.dedent(code), str(clip)]
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE) as server:
        assert b"at work" in server.stderr.readline()
        began = time.monotonic()
        server.kill()
        server.stderr.read()  # returns once nobody can write there any more
        assert time.monotonic() - began < 60


# --- what the process does, step by step in this one ---


@pytest.fixture
def left(monkeypatch):
    """The exit codes of a process that would have ended."""
    codes = []

    def leave(code):
        codes.append(code)
        if code:  # with 0 it ends when the server is gone, and here what it was asked before is answered first
            raise SystemExit(code)

    monkeypatch.setattr(helper, "_leave", leave)
    return codes


@pytest.fixture
def that_said(monkeypatch):
    """The server's side of a process that has said this, and then ended."""

    def begin(said: bytes) -> helper.Helper:
        ends = dict.fromkeys(("measured", "kill", "end_all"), lambda: None)
        run = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(said), limited=True, most=1, held=int, wait=lambda *_: 0, **ends)
        monkeypatch.setattr(limits, "Program", lambda command, **_: run)
        return helper.Helper("reel_lens.reader", most=1)

    return begin


def test_the_process_answers_as_the_server_reads_it(clip, monkeypatch, left, that_said, time_enough):
    asked = [
        ["probe"],
        ["pick_scenes", 4.0, 3],
        ["extract_frames", [1.0, 2.0], 100, None],
        ["read_through"],
        ["load_audio", 2.0],
        ["no video"],
        ["a mistake"],
        ["no memory"],
    ]
    wrong = {"no video": ValueError("no video"), "a mistake": KeyError("key"), "no memory": MemoryError()}
    requests, answers = io.BytesIO(b"".join(json.dumps(job).encode() + b"\n" for job in asked)), io.BytesIO()
    watched, signals = [], []
    do = reader._do

    def do_or_fail(path, job, *arguments):
        if job in wrong:
            raise wrong[job]
        return do(path, job, *arguments)

    monkeypatch.setattr(sys, "argv", ["reader.py", str(4 << 30), "-1", str(clip)])
    monkeypatch.setattr(limits, "groups", True)  # so that it is again after the test
    monkeypatch.setattr(reader, "_do", do_or_fail)
    monkeypatch.setattr(helper, "_move", lambda number, mode: {(0, "rb"): requests, (1, "wb"): answers}[number, mode])
    monkeypatch.setattr(helper, "_watch", lambda: watched.append(helper._most))
    monkeypatch.setattr(helper, "_notice_no_memory", not_in_the_server)  # FFmpeg says it of parts of a file, too
    monkeypatch.setattr(signal, "signal", lambda *what: signals.append(what))
    monkeypatch.setenv("OPENBLAS_NUM_THREADS", "")
    monkeypatch.delenv("OPENBLAS_NUM_THREADS")

    def run():
        with pytest.raises(SystemExit):
            reader.main()

    process = threading.Thread(target=run, daemon=True)  # it waits for requests, so a mistake would hold the tests up
    process.start()
    process.join(60)
    assert not process.is_alive() and os.environ["OPENBLAS_NUM_THREADS"] == "1" and limits.groups is False
    assert sorted(left) == [0, NO_MEMORY], "no more requests, and no more memory"
    assert watched == [4 << 30] and signals == [(signal.SIGINT, signal.SIG_IGN)]

    first: dict = {"json": json, "os": os, "helper": helper}
    exec(BEGUN, first)
    assert answers.getvalue().startswith(first["BEGUN"]), "the stand-ins of these tests begin with the same words"
    said = that_said(answers.getvalue())
    [(info, _)], [(scenes, _)], stills, nothing, sound = [list(said.do(job[0], 60)) for job in asked[:5]]
    assert reader.MediaInfo(**info) == frames.probe(clip)
    assert reader.SceneSelection(**scenes) == frames.pick_scenes(clip, 4.0, 3)
    assert [reader.Frame(jpeg=bytes(data), **facts) for facts, data in stills] == frames.extract_frames(clip, [1.0, 2.0], 100)
    assert nothing == [] and sound == [(None, b"".join(block.tobytes() for block in tr.decode_audio(clip, 2.0)))]
    for error in (("ValueError", "no video"), ("KeyError", "KeyError('key')")):
        with pytest.raises(helper.Failed) as failed:
            list(said.do("any", 60))
        assert (failed.value.name, str(failed.value)) == error and said.ready
    with pytest.raises(helper.Ended):
        list(said.do("no memory", 60))


def test_half_an_answer_is_none(that_said):
    said = b'{"process": 5, "looks": true}\n{"result": 1, "size": 5}\n12345{"end": 1}\n'
    for end in range(len(said) + 1):
        results = that_said(said[:end]).do("job", 60)
        if end >= said.index(b"5{") + 1:
            assert next(results) == (1, b"12345")
        if end == len(said):
            assert list(results) == []
            return
        with pytest.raises(helper.Ended):
            next(results)


def test_the_process_ends_itself_above_the_limit(monkeypatch, left):
    looks = iter([100 << 20, limits.MOST_BYTES, limits.MOST_BYTES + 1])
    monkeypatch.setattr(helper, "_most", limits.MOST_BYTES)
    monkeypatch.setattr(limits, "peak", lambda number: next(looks) if number == os.getpid() else 0)
    pauses = iter(range(5))
    monkeypatch.setattr(helper, "time", SimpleNamespace(sleep=lambda seconds: next(pauses)))
    with pytest.raises(SystemExit):
        helper._watch()
    assert left == [NO_MEMORY] and list(looks) == []


def test_what_libraries_read_and_write_is_not_the_servers(tmp_path):
    said = tmp_path / "said"
    said.write_bytes(b"a request")
    number = os.open(said, os.O_RDWR | getattr(os, "O_BINARY", 0))
    try:
        with helper._move(number, "rb") as pipe:
            assert os.read(number, 10) == b"" and os.write(number, b"a banner") == 8
            assert pipe.read() == b"a request"
    finally:
        os.close(number)
    assert said.read_bytes() == b"a request"


# --- its limits ---


def test_a_job_over_its_memory_is_refused(clip, cache_env, monkeypatch, instead):
    started = instead("""
        def probe(path): helper._most = 1 << 20
        frames.probe = probe
        reader.main()
    """)
    monkeypatch.setattr(av, "open", not_in_the_server)
    for tool, arguments in (("watch_file", {}), ("frames_at", {"seconds": [0.0]})):
        with pytest.raises(ToolError, match=r"tool \w+: The file is too large for reel-lens: reading it takes more than 4 GB"):
            call(tool, {"path": str(clip), **arguments})
        assert started.pop().returncode in TOO_MUCH


def test_a_job_is_stopped_on_the_way(clip, monkeypatch, instead):
    monkeypatch.setattr(reader, "MOST_BYTES", 200 << 20)
    started = instead("""
        def probe(path, kept=[]):
            while True:
                if len(kept) < 40:
                    kept.append(bytearray(b"x" * (10 << 20)))
                time.sleep(0.01)
        frames.probe = probe
        reader.main()
    """)
    with pytest.raises(TooMuch, match="too large"):
        reader.probe(clip)
    assert started[0].returncode not in (None, 0)  # the server and the process both look


def test_memory_taken_between_two_looks_counts_too(clip, monkeypatch, instead):
    monkeypatch.setattr(reader, "MOST_BYTES", 200 << 20)
    monkeypatch.setattr(limits, "LOOK_SECONDS", 600)
    started = instead("""
        limits.LOOK_SECONDS = 600
        frames.probe = lambda path, original=frames.probe: (bytearray(b"x" * (300 << 20)), original(path))[1]
        reader.main()
    """)
    with pytest.raises(TooMuch, match="too large"):
        reader.probe(clip)
    assert started[0].returncode in TOO_MUCH


def test_a_job_without_memory_left_ends_like_one_over_the_limit(clip, instead):
    started = instead("def probe(path): raise MemoryError\nframes.probe = probe; reader.main()")
    with pytest.raises(TooMuch, match="too large"):
        reader.probe(clip)
    assert started[0].returncode in TOO_MUCH


def test_memory_is_counted_from_the_start_of_the_process_itself():
    """And not from what the server holds, which a new process on Linux can take over."""
    held = np.ones(40 << 20)  # 320 MB
    code = """
        import os
        from reel_lens import limits
        before = limits.peak(os.getpid())
        kept = bytearray(b"x" * (200 << 20))
        print(before, limits.peak(os.getpid()))
    """
    command = [sys.executable, "-P", "-c", textwrap.dedent(code)]
    run = subprocess.run(command, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    before, after = map(int, run.stdout.split())
    assert held[-1] and 1 << 20 < before < 200 << 20
    assert 190 << 20 < after - before < 450 << 20


@pytest.mark.parametrize("limited", [True, False])
def test_a_system_that_does_not_say_how_much_memory_is_taken_is_named_in_the_log(clip, monkeypatch, processes, capfd, limited):
    """Not even with no limit at all does the server read the file itself: it would do so without the limit for the time."""

    def silent(*_):
        raise OSError("no answer")

    monkeypatch.setattr(limits, "peak", silent)
    monkeypatch.setattr(limits, "_limit", lambda *_: limited)
    monkeypatch.setattr(reader, "_do", not_in_the_server)
    assert reader.probe(clip).has_video
    assert "doesn't say how much memory a program takes" in capfd.readouterr().err


@pytest.mark.parametrize("starter", [False, True])
def test_the_system_limits_the_process_too(clip, monkeypatch, starter):
    """Also when Python is a small program that starts the real one, as in a virtual environment on Windows."""
    code = "import sys; from reel_lens import frames, helper, reader; helper._check = lambda: None; "
    code += "frames.probe = lambda path: b'x' * (900 << 20); reader.main()"
    first = """
import subprocess, sys, time
if sys.platform == "linux":  # the limit is set once the program runs, and holds for what it starts from then on
    import resource
    for _ in range(1000):
        if 0 <= resource.getrlimit(resource.RLIMIT_DATA)[0] <= 600 << 20:
            break
        time.sleep(0.01)
sys.exit(subprocess.call([sys.executable, "-c", *sys.argv[1:]]))
"""

    class Program(limits.Program):
        def __init__(self, command, **options):
            super().__init__([command[0], "-c", *([first] if starter else []), code, *command[4:]], **options)

    monkeypatch.setattr(limits, "Program", Program)
    monkeypatch.setattr(limits, "peak", lambda number: 1)
    monkeypatch.setattr(reader, "SYSTEM_BYTES", 600 << 20)
    with pytest.raises(TooMuch if sys.platform != "darwin" else ValueError):
        reader.probe(clip)


@pytest.mark.parametrize("begun", [True, False])
def test_a_job_over_its_time_is_refused(clip, cache_env, monkeypatch, instead, begun):
    """Also when the process has not even begun: a busy computer must not lead back into the server."""
    started = instead(("os.write(1, BEGUN)\n" if begun else "") + "time.sleep(600)")
    monkeypatch.setattr(reader, "OPEN_SECONDS", 1.5)
    monkeypatch.setattr(av, "open", not_in_the_server)
    with pytest.raises(ToolError, match=r"tool \w+: Reading the file took longer than 1.5 seconds. Copy it to a faster drive"):
        call("watch_file", {"path": str(clip)})
    # The first waits for the sound and has not been asked for anything.
    assert len(started) == 2 and all(process.returncode not in (None, 0) for process in started)


def test_two_calls_about_one_file_leave_no_process_behind(clip, processes):
    with reader.sound_process(clip):
        with reader.sound_process(clip):
            assert len(processes) == 2 and processes[1].returncode is not None, "one is enough"
            assert np.array_equal(reader.load_audio(clip), sound_of(clip)) and len(processes) == 2
        assert np.array_equal(reader.load_audio(clip), sound_of(clip)) and len(processes) == 3
    with reader.sound_process(clip):
        assert reader.probe(clip).has_video and len(processes) == 5, "it is for the sound"
    assert all(process.returncode is not None and process.stdout.closed for process in processes) and not reader._waiting


def test_the_sound_is_read_on_after_the_call_has_ended(clip, processes):
    with reader.sound_process(clip):
        read = reader._ask(clip, "load_audio", 60, 60.0)
        _, first = next(read)
    assert processes[0].returncode is None and len(processes) == 1
    assert len(first) + sum(len(more) for _, more in read) == 4 * len(sound_of(clip))


def test_each_job_has_its_time(clip, monkeypatch, computers_time):
    asked, original = [], helper.Helper.do
    monkeypatch.setattr(helper.Helper, "do", lambda self, *args: asked.append(args[:2]) or original(self, *args))
    reader.read_through(clip)
    reader.probe(clip)
    reader.pick_scenes(clip, 4.0, 3)
    reader.extract_frames(clip, [0.5], 64)
    assert asked == [("read_through", 600), ("probe", 60), ("pick_scenes", 30), ("extract_frames", 240)]


def test_the_time_is_that_of_one_job(clip, monkeypatch, processes):
    with helper.one_call():
        reader.probe(clip)
        monkeypatch.setattr(reader, "OPEN_SECONDS", 1.5)
        reader.probe(clip)
        time.sleep(2)
        assert reader.probe(clip).has_video and len(processes) == 1


def test_a_process_stopped_as_its_job_ended_gets_no_other(clip, monkeypatch, processes):
    monkeypatch.setattr(helper.Helper, "_look", lambda self, over: over.wait() and helper.TOO_LATE)
    with helper.one_call():
        assert reader.probe(clip).has_video
        assert len(reader.extract_frames(clip, [0.5], 64)) == 1
    assert len(processes) == 2


def test_a_process_that_does_not_listen_ends_too(clip, instead):
    started = instead("os.write(1, BEGUN + b'{\"result\": null, \"size\": 0}\\n{}\\n'); time.sleep(120)")
    began = time.monotonic()
    assert reader.pick_scenes(clip, 4.0, 3) is None
    assert started[0].returncode is not None and time.monotonic() - began < 60


@pytest.mark.parametrize(("limit_s", "seconds"), [(20 * 60, 360.0), (240 * 60, 3660.0), (480 * 60, 7260.0), (1440 * 60, 7260.0)])
def test_the_time_for_the_sound_goes_by_its_length(clip, monkeypatch, limit_s, seconds):
    asked, original = [], helper.Helper.do
    monkeypatch.setattr(helper.Helper, "do", lambda self, *args: asked.append(args) or original(self, *args))
    assert len(reader.load_audio(clip, Limit(limit_s))) == len(sound_of(clip))
    assert asked == [("load_audio", seconds, limit_s)]


@pytest.mark.parametrize("code", [1, 3, 127, 0xC0000005])
def test_a_crash_is_an_answer(clip, cache_env, monkeypatch, capfd, instead, code):
    """3 is what abort() ends with on Windows."""
    instead(f"os.write(1, BEGUN); os._exit({code - (code >> 31 << 32)} if os.name == 'nt' else {code & 255})")
    monkeypatch.setattr(av, "open", not_in_the_server)
    with pytest.raises(ToolError, match=r"tool \w+: The process that reads the file crashed\. The computer may have had too little"):
        call("watch_file", {"path": str(clip)})
    out, err = capfd.readouterr()
    assert not out and f"ended with exit code {code if os.name == 'nt' else code & 255}" in err


# The first picture is there when it crashes, while several decoders work.
CRASHES = """
stills = frames._stills
def crash(container, stream, times, *how):
    if times[-1] > 1 and ({when}):
        time.sleep({wait})
        os.abort()
    yield from stills(container, stream, times, *how)
frames._stills = crash
decoded = sheets._Gathering._decoded
def crash_too(*of):
    if sheets.THREADS > 1 and ({when}):
        os.abort()
    decoded(*of)
sheets._Gathering._decoded = crash_too
reader.main()
"""
SEVERAL = [0.2, 1.2, 2.2, 3.2]


def test_after_a_crash_one_decoder_does_it_once_more(clip, computers_time, instead, capfd):
    """What the first process had made doesn't count twice, and the rest of the call has one decoder from the start."""
    plain = reader.extract_frames(clip, SEVERAL, 64)
    started = instead(CRASHES.format(when="frames.DECODERS > 1", wait=0.5))
    with helper.one_call():
        assert reader.extract_frames(clip, SEVERAL, 64) == plain and len(plain) == 4
        assert [process.returncode is None for process in started] == [False, True], "never two at a time"
        assert reader.pick_scenes(clip, 4.0, 3) and reader.extract_frames(clip, SEVERAL, 64) == plain
        assert len(started) == 2, "the second process stays for the rest of the call"
    assert reader.extract_frames(clip, SEVERAL, 64) == plain and len(started) == 3, "no crash any more"
    assert capfd.readouterr().err.count("once more, with one decoder") == 1


def test_after_a_crash_the_sheets_have_one_decoder_too(clip, computers_time, instead):
    started = instead(CRASHES.format(when="frames.DECODERS > 1", wait=0))
    found = reader.overview(clip, 0.0, 4.0, 1, 256)
    assert len(found.sheets) == 1 and found.gap < 1.5 and len(started) == 2


@pytest.mark.skipif(os.name != "posix", reason="signals")
def test_the_computers_time_holds_in_a_process_for_a_file(clip, computers_time, instead):
    """computers_time in conftest.py: here the process has a second for the search, more on a slow computer, and stands
    still for twice as long."""
    took = []
    for _ in range(3):
        began = time.perf_counter()
        expected = frames.pick_scenes(clip, 4.0, 3)
        took.append(time.perf_counter() - began)
    limit = min(8.0, max(1.0, 5 * min(took)))  # the process has 30 s for all of it, the standstill too
    instead("""
        import signal, subprocess
        frames.SCAN_SECONDS = frames.KEYFRAME_SECONDS = LIMIT
        thumb = frames._thumb  # the first picture it looks at: a search in several parts begins its time anew before
        def stand_still(*picture):
            frames._thumb = thumb
            subprocess.Popen(["/bin/sh", "-c", f"sleep {2 * LIMIT}; kill -CONT {os.getpid()}"])
            os.kill(os.getpid(), signal.SIGSTOP)
            return thumb(*picture)
        frames._thumb = stand_still
        reader.main()
    """.replace("LIMIT", str(limit)))
    found = reader.pick_scenes(clip, 4.0, 3)
    assert found == expected and found.coarse is None


@pytest.mark.parametrize("room", [True, False])
def test_several_decoders_only_with_plenty_of_free_memory(clip, monkeypatch, instead, capfd, room):
    """Where the memory runs out, they crash or wait for each other for good, one of them far more rarely."""
    asked = []
    monkeypatch.setattr(streams, "room_for", lambda size: asked.append(size) or room)
    started = instead("""
        frames.probe = lambda path: frames.MediaInfo(frames.DECODERS, sheets.THREADS > 1, True)
        reader.main()
    """)
    info = reader.probe(clip)
    assert (info.duration, info.has_video) == ((4, True) if room else (1, False))
    assert asked == [2**30] and len(started) == 1 and not reader._one_decoder
    assert ("little free memory" in capfd.readouterr().err) is not room


def test_after_a_second_crash_there_is_no_third_process(clip, cache_env, instead):
    started = instead(CRASHES.format(when="True", wait=0))
    with pytest.raises(ToolError, match=r"The process that reads the file crashed\..* close other programs and try once more"):
        call("frames_at", {"path": str(clip), "seconds": SEVERAL})
    assert len(started) == 1 + 1  # the first has also looked into the file
    with pytest.raises(reader.Crashed):
        reader.extract_frames(clip, SEVERAL, 64)
    assert len(started) == 3, "not twice for each call either"


@pytest.mark.parametrize("took, asked", [(90, [240, 150]), (240, [240])], ids=["time is left", "none is left"])
def test_both_tries_have_the_time_of_one(monkeypatch, took, asked):
    now, seen = [1000.0], []

    def ask(path, job, seconds, *arguments):
        seen.append(seconds)
        yield {}, b"a picture"
        now[0] += min(took, seconds)
        raise reader.Crashed("it crashed") if len(seen) == 1 else limits.too_slow(seconds)

    monkeypatch.setattr(reader, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(reader, "_ask", ask)
    found = []
    with pytest.raises(TooMuch, match="took longer than 240 seconds" if len(asked) == 2 else "it crashed"):
        reader._ask_twice(found, "a.mp4", "extract_frames", 240)
    assert seen == asked and len(found) == 1 and reader._one_decoder == {"a.mp4"}


@pytest.mark.parametrize("job", ["read_through", "probe", "data_ends", "load_audio"])
def test_what_one_decoder_did_is_not_done_again(clip, instead, job):
    """The second time would be the same, only that a file made to crash FFmpeg gets one try more. And after read_through
    another program reads the file."""
    started = instead("os.write(1, BEGUN); os.abort()")
    with pytest.raises(reader.Crashed):
        {"data_ends": lambda: reader.data_ends(clip, 4.0)}.get(job, lambda: getattr(reader, job)(clip))()
    assert len(started) == 1 and not reader._one_decoder


def test_a_process_the_system_stops_counts_as_too_large(clip, instead):
    if os.name == "nt":
        pytest.skip("Windows does not stop programs when memory runs out")
    instead("os.write(1, BEGUN); os.kill(os.getpid(), 9)")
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
    assert len(started) == 1 + 4
    assert frames.DECODERS == sheets.THREADS == 1, "a crash would end the server"


def test_once_one_has_begun_the_server_never_reads_a_file(clip, monkeypatch, instead):
    assert reader.probe(clip).has_video
    monkeypatch.setattr(reader, "_do", not_in_the_server)
    instead("os._exit(1)")
    with pytest.raises(TooMuch, match="The file may be fine: restart the app"):
        reader.probe(clip)
    monkeypatch.setattr(sys, "executable", os.devnull + "/python")
    with pytest.raises(TooMuch, match="The file may be fine: restart the app"):
        reader.probe(clip)


def test_no_memory_for_the_first_process_does_not_make_the_server_read_the_file(clip, monkeypatch):
    def no_room(*_, **__):
        raise OSError(errno.ENOMEM, "Cannot allocate memory")

    monkeypatch.setattr(limits, "Program", no_room)
    monkeypatch.setattr(reader, "_do", not_in_the_server)
    with pytest.raises(TooMuch, match=r"\(Cannot allocate memory\)\. The file may be fine: try again in a minute, or close"):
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
        ("os._exit(9)", "process that reads the file crashed"),
        ("time.sleep(600)", "took longer than 5 seconds"),
    ],
)
def test_a_download_that_was_not_read_is_not_handed_on(clip, monkeypatch, instead, code, words):
    instead(f"os.write(1, BEGUN); {code}")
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
