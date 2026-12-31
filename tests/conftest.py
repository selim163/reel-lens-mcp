from __future__ import annotations

import builtins
import importlib.util
import io
import ipaddress
import itertools
import json
import math
import os
import socket
import stat
import threading
import time
import warnings
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp.client import stdio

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
BEAT_S = 0.01


def heartbeat(seen, clock=time.perf_counter, nap=time.sleep, every=BEAT_S, worked=time.process_time) -> None:
    """Until seen.done: keeps in seen.held_up how much later than asked the longest of its short waits
    came back, which is how long this whole process stood still. In seen.stopped the time the process computed
    meanwhile (`worked`) doesn't count: then code of its own kept the interpreter to itself, not the machine. seen.lost is
    the sum of those standstills, and seen.now the time without them.

    The pages of a test site measure only their own pauses. Before a page's first piece, between two requests and while
    one is silent no page measures, and a machine that is held up there keeps the bytes back just the
    same. The clock and the wait are the real ones (taken when this file is read), whatever a test puts in
    their place.
    """
    now, computed = clock(), worked()
    while not seen.done.is_set():
        nap(every)
        began, before, now, computed = now, computed, clock(), worked()  # no gap for a standstill between two of them
        late = now - began - every
        seen.held_up = max(seen.held_up, late)
        still = late - (computed - before)
        seen.stopped = max(seen.stopped, still)
        if still > STILL_S:
            seen.lost += still
        seen.now = now - seen.lost


def without_standstills(seen, clock=time.perf_counter) -> float:
    """What heartbeat() keeps as a clock that is as fine as the real one: a search that gets no time at all has to notice
    it between two beats. It goes no further than the next beat, which says whether the computer stood still. What was
    lost is read before the clock: the other way round a standstill between the two would put the clock back by it."""
    lost = seen.lost
    return min(clock() - lost, seen.now + BEAT_S)


def watched() -> SimpleNamespace:
    seen = SimpleNamespace(done=threading.Event(), held_up=0.0, stopped=0.0, lost=0.0, now=time.perf_counter(), file_waits=[])
    threading.Thread(target=heartbeat, args=(seen,), daemon=True).start()
    return seen


@pytest.fixture
def machine():
    """What heartbeat() keeps, for undisturbed() and computers_time, and in seen.computed what was computed before."""
    seen = watched()
    seen.computed = computing()
    yield seen
    seen.done.set()


FILE_WAITS: list[tuple[int, float]] = []  # by which thread, and for how many seconds


def time_files(seen, monkeypatch, clock=time.perf_counter, worked=time.process_time) -> None:
    """Keeps in seen.file_waits how long each step at a small file or folder took, where that was long: to open, make, write,
    cut, rename, close and delete it.

    Each takes a fraction of a millisecond, waits for nothing of reel-lens, and reel-lens can't end it. In CI on Windows
    closing the lock file of a download that had ended in time once took two seconds, and the rest of the process ran on
    (run 52750777908): so the heartbeat saw nothing. In another run it was to write the last few bytes (run 52880633310).
    Not counted are what the process computed meanwhile, a large file, which can take long because of its size, and a pipe,
    whose other end can be reel-lens's own. Nor is os.fsync(): who calls it wants to wait for the disk.

    Python's own files count too, whoever closes them: that happens in C, without os.close. In another run on Windows a call
    was late inside the garbage collector (run 52845466926), just as it is when the file that yt-dlp had left open closes
    slowly there. That can be one an earlier test left open, so there is only one list.
    """
    seen.file_waits = FILE_WAITS
    FILE_WAITS.clear()

    def timed(call, look, adds=lambda *_: 0):
        def one(*args, **options):
            try:
                found = look(*args, **options)
                small = stat.S_ISDIR(found.st_mode) or stat.S_ISREG(found.st_mode) and found.st_size + adds(*args) < 2**20
            except FileNotFoundError:  # it is made now, or the call fails, which can take as long
                small = True
            except (OSError, ValueError, TypeError):  # such as from a file that is closed already
                small = False
            began, before = clock(), worked()
            try:
                return call(*args, **options)
            finally:
                waited = clock() - began - (worked() - before)
                if small and waited > STILL_S:
                    FILE_WAITS.append((threading.get_ident(), waited))

        return one

    def there(path, *_, dir_fd=None, **__):
        """What is at path. What is open already is not opened on the disk again."""
        if isinstance(path, int):
            raise ValueError(path)
        return os.stat(path, dir_fd=dir_fd)

    def opened(*args, **options):
        # An opener is code that calls os.open itself, as tempfile's does.
        file = (python_open if options.get("opener") else timed(python_open, there))(*args, **options)
        raw = getattr(getattr(file, "buffer", file), "raw", None)
        # A file without a buffer would hold itself through `close`, and stay open until a collection. A pipe is left alone
        # for good: on Windows a look at one can wait for the thread that reads from it.
        if raw is not None and stat.S_ISREG(os.fstat(raw.fileno()).st_mode):
            look = lambda *_: os.fstat(raw.fileno())
            raw.close = timed(raw.close, look)  # what is around it closes it with this, at its end too
            raw.write = timed(raw.write, look, lambda data: memoryview(data).nbytes)  # and writes what it still holds before
            raw.truncate = timed(raw.truncate, look, lambda size=None: size or 0)
        return file

    python_open = io.open
    monkeypatch.setattr(io, "open", opened)
    monkeypatch.setattr(builtins, "open", opened)
    for name, look, *adds in (
        ("open", there),
        ("mkdir", there),
        ("write", lambda fd, data: os.fstat(fd), lambda fd, data: memoryview(data).nbytes),
        ("ftruncate", lambda fd, size: os.fstat(fd), lambda fd, size: size),
        ("rename", lambda path, to, *, src_dir_fd=None, **_: os.lstat(path, dir_fd=src_dir_fd)),
        ("replace", lambda path, to, *, src_dir_fd=None, **_: os.lstat(path, dir_fd=src_dir_fd)),
        ("close", os.fstat),
        ("remove", os.lstat),
        ("rmdir", os.lstat),
        ("unlink", os.lstat),
    ):
        monkeypatch.setattr(os, name, timed(getattr(os, name), look, *adds))


class Excused(UserWarning):
    """What a test puts down to the computer instead of failing. scripts/ci_tests.py says at its end how often that was."""


@pytest.fixture
def excused(recwarn):
    """excused() is what a test has put down to the computer so far. recwarn also holds what Python says of something an
    earlier test left behind, such as a socket without close(), whenever it happens to throw that away."""
    return lambda: [str(told.message) for told in recwarn if told.category is Excused]


def held_back(seen, stood_still: float) -> tuple[float, str]:
    """How long the computer held a test back, and by what: it stood still, or this process waited for small files
    (seen.file_waits, which time_files() keeps). The longer of the two, because a file also waits while the computer
    stands still."""
    if (files := sum(seconds for _, seconds in seen.file_waits)) > stood_still:
        return files, f"small files took {files:.2f} s"
    return stood_still, f"the computer stood still for {stood_still:.2f} s"


def explained(seen, what: str, seconds: float) -> bool:
    """Whether the computer held this test back for more than `seconds`: the only excuse for `what`, which the log tells
    then. For exactly the one outcome a short limit of reel-lens has where the computer used it up."""
    time.sleep(0.05)  # the heartbeat's turn, should the machine have stood still at the very end
    lost, why = held_back(seen, seen.lost)
    if lost <= seconds:
        return False
    warnings.warn(f"{what}, because {why}", Excused, stacklevel=3)
    return True


def undisturbed(seen, attempt, failures=AssertionError):
    """What attempt(n) returns, where it has to be quick on a real clock.

    When the machine stands still meanwhile, the clock runs on and nothing else does. A try that failed then says nothing
    about reel-lens, so it is made again, at most twice. One that failed although this process was let run
    (seen.stopped) and waited for no file fails at once, and so does the third. The log tells of every try that failed, and
    with what.
    """
    for n in range(3):
        seen.stopped = 0.0
        seen.file_waits.clear()
        try:
            return attempt(n)
        except failures as failure:
            time.sleep(0.05)  # the heartbeat's turn, should the machine have stood still at the very end
            lost, why = held_back(seen, seen.stopped)
            if n == 2 or lost <= STILL_S:
                raise
            warnings.warn(f"try {n + 1} is made again, because {why}: {failure!r}", Excused, stacklevel=2)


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
    if took < bound:
        return True
    if took - (waited := crowded_out(computed)) >= bound:
        return False
    warnings.warn(f"in time, because {waited:.2f} s of {took:.2f} s were a wait for a core", Excused, stacklevel=2)
    return True


def slow_here(took: float, rest: float, alone, tries: int = 5) -> bool:
    """For what was not there in good time: whether that is only because this computer computes slowly.

    alone() does what has to be computed in any case, without reel-lens, such as yt-dlp's part of a fetch, or gives the
    seconds of it itself. What it takes right now, in its quickest try, doesn't count, and all the rest has to be done in
    under `rest` seconds. On an ordinary computer the two are together no more than the bound was, so a wait in reel-lens
    is as red as before, and on a slow one it is as well."""
    quickest = math.inf
    for _ in range(tries):
        began = time.perf_counter()
        said = alone()
        quickest = min(quickest, said if isinstance(said, float) else time.perf_counter() - began)
    if took - quickest >= rest:
        return False
    warnings.warn(f"in time, because {quickest:.2f} s of {took:.2f} s are what this computer takes without reel-lens", Excused, stacklevel=2)
    return True


def quick(seen, work, bound: float, rest: float = 0.0, alone=None):
    """What work() returns, which has to be there in under `bound` seconds where the computer lets it run. For what would
    pass with a real delay too, because the limit in the code is made longer than a slow computer needs. With `rest` and
    `alone` as in slow_here."""

    def attempt(_):
        began, worked = time.perf_counter(), computing()
        found = work()
        took, worked = time.perf_counter() - began, computing() - worked
        there = in_good_time(took, worked, bound) or (alone is not None and slow_here(took, rest, alone))
        assert there, f"took {took:.2f} s, not under {bound:g} s, and computed for {worked:.2f} s"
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


def searches_go_by(seen, put=setattr) -> None:
    from reel_lens import cut_short, frames, sheets

    for module in (cut_short, frames, sheets):
        put(module, "time", SimpleNamespace(monotonic=lambda: without_standstills(seen)))


# Before the code of a process for a file.
THERE_TOO = f"import sys\nsys.path.append({str(Path(__file__).parent)!r})\nimport conftest\nconftest.searches_go_by(conftest.watched())\n"


@pytest.fixture
def computers_time(monkeypatch, machine):
    """For the other tests of what is found in a video. They have the real limits, because a search that is slow for one
    kind of video only, or that gets too little time there, shows nowhere else. Only the clock of the searches is
    another, in this process and in those that read a file: it stands still while the computer does. So a computer that
    stands still turns no test red, none has to be made again, and one that finds something wrong is red at once. The log
    tells when the clock stood still. A test that puts code of its own into the process takes this fixture first."""
    from reel_lens import limits

    class Program(limits.Program):
        def __init__(self, command, **options):
            if command[1:4] == ["-P", "-m", "reel_lens.reader"]:
                command = [command[0], "-P", "-c", "from reel_lens import reader\nreader.main()\n", *command[4:]]
            if command[1:3] == ["-P", "-c"]:
                command = [*command[:3], THERE_TOO + command[3], *command[4:]]
            super().__init__(command, **options)

    searches_go_by(machine, monkeypatch.setattr)
    monkeypatch.setattr(limits, "Program", Program)
    yield
    if machine.lost:
        warnings.warn(f"the clock of the searches stood still with the computer for {machine.lost:.2f} s", Excused, stacklevel=1)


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


# Python runs a file of this name at each start. Here it does for the processes of a test what NetworkGuard does for the
# test itself: a server that a test starts once fetched the recogniser of sounds.py from the internet, and on a slow line
# that turned the test red. Python started with -I or with an environment of its own (without PYTHONPATH) is not guarded.
PROCESS_GUARD = """
import os
import sys

NOTES = os.environ.get("REEL_LENS_TEST_WENT_OUT")
NAMES = ("socket.getaddrinfo", "socket.gethostbyname")
ADDRESSES = ("socket.connect", "socket.sendto", "socket.sendmsg")


def is_own(address):
    # On Windows an empty name leads to every address of this computer, also those in its networks, and yt-dlp asks for it
    # when a proxy setting names no host. Elsewhere there is no such name.
    import socket

    try:
        return address in [place[0] for *_, place in socket.getaddrinfo("", 80)]
    except OSError:
        return False


def stay_here(event, args):
    if event in NAMES:
        host, what = args[0], "name lookup of"
    elif event in ADDRESSES and isinstance(args[1], tuple):
        host, what = args[1][0], "connect to"
    else:
        return
    host = host.decode() if isinstance(host, (bytes, bytearray)) else host
    if not isinstance(host, str) or host in ("", "localhost", "::1") or host.startswith("127."):
        return
    if event in ADDRESSES and is_own(host):
        return
    with open(NOTES, "a", encoding="utf-8") as file:
        file.write(f"{what} {host} in a process it started\\n")
    raise ConnectionError(f"the tests stay offline: {what} {host}")


if NOTES:
    sys.addaudithook(stay_here)
"""


@pytest.fixture(scope="session")
def process_guard(tmp_path_factory):
    folder = tmp_path_factory.mktemp("offline")
    (folder / "sitecustomize.py").write_text(PROCESS_GUARD, encoding="utf-8")
    yield folder
    late = [line for file in sorted(folder.glob("*.txt")) for line in file.read_text(encoding="utf-8").splitlines()]
    assert not late, "tests must stay offline, but after one of them had ended this was tried: " + "; ".join(late)


PROXY_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")


class NetworkGuard:
    """Lets tests connect to this machine only. Attempts are recorded, so a test that swallows the
    error still fails. Proxy settings are removed first: a proxy on 127.0.0.1 would otherwise
    fetch any URL for a test.

    The processes a test starts have a guard of their own, PROCESS_GUARD.

    Limits: it sees Python sockets only. C libraries with their own networking (FFmpeg inside PyAV
    opening a URL) and, in this process, UDP sendto are not guarded; reel-lens passes only local
    files to PyAV. Neither guard sees gethostbyaddr and getnameinfo. In a process a name given to
    connect itself is looked up before its guard refuses it, and what a fixture for more than one
    test starts has none.
    """

    counter = itertools.count()

    def __init__(self, monkeypatch, process_guard):
        self.attempts: list[str] = []
        self.went_out = process_guard / f"{next(self.counter)}.txt"  # the attempts of processes
        monkeypatch.setenv("REEL_LENS_TEST_WENT_OUT", str(self.went_out))
        monkeypatch.setenv("PYTHONPATH", with_pythonpath(process_guard))
        # The SDK's client gives a server only a few variables of this process.
        inherited = [*stdio.DEFAULT_INHERITED_ENV_VARS, "PYTHONPATH", "REEL_LENS_TEST_WENT_OUT", "REEL_LENS_UPDATE_HOURS"]
        monkeypatch.setattr(stdio, "DEFAULT_INHERITED_ENV_VARS", inherited)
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

    def of_processes(self) -> list[str]:
        return self.went_out.read_text(encoding="utf-8").splitlines() if self.went_out.exists() else []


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


def with_pythonpath(*folders) -> str:
    """These folders before those of PYTHONPATH, for the environment of a process."""
    return os.pathsep.join(filter(None, [*map(str, folders), os.environ.get("PYTHONPATH")]))


@pytest.fixture(autouse=True)
def offline(request, monkeypatch, process_guard):
    """Every test runs without internet, except tests marked integration (they fetch a real model)."""
    # Else every downloaded link would ask PyPI for the newest reel-lens (tests/test_newer.py has a PyPI of its own).
    monkeypatch.setenv("REEL_LENS_UPDATE_HOURS", "0")  # for servers a test starts
    monkeypatch.setattr("reel_lens.newer._ask", lambda _settings: None)
    if request.node.get_closest_marker("integration"):
        yield None
        return
    guard = NetworkGuard(monkeypatch, process_guard)
    yield guard
    if attempts := [*guard.attempts, *guard.of_processes()]:
        guard.went_out.unlink(missing_ok=True)  # told here, not again at the end of the session
        pytest.fail("tests must stay offline, but this one tried: " + "; ".join(attempts), pytrace=False)


@pytest.fixture(autouse=True)
def transcriptions_end(monkeypatch, offline):
    """No transcription goes on in the next test. A call answers when its time is up, on a computer that stands still also in
    a test that expects the whole text. The run behind it has to end before monkeypatch takes the stand-in for Whisper away:
    once one asked for the real model in the middle of the next test."""
    yield
    for thread in threading.enumerate():
        if thread.name == "reel-lens transcription":
            thread.join(120)
            if thread.is_alive():
                thread.name += ", given up"  # told once: else every later test of the file waits for it as long, and the
                # run is out of time before pytest says why
                pytest.fail("a transcription still goes on", pytrace=False)


class _Here:
    """Does the jobs of a helper.Helper in this process. What goes to and fro is JSON, and the variables of loader.py are
    its own, as with a real one."""

    def __init__(self, module: str, *_: str, most: int):
        from reel_lens import loader

        assert module == "reel_lens.loader" and most > 0
        spec = importlib.util.find_spec(module)
        self.loader = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.loader)
        self.loader.RULES = loader.RULES  # tests change them
        self.ready = True

    def do(self, job, seconds, *arguments):
        from reel_lens import helper

        results = []
        self.loader.send = lambda result, data=b"": results.append((result, data))
        try:
            results.extend(self.loader._do(job, *json.loads(json.dumps(arguments))))
        except Exception as exc:
            raise helper.Failed(type(exc).__name__, str(exc)) from exc
        for result, data in results:
            yield json.loads(json.dumps(result)), bytearray(data)

    def close(self):
        if self.loader._reader is not None:
            self.loader._reader.__exit__(None, None, None)
            self.loader._reader = None


@pytest.fixture
def yt_dlp_here(monkeypatch):
    """Let the tools use yt-dlp in this process, so that a test can change it. The process it has otherwise is tested in
    test_loader.py."""
    from reel_lens import loader

    monkeypatch.setattr(loader, "Helper", _Here)
