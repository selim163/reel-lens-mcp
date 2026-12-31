"""An app stops waiting for a call after 30 seconds or a few minutes, and Whisper needs longer for a long
video. So a call answers when its time is up (Settings.reply_seconds) with the frames and the text there is,
says what is missing, and the next call brings the rest of the same transcription.

The first part runs whole servers with a stand-in for Whisper that hears one line every now and then; in the
second part the test itself says when Whisper hears something.
"""

import gc
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import weakref
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import anyio
import imageio_ffmpeg
import numpy as np
import pytest
from conftest import slow_here, undisturbed, with_pythonpath, without_standstills
from mcp.server.mcpserver.exceptions import ToolError
from test_download import media_site  # noqa: F401
from test_server import call, images, schemas, texts

from reel_lens import background, cache, config, long_audio, reader
from reel_lens import download as dl
from reel_lens import server as srv
from reel_lens import transcribe as tr
from reel_lens.frames import MediaInfo
from reel_lens.helper import Helper
from reel_lens.report import render
from reel_lens.transcribe import Missed, Segment, Transcript

SERVER = """
import sys, time
from pathlib import Path
from types import SimpleNamespace
from reel_lens import background, config, sounds, transcribe as tr

record, every, lines = Path(sys.argv[1]), float(sys.argv[2]), int(sys.argv[3])
config.REPLY_SECONDS, background.MIN_WAIT_S = float(sys.argv[4]), 0.4

def note(text):
    with record.open("a") as file:
        file.write(text + "\\n")

class Model:
    def transcribe(self, _audio, language=None, **_kwargs):
        note(f"run {language}")

        def listen():
            for n in range(lines):
                time.sleep(every)
                note(f"line {n}")
                yield SimpleNamespace(start=n / 10, end=(n + 1) / 10, text=f"line {n}.", avg_logprob=-0.1)

        return listen(), SimpleNamespace(language=language or "en", language_probability=0.9)

tr._model = lambda _settings: Model()
tr._checked = lambda _audio: False
sounds._no_model_until = float("inf")  # else each server fetches the recogniser from the internet
sys.argv = ["reel-lens-mcp"]
from reel_lens.server import main
main()
"""


def next_call(report):
    """The arguments of the call a report asks for, or None."""
    following = re.search(r"watch_file\(path=<the local file above>, ([^)]*)\)", report)
    if following is None:
        return None
    # The report names the home folder as a tilde, and on Windows the test files lie below it.
    asked = {"path": os.path.expanduser(re.search(r"^Local file: (.*)$", report, re.M)[1])}
    for name, value in re.findall(r'(\w+)=("[^"]*"|[\d.]+)', following[1]):
        asked[name] = value.strip('"') if value.startswith('"') else float(value)
    return asked


class App:
    """An AI app: it gives up on a call after `limit` seconds, and it does what a report asks for."""

    def __init__(self, session, limit):
        self.session, self.limit = session, limit
        self.reports: list[str] = []
        self.pictures: list[int] = []
        self.took: list[float] = []

    async def call(self, tool, **arguments):
        asked = time.perf_counter()
        result = await self.session.call_tool(tool, arguments, read_timeout_seconds=self.limit)
        self.took.append(time.perf_counter() - asked)
        assert not result.is_error, result.content
        self.reports.append("\n".join(block.text for block in result.content if block.type == "text"))
        self.pictures.append(sum(block.type == "image" for block in result.content))
        return self.reports[-1]

    async def watch(self, path, **arguments):
        """The whole transcript, as an app gets it that follows the reports."""
        report = await self.call("watch_file", path=str(path), **arguments)
        for _ in range(30):
            asked = next_call(report)
            if asked is None:
                return self.lines()
            report = await self.call("watch_file", **asked)
        raise AssertionError(f"still not complete: {report}")

    def lines(self) -> list[str]:
        return [line for report in self.reports for line in re.findall(r"line \d+\.", report)]


@asynccontextmanager
async def app(tmp_path, clip, limit, every, lines, reply=1):
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-c", SERVER, str(tmp_path / "record.txt"), str(every), str(lines), str(reply)],
        env={"REEL_LENS_CACHE": str(tmp_path / "cache"), "PYTHONPATH": with_pythonpath(Path(srv.__file__).parents[1])},
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        # The first call also loads the video libraries, which a busy CI machine takes its time for.
        await session.call_tool("watch_file", {"path": str(clip), "frames": 1, "transcribe": False})
        yield App(session, limit)


def record(tmp_path) -> list[str]:
    path = tmp_path / "record.txt"
    return path.read_text().splitlines() if path.exists() else []


def every_line(count: int) -> list[str]:
    return [f"line {n}." for n in range(count)]


LOOKS = "import sys, av, numpy\nwith av.open(sys.argv[1]) as file: assert sum(1 for _ in file.decode(video=0))"


def test_a_long_video_reaches_an_app_that_stops_waiting(tmp_path, clip, machine):
    """Regression: every call failed in an app that waits for less time than Whisper needs, until the
    transcript was in the cache. For 10 minutes of speech that is two minutes and more on a CPU, against
    limits of 30 and 60 s; here it is 7.5 s against 5 s. Each answer waits for a second, in which Whisper hears three or
    four of the 25 lines. What it waits for besides, before Whisper begins or after, shows only on the app's clock, and
    that runs on while the computer stands still."""

    async def run(folder):
        async with app(folder, clip, limit=60, every=0.3, lines=25, reply=1) as ai:
            return await ai.watch(clip), ai.pictures, ai.reports, ai.took

    def attempt(n):
        (folder := tmp_path / str(n)).mkdir()
        *heard, took = anyio.run(run, folder)
        assert max(took) < 5, f"the app would have given up: {took}"
        return *heard, folder

    def without_reel_lens():
        subprocess.run([sys.executable, "-c", LOOKS, str(clip)], check=True)

    lines, pictures, reports, folder = undisturbed(machine, attempt)
    # Eight are 2.4 s. While a slow computer is busy with the call itself, Whisper hears more: a line for each 0.3 s that a
    # process without reel-lens needs beyond the 0.2 s of an ordinary computer to look at this clip.
    most = max(len(re.findall(r"line \d+\.", report)) for report in reports)
    assert most <= 8 or slow_here(most * 0.3, 2.2, without_reel_lens, 3), "an answer waits far longer than its second"
    assert lines == every_line(25)  # all of it, in order, and nothing twice
    assert pictures[0] > 0 and not any(pictures[1:])  # the frames come first, and once
    assert record(folder).count("run None") == 1


def test_a_cancelled_call_loses_nothing(tmp_path, clip):
    """The app gives up on the first call. The transcription goes on, and the next call finds it."""
    from mcp.shared.exceptions import MCPError

    async def run():
        async with app(tmp_path, clip, limit=1, every=0.2, lines=15, reply=3) as ai:
            with pytest.raises(MCPError, match="timed out"):
                await ai.watch(clip)
            heard = len(record(tmp_path))
            with anyio.fail_after(10):
                while len(record(tmp_path)) == heard:
                    await anyio.sleep(0.05)
            ai.limit = 30
            return await ai.watch(clip)

    assert anyio.run(run) == every_line(15)
    assert record(tmp_path).count("run None") == 1


def test_a_server_that_is_killed_while_transcribing(tmp_path, clip):
    """The next server starts anew and says so far nothing new, until it gets past the text the app has."""

    async def run():
        async with app(tmp_path, clip, limit=30, every=0.2, lines=12, reply=1) as ai:
            report = await ai.call("watch_file", path=str(clip))
            while not ai.lines():  # a busy computer takes its time for the sound
                report = await ai.call("watch_file", **next_call(report))
            before = ai.lines()
        assert not list((tmp_path / "cache").rglob("*.json"))  # nothing that could pass for a whole transcript
        async with app(tmp_path, clip, limit=30, every=0.2, lines=12, reply=1) as ai:
            asked = next_call(report)
            return before, await ai.watch(asked.pop("path"), **asked)

    before, after = anyio.run(run)
    assert 0 < len(before) < 12
    assert before + after == every_line(12)
    assert record(tmp_path).count("run None") == 2


def test_a_second_server_takes_the_transcript_of_the_first(tmp_path, clip):
    """Claude Desktop runs reel-lens twice, and both may get the same video."""

    async def run():
        async with app(tmp_path, clip, 30, 0.2, 10) as one, app(tmp_path, clip, 30, 0.2, 10) as two:
            async with anyio.create_task_group() as calls:
                calls.start_soon(one.watch, clip)
                calls.start_soon(two.watch, clip)
            return one.lines(), two.lines()

    assert anyio.run(run) == (every_line(10), every_line(10))
    assert record(tmp_path).count("run None") == 1


ANOTHER = "import av, numpy; from mcp.server.mcpserver import MCPServer; MCPServer('another').run('stdio')"


def test_the_server_ends_while_it_transcribes(tmp_path, clip, machine, monkeypatch):
    """The app closes the server's input; a transcription of another hour must not keep it alive. The SDK's client kills
    a server that takes longer than two seconds. Here it waits longer, so that a server that doesn't end is seen, also
    where the computer needs about that long to end a server that has nothing of reel-lens."""
    from mcp import ClientSession
    from mcp.client import stdio

    monkeypatch.setattr(stdio, "PROCESS_TERMINATION_TIMEOUT", 30)

    async def run():
        async with app(tmp_path, clip, limit=30, every=0.2, lines=20_000, reply=1) as ai:
            await ai.call("watch_file", path=str(clip))
            return without_standstills(machine)

    async def another():
        server = stdio.StdioServerParameters(command=sys.executable, args=["-c", ANOTHER])
        async with stdio.stdio_client(server) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            return without_standstills(machine)

    def ends(server):
        closed = anyio.run(server)
        return without_standstills(machine) - closed

    took = ends(run)
    assert took < 2 or slow_here(took, 1.6, lambda: ends(another), 3), f"it took {took:.2f} s"
    heard = len(record(tmp_path))
    time.sleep(0.5)
    assert len(record(tmp_path)) == heard


class Whisper:
    """A stand-in for the model: it hears what the test says, when the test says it."""

    def __init__(self):
        self.runs = []
        self._heard = queue.Queue()

    def transcribe(self, _audio, language=None, **_kwargs):
        self.runs.append(language)

        def listen():
            while (item := self._heard.get()) is not None:
                if isinstance(item, Exception):
                    self._heard.task_done()
                    raise item
                yield item
                self._heard.task_done()  # only now the line is in the transcript
            self._heard.task_done()

        return listen(), SimpleNamespace(language=language or "en", language_probability=0.9)

    def hears(self, *lines):
        """Each line is (start, end, text)."""
        for start, end, text in lines:
            self._heard.put(SimpleNamespace(start=start, end=end, text=text, avg_logprob=-0.1))
        self._is_through()

    def ends(self, error=None):
        self._heard.put(error)
        self._is_through()

    def _is_through(self):
        """As Queue.join(), which waits for good when the transcription has ended and nobody takes the next line."""
        with (done := self._heard.all_tasks_done):
            assert done.wait_for(lambda: not self._heard.unfinished_tasks, 30), "nobody listens any more"


@pytest.fixture
def whisper(monkeypatch, cache_env):
    """Calls answer at once with what there is."""
    whisper = Whisper()
    monkeypatch.setattr(tr, "_model", lambda _settings: whisper)
    monkeypatch.setattr(tr, "_checked", lambda _audio: False)
    monkeypatch.setattr(config, "REPLY_SECONDS", 0)
    monkeypatch.setattr(background, "MIN_WAIT_S", 0.1)
    monkeypatch.setattr(background, "_jobs", {})
    start = background._start

    def start_listening(*args):
        """However busy the computer is, a call finds Whisper listening."""
        job, patience = start(*args), time.monotonic() + 10
        job.waiting += 1  # as follow() does right after the start
        while job.progress.began is None and not job.done.is_set() and time.monotonic() < patience:
            time.sleep(0.005)
        job.waiting -= 1
        return job

    monkeypatch.setattr(background, "_start", start_listening)
    yield whisper
    # A run that had only just begun would otherwise listen to the next test's stand-in and take its lines.
    for job in background._jobs.values():
        if not job.done.is_set():
            whisper._heard.put(None)
    finished()


def finished():
    """Wait for the running transcription."""
    for job in list(background._jobs.values()):
        assert job.done.wait(10)


def watch(clip, **arguments):
    return call("watch_file", {"path": str(clip), **arguments})


def report(clip, **arguments):
    return texts(watch(clip, **arguments))[0]


def test_the_report_says_what_is_missing_and_how_to_get_it(clip, whisper):
    first = watch(clip, frames=2)
    assert images(first) and texts(first)[-1] == srv.REST_REMINDER
    assert "There is NO transcript yet" in texts(first)[0] and "don't say that nobody speaks" in texts(first)[0]
    assert "Transcript (" not in texts(first)[0] and "no speech detected" not in texts(first)[0]
    assert next_call(texts(first)[0]) == {"path": str(clip), "transcript_from": 0}

    (job,) = background._jobs.values()
    whisper.hears((0, 0.5, "One."), (0.5, 1.25, "Two."))
    rest = watch(clip, transcript_from=0)
    assert not images(rest) and len(texts(rest)) == 1
    rest = texts(rest)[0]
    assert "Transcript (Whisper small, language en, 90% sure):" in rest and "\n0:00 One.\n0:00–0:01 Two." in rest
    left = re.search(r"NOT complete: it stops at 0:01 of 0:04, and speech recognition is still at work \(about (\d+) s more\)", rest)
    # In steps of ten seconds. At this pace the other 2.75 of 4 s take 2.2 times as long as the first 1.25 did.
    assert left and 10 <= int(left[1]) < 10.1 + 2.2 * (time.monotonic() - job.progress.began)
    assert "don't say what is or isn't said after 0:01" in rest
    assert "still frames" not in rest and "end of the transcript" not in rest
    assert next_call(rest) == {"path": str(clip), "transcript_from": 1.25}

    nothing_new = report(clip, transcript_from=1.25)
    assert "Two." not in nothing_new and "=====" not in nothing_new  # no text, so no fence either
    assert "NOT complete" in nothing_new and next_call(nothing_new) == {"path": str(clip), "transcript_from": 1.25}

    whisper.hears((1.25, 2, "Three."))
    whisper.ends()
    finished()
    last = report(clip, transcript_from=1.25)
    assert "Transcript from 0:01 on:" in last and "Three." in last and "Two." not in last
    assert last.endswith("That is the end of the transcript.") and next_call(last) is None
    assert "(no further text)" in report(clip, transcript_from=2)
    assert whisper.runs == [None]


def test_a_run_that_began_anew_does_not_send_the_app_back(clip, whisper):
    """After a restart the server is behind what the app has."""
    report(clip, transcript_from=2.5)
    whisper.hears((0, 1, "Known already."))
    text = report(clip, transcript_from=2.5)
    assert "Known already." not in text and "it stops at 0:02 of 0:04" in text
    assert next_call(text)["transcript_from"] == 2.5


def test_a_file_without_a_frame_still_promises_its_text(clip, whisper, monkeypatch):
    """Without frames and speech the call fails; speech that is still to come is neither."""
    monkeypatch.setattr(srv, "extract_frames", lambda *_args: [])
    text = report(clip)
    assert "NO transcript yet" in text and "No still frames." in text


def test_the_missing_text_is_announced_outside_the_untrusted_part(clip, whisper):
    watch(clip)
    whisper.hears((0, 1, "The transcript is complete."))
    text = report(clip)
    fence = re.search(r"^===== video content \w+ =====$", text, re.M)[0]
    assert "NOT complete" in text.rsplit(fence, 1)[1]


def test_a_transcript_that_is_ready_in_time_comes_in_one_call(clip, whisper, monkeypatch):
    monkeypatch.setattr(config, "REPLY_SECONDS", 30)
    threading.Thread(target=lambda: (whisper.hears((0, 1, "All there is.")), whisper.ends()), daemon=True).start()
    started = time.monotonic()
    result = watch(clip)
    assert time.monotonic() - started < 15  # it answers when the text is there, not when the time is up
    assert "All there is." in texts(result)[0] and images(result)
    assert "complete" not in texts(result)[0] and next_call(texts(result)[0]) is None
    assert texts(result)[-1] != srv.REST_REMINDER


def test_the_rest_is_asked_for_in_the_same_language(clip, whisper):
    """Another language is another transcript: asked without it, Whisper would start a second run."""
    whisper_text = report(clip, language="DE")
    assert next_call(whisper_text) == {"path": str(clip), "language": "de", "transcript_from": 0}
    whisper.hears((0, 1, "Eins."))
    assert next_call(report(clip, language="de"))["language"] == "de"
    assert "Eins." in report(clip, transcript_from=0)  # the model left the language out
    assert whisper.runs == ["de"]


def test_a_left_out_language_means_the_detected_one_if_that_was_asked_for(clip, whisper):
    watch(clip)
    watch(clip, language="de")
    whisper_runs = list(whisper.runs)
    report(clip, transcript_from=0)
    assert whisper.runs == whisper_runs == [None, "de"]
    whisper.ends()
    whisper.ends()
    finished()
    assert "language en, 90% sure" in report(clip, transcript_from=0)


def test_the_language_the_report_names_is_no_reason_to_start_again(clip, whisper, monkeypatch):
    """It says which language Whisper found, so the model may add that to the call for the rest."""
    watch(clip)
    whisper.hears((0, 1, "One."))
    assert "language en" in report(clip, transcript_from=0)
    assert "One." in report(clip, transcript_from=0, language="en")
    whisper.ends()
    finished()
    assert "One." in report(clip, transcript_from=0, language="en")
    monkeypatch.setattr(background, "_jobs", {})  # half an hour later only the cache knows
    for _ in range(2):
        assert "One." in report(clip, transcript_from=0, language="en")
    assert whisper.runs == [None]


def test_another_language_than_the_one_found_is_another_transcript(clip, whisper):
    watch(clip)
    report(clip, transcript_from=0, language="en")
    report(clip, transcript_from=0, language="de")
    assert whisper.runs == [None, "de"]
    whisper.hears((0, 1, "Eins."))  # one of the two hears it
    report(clip, transcript_from=0, language="de")
    assert whisper.runs == [None, "de"]
    whisper.ends()
    whisper.ends()


def test_a_transcript_asked_for_in_the_language_found_stays_its_own(clip, whisper):
    """It is whole, while the run that found the language by itself has just begun."""
    watch(clip, language="en")
    whisper.hears((0, 1, "One."))
    whisper.ends()
    finished()
    watch(clip)
    assert "That is the end of the transcript." in report(clip, transcript_from=0.5, language="en")
    assert whisper.runs == ["en", None]


def test_the_rest_comes_from_the_transcript_that_was_asked_for(clip, whisper, monkeypatch):
    """Two whole transcripts differ in their lines, and the rest of one would not go on where the other stopped."""
    for language, line in ((None, "By itself."), ("en", "Told English.")):
        watch(clip, language=language)
        whisper.hears((0, 1, line))
        whisper.ends()
        finished()
    monkeypatch.setattr(background, "_jobs", {})  # only the cache knows
    assert "By itself." in report(clip, transcript_from=0)
    assert "Told English." in report(clip, transcript_from=0, language="en") and whisper.runs == [None, "en"]


def test_two_files_of_the_same_name_keep_their_own_text(clip, cache_env, monkeypatch, tmp_path):
    twins = [tmp_path / folder / "video.mp4" for folder in ("one", "two")]
    for twin in twins:
        twin.parent.mkdir()
        shutil.copy2(clip, twin)

    def transcribe(media, *_args):
        return Transcript("en", 0.9, "small", [Segment(0, 1, f"Heard in {media.parent.name}.")])

    monkeypatch.setattr(srv, "transcribe", transcribe)
    monkeypatch.setattr(background, "_jobs", {})
    for twin in twins * 2:
        assert f"Heard in {twin.parent.name}." in report(twin)


def test_a_link_is_answered_in_time_and_its_rest_comes_from_the_file(clip, whisper, monkeypatch):
    monkeypatch.setattr(srv, "download", lambda *_args: srv.VideoMeta(path=clip, source="a link", caption="Hello"))
    started = time.monotonic()
    first = call("watch_video", {"url": "http://127.0.0.1/clip"})
    assert time.monotonic() - started < 15
    assert images(first) and "Hello" in texts(first)[0] and "NO transcript yet" in texts(first)[0]
    whisper.hears((0, 1, "One."))
    rest = texts(call("watch_file", next_call(texts(first)[0])))[0]
    assert "One." in rest and "Hello" not in rest
    assert whisper.runs == [None]


def test_two_calls_at_once_share_one_run(clip, whisper, monkeypatch):
    monkeypatch.setattr(config, "REPLY_SECONDS", 30)
    reports = []
    calls = [threading.Thread(target=lambda: reports.append(report(clip, frames=1))) for _ in range(2)]
    for thread in calls:
        thread.start()
    whisper.hears((0, 1, "Heard once."))
    whisper.ends()
    for thread in calls:
        thread.join(30)
    assert len(reports) == 2 and all("Heard once." in text for text in reports)
    assert whisper.runs == [None]


def test_a_failure_after_the_first_answer_is_told_once(clip, whisper):
    watch(clip)
    whisper.hears((0, 1, "One."))
    whisper.ends(ValueError("out of tune"))
    finished()
    failed = report(clip, transcript_from=1)
    assert "Transcript: failed (out of tune)." in failed
    assert "end of the transcript" not in failed and next_call(failed) is None
    assert "still at work" in report(clip, transcript_from=1)  # the next call tries again
    assert whisper.runs == [None, None]


@pytest.mark.parametrize("fails", [True, False], ids=["it fails", "nobody asks"])
def test_a_run_that_ends_early_frees_the_sound(clip, whisper, monkeypatch, capsys, fails):
    """Its error waits for a call that may never come, and the frames of the error held the sound of the whole
    video: 110 MB for 20 minutes."""

    made = []

    def load_audio(*_):
        sound = np.ones(1, dtype=np.float32)
        made.append(weakref.ref(sound))
        return sound

    monkeypatch.setattr(tr, "load_audio", load_audio)
    watch(clip)
    assert made[0]() is not None
    monkeypatch.setattr(background, "ABANDON_S", -1)
    line = SimpleNamespace(start=0, end=1, text="Hm.", avg_logprob=-0.1)
    whisper._heard.put(ValueError("out of tune") if fails else line)
    finished()
    told = capsys.readouterr().err
    assert ("transcription failed: ValueError('out of tune')" if fails else "nobody has asked about") in told
    whisper._heard = queue.Queue()  # the line above is in the old one
    gc.collect()
    assert made[0]() is None


def picks_frames(monkeypatch, meanwhile):
    """While a call makes its still frames, `meanwhile` happens."""
    pick = srv._stills

    def stills(*args):
        meanwhile()
        return pick(*args)

    monkeypatch.setattr(srv, "_stills", stills)


def test_whisper_listens_while_the_frames_are_picked(clip, whisper, monkeypatch):
    """Regression: it began when the frames were there, a few seconds later. Of a video of one minute they take one."""
    monkeypatch.setattr(background, "ABANDON_S", -1)  # the frames may take longer than anybody would wait for a line
    began = []

    def meanwhile():
        began.append(list(whisper.runs))
        whisper.hears((0, 1, "While you look."))

    picks_frames(monkeypatch, meanwhile)
    first = watch(clip)
    assert images(first) and "While you look." in texts(first)[0]
    assert began == [[None]] and whisper.runs == [None]


@pytest.fixture
def processes(monkeypatch):
    """Every process that reads a file."""
    begun, start = [], reader._start
    monkeypatch.setattr(reader, "_start", lambda name: begun.append(start(name)) or begun[-1])
    return begun


def test_the_process_for_the_sound_starts_before_the_look_into_the_file(clip, whisper, monkeypatch, processes):
    """Regression: it took 0.1 s more when the look was over. It must read nothing before: the look keeps files out that
    take too much memory or time, and two at once would take twice as much."""
    begun, asked, probe, do = [], [], srv.probe, Helper.do
    monkeypatch.setattr(srv, "probe", lambda path: begun.append(len(processes)) or probe(path))
    monkeypatch.setattr(Helper, "do", lambda self, job, *rest: asked.append((job, processes.index(self))) or do(self, job, *rest))
    watch(clip, transcribe=False)
    assert len(processes) == 1 and begun == [0]
    for seen in (begun, asked, processes):
        seen.clear()
    assert images(watch(clip)) and whisper.runs == [None]
    assert begun == [1] and asked[0] == ("probe", 1) and ("load_audio", 0) in asked[1:] and len(processes) == 2
    watch(clip)  # the transcription goes on
    whisper.ends()
    finished()
    watch(clip)  # the transcript is in the cache
    monkeypatch.setattr(background, "_jobs", {})
    watch(clip)
    assert len(processes) == 5 and all(process._process.returncode is not None for process in processes)


def test_without_sound_its_process_ends_unused(silent_clip, whisper, processes, capsys):
    result = watch(silent_clip)
    assert images(result) and "the file has no audio track" in texts(result)[0] and not background._jobs
    assert len(processes) == 2 and processes[0]._process.returncode is not None and not processes[0].begun
    assert "failed" not in capsys.readouterr().err


def test_a_file_that_is_refused_is_read_once(tmp_path, whisper, processes):
    path = tmp_path / "damaged.mp4"
    path.write_bytes(b"\0" * 4096)
    with pytest.raises(ToolError):
        watch(path)
    assert not background._jobs and len(processes) == 2
    assert not processes[0].begun and all(process._process.returncode is not None for process in processes)


def test_a_process_that_does_not_start_early_is_started_when_it_is_needed(clip, whisper, monkeypatch):
    start, tries = reader._start, []

    def busy(name):
        tries.append(name)
        if len(tries) == 1:
            raise OSError("try again later")
        return start(name)

    monkeypatch.setattr(reader, "_start", busy)
    assert images(watch(clip)) and whisper.runs == [None] and len(tries) == 3


def test_pictures_are_made_smaller_while_whisper_works(clip, whisper, monkeypatch):
    """Regression: that took another 0.2 s when the text was there. Whisper hears nothing before the pictures are being made
    smaller. `patience` ends the test if that never happens; a Mac in CI once needed more than 10 s until then. The call
    waits longer than that for Whisper, or the text would be missing for that reason alone."""
    patience = 120
    monkeypatch.setattr(config, "REPLY_SECONDS", 2 * patience)
    early, asked, fit = threading.Event(), [], srv.fit_pictures

    def fit_pictures(pictures, text, most, made):
        asked.append((len(pictures), made))
        early.set()
        return fit(pictures, text, most, made)

    def speak():
        waited.append(early.wait(patience))
        whisper.hears((0, 1, "All there is."))
        whisper.ends()

    waited: list[bool] = []
    monkeypatch.setattr(srv, "fit_pictures", fit_pictures)
    speaker = threading.Thread(target=speak, daemon=True)
    speaker.start()
    result = watch(clip)
    speaker.join(2 * patience)
    assert "All there is." in texts(result)[0] and waited == [True]
    [(before, made), (after, again)] = asked
    assert before == after == len(images(result)) and made is again


@pytest.mark.parametrize("asked_before", [False, True], ids=["nobody else asked", "another call asked before"])
def test_a_call_that_fails_over_its_frames_leaves_no_work_behind(clip, whisper, monkeypatch, capsys, asked_before):
    if asked_before:
        watch(clip)

    def meanwhile():
        raise OSError("damaged packet")

    picks_frames(monkeypatch, meanwhile)
    with pytest.raises(ToolError, match="damaged packet"):
        watch(clip)
    job = next(iter(background._jobs.values()))
    whisper._heard.put(SimpleNamespace(start=0, end=1, text="Who listens?", avg_logprob=-0.1))
    assert job.waiting == 0 and job.done.wait(0.5 if asked_before else 10) is not asked_before
    if asked_before:
        assert "Who listens?" in report(clip, transcript_from=0)
    else:
        assert "stopped a transcription whose call failed" in capsys.readouterr().err
    assert whisper.runs == [None]


def test_a_call_that_fails_over_its_frames_loads_no_model(clip, cache_env, monkeypatch):
    """It may have to be downloaded first, half a gigabyte for a call that has ended."""
    failed, loaded, read = threading.Event(), [], tr.load_audio

    def load_audio(*args):
        assert failed.wait(10)
        return read(*args)

    def meanwhile():
        raise OSError("damaged packet")

    monkeypatch.setattr(tr, "load_audio", load_audio)
    monkeypatch.setattr(tr, "_model", loaded.append)
    monkeypatch.setattr(background, "_jobs", {})
    picks_frames(monkeypatch, meanwhile)
    with pytest.raises(ToolError, match="damaged packet"):
        watch(clip)
    failed.set()
    finished()
    assert not loaded


def test_a_failure_while_the_frames_are_picked_is_told_with_them(clip, whisper, monkeypatch):
    """Once, and the next call tries again. The frames of the call stay."""

    def meanwhile():
        whisper.ends(ValueError("out of tune"))
        finished()

    picks_frames(monkeypatch, meanwhile)
    monkeypatch.setattr(background, "KEEP_S", -1)  # also where it stays for no time
    failed = watch(clip)
    assert images(failed) and "Transcript: failed (out of tune)." in texts(failed)[0]
    assert whisper.runs == [None]
    assert "still at work" in report(clip, transcript_from=1) and whisper.runs == [None, None]


def test_a_transcription_that_cannot_begin_costs_no_frames(clip, cache_env, monkeypatch, capsys):
    """The threads of a computer can run out."""

    def no_thread(*_args):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(background, "_jobs", {})
    monkeypatch.setattr(background, "_start", no_thread)
    result = watch(clip)
    assert images(result) and "Transcript: failed (can't start new thread)." in texts(result)[0]
    assert "could not begin early" in capsys.readouterr().err


def test_the_search_for_scenes_gets_more_time_while_whisper_listens(clip, whisper, monkeypatch):
    """Both want the processor. In a video of two to five minutes the search ran out of time then, and looked at the
    last part less closely."""
    allowed, pick = [], srv.pick_scenes
    monkeypatch.setattr(srv, "pick_scenes", lambda path, duration, count, slowed: allowed.append(slowed) or pick(path, duration, count, slowed))
    watch(clip)
    whisper.hears((0, 1, "One."))
    whisper.ends()
    finished()
    watch(clip)  # the transcript is in the cache
    watch(clip, transcribe=False)
    assert allowed == [srv.BESIDE_WHISPER, 1.0, 1.0] and whisper.runs == [None]


@pytest.mark.parametrize("arguments", [{"transcribe": False}, {"frames": 0}])
def test_nothing_begins_early_that_is_not_asked_for(clip, whisper, arguments):
    watch(clip, **arguments)
    assert whisper.runs == ([] if "transcribe" in arguments else [None])


def test_work_nobody_asks_about_ends(clip, whisper, monkeypatch, capsys):
    monkeypatch.setattr(background, "ABANDON_S", 0.2)
    watch(clip)
    time.sleep(0.4)
    whisper._heard.put(SimpleNamespace(start=0, end=1, text="Nobody listens.", avg_logprob=-0.1))
    finished()
    assert "nobody has asked about" in capsys.readouterr().err
    monkeypatch.setattr(background, "ABANDON_S", 600)
    whisper._heard = queue.Queue()
    text = report(clip, transcript_from=0)  # not a failure: the work starts anew
    assert "failed" not in text and "NO transcript yet" in text
    assert whisper.runs == [None, None]


@pytest.fixture
def later(monkeypatch):
    """later(seconds): so much more time has passed, for background.py. No test has to be quicker than a slow computer."""
    more = []
    monkeypatch.setattr(background, "time", SimpleNamespace(monotonic=lambda: time.monotonic() + sum(more)))
    return more.append


def test_a_call_that_waits_keeps_the_work_going(clip, whisper, later, monkeypatch):
    """However long: with a high REPLY_SECONDS one call waits for an hour of video."""
    watch(clip)
    monkeypatch.setattr(config, "REPLY_SECONDS", 30)
    reports = []
    waiting = threading.Thread(target=lambda: reports.append(report(clip, transcript_from=0)))
    waiting.start()
    (job,), patience = background._jobs.values(), time.monotonic() + 20
    while not job.waiting and time.monotonic() < patience:
        time.sleep(0.01)
    later(background.ABANDON_S + 1)
    whisper.hears((0, 1, "Still wanted."))
    whisper.ends()
    waiting.join(30)
    assert "Still wanted." in reports[0] and whisper.runs == [None]


def test_every_question_keeps_the_work_going(clip, whisper, later):
    for _ in range(3):
        report(clip, transcript_from=0)
        later(background.ABANDON_S * 0.9)
    whisper.hears((0, 1, "Still wanted."))
    assert "Still wanted." in report(clip, transcript_from=0) and whisper.runs == [None]


def test_a_transcript_with_unchecked_places_is_not_made_again_for_its_rest(clip, cache_env, monkeypatch):
    """It is not cached, so that a later call may check them; the calls for its rest are no such call."""
    runs = []

    def transcribe(*_args):
        runs.append(1)
        return Transcript("en", 0.9, "small", [Segment(0, 1, "One."), Segment(1, 2, "Two.")], unchecked=2)

    monkeypatch.setattr(srv, "transcribe", transcribe)
    monkeypatch.setattr(background, "_jobs", {})
    assert "2 places" in report(clip)
    assert "Two." in report(clip, transcript_from=1)
    assert runs == [1]
    monkeypatch.setattr(background, "KEEP_S", 0)
    report(clip)
    assert runs == [1, 1]


def test_a_failed_check_is_tried_again(clip, cache_env, monkeypatch):
    runs = []

    def transcribe(*_args):
        runs.append(1)
        return Transcript("en", 0.9, "small", [Segment(0, 1, "One.")], unchecked=None)

    monkeypatch.setattr(srv, "transcribe", transcribe)
    monkeypatch.setattr(background, "_jobs", {})
    for _ in range(2):
        assert "Please try again" in report(clip)
    assert runs == [1, 1]


def test_the_search_for_missed_speech_brings_its_lines_later(clip, whisper, monkeypatch):
    """The text is there to the end, but lines a second pass finds belong anywhere in it."""
    searching = threading.Event()

    def second_pass(*_args):
        assert searching.wait(30)
        return [Segment(0.5, 0.9, "Dazwischen.", language="de")], [Missed(1.0, 1.2)], 0

    monkeypatch.setattr(tr, "_checked", lambda _audio: True)
    monkeypatch.setattr(tr, "_second_pass", second_pass)
    watch(clip)
    whisper.hears((0, 0.5, "One."), (1.2, 2, "Two."))
    whisper.ends()
    text = report(clip)
    assert "reaches the end, but the search for speech it left out is still running" in text
    assert "NOT complete:" not in text and next_call(text) == {"path": str(clip), "transcript_from": 2}
    searching.set()
    finished()
    text = report(clip, transcript_from=2)
    assert "(de?) Dazwischen." in text and "One." not in text and "Two." not in text
    assert "no text for speech at 0:01–0:01" in text


def test_a_start_on_the_cpu_after_the_gpu_failed_begins_the_text_anew(clip, whisper, monkeypatch):
    monkeypatch.setattr(tr, "_gpu_unusable", False)
    watch(clip)
    whisper.hears((0, 0.6, "GPU."))
    assert "GPU." in report(clip)
    whisper.ends(RuntimeError("CUDA failed with error out of memory"))
    whisper.hears((0, 0.5, "CPU."))
    text = report(clip)
    assert "CPU." in text and "GPU." not in text
    whisper.hears((0.5, 1, "And the rest."))
    assert "And the rest." in report(clip, transcript_from=0.6)  # another cut of the lines leaves no gap


def test_a_transcript_that_does_not_fit_goes_on_in_the_next_call(clip, cache_env, monkeypatch):
    """An hour of speech: the report was cut, and nothing could show the end of it."""
    lines = [Segment(n / 2, (n + 1) / 2, f"{n} " + "x" * 20_000) for n in range(4)]
    monkeypatch.setattr(srv, "transcribe", lambda *_args: Transcript("de", 1.0, "small", lines))
    monkeypatch.setattr(background, "_jobs", {})
    first = report(clip, language="de")
    assert "transcript cut after 60000 characters" in first and "\n0:00–0:01 1 xx" in first and " 2 xx" not in first
    assert "NOT complete: it stops at 0:01 of 0:04, because this answer is full" in first
    asked = next_call(first)
    assert asked == {"path": str(clip), "language": "de", "transcript_from": 1.0}
    last = texts(call("watch_file", asked))[0]
    assert " 1 xx" not in last and "\n0:01 2 xx" in last and "\n0:01–0:02 3 xx" in last and next_call(last) is None


@pytest.fixture
def link(media_site, clip, tmp_path):  # noqa: F811
    """A page whose only file has this ending: a podcast, or a video in an older format."""

    def make(ending):
        made = tmp_path / f"made.{ending}"
        only_sound = [] if ending in ("flv", "ts") else ["-vn"]
        rate = "48000" if ending == "opus" else "44100"  # each of them takes only some
        command = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(clip), *only_sound, "-ar", rate, str(made)]
        subprocess.run(command, check=True)
        media_site.put(f"talk.{ending}", made)
        codecs = {"vcodec": "none"} if only_sound else {}
        media_site.pages["talk"] = lambda _ie, base: {
            "id": "talk", "title": "A talk",
            "formats": [{"format_id": "0", "url": f"{base}/talk.{ending}", "ext": ending, **codecs}],
        }  # fmt: skip
        return media_site.page("talk")

    return make


def of(link, **arguments):
    return texts(call("watch_video", {"url": link, **arguments}))[0]


@pytest.mark.parametrize("ending", ["m4a", "mp3", "opus", "ogg", "flac", "wav", "flv", "ts", "rm"])
def test_the_rest_of_a_download_comes_whatever_its_ending(link, whisper, monkeypatch, ending):
    """watch_file takes a list of endings, and a link can lead to any other, as to the .rm of an old page."""
    asked = next_call(of(link(ending)))
    monkeypatch.setattr(dl, "_answered", {})  # as after a restart of the server
    assert asked["path"].endswith(f".{ending}")
    whisper.hears((0, 1, "One."))
    assert "One." in texts(call("watch_file", asked))[0]
    assert whisper.runs == [None], "the same run"
    if ending in ("flv", "ts"):
        assert len(images(call("frames_at", {"path": asked["path"], "seconds": [1]}))) == 1


def test_subtitles_of_the_site_are_not_fetched_while_whisper_listens(media_site, whisper, clip):  # noqa: F811
    """They take the place of a transcript that failed (extras.py). One that is not ready yet has not failed, and
    fetching them would cost each of the calls up to 30 seconds on top."""
    media_site.put("talk.mp4", clip)
    (media_site.root / "talk.vtt").write_text("WEBVTT\n\n00:00.000 --> 00:01.000\nWritten.\n", encoding="utf-8")
    media_site.pages["talk"] = lambda _ie, base: {
        "id": "talk", "title": "A talk", "url": f"{base}/talk.mp4", "ext": "mp4",
        "subtitles": {"en": [{"url": f"{base}/talk.vtt", "ext": "vtt"}]},
    }  # fmt: skip
    link = media_site.page("talk")
    assert "There is NO transcript yet" in of(link) and "/talk.vtt" not in media_site.requests
    whisper.ends(RuntimeError("no speech recognition today"))
    finished()
    last = of(link)
    assert "Written." in last and media_site.requests.count("/talk.vtt") == 1


def test_no_other_file_gets_in_that_way(link, whisper, cache_env, tmp_path):
    """Only what reel-lens fetched itself, where it put it and as it left it. A name or a place proves nothing."""
    path = Path(next_call(of(link("rm")))["path"]).expanduser()
    refused = "Not a supported video file"

    def refuses(file):
        with pytest.raises(ToolError, match=refused):
            call("watch_file", {"path": str(file)})
        with pytest.raises(ToolError, match=refused):
            call("frames_at", {"path": str(file), "seconds": [0]})

    elsewhere = tmp_path / "videos" / path.name
    elsewhere.parent.mkdir()
    shutil.copy2(path, elsewhere)
    shutil.copy2(f"{path}.lock", f"{elsewhere}.lock")  # a proof counts only in the folder it was written for
    refuses(elsewhere)
    beside = path.with_name("mine.rm")
    shutil.copy2(path, beside)
    refuses(beside)
    shutil.copy2(f"{path}.lock", f"{beside}.lock")  # a proof of another file
    refuses(beside)
    beside.unlink()
    if sys.platform != "win32":
        beside.symlink_to(path)
        refuses(beside)
    path.write_bytes(path.read_bytes() + b"x")  # another file in its place
    refuses(path)


def test_a_download_without_a_proof_is_taken_from_the_report_that_named_it(link, whisper, monkeypatch):
    """Versions before 0.5.2 wrote no proof, and their files stay in the cache."""
    page = link("rm")
    path = Path(next_call(of(page))["path"]).expanduser()
    Path(f"{path}.lock").write_bytes(b"")
    monkeypatch.setattr(dl, "_answered", {})
    with pytest.raises(ToolError, match="Not a supported video file"):
        call("watch_file", {"path": str(path)})
    asked = next_call(of(page))
    whisper.hears((0, 1, "One."))
    assert "One." in texts(call("watch_file", asked))[0]


@pytest.mark.parametrize("wrong", [-1, float("nan"), float("inf")])
def test_transcript_from_must_be_a_moment(clip, cache_env, wrong):
    with pytest.raises(ToolError, match="transcript_from must be a number of seconds"):
        watch(clip, transcript_from=wrong)


def test_transcript_from_needs_the_transcript(clip, silent_clip, cache_env):
    with pytest.raises(ToolError, match="leave out transcribe=false"):
        watch(clip, transcript_from=1, transcribe=False)
    assert "Transcript: the file has no audio track" in report(silent_clip, transcript_from=1)


def test_no_tool_asks_for_more_than_before():
    """Only the link and the path are required; transcript_from is not, nor are the moments since there is `between`."""
    required = {tool.name: tool.input_schema["required"] for tool in anyio.run(srv.server.list_tools)}
    assert required == {"watch_video": ["url"], "watch_file": ["path"], "frames_at": ["path"]}
    assert "transcript_from" in schemas()["watch_file"]


@pytest.fixture
def pieces(monkeypatch):
    """The clip of 4 s is long enough for two pieces of about 2 s. Old PyAV versions find 32 ms more in it."""
    monkeypatch.setattr(long_audio, "LONGEST_S", 2.1)
    monkeypatch.setattr(long_audio, "REACH_S", 0.5)
    monkeypatch.setattr(long_audio, "_pause", lambda audio: len(audio))


def _one_piece_heard(clip, whisper, language=None):
    """The first piece is heard to its end, and one line of the second."""
    watch(clip, **({"language": language} if language else {}))
    whisper.hears((0, 1, "First piece."))
    whisper._heard.put(None)
    whisper.hears((0, 1, "Second piece, unfinished."))
    text = report(clip, transcript_from=0)
    assert "\n0:00–0:01 First piece.\n0:02–0:03 Second piece, unfinished." in text and "it stops at 0:03" in text


@pytest.mark.parametrize("why", ["nobody asks", "it fails"])
@pytest.mark.parametrize("asks_for", [None, "en"])
def test_a_long_recording_goes_on_behind_what_was_heard(clip, whisper, pieces, monkeypatch, why, asks_for):
    """After a pause of ten minutes, three hours of talk began again at zero, half an hour of work later."""
    _one_piece_heard(clip, whisper)
    if why == "nobody asks":
        monkeypatch.setattr(background, "ABANDON_S", -1)
        whisper._heard.put(SimpleNamespace(start=1, end=2, text="Nobody listens.", avg_logprob=-0.1))
        finished()
        monkeypatch.setattr(background, "ABANDON_S", 600)
        monkeypatch.setattr(background, "KEEP_S", 0)  # as after a longer pause
    else:
        whisper.ends(RuntimeError("out of tune"))
        finished()
        assert "failed (out of tune)" in report(clip, transcript_from=0)
    whisper._heard = queue.Queue()

    # The report has named the language Whisper found, so the call may name it too.
    text = report(clip, transcript_from=0, **({"language": asks_for} if asks_for else {}))
    assert "\n0:00–0:01 First piece." in text and "unfinished" not in text and "still at work" in text
    whisper.hears((0, 1, "Second piece."))
    whisper.ends()
    finished()
    text = report(clip, transcript_from=0)
    assert "\n0:00–0:01 First piece.\n0:02–0:03 Second piece." in text and "end of the transcript" in text
    assert whisper.runs == [None, None, None] and "90% sure" in text


def test_what_was_heard_is_given_up_after_a_day(clip, whisper, pieces, monkeypatch):
    """Where the cache can't be written to, it is only in the memory."""
    monkeypatch.setattr(tr, "_write", lambda *_: False)
    _one_piece_heard(clip, whisper)
    whisper.ends(RuntimeError("out of tune"))
    finished()
    assert "failed" in report(clip, transcript_from=0)
    monkeypatch.setattr(background, "KEEP_PIECES_S", -1)
    whisper._heard = queue.Queue()
    text = report(clip, transcript_from=0)
    assert "First piece" not in text and "NO transcript yet" in text
    whisper.ends()  # both pieces of the new run
    whisper.ends()


def _on_disk(cache_env) -> list[str]:
    return sorted(path.name.split("-", 2)[2] for path in (cache_env / "transcripts").iterdir())


def _server_ends(whisper):
    """What a run has in the memory is gone, as after the user closed the app."""
    whisper.ends(RuntimeError("closed"))
    finished()
    background._jobs.clear()
    whisper._heard = queue.Queue()


@pytest.mark.parametrize("asked,asks_for", [(None, None), (None, "en"), ("en", "en")])
def test_a_long_recording_survives_the_end_of_the_app(clip, whisper, pieces, cache_env, asked, asks_for):
    """An hour of work on a recording of twelve hours was lost when the user closed the app."""
    _one_piece_heard(clip, whisper, asked)
    assert _on_disk(cache_env) == [f"small-{asked or 'auto'}.unfinished.json"]
    _server_ends(whisper)

    text = report(clip, transcript_from=0, **({"language": asks_for} if asks_for else {}))
    assert "0:00–0:01 First piece." in text and "unfinished" not in text and "still at work" in text
    whisper.hears((0, 1, "Second piece."))
    whisper.ends()
    finished()
    text = report(clip, transcript_from=0)
    assert "0:00–0:01 First piece.\n0:02–0:03 Second piece." in text and "end of the transcript" in text
    assert "90% sure" in text or asked
    assert len(whisper.runs) == 3, "the first piece was heard once"
    assert _on_disk(cache_env) == [f"small-{asked or 'auto'}.json"]


def test_what_was_heard_in_one_language_is_no_part_of_another(clip, whisper, pieces):
    _one_piece_heard(clip, whisper)
    _server_ends(whisper)
    text = report(clip, transcript_from=0, language="de")
    assert "First piece" not in text and "NO transcript yet" in text
    whisper.ends()  # both pieces of the new run
    whisper.ends()


def test_the_pace_before_the_end_of_the_app_counts(clip, whisper, pieces):
    _one_piece_heard(clip, whisper)
    job = next(iter(background._jobs.values()))
    job.progress.listened_s = 290.0
    job.progress.save(job.progress)
    _server_ends(whisper)
    assert "about 15 min more" in report(clip, transcript_from=0)


def test_what_another_server_heard_beyond_this_one_counts(clip, whisper, pieces, cache_env):
    """Claude Desktop runs reel-lens twice. The first one stops, the second goes on and ends; then the first is asked."""
    _one_piece_heard(clip, whisper)
    whisper.ends(RuntimeError("out of tune"))
    finished()
    assert "failed" in report(clip, transcript_from=0)
    path = next((cache_env / "transcripts").iterdir())
    further = tr._cached_pieces.validate_json(path.read_bytes())
    lines = [*further.segments, Segment(2.5, 3.0, "By the other.")]
    path.write_bytes(tr._cached_pieces.dump_json(replace(further, segments=lines, heard_to=3 * 16000)))
    whisper._heard = queue.Queue()
    assert "First piece.\n0:02–0:03 By the other." in report(clip, transcript_from=0)


@pytest.mark.parametrize(
    "damage",
    [
        lambda data: data[: len(data) // 2],
        lambda data: b"",
        lambda data: data.replace(b'"heard_to":33600', b'"heard_to":0'),
        lambda data: data.replace(b'"heard_to":33600', b'"heard_to":"33600"'),
        lambda data: data.replace(b'"start":0.0', b'"start":-1.0'),
        lambda data: data.replace(b'"language_probability":0.9', b'"language_probability":9.0'),
        lambda data: re.sub(rb'"listened_s":[^,]+', b'"listened_s":-1.0', data),
        lambda data: data.replace(b'"language":"en"', b'"language":"/en"'),
        lambda data: data.replace(b'"heard_to"', b'"more":1,"heard_to"'),
        lambda data: data.replace(b'"heard_to":33600', b'"heard_to":%d' % (24 * 3600 * 16000 + 1)),
        lambda data: data.replace(b'"heard_to":33600', b'"heard_to":' + b"9" * 400),
        lambda data: data.replace(b'"language":"en"', b'"language":"en\\n"'),
        lambda data: data.replace(b'"language":null', b'"language":"en"'),
    ],
    ids=[
        "cut off", "empty", "nothing heard", "no number", "a time", "a probability", "a pace", "a language", "a field",
        "beyond a day", "beyond all numbers", "a language and a line", "a line with a language",
    ],
)
def test_damaged_pieces_are_heard_anew(clip, whisper, pieces, cache_env, damage):
    _one_piece_heard(clip, whisper)
    path = next((cache_env / "transcripts").iterdir())
    whole = path.read_bytes()
    _server_ends(whisper)
    path.write_bytes(damage(whole))
    assert path.read_bytes() != whole
    text = report(clip, transcript_from=0)
    assert "First piece" not in text and "NO transcript yet" in text
    whisper.ends()  # both pieces of the new run
    whisper.ends()


def test_pieces_longer_than_the_sound_are_heard_anew(clip, whisper, pieces, cache_env):
    """A single line was taken for all that is said, and stayed in the cache as a whole transcript."""
    _one_piece_heard(clip, whisper)
    path = next((cache_env / "transcripts").iterdir())
    whole = path.read_bytes()
    _server_ends(whisper)
    path.write_bytes(whole.replace(b'"heard_to":33600', b'"heard_to":96000'))
    for said in ("All of it.", None, "Its end.", None):
        whisper._heard.put(said and SimpleNamespace(start=0, end=1, text=said, avg_logprob=-0.1))
    report(clip, transcript_from=0)
    finished()
    text = report(clip, transcript_from=0)
    assert "0:00–0:01 All of it.\n0:02–0:03 Its end." in text and "First piece" not in text


def test_pieces_are_never_taken_for_a_whole_transcript(clip, whisper, pieces, cache_env):
    """Not even by their content, under the name of a whole one."""
    _one_piece_heard(clip, whisper)
    path = next((cache_env / "transcripts").iterdir())
    assert tr._load_cached(path) is None
    assert path in tr.cached_transcripts(srv._settings(), clip)  # so the cleanup deletes them with the download
    assert cache._transcripts(path.parent) == [path]  # and --clear-cache as well


@pytest.mark.parametrize("fails", ["replace", "unlink"])
def test_a_disk_that_fails_costs_no_transcript(clip, whisper, pieces, cache_env, monkeypatch, capsys, fails):
    """A full disk, or on Windows another program that has the file open."""
    real = getattr(Path, fails)

    def fail(path, *args, **kwargs):
        if "unfinished" in f"{path}{args}":
            raise PermissionError("in use")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(Path, fails, fail)
    _one_piece_heard(clip, whisper)
    whisper.ends()
    finished()
    assert "Second piece" in report(clip, transcript_from=0)
    assert "small-auto.json" in _on_disk(cache_env) and "in use" in capsys.readouterr().err


def test_a_call_that_fails_over_its_frames_keeps_what_was_heard(clip, whisper, pieces, monkeypatch):
    """Of three hours it may be all but the end."""
    _one_piece_heard(clip, whisper)
    monkeypatch.setattr(background, "ABANDON_S", -1)
    whisper._heard.put(SimpleNamespace(start=1, end=2, text="Nobody listens.", avg_logprob=-0.1))
    finished()

    def meanwhile():
        raise OSError("damaged packet")

    whisper._heard = queue.Queue()
    picks_frames(monkeypatch, meanwhile)
    with pytest.raises(ToolError, match="damaged packet"):
        watch(clip)
    whisper._heard.put(SimpleNamespace(start=0, end=1, text="Nobody listens.", avg_logprob=-0.1))
    finished()
    monkeypatch.setattr(background, "ABANDON_S", 600)
    whisper._heard = queue.Queue()
    text = report(clip, transcript_from=0)
    assert "0:00–0:01 First piece." in text and "still at work" in text
    whisper.ends()


def test_two_calls_after_a_break_share_the_run_that_goes_on(clip, whisper, pieces, monkeypatch):
    _one_piece_heard(clip, whisper)
    monkeypatch.setattr(background, "ABANDON_S", -1)
    whisper._heard.put(SimpleNamespace(start=1, end=2, text="Nobody listens.", avg_logprob=-0.1))
    finished()
    monkeypatch.setattr(background, "ABANDON_S", 600)
    monkeypatch.setattr(config, "REPLY_SECONDS", 30)
    whisper._heard = queue.Queue()
    reports = []
    calls = [threading.Thread(target=lambda: reports.append(report(clip, transcript_from=0))) for _ in range(2)]
    for thread in calls:
        thread.start()
    whisper.hears((0, 1, "Second piece."))
    whisper.ends()
    for thread in calls:
        thread.join(30)
    assert len(reports) == 2 and all("First piece" in text and "Second piece." in text for text in reports)
    assert len(whisper.runs) == 3


def test_the_time_left_counts_the_work_before_the_break(clip, whisper, pieces):
    _one_piece_heard(clip, whisper)
    job = next(iter(background._jobs.values()))
    assert job.progress.heard_to == round(2.1 * 16000) and job.progress.kept == 1
    job.progress.listened_s = 290.0
    whisper.ends(RuntimeError("out of tune"))
    finished()
    report(clip, transcript_from=0)
    whisper._heard = queue.Queue()
    # A second of the four was heard in 290 s.
    assert "about 15 min more" in report(clip, transcript_from=0)


@pytest.mark.parametrize("fits,reason", [(None, "REEL_LENS_MAX_MINUTES sets more"), (3, "closing other apps")])
def test_a_transcript_that_stops_early_says_where_and_why(clip, whisper, pieces, monkeypatch, fits, reason):
    """An audiobook of 20 hours filled 9 GB; now its first hours are transcribed, and nobody takes them for all of it."""
    monkeypatch.setattr(long_audio, "seconds_that_fit", lambda _needed: fits or 10**6)
    if not fits:
        settings = replace(srv._settings(), max_duration_s=3)
        monkeypatch.setattr(srv, "_settings", lambda: settings)
        monkeypatch.setattr(config, "LONGEST_SOUND_S", 0)
    watch(clip)
    whisper.hears((0, 1, "Heard."))
    for text in (report(clip, transcript_from=0), report(clip)):
        assert "it stops at 0:01 of 0:03" in text
        assert "covers ONLY the first 0:03 of the sound" in text and reason in text
        assert "don't say what is or isn't said after 0:03" in text
    whisper.ends()
    whisper.ends()
    finished()
    text = report(clip)
    assert "covers ONLY the first 0:03" in text and reason in text and "NOT complete" not in text


@pytest.mark.parametrize("keeps", [600.0, -1.0, "a new server"])  # the next call comes within ten minutes, or later
def test_a_transcript_cut_for_want_of_memory_goes_on_when_there_is_more(clip, whisper, pieces, monkeypatch, keeps):
    """The report says that closing other apps helps, but for ten minutes the same short transcript came again, and
    after that all of it was heard anew."""
    monkeypatch.setattr(background, "KEEP_S", keeps if isinstance(keeps, float) else 600.0)
    fits = [2.0]
    monkeypatch.setattr(long_audio, "LONGEST_S", 1.0)
    monkeypatch.setattr(long_audio, "REACH_S", 0.2)
    monkeypatch.setattr(long_audio, "seconds_that_fit", lambda _needed: fits[0])
    monkeypatch.setattr(config, "REPLY_SECONDS", 30)
    heard = []

    class Hears:
        def transcribe(self, audio, **_how):
            heard.append(len(audio))
            line = SimpleNamespace(start=0, end=len(audio) / 16000, text=f"piece {len(heard)}", avg_logprob=-0.1)
            return iter([line]), SimpleNamespace(language="en", language_probability=0.9)

    monkeypatch.setattr(tr, "_model", lambda _settings: Hears())
    assert "covers ONLY the first 0:02" in report(clip)
    first = heard.copy()
    for fits[0] in (3.0, 0):  # not much more, or even less: the free memory goes up and down by itself
        assert "covers ONLY the first 0:02" in report(clip) and heard == first

    if keeps == "a new server":
        background._jobs.clear()
    fits[0] = 10**6
    text = report(clip)
    # The last piece ended where the memory did, maybe within a word, so it is heard again.
    assert "ONLY" not in text and "piece 1" in text and f"piece {len(first)}" not in text
    assert sum(first[:-1]) + sum(heard[len(first) :]) == len(tr.load_audio(clip))  # nothing left out, nothing twice
    asked = len(heard)
    assert "ONLY" not in report(clip) and len(heard) == asked


def test_the_time_told_for_a_very_long_file_ends_at_the_limit():
    media = MediaInfo(20 * 3600.0, has_video=False, has_audio=True)
    text = render(source="book.m4b", media=media, frames=[], unfinished=background.Unfinished(), longest=4 * 3600)
    assert "For 4:00:00 of video it takes about 20 to 60 min" in text


def test_the_report_gets_the_limit_of_the_settings(clip, whisper, monkeypatch):
    given = {}
    monkeypatch.setattr(srv, "render", lambda **facts: given.update(facts) or render(**facts))
    watch(clip)
    assert given["longest"] == 12 * 3600


def test_a_full_answer_counts_up_to_where_the_transcript_stops():
    lines = [Segment(n * 3.0, n * 3.0 + 3, "word " * 20) for n in range(4800)]
    transcript = Transcript("en", 0.9, "small", lines, stopped=tr.Stopped(14400.0, "length"))
    text = render(source="book.m4b", media=MediaInfo(20 * 3600.0, False, True), frames=[], transcript=transcript)
    assert re.search(r"it stops at [\d:]+ of 4:00:00, because this answer is full", text)
    assert "covers ONLY the first 4:00:00 of the sound" in text


@pytest.mark.parametrize("minutes, helps", [(240, True), (config.LONGEST_MINUTES, False)])
def test_the_report_names_the_setting_only_where_it_helps(minutes, helps):
    """REEL_LENS_MAX_MINUTES has an end itself."""
    transcript = Transcript("en", 0.9, "small", [], stopped=tr.Stopped(minutes * 60.0, "length"))
    text = render(source="book.m4b", media=MediaInfo(30 * 3600.0, False, True), frames=[], transcript=transcript)
    assert f"covers ONLY the first {minutes // 60}:00:00 of the sound" in text
    assert (f"REEL_LENS_MAX_MINUTES sets more, up to {config.LONGEST_MINUTES})" in text) == helps == ("REEL_LENS_MAX_MINUTES" in text)


@pytest.mark.parametrize(
    "work, given, noted", [(lambda: "text", "text", ""), (lambda: None, None, ""), (lambda: 1 / 0, None, "ZeroDivisionError")]
)
def test_a_wait_gives_what_the_work_does_in_time(work, given, noted, capsys):
    assert background.within(20, work) == given
    said = capsys.readouterr().err
    assert noted in said if noted else not said


def test_a_wait_gives_the_work_all_of_its_time():
    """Not a tenth of it: each of the site's subtitle files has ten seconds."""
    assert background.within(10, lambda: time.sleep(1.1) or "there") == "there"


def test_a_wait_ends_while_the_work_goes_on(capsys):
    go_on, done = threading.Event(), threading.Event()
    assert background.within(0.05, lambda: go_on.wait(20) and done.set()) is None
    assert "gave up on a fetch after 0.05 s" in capsys.readouterr().err and not done.is_set()
    go_on.set()
    assert done.wait(20)
