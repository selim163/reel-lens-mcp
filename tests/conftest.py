from __future__ import annotations

import ipaddress
import json
import os
import socket
import stat
import threading
import time
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import pytest
from _pytest.runner import runtestprotocol  # once more, as the plugin pytest-rerunfailures does it

from reel_lens import addresses

addresses._watch.__cantrace__ = True  # an audit hook: without this, coverage sees nothing of what it does


def pytest_make_parametrize_id(val, argname):
    """A long value stands in the name of its test by the name of its argument, as in pytest 9. Older ones write all of it
    out, and Windows takes no more than 32,767 characters where pytest puts the name (PYTEST_CURRENT_TEST)."""
    return argname if isinstance(val, (str, bytes)) and len(val) > 100 else None


RED = (220, 30, 30)
BLUE = (30, 30, 220)


def sound_of(path: Path, most_s: float = 8 * 3600):
    """What reader.load_audio gives, decoded in this process, where the changes of a test hold."""
    from reel_lens import long_audio, transcribe

    sound = long_audio.Sound(long_audio.Limit(most_s))
    for samples in transcribe.decode_audio(path, most_s):
        sound.add(samples)
    return sound.whole()


def make_video(
    path: Path,
    *,
    seconds: float = 4.0,
    fps: int = 10,
    size: tuple[int, int] = (180, 320),
    with_video: bool = True,
    with_audio: bool = True,
    speech_wav: Path | None = None,
) -> Path:
    """Vertical test clip: red for the first half, blue for the second, with a 440 Hz tone or a WAV."""
    import av
    import numpy as np
    from PIL import Image

    with av.open(str(path), mode="w") as out:
        if with_video:
            vstream = out.add_stream("mpeg4", rate=fps)
            vstream.width, vstream.height = size
            vstream.pix_fmt = "yuv420p"
        if with_audio:
            astream = out.add_stream("aac", rate=16000)
            astream.layout = "mono"

        if with_video:
            for i in range(int(seconds * fps)):
                color = RED if i < seconds * fps / 2 else BLUE
                frame = av.VideoFrame.from_image(Image.new("RGB", size, color))
                for packet in vstream.encode(frame):
                    out.mux(packet)
            for packet in vstream.encode():
                out.mux(packet)

        if with_audio:
            if speech_wav is not None:
                with av.open(str(speech_wav)) as src:
                    resampler = av.AudioResampler(format="fltp", layout="mono", rate=16000)
                    samples = np.concatenate(
                        [r.to_ndarray()[0] for f in src.decode(audio=0) for r in resampler.resample(f)]
                    )
            else:
                t = np.arange(int(seconds * 16000)) / 16000
                samples = (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
            pts = 0
            for start in range(0, len(samples), 1024):
                chunk = samples[start : start + 1024].astype(np.float32).reshape(1, -1)
                frame = av.AudioFrame.from_ndarray(chunk, format="fltp", layout="mono")
                frame.sample_rate = 16000
                frame.pts = pts
                frame.time_base = Fraction(1, 16000)
                pts += chunk.shape[1]
                for packet in astream.encode(frame):
                    out.mux(packet)
            for packet in astream.encode():
                out.mux(packet)
    return path


def with_empty_packets(source: Path, path: Path, *, keep_empty: bool = True) -> Path:
    """Copy the tracks of `source` into `path` (NUT or Ogg, which keep empty packets) and make every third
    packet empty, or leave it out with `keep_empty=False`. Video keyframes stay, so every picture decodes."""
    import av

    with av.open(str(source)) as src, av.open(str(path), mode="w") as out:
        tracks = [s for s in src.streams if s.type in ("video", "audio")]
        copies = {s.index: out.add_stream_from_template(s) for s in tracks}
        counts = dict.fromkeys(copies, 0)
        for packet in src.demux(tracks):
            if not packet.size:
                continue  # PyAV's end-of-stream packets
            index = packet.stream.index
            counts[index] += 1
            if counts[index] % 3 == 0 and (packet.stream.type == "audio" or not packet.is_keyframe):
                if not keep_empty:
                    continue
                empty = av.Packet(0)
                empty.pts, empty.dts, empty.time_base = packet.pts, packet.dts, packet.time_base
                packet = empty
            packet.stream = copies[index]
            out.mux(packet)
    return path


def empty_packets(path: Path, kind: str) -> int:
    """How many empty packets with data the first `kind` track of `path` holds (the kind decoders refuse)."""
    import av

    with av.open(str(path)) as media:
        return sum(1 for packet in media.demux(**{kind: 0}) if not packet.size and packet.buffer_ptr)


STILL_S = 0.075  # a machine that lets a process wait this much longer than asked is only inexact


def heartbeat(seen, clock=time.perf_counter, nap=time.sleep, every=0.01, worked=time.process_time) -> None:
    """Until seen.done: keeps in seen.held_up how much later than asked the longest of its short waits
    came back, which is how long this whole process stood still. In seen.stopped the time the process computed
    meanwhile (`worked`) doesn't count: then code of its own kept the interpreter to itself, not the machine. seen.lost is
    the sum of those standstills.

    The pages of a test site measure only their own pauses. Before a page's first piece, between two requests and while
    one is silent no page measures, and a machine that is held up there keeps the bytes back just the
    same. The clock and the wait are the real ones (taken when this file is read), whatever a test puts in
    their place.
    """
    while not seen.done.is_set():
        due, before = clock() + every, worked()
        nap(every)
        late = clock() - due
        seen.held_up = max(seen.held_up, late)
        still = late - (worked() - before)
        if still > seen.stopped:  # not max(): files_too() could write between its call and this line
            seen.stopped = still
        if still > STILL_S:
            seen.lost += still


def files_too(seen, monkeypatch, clock=time.perf_counter, worked=time.process_time) -> None:
    """From now on a file that takes long to close or to delete counts in seen.stopped like a standstill.

    Then only the thread that does it waits, and the heartbeat sees nothing: in CI on Windows closing a lock file once took
    two seconds instead of a fraction of a millisecond (run 52750777908). reel-lens can't shorten that, and nothing of its
    own is in it: what the process computed meanwhile doesn't count, nor does closing a pipe, whose other end can be ours.
    """

    def timed(call, counts):
        def one(*args, **options):
            if not counts(*args):
                return call(*args, **options)
            began, before = clock(), worked()
            try:
                return call(*args, **options)
            finally:
                still = clock() - began - (worked() - before)
                if still > seen.stopped:
                    seen.stopped = still

        return one

    def a_file(fd=-1) -> bool:
        try:
            return stat.S_ISREG(os.fstat(fd).st_mode)
        except OSError:
            return False

    monkeypatch.setattr(os, "close", timed(os.close, a_file))
    for name in ("remove", "rmdir", "unlink"):
        monkeypatch.setattr(os, name, timed(getattr(os, name), lambda *path: True))


@pytest.fixture
def machine(monkeypatch):
    """What heartbeat() and files_too() keep, for undisturbed()."""
    seen = SimpleNamespace(done=threading.Event(), held_up=0.0, stopped=0.0, lost=0.0)
    files_too(seen, monkeypatch)
    threading.Thread(target=heartbeat, args=(seen,), daemon=True).start()
    yield seen
    seen.done.set()


def undisturbed(seen, attempt, failures=AssertionError):
    """What attempt(n) returns, where it has to be quick on a real clock.

    When the machine stands still meanwhile, the clock runs on and nothing else does. A try that failed then says nothing
    about reel-lens, so it is made again, at most twice. One that failed although this process was let run
    (seen.stopped) fails at once, and so does the third.
    """
    for n in range(3):
        seen.stopped = 0.0
        try:
            return attempt(n)
        except failures:
            time.sleep(0.05)  # the heartbeat's turn, should the machine have stood still at the very end
            if n == 2 or seen.stopped <= STILL_S:
                raise


def computing() -> float:
    """The seconds this process has computed, and the programs it started and saw end, such as ffmpeg (not on Windows)."""
    times = os.times()
    return time.process_time() + times.children_user + times.children_system


def crowded_out(computed: float) -> float:
    """How long something waited for a core that computed for so many seconds, by how long this process waits right now:
    not at all on a computer with room, 14 times as long on a core that 14 other programs want too. The middle one of
    three looks, because a machine that stands still once during one of them is not a busy one."""
    shares = []
    for _ in range(3):
        began, worked = time.perf_counter(), time.process_time()
        while (now := time.process_time() - worked) < 0.15:  # Windows counts it in steps of 0.016 s
            sum(range(1000))
        shares.append((time.perf_counter() - began) / now - 1)
    return computed * max(0.0, sorted(shares)[1])


def in_good_time(took: float, computed: float, bound: float) -> bool:
    """Whether something was done in under `bound` seconds, or would have been without waiting for a core."""
    return took < bound or took - crowded_out(computed) < bound


def quick(seen, work, bound: float):
    """What work() returns, which has to be there in under `bound` seconds where the computer lets it run. For what would
    pass with a real delay too, because the limit in the code is made longer than a slow computer needs."""

    def attempt(_):
        began, worked = time.perf_counter(), computing()
        found = work()
        took, worked = time.perf_counter() - began, computing() - worked
        assert in_good_time(took, worked, bound), f"took {took:.2f} s, not under {bound:g} s, and computed for {worked:.2f} s"
        return found

    return undisturbed(seen, attempt)


@pytest.fixture
def cache_env(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    monkeypatch.setenv("REEL_LENS_CACHE", str(cache))
    for name in ("REEL_LENS_COOKIES_FROM_BROWSER", "REEL_LENS_COOKIES_FILE", "REEL_LENS_WHISPER_MODEL"):
        monkeypatch.delenv(name, raising=False)
    return cache


@pytest.fixture
def time_enough(monkeypatch):
    """For tests of what is found in a video, not of how long that may take: a computer can be slow (in CI on a Mac the
    3 seconds for the search once passed with four pictures seen)."""
    from reel_lens import frames, server, sheets

    monkeypatch.setattr(sheets, "SECONDS", 60.0)
    monkeypatch.setattr(frames, "SCAN_SECONDS", 60.0)
    look, pick = server.overview, server.pick_scenes  # in a process of their own
    monkeypatch.setattr(server, "overview", lambda *args, **options: look(*args, **{**options, "slowed": 20.0}))
    monkeypatch.setattr(server, "pick_scenes", lambda path, duration, count, *_slowed: pick(path, duration, count, 20.0))


@pytest.fixture
def time_if_held_up(request, monkeypatch, machine):
    """For the other tests of what is found in a video. They have the real limits, because a search that is slow for one
    kind of video only, or that gets too little time there, shows nowhere else.

    Where such a test failed although the computer held it up, pytest_runtest_protocol() makes it once more. Then there
    is time enough, but every search in this process still has to be done within its limit, without what the computer
    took. The value: how many times as much time a test has to give a search in a process of its own.
    """
    request.node.machine = machine
    if not getattr(request.node, "again", False):
        yield 1.0
        return
    from reel_lens import cut_short, frames, sheets

    late = []
    for owner, name, limit in (
        (cut_short, "_search", cut_short.SEARCH_SECONDS),
        (frames, "_scan_with", frames.SCAN_SECONDS),
        (sheets._Gathering, "looks", sheets.SECONDS),
    ):
        monkeypatch.setattr(owner, name, _watched(machine, getattr(owner, name), limit, late))
    request.getfixturevalue("time_enough")
    monkeypatch.setattr(cut_short, "SEARCH_SECONDS", 60.0)
    monkeypatch.setattr(frames, "KEYFRAME_SECONDS", 60.0)
    yield 20.0
    assert not late, late


def _watched(seen, search, limit: float, late: list[str]):
    """`search`, noting in `late` when it took longer than `limit` seconds without the computer being the reason."""

    def timed(*args, **options):
        began, worked, lost = time.perf_counter(), computing(), seen.lost
        try:
            return search(*args, **options)
        finally:
            if (took := time.perf_counter() - began) >= limit:
                time.sleep(0.05)  # the heartbeat's turn
                stood = seen.lost - lost
                if not in_good_time(took - stood, computing() - worked, limit):
                    late.append(f"{search.__name__} took {took:.2f} s, not under {limit:g}; the computer stood still for {stood:.2f}")

    return timed


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_protocol(item, nextitem):
    """A test with time_if_held_up that failed while the computer stood still, or let it wait for a core for more than
    half of the time, is made once more from the start: new fixtures, new folders. A warning tells of the first run."""
    if "time_if_held_up" not in getattr(item, "fixturenames", ()):
        return None
    item.ihook.pytest_runtest_logstart(nodeid=item.nodeid, location=item.location)
    reports = runtestprotocol(item, log=False, nextitem=nextitem)
    if any(report.failed for report in reports) and held_up(getattr(item, "machine", None)):
        item.again = True
        why = next(report.longreprtext for report in reports if report.failed).splitlines()[-1:]
        item.warn(pytest.PytestWarning(f"made once more, because the computer held it up: {item.nodeid} {why}"))
        reports = runtestprotocol(item, log=False, nextitem=nextitem)
    for report in reports:
        item.ihook.pytest_runtest_logreport(report=report)
    item.ihook.pytest_runtest_logfinish(nodeid=item.nodeid, location=item.location)
    return True


def held_up(seen) -> bool:
    if seen is None:  # it failed before it began
        return False
    time.sleep(0.05)  # the heartbeat's turn, should the machine have stood still at the very end
    return seen.stopped > STILL_S or crowded_out(1.0) > 1.0


@pytest.fixture(scope="session")
def clip(tmp_path_factory) -> Path:
    return make_video(tmp_path_factory.mktemp("media") / "clip.mp4")


@pytest.fixture(scope="session")
def silent_clip(tmp_path_factory) -> Path:
    return make_video(tmp_path_factory.mktemp("media") / "silent.mp4", with_audio=False)


class NetworkBlocked(RuntimeError):
    """A test tried to reach another machine. Tests stay offline; serve what they need on 127.0.0.1."""


def _is_local(host) -> bool:
    if host in (None, "", "localhost"):
        return True
    try:
        return ipaddress.ip_address(str(host).split("%")[0]).is_loopback
    except ValueError:
        return False


PROXY_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")


class NetworkGuard:
    """Lets tests connect to this machine only. Attempts are recorded, so a test that swallows the
    error still fails. Proxy settings are removed first: a proxy on 127.0.0.1 would otherwise
    fetch any URL for a test.

    Limits: it sees Python sockets in this process only. Servers that tests start as subprocesses,
    C libraries with their own networking (FFmpeg inside PyAV opening a URL) and UDP sendto are
    not guarded; reel-lens passes only local files to PyAV.
    """

    def __init__(self, monkeypatch):
        self.attempts: list[str] = []
        for name in PROXY_VARIABLES:
            monkeypatch.delenv(name, raising=False)
        # The sites of the tests are servers on this computer, which reel-lens opens only if the user allows it.
        monkeypatch.setenv("REEL_LENS_LOCAL_SERVERS", "127.0.0.0/8 ::1")
        real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex
        real_getaddrinfo = socket.getaddrinfo
        real_gethostbyname, real_gethostbyname_ex = socket.gethostbyname, socket.gethostbyname_ex

        def check(sock, address):
            if sock.family in (socket.AF_INET, socket.AF_INET6) and not _is_local(address[0]):
                self.attempts.append(f"connect to {address[0]}:{address[1]}")
                raise NetworkBlocked(f"test tried to connect to {address[0]}:{address[1]}")

        def connect(sock, address):
            check(sock, address)
            return real_connect(sock, address)

        def connect_ex(sock, address):
            check(sock, address)
            return real_connect_ex(sock, address)

        def getaddrinfo(host, *args, **kwargs):
            name = host.decode() if isinstance(host, bytes) else host
            if not _is_local(name):
                self.attempts.append(f"name lookup of {name}")
                raise NetworkBlocked(f"test tried to look up {name}")
            return real_getaddrinfo(host, *args, **kwargs)

        def lookup(real):
            def guarded(host):
                if not _is_local(host):
                    self.attempts.append(f"name lookup of {host}")
                    raise NetworkBlocked(f"test tried to look up {host}")
                return real(host)

            return guarded

        monkeypatch.setattr(socket, "gethostbyname", lookup(real_gethostbyname))
        monkeypatch.setattr(socket, "gethostbyname_ex", lookup(real_gethostbyname_ex))
        monkeypatch.setattr(socket.socket, "connect", connect)
        monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
        monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


@pytest.fixture(autouse=True)
def no_sound_model(request, monkeypatch):
    """The recogniser of sounds.py counts as impossible to download, as on a computer without a connection.
    Its own tests put something in its place; tests marked integration use the real one."""
    if not request.node.get_closest_marker("integration"):
        monkeypatch.setattr("reel_lens.sounds._no_model_until", float("inf"))


@pytest.fixture(autouse=True)
def one_part_at_a_time(monkeypatch):
    """Most stand-ins for Whisper hear one piece of sound after the other, on every computer. Tests for several at a time
    (test_streams.py, test_long_audio.py) say so."""
    monkeypatch.setattr("reel_lens.streams.how_many", lambda *_, **__: 1)
    monkeypatch.setattr("reel_lens.transcribe._loaded_for", {})


@pytest.fixture(autouse=True)
def decoders_as_before(monkeypatch):
    """Once the server has to read a file itself, it takes one decoder from then on. With the test that is over."""
    from reel_lens import frames, sheets

    monkeypatch.setattr(frames, "DECODERS", frames.DECODERS)
    monkeypatch.setattr(sheets, "THREADS", sheets.THREADS)


@pytest.fixture(autouse=True)
def offline(request, monkeypatch):
    """Every test runs without internet, except tests marked integration (they fetch a real model)."""
    # Else every downloaded link would ask PyPI for the newest reel-lens (tests/test_newer.py has a PyPI of its own).
    monkeypatch.setenv("REEL_LENS_UPDATE_HOURS", "0")  # for servers a test starts
    monkeypatch.setattr("reel_lens.newer._ask", lambda _settings: None)
    if request.node.get_closest_marker("integration"):
        yield None
        return
    guard = NetworkGuard(monkeypatch)
    yield guard
    if guard.attempts:
        pytest.fail("tests must stay offline, but this one tried: " + "; ".join(guard.attempts), pytrace=False)


class _Here:
    """Does the jobs of a helper.Helper in this process. What goes to and fro is JSON, as with a real one."""

    def __init__(self, module: str, *_: str, most: int):
        assert module == "reel_lens.loader" and most > 0
        self.ready = True

    def do(self, job, seconds, *arguments):
        from reel_lens import helper, loader

        results = []
        before, loader.send = loader.send, lambda result, data=b"": results.append((result, data))
        try:
            results.extend(loader._do(job, *json.loads(json.dumps(arguments))))
        except Exception as exc:
            raise helper.Failed(type(exc).__name__, str(exc)) from exc
        finally:
            loader.send = before
        for result, data in results:
            yield json.loads(json.dumps(result)), bytearray(data)

    def close(self):
        from reel_lens import loader

        if loader._reader is not None:
            loader._reader.__exit__(None, None, None)
            loader._reader = None


@pytest.fixture
def yt_dlp_here(monkeypatch):
    """Let the tools use yt-dlp in this process, so that a test can change it. The process it has otherwise is tested in
    test_loader.py."""
    from reel_lens import loader

    monkeypatch.setattr(loader, "Helper", _Here)
