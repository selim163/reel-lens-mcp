"""What one watch_video call may download: REEL_LENS_MAX_FILESIZE_MB and a deadline, on every path.

Regression for December 2026: the size limit was yt-dlp's max_filesize, which only looks at a
Content-Length header. With the limit at 1 MiB, reel-lens kept 48 MiB from a stream without that
header, 32 MiB from a gzip response of 31 KiB, 48 MiB of HLS or DASH fragments and 35 MB that ffmpeg
had fetched; video and audio of 700 KB each passed one by one. A stopped download left its .part,
fragment and .ytdl files, or the video whose audio failed, in the cache. HLS from a stalled site
took 20 s per fragment, with no end in sight for a long stream.

Every site here runs on 127.0.0.1 with its own extractor, sends at most a few MiB and stops
waiting when the test ends.
"""

import contextlib
import gc
import gzip
import http.server
import io
import itertools
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import types
import urllib.parse
import urllib.request
import warnings
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import brotli
import pytest
from conftest import BEAT_S, STILL_S, Excused, computing, crowded_out, explained, heartbeat, in_good_time, quick, slow_here, time_files, undisturbed, without_standstills
from test_extras import CHUNKED, STUCK

from reel_lens import download as dl
from reel_lens import limits
from reel_lens.config import Settings
from reel_lens.locks import file_lock

MIB = 1024 * 1024
LIMIT = 1 * MIB  # Settings(max_filesize_mb=1)
CAP = 8 * MIB  # the most one test's site sends
# yt-dlp's .ytdl file, which records which fragments are done, takes about 200 bytes next to them.
STATE_FILE = 4096
BLOCK = 256 * 1024  # dl.BLOCK_BYTES, the most a stopped download may leave over the limit
SIZE_MESSAGE = (
    "The download went over the limit of 1 MB (REEL_LENS_MAX_FILESIZE_MB, video and audio together), so reel-lens "
    "stopped it and kept nothing of it. Raise the limit in the MCP server's settings, or save the video yourself "
    "and use watch_file."
)

OK = b"HTTP/1.1 200 OK\r\n"
# Where a page or a file can go on without end although bytes keep coming (see STUCK), its own bytes included.
DRIPS = STUCK | {
    "redirects": (*STUCK["redirects"][:2], 0.5),
    "its own bytes": (OK + b"\r\n<html>", b".", 0.02),
    "its own bytes, with a length": (OK + b"Content-Length: 90000\r\n\r\n<html>", b".", 0.02),
    "its own bytes, in chunks": (CHUNKED, b"1\r\n.\r\n", 0.02),
    "a compressed file's name": (OK + b"Content-Encoding: gzip\r\n\r\n\x1f\x8b\x08\x08" + bytes(6), b".", 0.02),
}


def make_ts_segment(path: Path, seconds: float = 1.0) -> Path:
    """An MPEG-TS segment of noise, which compresses badly and so has some size. HLS mostly sends these.

    The Linux ffmpeg 7.0.2 of imageio-ffmpeg 0.6 and 0.7 crashed (SIGSEGV) on every MPEG-TS input, which
    is why reel-lens needs 0.8.
    """
    import av
    import numpy as np

    rng = np.random.default_rng(1)
    with av.open(str(path), mode="w", format="mpegts") as out:
        stream = out.add_stream("mpeg4", rate=10)
        stream.width, stream.height = 160, 120
        stream.pix_fmt = "yuv420p"
        stream.bit_rate = 4_000_000
        for i in range(int(seconds * 10)):
            frame = av.VideoFrame.from_ndarray(rng.integers(0, 256, (120, 160, 3), dtype=np.uint8), format="rgb24")
            frame.pts, frame.time_base = i, Fraction(1, 10)
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    return path


def make_adts_segment(path: Path, seconds: float = 6.0) -> Path:
    """An HLS segment of AAC noise without a container (ADTS), as audio-only HLS sends it."""
    import av
    import numpy as np

    rng = np.random.default_rng(1)
    rate, size = 48000, 1024
    with av.open(str(path), mode="w", format="adts") as out:
        stream = out.add_stream("aac", rate=rate, layout="stereo")
        stream.bit_rate = 320_000
        for i in range(int(seconds * rate) // size):
            samples = rng.uniform(-0.5, 0.5, (2, size)).astype(np.float32)
            frame = av.AudioFrame.from_ndarray(samples, format="fltp", layout="stereo")
            frame.sample_rate, frame.pts, frame.time_base = rate, i * size, Fraction(1, rate)
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    return path


class ByteSite:
    """A local site whose paths say what to send, and a log of how much it sent for each request.

    /stream/<n>   n zero bytes without Content-Length
    /sized/<n>    n zero bytes with Content-Length
    /gzip/<n>     n zero bytes gzip-compressed, Content-Encoding gzip, the compressed Content-Length
    /br/<n>       the same with brotli
    /gzips/<name>  a file the test put there as gzip in parts of 64 KiB, one after the other
    /slow/<n>     n zero bytes without Content-Length, 16 KiB every 40 ms
    /trickle/<piece>/<pause>        zero bytes without Content-Length, <piece> bytes every <pause> s, no end
    /paced/<n>/<piece>/<pause>      n zero bytes with Content-Length, <piece> bytes every <pause> s
    /fading/<n>/<piece>/<pause>     n zero bytes at once, then as /trickle
    /hiccup/<n>/<piece>/<pause>/<at>  as /paced, but a request without Range sends nothing more after <at>
                  bytes until the test ends; a request with Range gets the rest
    /stall        headers, then nothing until the test ends
    /cut/<n>      Content-Length n, but the connection ends after 700,000 bytes; ignores Range
    /cut/<n>/<sent>  the same after <sent> bytes
    /drop/<n>     Content-Length n, the first connection ends halfway; later ones answer Range
    /file/<name>  a file the test put there, with Content-Length
    /parts/<piece>/<pause>/<name>  the same, <piece> bytes every <pause> s
    /refresh/<n>  after 50 ms a page that sends the browser on to /refresh/<n + 1>
    /hollow/<n>   Content-Length n, but only the first request brings bytes: the first n of a Range, else all
    /drip/<status>/<how>  with that HTTP status, never gets to the end of what DRIPS[how] says
    /coded/<name>/<how>/<pause>  a file the test put there, "gzip" or in "chunks": the lines before it in ten pieces,
                  then the file in ten, with <pause> s after each
    /hls/<kind>/<count>.m3u8  an HLS playlist of <count> segments, each /<kind> (for example sized/262144)
                  (after site.playlist_padding bytes of comment lines)
    """

    def __init__(self, root: Path, url: str):
        self.root, self.url = root, url
        self.sent: dict[str, int] = {}
        self.pages: dict = {}
        self.first: dict[str, str] = {}  # what /page/<name> reads first, whatever its HTTP status
        self.done = threading.Event()
        self.lock = threading.Lock()
        self.fields: dict = {}  # more about every video, such as A_PART
        self.live = False  # no playlist says that it ends, and each has one segment more every time
        self.requests: list[str] = []  # the path of every request
        self.playlist_padding = 0  # bytes of comment lines before the segments of every playlist
        self.hiccups: list[int] = []  # where each /hiccup request started (its Range), in order
        self.spoke_again = False  # a /hiccup request that had gone silent ended before the test did
        self.last_piece = 0.0  # when /hiccup went silent
        self.late = 0.0  # the most a piece of a page with a pause, or the request after a /hiccup, came after its time
        self.held_up = 0.0  # the longest this whole process stood still, in seconds (heartbeat keeps it)
        self.stopped = 0.0  # the longest of it in which the process did not compute: it was not let run
        self.lost = 0.0  # all of these together, without what is only inexact
        self.file_waits: list[tuple[int, float]] = []  # which thread waited how long for a small file (time_files keeps it)

    def page(self, name: str) -> str:
        return f"{self.url}/page/{name}"

    def total_sent(self) -> int:
        return sum(self.sent.values())


@pytest.fixture
def byte_site(tmp_path, monkeypatch):
    import yt_dlp
    from yt_dlp.extractor.common import InfoExtractor

    root = tmp_path / "site"
    root.mkdir()
    site: ByteSite

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *args):
            pass

        def send(self, data: bytes) -> None:
            with site.lock:
                if site.total_sent() + len(data) > CAP:
                    raise ConnectionAbortedError("the test site sent all it may")
                site.sent[self.path] = site.sent.get(self.path, 0) + len(data)
            self.wfile.write(data)

        def zeros(self, n: int, pause: float = 0.0, piece: int = 64 * 1024) -> float:
            """Returns when the last piece was sent, before its pause."""
            sent = time.perf_counter()  # not monotonic(): 15.6 ms steps on Windows before Python 3.13
            while n > 0 and not site.done.is_set():
                self.send(bytes(min(n, piece)))
                self.wfile.flush()
                n -= piece
                sent = time.perf_counter()
                if pause:
                    time.sleep(pause)
                    site.late = max(site.late, time.perf_counter() - (sent + pause))
            return sent

        def head(self, length: int | None = None, **headers) -> None:
            self.send_response(200)
            if length is not None:
                self.send_header("Content-Length", str(length))
            for name, value in headers.items():
                self.send_header(name.replace("_", "-"), value)
            self.end_headers()

        def do_GET(self):
            path = urllib.parse.urlsplit(self.path).path
            site.requests.append(path)
            kind, _, rest = path.strip("/").partition("/")
            try:
                if kind == "stream":
                    self.head()
                    self.zeros(int(rest))
                elif kind == "sized":
                    self.head(int(rest))
                    self.zeros(int(rest))
                elif kind == "gzip":
                    body = gzip.compress(bytes(int(rest)))
                    self.head(len(body), Content_Encoding="gzip")
                    self.send(body)
                elif kind == "br":
                    body = brotli.compress(bytes(int(rest)))
                    self.head(len(body), Content_Encoding="br")
                    self.send(body)
                elif kind == "gzips":
                    data = (root / rest).read_bytes()
                    body = b"".join(gzip.compress(data[i : i + 65536]) for i in range(0, len(data), 65536))
                    self.head(len(body), Content_Encoding="gzip")
                    self.send(body)
                elif kind == "slow":
                    self.head()
                    self.zeros(int(rest), pause=0.04, piece=16 * 1024)
                elif kind == "trickle":
                    piece, pause = rest.split("/")
                    self.head()
                    self.zeros(CAP, pause=float(pause), piece=int(piece))
                elif kind == "fading":
                    first, piece, pause = rest.split("/")
                    self.head()
                    self.zeros(int(first))
                    self.wfile.flush()
                    self.zeros(CAP, pause=float(pause), piece=int(piece))
                elif kind == "paced":
                    size, piece, pause = rest.split("/")
                    self.head(int(size))
                    self.zeros(int(size), pause=float(pause), piece=int(piece))
                elif kind == "hiccup":
                    size, piece, pause, at = (float(x) for x in rest.split("/"))
                    start = int(self.headers.get("Range", "bytes=0-").removeprefix("bytes=").partition("-")[0])
                    site.hiccups.append(start)
                    if start:  # after the read that timed out and the pause: when the process that downloads was held up
                        due = site.last_piece + dl.SOCKET_TIMEOUT_S + dl.RETRY_PAUSE_S
                        site.late = max(site.late, time.perf_counter() - due)
                    if start:
                        self.send_response(206)
                        self.send_header("Content-Range", f"bytes {start}-{int(size) - 1}/{int(size)}")
                        self.send_header("Content-Length", str(int(size) - start))
                        self.end_headers()
                        self.zeros(int(size) - start, pause=pause, piece=int(piece))
                    else:
                        self.head(int(size))
                        site.last_piece = self.zeros(int(at), pause=pause, piece=int(piece))
                        site.done.wait(60)  # no timer: one could run out before a read that was held up timed out
                        site.spoke_again |= not site.done.is_set()
                elif kind == "cut":
                    size, _, sent = rest.partition("/")
                    self.head(int(size))
                    self.zeros(int(sent or 700_000))
                elif kind == "drop":
                    size, asked = int(rest), self.headers.get("Range")
                    if asked:
                        start = int(asked.removeprefix("bytes=").partition("-")[0])
                        self.send_response(206)
                        self.send_header("Content-Range", f"bytes {start}-{size - 1}/{size}")
                        self.send_header("Content-Length", str(size - start))
                        self.end_headers()
                        self.zeros(size - start)
                    else:
                        self.head(size)
                        self.zeros(size // 2)
                elif kind == "refresh":
                    site.done.wait(0.05)
                    body = f'<html><meta http-equiv="refresh" content="0; url=/refresh/{int(rest) + 1}"></html>'.encode()
                    self.head(len(body), Content_Type="text/html")
                    self.wfile.write(body)
                elif kind == "hollow":
                    size, asked, first = int(rest), self.headers.get("Range"), site.requests.count(path) == 1
                    if asked:
                        start, _, end = asked.removeprefix("bytes=").partition("-")
                        self.send_response(206)
                        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                        self.end_headers()
                        self.zeros(int(end) - int(start) + 1 if first else 0)
                    else:
                        self.head(size if first else 0)
                        self.zeros(size if first else 0)
                elif kind == "stall":
                    self.head()
                    self.wfile.flush()
                    site.done.wait(60)
                elif kind == "file":
                    data = (root / rest).read_bytes()
                    self.head(len(data))
                    self.send(data)
                elif kind == "parts":
                    piece, pause, name = rest.split("/")
                    data = (root / name).read_bytes()
                    self.head(len(data))
                    for at in range(0, len(data), int(piece)):
                        self.send(data[at : at + int(piece)])
                        self.wfile.flush()
                        site.done.wait(float(pause))
                elif kind == "drip":
                    status, _, how = rest.partition("/")
                    start, again, pause = DRIPS[urllib.parse.unquote(how)]
                    self.wfile.write(start.replace(b" 200 ", f" {status} ".encode()))
                    while not site.done.wait(pause):
                        self.wfile.write(again)
                        if b"Location" in again:
                            break
                elif kind == "coded":
                    name, how, pause = rest.split("/")
                    data, chunked = (root / name).read_bytes(), how == "chunks"
                    data = data if chunked else gzip.compress(data)
                    head = CHUNKED if chunked else OK + b"Content-Encoding: gzip\r\n\r\n"
                    pieces = [head[n : n + 1] for n in range(9)] + [head[9:]]
                    for n in range(10):
                        part = data[n * len(data) // 10 : (n + 1) * len(data) // 10]
                        pieces.append(b"%x\r\n%b\r\n" % (len(part), part) if chunked else part)
                    for part in pieces:
                        self.wfile.write(part)
                        site.done.wait(float(pause))
                    self.wfile.write(b"0\r\n\r\n" if chunked else b"")
                elif kind == "hls":
                    segment, _, count = rest.rpartition("/")
                    lines = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:1", "#EXT-X-MEDIA-SEQUENCE:0"]
                    lines += ["#" + "x" * 79] * (site.playlist_padding // 80)
                    more = site.requests.count(path) if site.live else 0
                    for i in range(int(count.removesuffix(".m3u8")) + more):
                        lines += ["#EXTINF:1.0,", f"{site.url}/{segment}?{i}"]
                    if not site.live:
                        lines.append("#EXT-X-ENDLIST")
                    body = ("\n".join(lines) + "\n").encode()
                    self.head(len(body), Content_Type="application/vnd.apple.mpegurl")
                    self.wfile.write(body)
                else:
                    self.send_error(404)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass  # the downloader stopped, or the site sent all it may

    class QuietServer(http.server.ThreadingHTTPServer):
        def handle_error(self, request, client_address):
            pass

    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    httpd = QuietServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    site = ByteSite(root, f"http://127.0.0.1:{httpd.server_address[1]}")
    threading.Thread(target=heartbeat, args=(site,), daemon=True).start()
    time_files(site, monkeypatch)

    class ByteSiteIE(InfoExtractor):
        IE_NAME = "byte:site"
        _VALID_URL = r"http://127\.0\.0\.1:\d+/page/(?P<name>[^?#]+)"

        def _real_extract(self, url):
            name = self._match_valid_url(url)["name"]
            if name in site.first:
                self._download_webpage(site.url + site.first[name], name, expected_status=lambda _: True)
            return {"id": name, "title": "A title", "formats": site.pages[name](site.url), **site.fields}

    original = yt_dlp.YoutubeDL.add_default_info_extractors

    def add_default_info_extractors(self):
        original(self)
        self.add_info_extractor(ByteSiteIE())
        self._ies = {"ByteSite": self._ies.pop("ByteSite"), **self._ies}  # before the generic extractor

    monkeypatch.setattr(yt_dlp.YoutubeDL, "add_default_info_extractors", add_default_info_extractors)
    monkeypatch.setattr(dl, "SITES_WITH_PARTS", dl.SITES_WITH_PARTS | {"ByteSite"})
    yield site
    site.done.set()
    httpd.shutdown()


def fmt(url: str, protocol: str = "https", **fields) -> dict:
    return {"format_id": "f", "url": url, "protocol": protocol, "ext": "mp4", "vcodec": "avc1", "acodec": "mp4a", **fields}


A_PART = {"section_start": 0, "section_end": 900}  # yt-dlp has ffmpeg cut it out


def offer(site: ByteSite, name: str, *formats) -> str:
    site.pages[name] = lambda base: [f(base) if callable(f) else f for f in formats]
    return site.page(name)


def folder_bytes(folder: Path) -> int:
    """What a download brought: everything but the short proofs for the cleanup (own_files)."""
    ours = (dl.WORK_PROOF, ".lock")
    return sum(p.stat().st_size for p in Path(folder).rglob("*") if p.is_file() and not p.name.endswith(ours))


@pytest.fixture
def on_disk(monkeypatch, tmp_path):
    """The most the download put on the disk: its own folder when it is removed, or what it left in the cache."""
    seen: list[int] = []
    original = getattr(dl, "remove_work_folder", None)

    def measuring(folder, *args, **kwargs):
        seen.append(folder_bytes(folder))
        return original(folder, *args, **kwargs)

    if original is not None:  # a version without it leaves everything in the cache
        monkeypatch.setattr(dl, "remove_work_folder", measuring)
    return lambda: max([*seen, folder_bytes(tmp_path / "cache")])


def cache_files(settings: Settings) -> list[str]:
    """Everything in the cache but the lock files, which stay by design (see locks.py)."""
    return sorted(
        p.relative_to(settings.cache_dir).as_posix() for p in settings.cache_dir.rglob("*") if not p.name.endswith(".lock")
    )


def small(tmp_path: Path, **fields) -> Settings:
    return Settings(cache_dir=tmp_path / "cache", max_filesize_mb=1, **fields)


def refused(link: str, settings: Settings) -> str:
    with pytest.raises(dl.DownloadError) as err:
        dl.download(link, settings)
    return str(err.value)


def in_time(call, limit_s: float):
    """Run call in a thread and return its outcome and how long it took; fail if it is not done in limit_s."""
    outcome: list = []

    def run():
        start = time.monotonic()
        try:
            outcome.append(call())
        except Exception as exc:  # checked by the caller
            outcome.append(exc)
        outcome.append(time.monotonic() - start)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(limit_s)
    assert not thread.is_alive(), f"the call was still running after {limit_s} s"
    return outcome[0], outcome[1]


def ends_in_time(site: ByteSite, call, bound: float, timed=in_time, waited=crowded_out):
    """What call(n) returns or raises, which has to be there in under `bound` seconds.

    No deadline inside a process holds while the machine stands still. In CI on Windows one of these calls came back
    after 9.3 s instead of 1.6 s, with the right message, and nothing told why (run 49823547254). So a call that took too
    long is made again, at most twice, but only when this process was not let run (site.stopped) for so long that the
    call was in time without it. Every other one fails at once and says where it was when its time was up: code of
    reel-lens that computes on and on, a file, a lookup or a program it waits for.

    On a computer that is busy all the time the next try takes as long. There a call is in time when it would have been
    without waiting for a core. That is measured by what a loop of our own takes, not by a download: so reel-lens can't
    be the reason, and on a computer with room `bound` stays what it is.

    What the call itself waited for small files on a slow disk (time_files) is taken off too, without what the process
    stood still meanwhile. A call that was in time only for that is made again as well, and only the third such one
    counts: a deadline that ran on meanwhile can hide that reel-lens itself is late. The log tells of all three.
    """
    for n in range(3):
        caller, where = [], []

        def run():
            caller.append(threading.get_ident())
            return call(n)

        def look():
            frame = sys._current_frames().get(caller[0])
            where.extend(traceback.format_stack(frame)[-8:] if frame else ["it had just ended"])

        site.stopped, lost, worked = 0.0, site.lost, computing()
        site.file_waits.clear()
        timer = threading.Timer(bound, look)
        timer.start()
        try:
            outcome, took = timed(run, 30)
        finally:
            timer.cancel()
            timer.join()  # look() reads the lines of code from the disk: that can take longer than the rest of the call
        if took < bound:
            return outcome
        crowd = waited(computing() - worked)
        time.sleep(0.05)  # the heartbeat's turn, should the machine have stood still at the very end
        files = max(0.0, sum(s for thread, s in site.file_waits if thread == caller[0]) - (site.lost - lost))
        said = (
            f"try {n + 1} took {took:.2f} s, not under {bound:.2f} s, and gave {outcome!r}. The process was not let run for "
            f"at most {site.stopped:.2f} s of it at a time, waited about {crowd:.2f} s for a core, and the call {files:.2f} s "
            f"for small files. When the time was up, the call was here:\n{''.join(where)}"
        )
        late = took - max(crowd, files)
        assert late < bound or n < 2 and site.stopped > PACE_SLACK_S and late - site.stopped < bound, said
        warnings.warn(said, Excused, stacklevel=2)
        if n == 2 or took - crowd < bound:
            return outcome


def comes_in_time(site: ByteSite, link: str, folder: Path, bound: float) -> None:
    """The smaller version of _portrait() is there in under `bound` seconds. A machine that stands still for a part of
    them can also end the call in time with an error, because the clock of its deadline ran on."""

    def attempt(n: int) -> None:
        call = lambda again: dl.download(link, Settings(cache_dir=folder / f"cache{n}-{again}"))
        outcome = ends_in_time(site, call, bound)
        assert isinstance(outcome, dl.VideoMeta) and outcome.path.stat().st_size == 1000, outcome

    undisturbed(site, attempt)


# --- the size limit on every path ---


def test_a_stream_without_a_length_stops_at_the_limit(byte_site, tmp_path, on_disk):
    settings = small(tmp_path)
    assert refused(offer(byte_site, "endless", lambda b: fmt(f"{b}/stream/{CAP}")), settings) == SIZE_MESSAGE
    # yt-dlp writes a block before the budget sees it: at most one block over the limit, never more.
    assert LIMIT < on_disk() <= LIMIT + BLOCK
    assert cache_files(settings) == ["videos"]


@pytest.mark.parametrize("size, kept", [(LIMIT, True), (LIMIT + 1, False)], ids=["the limit", "one byte more"])
def test_exactly_the_limit_is_kept_and_one_byte_more_is_not(byte_site, tmp_path, size, kept):
    settings = small(tmp_path)
    link = offer(byte_site, "edge", lambda b: fmt(f"{b}/stream/{size}"))
    if kept:
        assert dl.download(link, settings).path.stat().st_size == LIMIT
    else:
        assert refused(link, settings) == SIZE_MESSAGE
        assert cache_files(settings) == ["videos"]


@pytest.mark.parametrize("packed", ["gzip", "br"])
def test_a_compressed_response_counts_what_it_unpacks_to(byte_site, tmp_path, on_disk, recwarn, packed):
    """The site answers gzip or brotli despite Accept-Encoding: identity; its Content-Length passes max_filesize."""
    settings = small(tmp_path)
    assert refused(offer(byte_site, "gz", lambda b: fmt(f"{b}/{packed}/{CAP}")), settings) == SIZE_MESSAGE
    assert byte_site.total_sent() < 64 * 1024
    assert on_disk() <= LIMIT + BLOCK
    assert cache_files(settings) == ["videos"]
    # urllib3 warns when the installed brotli can only unpack all of it at once.
    assert not [str(w.message) for w in recwarn if "brotli" in str(w.message).lower()]


def test_gzip_in_several_parts_arrives_whole(byte_site, tmp_path):
    """urllib3 before 2.8.1 gave some of the parts twice (CVE-2026-141413)."""
    data = b"\0\0\0\x18ftypmp42".ljust(65536, b"\0") + b"".join(bytes([i]) * 65536 for i in range(1, 6))
    (byte_site.root / "a.mp4").write_bytes(data)
    link = offer(byte_site, "parts", lambda b: fmt(f"{b}/gzips/a.mp4"))
    assert dl.download(link, small(tmp_path)).path.read_bytes() == data


FRAGMENTED = {
    "hls": lambda b: fmt(f"{b}/hls/sized/262144/32.m3u8", "m3u8_native"),
    "hls of one endless fragment": lambda b: fmt(f"{b}/hls/stream/{CAP}/1.m3u8", "m3u8_native"),
    "dash": lambda b: fmt(
        f"{b}/", "http_dash_segments", fragment_base_url=f"{b}/", fragments=[{"path": "sized/262144"}] * 32
    ),
    # A few extractors leave HLS to ffmpeg, which reports nothing until it is done: native instead.
    "hls an extractor gives to ffmpeg": lambda b: fmt(f"{b}/hls/sized/262144/32.m3u8", "m3u8"),
}


@pytest.mark.parametrize("formats", FRAGMENTED.values(), ids=FRAGMENTED.keys())
def test_fragmented_downloads_stop_at_the_limit(byte_site, tmp_path, on_disk, formats):
    settings = small(tmp_path)
    assert refused(offer(byte_site, "frags", formats), settings) == SIZE_MESSAGE
    assert on_disk() <= LIMIT + BLOCK + STATE_FILE
    assert cache_files(settings) == ["videos"]


def open_files_in(folder: Path) -> list[str]:
    return [
        target
        for fd in os.listdir("/proc/self/fd")
        if str(folder) in (target := os.path.realpath(f"/proc/self/fd/{fd}"))
    ]


@pytest.mark.skipif(not os.path.isdir("/proc/self/fd"), reason="lists open files through /proc (Linux)")
@pytest.mark.parametrize("formats", [*FRAGMENTED.values(), lambda b: fmt(f"{b}/stream/{CAP}")], ids=[*FRAGMENTED, "one file"])
def test_a_stopped_download_leaves_no_file_open(byte_site, tmp_path, formats):
    """yt-dlp's fragment downloader keeps its file open in the closure of a progress hook, which the
    exception that stopped it still holds. On Windows the file could not be deleted (seen in CI), and
    elsewhere a deleted file keeps its space while it is open."""
    settings = small(tmp_path)
    assert refused(offer(byte_site, "open", formats), settings) == SIZE_MESSAGE
    assert open_files_in(settings.cache_dir) == []


def test_video_and_audio_count_together(byte_site, tmp_path, on_disk):
    """Each is under the limit and passes max_filesize; together they are over it."""
    settings = small(tmp_path)
    link = offer(
        byte_site,
        "split",
        lambda b: fmt(f"{b}/sized/700000", format_id="v", acodec="none"),
        lambda b: fmt(f"{b}/sized/700000", format_id="a", vcodec="none", ext="m4a"),
    )
    assert refused(link, settings) == SIZE_MESSAGE
    assert on_disk() <= LIMIT + BLOCK
    assert cache_files(settings) == ["videos"], "the finished video stayed behind"


def test_bytes_a_site_sends_again_count_again(byte_site, tmp_path, on_disk):
    """A site that drops the connection and ignores Range makes yt-dlp start over: each try of this 900 KB
    file is under the limit, all of them together are over it (without the count: "Giving up after 3 retries")."""
    settings = small(tmp_path)
    assert refused(offer(byte_site, "cut", lambda b: fmt(f"{b}/cut/900000")), settings) == SIZE_MESSAGE
    assert cache_files(settings) == ["videos"]


def test_tries_that_start_over_count_from_their_first_byte(byte_site, tmp_path, monkeypatch):
    """Regression: the first report of a new try was not counted. Here every try brings a quarter of the limit and one
    byte, so four are just over it; without the count they ended as "Giving up after 3 retries"."""
    monkeypatch.setattr(dl, "RETRY_PAUSE_S", 0.01)
    each = LIMIT // 4 + 1
    settings = small(tmp_path)
    assert refused(offer(byte_site, "quarter", lambda b: fmt(f"{b}/cut/900000/{each}")), settings) == SIZE_MESSAGE
    assert byte_site.total_sent() == 4 * each
    assert cache_files(settings) == ["videos"]


SENT_AGAIN = {
    "one file, started over": lambda b: fmt(f"{b}/cut/900000"),
    "one file, resumed": lambda b: fmt(f"{b}/drop/600000"),
    "hls, every fragment started over": lambda b: fmt(f"{b}/hls/cut/900000/2.m3u8", "m3u8_native"),
    "hls, every try brings the same 8,000 bytes": lambda b: fmt(f"{b}/hls/cut/900000/8000/6.m3u8", "m3u8_native"),
    "hls, every fragment resumed": lambda b: fmt(f"{b}/hls/drop/600000/2.m3u8", "m3u8_native"),
    "hls, nothing sent again": lambda b: fmt(f"{b}/hls/sized/262144/4.m3u8", "m3u8_native"),
    "dash, a fragment started over": lambda b: fmt(
        f"{b}/", "http_dash_segments", fragment_base_url=f"{b}/", fragments=[{"path": "cut/900000"}] * 2
    ),
}


@pytest.mark.parametrize("client", ["requests", "urllib"])
@pytest.mark.parametrize("formats", SENT_AGAIN.values(), ids=SENT_AGAIN.keys())
def test_the_count_is_what_the_site_sent_for_the_video(byte_site, tmp_path, monkeypatch, formats, client):
    """Every byte once: also those of a try that starts over (four of 700,000 counted as 2,775,775, and six fragments
    whose tries all bring the same 8,000 in one read as 8,000 of 192,000), and not twice those of a file that goes on
    where it stopped. The playlist is not part of it."""
    from yt_dlp.networking.common import _REQUEST_HANDLERS

    if client == "urllib":  # what yt-dlp takes where the package requests is missing
        monkeypatch.delitem(_REQUEST_HANDLERS, "Requests")
    budgets, make = [], dl.Budget
    monkeypatch.setattr(dl, "Budget", lambda *args: budgets.append(make(*args)) or budgets[-1])
    monkeypatch.setattr(dl, "RETRY_PAUSE_S", 0.01)
    byte_site.playlist_padding = 300_000
    with suppress(dl.DownloadError):  # how each of these ends is the subject of other tests
        dl.download(offer(byte_site, "count", formats), Settings(cache_dir=tmp_path / "cache"))
    (budget,) = budgets
    assert budget.stopped is None
    assert budget.fetched() == byte_site.total_sent() > 0


def test_a_downloader_that_only_reports_is_counted_by_its_reports():
    """ffmpeg reads nothing through yt-dlp. What was read before it, a playlist, is not part of the video."""
    budget = dl.Budget(100 * MIB, time.monotonic() + 600, 30.0, 1)
    budget.arrived(800_000)
    budget.request()
    for got, counted in ((500, 500), (100, 500), (600, 1000)):
        _step(budget, got)
        assert budget.fetched() == counted


def test_a_dropped_connection_is_resumed(byte_site, tmp_path):
    """Through its Python API yt-dlp retries nothing unless asked; a retry resumes where the file stopped."""
    meta = dl.download(offer(byte_site, "drop", lambda b: fmt(f"{b}/drop/600000")), small(tmp_path))
    assert meta.path.read_bytes() == bytes(600_000)
    assert byte_site.total_sent() < 300_000 + 600_000, "the second try started from the beginning"


@pytest.fixture(params=["seg.ts", "seg.aac"], ids=["mpeg-ts", "adts"])
def segment(request, byte_site, tmp_path_factory):
    make = make_ts_segment if request.param.endswith(".ts") else make_adts_segment
    path = make(tmp_path_factory.mktemp("hls") / request.param)
    (byte_site.root / path.name).write_bytes(path.read_bytes())
    return path


def test_a_stream_handed_to_ffmpeg_stops_at_the_limit(byte_site, tmp_path, on_disk, segment):
    """yt-dlp gives a stream to ffmpeg when only a part of it is wanted. ffmpeg stops writing just over the limit
    (-fs), and such a file is never kept."""
    byte_site.fields = A_PART
    count = LIMIT // segment.stat().st_size + 8
    settings = small(tmp_path)
    assert refused(offer(byte_site, "ff", lambda b: fmt(f"{b}/hls/file/{segment.name}/{count}.m3u8", "m3u8_native")), settings) == SIZE_MESSAGE
    assert LIMIT < on_disk() <= LIMIT + BLOCK
    assert cache_files(settings) == ["videos"]


def test_a_stream_handed_to_ffmpeg_under_the_limit_is_kept(byte_site, tmp_path, segment):
    byte_site.fields = A_PART
    meta = dl.download(offer(byte_site, "ffok", lambda b: fmt(f"{b}/hls/file/{segment.name}/2.m3u8", "m3u8_native")), small(tmp_path))
    assert 0 < meta.path.stat().st_size <= LIMIT


def test_a_part_of_a_video_loads_with_the_ffmpeg_reel_lens_brings_along(byte_site, tmp_path, monkeypatch, segment):
    """Regression: yt-dlp looked for ffmpeg on the PATH only, and said that it is not installed."""
    import imageio_ffmpeg
    from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor

    ours = imageio_ffmpeg.get_ffmpeg_exe()
    monkeypatch.setenv("PATH", str(tmp_path))
    # yt-dlp remembers that the computer has one, if a test before this one used it.
    monkeypatch.setattr(FFmpegPostProcessor, "_version_cache", {None: None})
    monkeypatch.setattr(dl, "find_ffmpeg", lambda: ours)
    byte_site.fields = A_PART
    link = offer(byte_site, "ffown", lambda b: fmt(f"{b}/hls/file/{segment.name}/2.m3u8", "m3u8_native"))
    assert 0 < dl.download(link, small(tmp_path)).path.stat().st_size <= LIMIT


def test_a_yt_dlp_that_can_not_be_told_where_ffmpeg_is_still_downloads(byte_site, tmp_path, monkeypatch, capfd):
    """The extension takes a new yt-dlp by itself, so a change there must not end every download."""
    from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor

    monkeypatch.setattr(FFmpegPostProcessor, "_ffmpeg_location", SimpleNamespace(get=lambda: None))
    meta = dl.download(offer(byte_site, "plain", lambda b: fmt(f"{b}/sized/1000")), small(tmp_path))
    assert meta.path.stat().st_size == 1000 and "can't be told where ffmpeg is" in capfd.readouterr().err


# --- the limits for the programs yt-dlp starts (limits.py) ---


def two_parts(site: ByteSite, clip: Path, silent_clip: Path) -> str:
    """A video that comes without its sound, so that yt-dlp has ffmpeg merge the two."""
    for name, source in (("video.mp4", silent_clip), ("sound.mp4", clip)):
        (site.root / name).write_bytes(source.read_bytes())
    video = lambda b: fmt(f"{b}/file/video.mp4", format_id="v", acodec="none")
    return offer(site, "two", lambda b: fmt(f"{b}/file/sound.mp4", format_id="a", vcodec="none", ext="m4a"), video)


def a_part(site: ByteSite, clip: Path, silent_clip: Path) -> str:
    """A part of a video, which ffmpeg fetches itself."""
    (site.root / "whole.mp4").write_bytes(clip.read_bytes())
    site.fields = {"section_start": 0, "section_end": 2}
    return offer(site, "part", lambda b: fmt(f"{b}/file/whole.mp4"))


@pytest.fixture
def commands(monkeypatch):
    """The commands of all programs that are started, and in `large` a word of those that take too much memory."""
    seen = SimpleNamespace(all=[], large=None)
    original = limits.Program.held

    def held(program):
        if program.args not in seen.all:
            seen.all.append(program.args)
        return 1 << 60 if seen.large in program.args else original(program)

    monkeypatch.setattr(limits.Program, "held", held)
    return seen


@pytest.mark.parametrize("video", [two_parts, a_part])
def test_what_ffmpeg_does_for_a_download_has_limits(byte_site, tmp_path, monkeypatch, clip, silent_clip, commands, video):
    link, settings = video(byte_site, clip, silent_clip), small(tmp_path)
    commands.large = "-y"  # yt-dlp says that to ffmpeg when it is to write a file
    with pytest.raises(dl.DownloadError, match="reading it takes more than 4 GB of memory") as caught:
        dl.download(link, settings)
    assert caught.value.kind == "UNSUPPORTED_MEDIA" and cache_files(settings) == ["videos"]
    commands.large = None
    monkeypatch.setattr(limits, "LONGEST_SECONDS", -1.0)
    if video is a_part:  # what ffmpeg fetches has the time of the download instead, see the tests of the deadline
        assert dl.download(link, settings).path.stat().st_size > 0
        return
    with pytest.raises(dl.DownloadError, match="The download took longer than") as caught:
        dl.download(link, settings)
    assert caught.value.kind == "DOWNLOAD_LIMIT_EXCEEDED" and cache_files(settings) == ["videos"]


@pytest.mark.parametrize("video", [two_parts, a_part])
def test_what_ffmpeg_writes_for_a_download_ends_at_the_limit(byte_site, tmp_path, clip, silent_clip, commands, video):
    assert dl.download(video(byte_site, clip, silent_clip), small(tmp_path)).path.stat().st_size > 0
    [command] = [command for command in commands.all if "-y" in command]
    assert command[command.index("-fs") + 1] == str(LIMIT + 1)


@pytest.mark.parametrize("name", ["ffmpeg", "ffprobe"])
def test_the_check_of_a_download_has_limits(clip, name, commands):
    """The ffmpeg on the computer can be of another version than PyAV's and take more for the same file."""
    commands.large = "error"
    if program := dl.find_ffmpeg() if name == "ffmpeg" else shutil.which(name):
        assert "more than 4 GB of memory" in dl.check_part([(name, program)], clip)


def test_the_last_check_refuses_a_file_over_the_limit_whatever_wrote_it(byte_site, tmp_path, monkeypatch):
    """A downloader that reports no progress (yt-dlp has external ones) still leaves nothing over the limit."""
    import yt_dlp

    original = yt_dlp.YoutubeDL.process_ie_result

    def silent_downloader(self, info, download=True, *args, **kwargs):
        if not download:  # extract_info resolves the page with it
            return original(self, info, download, *args, **kwargs)
        path = Path(self.prepare_filename(info))
        path.write_bytes(bytes(LIMIT + 1))
        return {**info, "requested_downloads": [{"filepath": str(path)}]}

    link = offer(byte_site, "silent", lambda b: fmt(f"{b}/sized/10"))
    monkeypatch.setattr(yt_dlp.YoutubeDL, "process_ie_result", silent_downloader)
    settings = small(tmp_path)
    assert refused(link, settings) == SIZE_MESSAGE
    assert cache_files(settings) == ["videos"]


# --- nothing of a failed download stays behind ---


def test_a_failed_download_leaves_nothing_behind(byte_site, tmp_path):
    """The video arrives, the audio is missing: the video must not stay in the cache."""
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(
        byte_site,
        "half",
        lambda b: fmt(f"{b}/sized/5000", format_id="v", acodec="none"),
        lambda b: fmt(f"{b}/missing", format_id="a", vcodec="none", ext="m4a"),
    )
    assert "404" in refused(link, settings)
    assert cache_files(settings) == ["videos"]


def test_a_full_disk_leaves_nothing_behind(byte_site, tmp_path, monkeypatch):
    import errno

    import yt_dlp.downloader.common as common

    class FullDisk:
        def __init__(self, stream):
            self.stream, self.written = stream, 0

        def write(self, data):
            if self.written + len(data) > 300_000:
                raise OSError(errno.ENOSPC, "No space left on device")
            self.written += len(data)
            return self.stream.write(data)

        def __getattr__(self, name):
            return getattr(self.stream, name)

    original = common.FileDownloader.sanitize_open

    def sanitize_open(self, filename, open_mode):
        stream, name = original(self, filename, open_mode)
        return FullDisk(stream), name

    monkeypatch.setattr(common.FileDownloader, "sanitize_open", sanitize_open)
    settings = Settings(cache_dir=tmp_path / "cache")
    message = refused(offer(byte_site, "full", lambda b: fmt(f"{b}/stream/{MIB}")), settings)
    assert "No space left on device" in message and "REEL_LENS_CACHE" in message
    assert cache_files(settings) == ["videos"]


def test_the_cleanup_removes_the_folders_of_killed_downloads(tmp_path):
    """Every call removes its own folder; one stays only when its server was killed. A folder of the user's
    stays, also with the start of our names and with a copied proof in it."""
    videos = tmp_path / "videos"
    videos.mkdir()
    old, fresh = dl.new_work_folder(videos), dl.new_work_folder(videos)
    others = [videos / "not-ours", videos / f"{dl.WORK_PREFIX}notes", videos / f"{dl.WORK_PREFIX}abcdefgh"]
    for folder in others:
        folder.mkdir()
    shutil.copy2(old / dl.WORK_PROOF, others[2])
    two_days_ago = time.time() - 48 * 3600
    for folder in (old, fresh, *others):
        (folder / "x.mp4.part").write_bytes(b"x")
        if folder != fresh:
            os.utime(folder, (two_days_ago, two_days_ago))

    assert dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=24)) == 1
    assert sorted(videos.iterdir()) == sorted([fresh, *others])


def test_a_finished_download_is_used_again_without_fetching_it(byte_site, tmp_path):
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "again", lambda b: fmt(f"{b}/sized/5000"))
    first = dl.download(link, settings)
    sent = byte_site.total_sent()
    second = dl.download(link, settings)
    assert second.path == first.path and second.path.parent == settings.cache_dir / "videos"
    assert byte_site.total_sent() == sent
    assert cache_files(settings) == ["videos", "videos/ByteSite-again.mp4"]


# --- the cache folder's name is not part of yt-dlp's template ---


@pytest.mark.parametrize("folder", ["100%(id)s", "%(title)s", "50%"])
def test_a_percent_sign_in_the_cache_folder_is_part_of_its_name(byte_site, tmp_path, folder):
    """yt-dlp reads its output template folder and all: 100%(id)s sent the file to 100clip/videos."""
    home = tmp_path / "home"
    home.mkdir()
    settings = Settings(cache_dir=home / folder)
    meta = dl.download(offer(byte_site, "clip", lambda b: fmt(f"{b}/sized/5000")), settings)
    assert meta.path == settings.cache_dir / "videos" / "ByteSite-clip.mp4"
    assert [p.name for p in home.iterdir()] == [folder], "yt-dlp wrote to a folder next to the cache"


def test_a_cache_folder_with_an_environment_variable_in_its_path_is_refused(byte_site, tmp_path, monkeypatch):
    """yt-dlp expands $NAME in the template, so the file would land in the folder the variable names."""
    elsewhere = tmp_path / "elsewhere"
    monkeypatch.setenv("REEL_LENS_TEST_FOLDER", str(elsewhere))
    home = tmp_path / "home"
    home.mkdir()
    settings = Settings(cache_dir=home / "$REEL_LENS_TEST_FOLDER")
    message = refused(offer(byte_site, "clip", lambda b: fmt(f"{b}/sized/5000")), settings)
    assert "REEL_LENS_CACHE" in message and "$" in message
    assert not elsewhere.exists()
    assert byte_site.total_sent() == 0
    assert cache_files(settings) == ["videos"]


# --- a portrait video whose large version does not fit ---


def _portrait(site, large: str, small_bytes: int | None = 1000, split: bool = False, **fields) -> str:
    """A link that offers 1080x1920 at the path `large`, without a size, and 480x854 unless small_bytes is None.
    With `split` the large version has its sound in a file of its own. `fields`: more about the large version."""
    protocol = "m3u8_native" if large.endswith(".m3u8") else "https"
    if split:
        fields["acodec"] = "none"
    formats = [lambda b: fmt(f"{b}/{large}", protocol, format_id="large", width=1080, height=1920, **fields)]
    if split:
        formats.append(lambda b: fmt(f"{b}/sized/500", format_id="sound", ext="m4a", vcodec="none"))
    if small_bytes is not None:
        formats.append(lambda b: fmt(f"{b}/sized/{small_bytes}", format_id="small", width=480, height=854))
    return offer(site, "portrait", *formats)


OVER_THE_LIMIT = {
    "with a length": f"sized/{2 * MIB}",  # yt-dlp doesn't start it
    "without one": f"stream/{2 * MIB}",
    "in fragments": "hls/sized/262144/8.m3u8",
}


@pytest.mark.parametrize("split", [False, True], ids=["one file", "sound apart"])
@pytest.mark.parametrize("large", OVER_THE_LIMIT.values(), ids=OVER_THE_LIMIT.keys())
def test_a_portrait_video_over_the_limit_comes_in_its_smaller_version(byte_site, tmp_path, large, split):
    """Regression: with portrait videos chosen by their width, one that used to come as 480x854 was refused."""
    settings = small(tmp_path)
    meta = dl.download(_portrait(byte_site, large, split=split), settings)
    assert meta.path.stat().st_size == 1000
    assert cache_files(settings) == ["videos", f"videos/{meta.path.name}"]


@pytest.mark.parametrize("large", [f"slow/{CAP}", "drip/200/the%20size%20of%20a%20chunk", "drip/200/the%20first%20line"])
def test_a_portrait_video_that_takes_too_long_comes_in_its_smaller_version(byte_site, tmp_path, fitting_deadline, large):
    """The large version gets half of the time, so that the small one has a chance within the same deadline."""
    comes_in_time(byte_site, _portrait(byte_site, large), tmp_path, fitting_deadline + 1.6)


# Each needs far longer than the call has time to answer, and says so early, or not at all.
TOO_SLOW = {
    "with a length": f"paced/{CAP}/65536/0.05",  # 6.4 s
    "without one": f"slow/{CAP}",  # 20 s
    "in fragments": "hls/paced/262144/65536/0.05/40.m3u8",  # 8 s
}


@pytest.mark.parametrize("large", TOO_SLOW.values(), ids=TOO_SLOW.keys())
def test_a_portrait_video_too_large_for_the_line_is_given_up_early(byte_site, tmp_path, monkeypatch, large):
    """Regression: on a slow line the large version ran for up to 5 minutes before the smaller one had its turn,
    long after the app had stopped waiting for the call."""
    monkeypatch.setattr(dl, "LOOK_S", 0.3, raising=False)
    link = _portrait(byte_site, large)
    rest = max(1.5, 6 * plain_takes(byte_site, tmp_path))

    def attempt(n):
        def call(again):
            byte_site.sent.clear()
            return dl.download(link, Settings(cache_dir=tmp_path / f"cache{n}-{again}", reply_seconds=1.5))

        meta = ends_in_time(byte_site, call, 1.5 + rest)  # a second and a half of patience, and the rest
        assert meta.path.stat().st_size == 1000
        assert byte_site.total_sent() < CAP / 2
        assert "a smaller version (480x854)" in meta.note and "taken too long" in meta.note

    # Where the first bytes come late, the large version may take that much longer: a standstill there counts twice.
    undisturbed(byte_site, attempt)


def test_a_portrait_video_in_time_comes_in_its_large_version(byte_site, tmp_path, monkeypatch):
    monkeypatch.setattr(dl, "LOOK_S", 0.1, raising=False)
    link = _portrait(byte_site, f"paced/{MIB}/65536/0.03")

    def attempt(n: int) -> None:
        meta = dl.download(link, Settings(cache_dir=tmp_path / f"cache{n}", reply_seconds=20))
        assert meta.path.stat().st_size == MIB and meta.note is None

    undisturbed(byte_site, attempt)  # its first 0.1 s say how long the rest takes


def _refused(site, *whole, picture: str = "nothing/here", sound: str = "sized/500") -> str:
    """A link whose picture streams are gone, and files with picture and sound as (path, width, height, more)."""
    formats = [lambda b: fmt(f"{b}/{sound}", format_id="sound", ext="m4a", vcodec="none")]
    for path, width, height, more in whole:
        formats.append(
            lambda b, path=path, size=(width, height), more=more: fmt(
                f"{b}/{path}", format_id=f"both{size[0]}", width=size[0], height=size[1], **more
            )
        )
    streams = {"nothing/there": (180, 320), picture: (1080, 1920)}
    for path, (width, height) in streams.items():  # of better quality, so they are the first choice
        more = {"width": width, "height": height, "acodec": "none", "quality": 1}
        formats.append(lambda b, path=path, more=more: fmt(f"{b}/{path}", format_id=f"video{more['width']}", **more))
    return offer(site, "refused", *formats)


@pytest.mark.parametrize("size", [(480, 854), (854, 480)], ids=["portrait", "landscape"])
def test_what_replaces_a_refused_stream_fits_the_size_limit(byte_site, tmp_path, clip, size):
    """Regression: the one file with picture and sound was chosen without a look at the limit, and then refused
    for it, although the site told the size and offered a smaller one."""
    (byte_site.root / "both.mp4").write_bytes(clip.read_bytes())
    small_size = tuple(side * 3 // 4 for side in size)
    link = _refused(
        byte_site,
        ("file/both.mp4", *small_size, {"filesize": clip.stat().st_size}),
        (f"sized/{2 * MIB}", *size, {"filesize": 2 * MIB}),
    )
    meta = dl.download(link, small(tmp_path))
    assert meta.path.read_bytes() == clip.read_bytes() and meta.missing is None


def test_what_replaces_a_refused_sound_fits_the_rest_of_the_limit(byte_site, tmp_path, clip):
    """The picture came before its sound was refused, and counts too."""
    (byte_site.root / "both.mp4").write_bytes(clip.read_bytes())
    half = LIMIT // 2
    link = _refused(
        byte_site,
        ("file/both.mp4", 360, 640, {"filesize": clip.stat().st_size}),
        (f"sized/{half + 1}", 480, 854, {"filesize": half + 1}),
        picture=f"sized/{half}",
        sound="nothing/here",
    )
    meta = dl.download(link, small(tmp_path))
    assert byte_site.sent[f"/sized/{half}"] == half
    assert meta.path.read_bytes() == clip.read_bytes() and meta.missing is None


def test_a_large_replacement_too_slow_for_the_line_gives_way_to_a_smaller_one(byte_site, tmp_path, clip, monkeypatch):
    """The replacement can be a large version itself: then the same rule holds for it."""
    monkeypatch.setattr(dl, "LOOK_S", 0.3)
    (byte_site.root / "both.mp4").write_bytes(clip.read_bytes())
    link = _refused(byte_site, ("file/both.mp4", 360, 640, {}), (TOO_SLOW["with a length"], 1080, 1920, {}))

    def attempt(n: int) -> None:
        byte_site.sent.clear()
        meta = dl.download(link, Settings(cache_dir=tmp_path / f"cache{n}", reply_seconds=1.5))
        assert meta.path.read_bytes() == clip.read_bytes()
        assert "a smaller version (360x640)" in meta.note and "taken too long" in meta.note
        assert byte_site.total_sent() < CAP / 2

    undisturbed(byte_site, attempt, (AssertionError, dl.DownloadError))  # its first 0.3 s say how long the rest takes


def _two_attempts(monkeypatch) -> list:
    """The attempts of a call, which may be two at most."""
    attempts, attempt = [], dl._download_into

    def count(*args):
        attempts.append(args)
        assert len(attempts) <= 2, "it starts over without end"
        return attempt(*args)

    monkeypatch.setattr(dl, "_download_into", count)
    return attempts


@pytest.mark.parametrize("mark", [{"__needs_testing": True}, {"has_drm": "maybe"}], ids=["to be tested", "maybe protected"])
def test_a_large_replacement_is_given_up_only_once(byte_site, tmp_path, monkeypatch, mark):
    """yt-dlp tries a file marked so before it chooses it (YouTube's HLS files of the last two days). When the smaller
    one is listed but gone, the second attempt gets the large one again. Regression: it was given up again and again,
    past the deadline and without end."""
    monkeypatch.setattr(dl, "LOOK_S", 0.3)
    monkeypatch.setattr(dl, "DOWNLOAD_DEADLINE_S", 3)
    attempts = _two_attempts(monkeypatch)
    link = _refused(byte_site, ("nothing/small", 360, 640, mark), (TOO_SLOW["with a length"], 1080, 1920, {}))
    message = refused(link, Settings(cache_dir=tmp_path / "cache", reply_seconds=1))
    assert message.startswith(time_message(3)) and len(attempts) == 2


@pytest.mark.parametrize("told", ["filesize", "filesize_approx"])
def test_a_portrait_video_with_a_long_sound_comes_in_its_smaller_version(byte_site, tmp_path, clip, silent_clip, told):
    """Picture and sound fit one by one, but not together. Regression: the large picture was downloaded, thrown away
    for its sound, and left too little of the limit for the smaller one."""
    for name, made in (("small.mp4", silent_clip), ("sound.mp4", clip)):
        (byte_site.root / name).write_bytes(made.read_bytes())
    large, picture, sound = LIMIT * 88 // 100, silent_clip.stat().st_size, LIMIT // 5
    link = offer(
        byte_site,
        "long",
        lambda b: fmt(f"{b}/file/sound.mp4", format_id="sound", ext="m4a", vcodec="none", **{told: sound}),
        lambda b: fmt(f"{b}/sized/{large}", format_id="l", width=1080, height=1920, acodec="none", **{told: large}),
        lambda b: fmt(f"{b}/file/small.mp4", format_id="s", width=480, height=854, acodec="none", **{told: picture}),
    )
    meta = dl.download(link, small(tmp_path))
    assert "a smaller version (480x854)" in meta.note and f"/sized/{large}" not in byte_site.requests


def test_a_portrait_video_without_room_for_its_sound_is_tried_twice(byte_site, tmp_path, monkeypatch):
    """The smaller version is listed but gone, so the second attempt gets the large one too. There is no third."""
    attempts = _two_attempts(monkeypatch)
    link = offer(
        byte_site,
        "longer",
        lambda b: fmt(f"{b}/sized/{2 * LIMIT}", format_id="sound", ext="m4a", vcodec="none", filesize=2 * LIMIT),
        lambda b: fmt(f"{b}/sized/2000", format_id="l", width=1080, height=1920, acodec="none", filesize=2000),
        lambda b: fmt(f"{b}/nothing/s", format_id="s", width=480, height=854, acodec="none", __needs_testing=True),
    )
    outcome, _ = in_time(lambda: dl.download(link, small(tmp_path)), 20)
    assert isinstance(outcome, dl.DownloadError) and "REEL_LENS_MAX_FILESIZE_MB" in str(outcome)
    assert len(attempts) == 2


def test_the_smaller_version_fits_what_the_large_one_left_of_the_limit(byte_site, tmp_path):
    """Regression: it was chosen for the whole limit, and stopped when the rest was used up."""
    formats = [lambda b: fmt(f"{b}/stream/{2 * MIB}", format_id="large", width=1080, height=1920)]
    for width, height, size in ((480, 854, LIMIT * 3 // 4), (360, 640, LIMIT // 8)):
        whole = {"width": width, "height": height, "filesize": size, "format_id": str(width)}
        formats.append(lambda b, size=size, whole=whole: fmt(f"{b}/sized/{size}", **whole))
    meta = dl.download(offer(byte_site, "portrait", *formats), small(tmp_path))
    assert meta.path.stat().st_size == LIMIT // 8 and "(360x640)" in meta.note


@pytest.mark.parametrize("size", [(360, 640), (1080, 1920)], ids=["small", "large, smaller ones refused too"])
def test_what_replaces_a_refused_large_version_is_not_given_up(byte_site, tmp_path, clip, monkeypatch, size):
    """The site refuses the large version's stream, and the only file with picture and sound comes in its place
    (fallback()). Regression: that file was judged as the large version still, so on a slow line it was stopped,
    everything began anew, and the report said the large version would have taken too long."""
    monkeypatch.setattr(dl, "LOOK_S", 0.2)
    (byte_site.root / "both.mp4").write_bytes(clip.read_bytes())
    whole = f"parts/{clip.stat().st_size // 10}/0.1/both.mp4"
    link = _refused(byte_site, (whole, *size, {}))
    meta = dl.download(link, Settings(cache_dir=tmp_path / "cache", reply_seconds=0.3))
    assert meta.path.read_bytes() == clip.read_bytes() and (meta.missing, meta.note) == (None, None)
    assert byte_site.sent[f"/{whole}"] == clip.stat().st_size, "sent once"


def test_a_smaller_version_that_is_the_only_one_that_fits_says_why(byte_site, tmp_path):
    meta = dl.download(_portrait(byte_site, OVER_THE_LIMIT["without one"]), small(tmp_path))
    assert "a smaller version (480x854)" in meta.note and "1 MB (REEL_LENS_MAX_FILESIZE_MB)" in meta.note


def test_both_versions_share_the_size_limit(byte_site, tmp_path):
    """Regression: each version could take the whole limit. The large one, whose size nobody knows, stops at half."""
    settings = small(tmp_path)
    assert refused(_portrait(byte_site, f"stream/{2 * MIB}", small_bytes=LIMIT * 3 // 4), settings) == SIZE_MESSAGE
    assert cache_files(settings) == ["videos"]
    meta = dl.download(_portrait(byte_site, f"stream/{2 * MIB}", small_bytes=LIMIT // 8), settings)
    assert meta.path.stat().st_size == LIMIT // 8


def test_both_versions_share_one_deadline(byte_site, tmp_path, monkeypatch):
    """The app waits for one call, however many versions it tries."""
    deadlines, start_budget = [], dl.Budget
    monkeypatch.setattr(dl, "Budget", lambda *limits: deadlines.append(limits[1]) or start_budget(*limits))
    dl.download(_portrait(byte_site, OVER_THE_LIMIT["without one"]), small(tmp_path))
    assert len(deadlines) == 2 and deadlines[0] == deadlines[1]


class Hand:
    """A clock the test moves."""

    def __init__(self, monkeypatch):
        self.now = 1000.0
        monkeypatch.setattr(dl, "time", self)

    def monotonic(self):
        return self.now


def _step(budget, got, **size):
    budget.progress({"status": "downloading", "filename": "v.mp4", "downloaded_bytes": got, **size})


def test_a_large_version_more_than_half_there_is_not_given_up(monkeypatch):
    """Starting over would take longer than the rest: only the deadline ends it then."""
    import yt_dlp.utils

    clock = Hand(monkeypatch)
    budget = dl.Budget(100 * MIB, clock.now + 600, 30.0, 1)
    budget.start(large_by=clock.now + 20)
    clock.now += 10
    _step(budget, 6 * MIB, total_bytes=10 * MIB)
    clock.now += 60  # the line got slow: 6.5 of 10 MiB after 70 s
    _step(budget, 6 * MIB + MIB // 2, total_bytes=10 * MIB)
    clock.now += 231
    with pytest.raises(yt_dlp.utils.DownloadCancelled):
        _step(budget, 7 * MIB, total_bytes=10 * MIB)
    assert budget.stopped == "time", "half of the time is for the smaller version"


def test_the_sound_after_a_large_picture_file_is_not_given_up(monkeypatch):
    """The picture came just in time, so its sound, a file of its own, starts after that."""
    clock = Hand(monkeypatch)
    budget = dl.Budget(100 * MIB, clock.now + 600, 30.0, 1)
    budget.start(large_by=clock.now + 20)
    clock.now += 19
    _step(budget, 30 * MIB, total_bytes=30 * MIB)
    clock.now += 2
    budget.progress({"status": "downloading", "filename": "v.m4a", "downloaded_bytes": 1000, "total_bytes": MIB})
    assert budget.stopped is None


# The large version comes within two seconds. Before or in between, nothing comes for a while.
PAUSED = {
    "an ad before the file": (f"paced/{4 * MIB}/65536/0.03", 3),
    "an ad before the fragments": ("hls/paced/262144/65536/0.03/16.m3u8", 3),
    "a dropped connection": (f"hiccup/{4 * MIB}/65536/0.03/524288", 0),
}


@pytest.mark.parametrize("large, wait", PAUSED.values(), ids=PAUSED.keys())
def test_a_pause_does_not_make_the_line_slow(byte_site, tmp_path, monkeypatch, large, wait):
    """Regression: YouTube has yt-dlp wait for the length of an ad (`available_at`). Counted as time of the download, it
    made every line look slow: the small version came instead, after the wait for a second ad."""
    # Looked at this early, the ad would count for many times what has come. That leaves a busy computer time enough.
    look_s, reply_s = (0.1, 30) if wait else (0.3, 10)
    monkeypatch.setattr(dl, "LOOK_S", look_s)
    if not wait:  # only the dropped connection has to run into it: nothing else is asked for again after it
        monkeypatch.setattr(dl, "SOCKET_TIMEOUT_S", 0.5)
    # The fragments are zeros. In a file called .mp4 yt-dlp has ffmpeg repair them where no ffprobe tells it otherwise.
    kind, ext = ("m3u8_native", "mkv") if large.endswith(".m3u8") else ("https", "mp4")
    for n in range(3):
        # With pieces at most this late the large version takes 7 s. A line that fell further behind was slow, and to say
        # so is right: such a try tells nothing about the pause, so it is made again, at most twice (see goes_through).
        byte_site.late = byte_site.held_up = 0.0
        byte_site.sent.clear()
        ad = {"available_at": int(time.time()) + wait} if wait else {}
        link = offer(
            byte_site,
            "portrait",
            lambda b: fmt(f"{b}/{large}", kind, format_id="large", width=1080, height=1920, ext=ext, **ad),
            lambda b: fmt(f"{b}/sized/1000", format_id="small", width=480, height=854, **ad),
        )
        meta = dl.download(link, Settings(cache_dir=tmp_path / f"cache{n}", reply_seconds=reply_s))
        if meta.note is None or max(byte_site.late, byte_site.held_up) <= PACE_SLACK_S:
            break
    assert meta.path.stat().st_size == 4 * MIB and meta.note is None


def test_a_replacement_gets_no_more_time_than_the_call_has(monkeypatch):
    """start() begins anew for what replaces a refused stream (fallback()), and the call's deadline stays."""
    clock = Hand(monkeypatch)
    budget, end = dl.Budget(MIB, clock.now + 600, 30.0, 1), clock.now + 600
    budget.start(large_by=clock.now + 20)
    assert budget.deadline == clock.now + 300
    clock.now += 200
    budget.start()
    assert budget.deadline == end and budget.window == (clock.now, 0)
    clock.now += 200
    budget.start(large_by=clock.now + 20)
    assert budget.deadline == clock.now + 100


def test_a_wait_the_site_asks_for_is_no_standstill(byte_site, tmp_path, monkeypatch):
    """Regression: a wait longer than the window in which some bytes must come ended every download, in any format."""
    monkeypatch.setattr(dl, "PROGRESS_WINDOW_S", 2.0)

    def attempt(n):
        link = offer(byte_site, f"ad{n}", lambda b: fmt(f"{b}/paced/{MIB}/16384/0.001", available_at=int(time.time()) + 4))
        assert dl.download(link, Settings(cache_dir=tmp_path / "cache")).path.stat().st_size == MIB

    undisturbed(byte_site, attempt, dl.DownloadError)


@pytest.mark.parametrize("pause", ["to connect", "after an error", "between two files"])
def test_only_the_time_between_two_blocks_tells_the_speed(monkeypatch, pause):
    """2 MiB a second and 40 MiB to go take 20 s. The pause of 12 s is over and won't come again."""
    clock = Hand(monkeypatch)
    budget = dl.Budget(500 * MIB, clock.now + 600, 30.0, 1)
    budget.start(large_by=clock.now + 40)
    if pause == "to connect":
        clock.now += 12
    elif pause == "between two files":
        budget.progress({"status": "finished", "filename": "v.m4a", "downloaded_bytes": MIB, "total_bytes": MIB})
        clock.now += 12
    _step(budget, 1000, total_bytes=48 * MIB)
    clock.now += 2
    _step(budget, 4 * MIB, total_bytes=48 * MIB)
    if pause == "after an error":
        budget.retry_pause()
        clock.now += 12
        _step(budget, 4 * MIB + 1000, total_bytes=48 * MIB)
    clock.now += 2
    _step(budget, 8 * MIB, total_bytes=48 * MIB)
    assert budget.stopped is None


@pytest.mark.parametrize("blocks", [[(12, 4)], [(1, 1), (1, 2), (1, 3), (1, 4)]], ids=["one pause", "all the time"])
def test_a_slow_line_is_seen_after_a_few_seconds(monkeypatch, blocks):
    """A pause within a file, without an error, is the line itself. (seconds, MiB so far), 48 MiB in all."""
    import yt_dlp.utils

    clock = Hand(monkeypatch)
    budget = dl.Budget(500 * MIB, clock.now + 600, 30.0, 1)
    budget.start(large_by=clock.now + 40)
    _step(budget, 1000, total_bytes=48 * MIB)
    with pytest.raises(yt_dlp.utils.DownloadCancelled):
        for seconds, mib in blocks:
            clock.now += seconds
            _step(budget, mib * MIB, total_bytes=48 * MIB)
    assert budget.stopped == "time"


@pytest.mark.parametrize("size", [{"total_bytes": 40 * MIB}, {}], ids=["with a length", "without one"])
@pytest.mark.parametrize("page, ad, stops", [(1, 1, True), (1, 14, False), (14, 1, False)])
def test_starting_over_must_be_worth_it(monkeypatch, page, ad, stops, size):
    """After 4 s of the large version 11 s are left, some too many. The small one needs the page and the ad again."""
    import yt_dlp.utils

    clock = Hand(monkeypatch)
    budget = dl.Budget(500 * MIB, clock.now + 600, 30.0, 1)
    budget.start(large_by=clock.now + ad + 10, page_s=page)
    clock.now += ad
    _step(budget, 1000, **size)
    clock.now += 4 if size else 13
    if stops:
        with pytest.raises(yt_dlp.utils.DownloadCancelled):
            _step(budget, 11 * MIB, **size)
        assert budget.stopped == "time"
    else:
        _step(budget, 11 * MIB, **size)
        assert budget.stopped is None


def test_a_second_certificate_list_does_not_halve_the_time_again(monkeypatch):
    clock = Hand(monkeypatch)
    budget = dl.Budget(100 * MIB, clock.now + 600, 30.0, 1)
    budget.start(large_by=clock.now + 20)
    budget.start(large_by=clock.now + 20)
    assert budget.deadline == clock.now + 300
    budget.start()
    assert budget.deadline == clock.now + 600 and budget.large is None


@pytest.mark.parametrize("size, stops", [("total_bytes", True), ("total_bytes_estimate", False)])
def test_an_estimate_counts_once_there_was_time_to_look(monkeypatch, size, stops):
    """The first of 100 fragments can be far larger than the others."""
    import yt_dlp.utils

    clock = Hand(monkeypatch)
    budget = dl.Budget(100 * MIB, clock.now + 600, 30.0, 1)
    budget.start(large_by=clock.now + 20)
    clock.now += 0.5
    if stops:
        with pytest.raises(yt_dlp.utils.DownloadCancelled):
            _step(budget, 2 * MIB, **{size: 101 * MIB})
        assert budget.stopped == "size"
        return
    _step(budget, 2 * MIB, **{size: 200 * MIB})
    clock.now += dl.LOOK_S
    with pytest.raises(yt_dlp.utils.DownloadCancelled):
        _step(budget, 20 * MIB, **{size: 180 * MIB})
    assert budget.stopped == "size"


def test_a_video_without_a_smaller_version_has_all_the_time(monkeypatch):
    clock = Hand(monkeypatch)
    budget = dl.Budget(100 * MIB, clock.now + 600, 30.0, 1)
    budget.start()
    clock.now += 25
    _step(budget, MIB, total_bytes=50 * MIB)
    _step(budget, 60 * MIB)
    assert budget.stopped is None


@pytest.mark.parametrize("small_bytes, tries", [(2 * MIB, 2), (None, 1)], ids=["both too large", "only one version"])
def test_a_portrait_video_without_a_version_that_fits_is_refused(byte_site, tmp_path, monkeypatch, small_bytes, tries):
    settings = small(tmp_path)
    tried, build_options = [], dl.build_options
    monkeypatch.setattr(dl, "build_options", lambda *args: tried.append(args) or build_options(*args))
    message = refused(_portrait(byte_site, f"stream/{CAP}", small_bytes), settings)
    assert "REEL_LENS_MAX_FILESIZE_MB" in message
    assert len(tried) == tries
    assert cache_files(settings) == ["videos"]


def test_a_landscape_video_over_the_limit_is_not_tried_again(byte_site, tmp_path):
    settings = small(tmp_path)
    link = offer(
        byte_site,
        "landscape",
        lambda b: fmt(f"{b}/stream/{CAP}", format_id="large", width=1920, height=1080),
        lambda b: fmt(f"{b}/sized/1000", format_id="small", width=854, height=480),
    )
    assert refused(link, settings) == SIZE_MESSAGE
    assert "/sized/1000" not in byte_site.sent


# --- the deadline ---


@pytest.fixture
def short_deadline(monkeypatch):
    monkeypatch.setattr(dl, "DOWNLOAD_DEADLINE_S", 1.5, raising=False)
    monkeypatch.setattr(dl, "SOCKET_TIMEOUT_S", 0.3, raising=False)
    return 1.5 + 2 * 0.3  # the bound download() promises (see DOWNLOAD_DEADLINE_S)


def time_message(seconds: float) -> str:
    return f"The download took longer than {seconds:g} seconds, so reel-lens stopped it and kept nothing of it"


def plain_takes(byte_site, tmp_path) -> float:
    """The seconds of a plain download, which show how fast the computer is right now. The first one loads yt-dlp's
    extractors and doesn't count."""
    link = offer(byte_site, "plain", lambda b: fmt(f"{b}/sized/1000"))
    took = [in_time(lambda: dl.download(link, Settings(cache_dir=tmp_path / f"plain{n}")), 60)[1] for n in range(3)]
    return max(took[1:])


@pytest.fixture
def fitting_deadline(monkeypatch, byte_site, tmp_path, short_deadline):
    """The short deadline where something still has to work in time: 1.5 s, and more on a computer that other work slows
    down. There the time was up before the site was asked, or before the smaller version had its turn."""
    monkeypatch.setattr(dl, "DOWNLOAD_DEADLINE_S", 60)
    deadline = round(max(1.5, 6 * plain_takes(byte_site, tmp_path)), 1)
    monkeypatch.setattr(dl, "DOWNLOAD_DEADLINE_S", deadline)
    return deadline


def test_a_slow_stream_stops_at_the_deadline(byte_site, tmp_path, short_deadline):
    """Data keeps coming fast enough for the progress rule, so only the deadline ends it."""
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "slow", lambda b: fmt(f"{b}/slow/{CAP}"))
    outcome = ends_in_time(byte_site, lambda n: dl.download(link, settings), short_deadline + 1)
    assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(time_message(1.5))
    assert cache_files(settings) == ["videos"]


@pytest.mark.parametrize("piece, pause", [(1024, 0.1), (1, 0.2)], ids=["10 KiB/s", "5 bytes/s"])
def test_a_trickle_under_one_block_stops_at_the_deadline(byte_site, tmp_path, short_deadline, piece, pause):
    """yt-dlp reads a block of 256 KiB before it calls the hooks. A site that sends less, but something
    before every read times out, was never checked again: at 10 KiB/s a block took 26 s, and at one byte
    every 9.9 s (the real timeout is 10 s) it would take 30 days."""
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "trickle", lambda b: fmt(f"{b}/trickle/{piece}/{pause}"))
    outcome = ends_in_time(byte_site, lambda n: dl.download(link, settings), short_deadline + 1)
    assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(time_message(1.5))
    assert cache_files(settings) == ["videos"]


@pytest.fixture
def progress_rule(monkeypatch):
    """The progress rule at a scale a test can wait for: 64 KiB per second (the real one: 256 KiB per 30 s).

    Every time the rule depends on shrinks with the window, the read timeout and the pauses before a retry
    too: with the real pause of 1 s next to a window of 1 s, a single read that timed out stopped a download
    at twice the minimum, which the real rule lets through.
    """
    scale = 1.0 / dl.PROGRESS_WINDOW_S
    monkeypatch.setattr(dl, "DOWNLOAD_DEADLINE_S", 60.0, raising=False)
    for name, before in (("SOCKET_TIMEOUT_S", 10.0), ("RETRY_PAUSE_S", 1.0), ("RETRY_PAUSE_MAX_S", 4.0)):
        monkeypatch.setattr(dl, name, getattr(dl, name, before) * scale, raising=False)  # before: older code
    monkeypatch.setattr(dl, "PROGRESS_WINDOW_S", 1.0, raising=False)
    monkeypatch.setattr(dl, "PROGRESS_BYTES", 64 * 1024, raising=False)
    return dl.PROGRESS_WINDOW_S + 2 * dl.SOCKET_TIMEOUT_S


SLOW_MESSAGE = "The site sent less than 64 KB in 1 second, so reel-lens stopped the download and kept nothing of it."
# A page with a pause whose pieces come at most this late still sends more than the scaled rule asks for:
# 16 KiB every 0.125 s are due, and at 0.2 s apart 80 KiB a second arrive.
PACE_SLACK_S = 0.075


def goes_through(site: ByteSite, attempt):
    """What attempt(n) returns: a download from a page with a pause that the progress rule must let through.

    The site runs in this process. When the machine is held up for a moment (in CI on macOS on Intel a
    request to a local test site has taken over half a second), the site sends nothing either, and the
    rule then rightly stops the download. Such a try says nothing about the rule, so it is made again,
    at most twice. It counts as such a try when a piece of the page came late, or reel-lens asked late for the
    rest of it (site.late), or the whole process stood still (site.held_up), or it waited for small files on a slow disk
    and read nothing meanwhile (site.file_waits), for longer than PACE_SLACK_S. A download that is stopped although
    none of that happened fails at once, and so does any other error.
    """
    for n in range(3):
        site.late = site.held_up = 0.0
        site.file_waits.clear()
        try:
            return attempt(n)
        except dl.DownloadError as exc:
            files = sum(seconds for _, seconds in site.file_waits)
            if n == 2 or max(site.late, site.held_up, files) <= PACE_SLACK_S or not str(exc).startswith(SLOW_MESSAGE):
                raise
            why = f"the site was {site.late:.2f} s late or stood still for {site.held_up:.2f} s, or small files took {files:.2f} s"
            warnings.warn(f"try {n + 1} is made again, because {why}", Excused, stacklevel=2)


@pytest.mark.parametrize(
    "late, held_up, files, message, tries",
    [
        (0.0, 0.0, 0.0, SLOW_MESSAGE, 1),
        (0.02, 0.02, 0.02, SLOW_MESSAGE, 1),
        (PACE_SLACK_S, PACE_SLACK_S, PACE_SLACK_S, SLOW_MESSAGE, 1),
        (1.0, 1.0, 1.0, "Another error", 1),
        (1.0, 0.0, 0.0, SLOW_MESSAGE, 3),
        (0.0, 1.0, 0.0, SLOW_MESSAGE, 3),
        (0.0, 0.0, 1.0, SLOW_MESSAGE, 3),
    ],
    ids=[
        "the site kept its pace",
        "a timer is this inexact",
        "the site was as late as it may be",
        "another error",
        "the site is late every time",
        "the process stands still every time",
        "the disk is slow every time",
    ],
)
def test_a_stopped_download_is_tried_again_only_when_the_site_fell_behind(late, held_up, files, message, tries, excused):
    site, seen = ByteSite(Path("."), "http://127.0.0.1:1"), []

    def attempt(n: int):
        assert (site.late, site.held_up, site.file_waits) == (0.0, 0.0, []), "what the try before measured was kept"
        seen.append(n)
        site.late, site.held_up = late, held_up
        site.file_waits += [(n, files / 2)] * 2
        raise dl.DownloadError(message)

    with pytest.raises(dl.DownloadError, match=message):
        goes_through(site, attempt)
    assert seen == list(range(tries))
    assert [f"try {n} is made again" in said for n, said in enumerate(excused(), 1)] == [True] * (tries - 1)


@pytest.mark.parametrize("why", ["the computer stood still for 0.50 s", "small files took 0.50 s"])
@pytest.mark.parametrize("held, tries, error", [
    ([0.0], 1, AssertionError),  # this process was let run: reel-lens is too slow
    ([STILL_S], 1, AssertionError),
    ([0.5, 0.0], 2, AssertionError),  # what the first try measured doesn't excuse the second
    ([0.5, 0.5, 0.5], 3, AssertionError),
    ([0.5], 1, KeyError),  # not one that a standstill explains
])
def test_an_attempt_is_made_again_only_when_the_machine_held_it_back(held, tries, error, why, excused):
    seen, made = types.SimpleNamespace(stopped=9.0, file_waits=[(0, 9.0)]), []

    def attempt(n: int):
        made.append((n, seen.stopped, len(seen.file_waits)))
        if "files" in why:
            seen.file_waits.extend([(0, held[n] / 2), (1, held[n] / 2)])
        else:
            seen.stopped = held[n]
        raise error("the reason")

    with pytest.raises(error):
        undisturbed(seen, attempt)
    assert made == [(n, 0.0, 0) for n in range(tries)]
    assert excused() == [f"try {n} is made again, because {why}: AssertionError('the reason')" for n in range(1, tries)]
    assert undisturbed(seen, lambda n: n) == 0


@pytest.mark.parametrize("lost, files, fine", [(0.6, 0.0, True), (0.5, 0.0, False), (0.0, 0.6, True), (0.0, 0.5, False), (0.3, 0.4, False), (0.4, 0.3, False)])
def test_an_outcome_is_explained_only_by_what_held_the_test_back(lost, files, fine, excused):
    """A file waits too while the computer stands still, so only the longer of the two counts."""
    seen = types.SimpleNamespace(lost=lost, file_waits=[(0, files)])
    assert explained(seen, "it is late", 0.5) is fine
    assert excused() == ["it is late, because " + ("the computer stood still for 0.60 s" if lost else "small files took 0.60 s")] * fine


def test_the_site_notices_when_a_piece_comes_late(byte_site, monkeypatch):
    """Twice the slack late, and asked to be over the slack: a sleep and a clock are only so exact (in CI on
    Windows with Python 3.11 a pause 0.1 s too long once measured 0.0989 s on the clock used before)."""
    sleep = time.sleep
    late = 2 * PACE_SLACK_S
    monkeypatch.setattr(time, "sleep", lambda s: sleep(s + late if s == 0.0101 else s))  # only this page's pause
    with urllib.request.urlopen(f"{byte_site.url}/paced/32768/16384/0.0101", timeout=10) as response:
        assert response.read() == bytes(32768)
    assert byte_site.late > PACE_SLACK_S


def test_the_site_measures_how_late_each_piece_comes(byte_site, monkeypatch):
    """On a clock this test moves, so the numbers are exact: a pause that ends on time is no lateness (were it
    one, every stopped download would be tried again), and of several late pieces the latest counts."""
    now = [0.0]
    longer: list[float] = []  # how much longer than asked the next pauses of the page take
    sleep = time.sleep

    def paused(s: float) -> None:  # only the page's pauses pass on this test's clock; every other sleep is real
        if s == 0.04:
            now[0] += s + (longer.pop(0) if longer else 0.0)
        else:
            sleep(s)

    monkeypatch.setattr(time, "perf_counter", lambda: now[0])
    monkeypatch.setattr(time, "sleep", paused)

    def lateness() -> float:
        byte_site.late = 0.0
        with urllib.request.urlopen(f"{byte_site.url}/slow/49152", timeout=10) as response:
            assert response.read() == bytes(49152)  # three pieces; no length, so read() ends when the page is done
        return byte_site.late

    assert lateness() == 0.0
    longer[:] = [0.25, 0.1, 0.0]
    assert lateness() == pytest.approx(0.25)


def test_the_site_notices_when_reel_lens_asks_late_for_the_rest(byte_site, monkeypatch):
    """Then the process that downloads was held up, which the heartbeat doesn't see. On a clock this test moves:
    what counts is the time since the last piece was sent, also when the page's pause after it takes longer than
    asked (in CI on a Mac 0.01 s once took 0.08 s)."""
    now = [100.0]
    sleep = time.sleep

    def paused(s: float) -> None:  # only the page's pauses pass on this test's clock; every other sleep is real
        if s == 0.0101:
            now[0] += 0.08
        else:
            sleep(s)

    monkeypatch.setattr(time, "perf_counter", lambda: now[0])
    monkeypatch.setattr(time, "sleep", paused)
    link = f"{byte_site.url}/hiccup/2000/1000/0.0101/1000"
    with urllib.request.urlopen(link, timeout=10) as answer:
        assert len(answer.read(1000)) == 1000
        ends = time.monotonic() + 10
        while not byte_site.last_piece and time.monotonic() < ends:
            sleep(0.01)
        assert byte_site.last_piece == 100.0
        now[0] += dl.SOCKET_TIMEOUT_S + dl.RETRY_PAUSE_S + 0.5
        with urllib.request.urlopen(urllib.request.Request(link, headers={"Range": "bytes=1000-"}), timeout=10) as rest:
            assert len(rest.read()) == 1000
    assert byte_site.late == pytest.approx(0.08 + 0.5)


def test_the_heartbeat_measures_how_long_the_process_stood_still():
    """On a clock this test moves: waits that come back on time are no hold-up (were they one, every stopped
    download would be tried again), and of several hold-ups the longest counts. site.lost is the sum of them, and
    site.now goes on without them, but with what the process computed."""

    def measured(*longer, computing=0.0, clock=None):  # how much longer than asked each wait takes; then the site closes
        site, now, busy, left = ByteSite(Path("."), "http://127.0.0.1:1"), [0.0], [0.0], list(longer)

        def nap(s: float) -> None:
            late = left.pop(0)
            now[0] += s + late
            busy[0] += late * computing
            if not left:
                site.done.set()

        heartbeat(site, clock=clock or (lambda: now[0]), nap=nap, worked=lambda: busy[0])
        assert not left
        return site.held_up, site.stopped, site.lost, site.now

    assert measured(0.0, 0.0, 0.0) == pytest.approx((0.0, 0.0, 0.0, 0.03))
    assert measured(0.0, 0.25, 0.05, 0.1, 0.0) == pytest.approx((0.25, 0.25, 0.35, 0.1))
    assert measured(0.0, 0.25, 0.1, 0.0, computing=1.0) == pytest.approx((0.25, 0.0, 0.0, 0.39)), "it computed all the time"
    looks = itertools.count()  # a standstill of a second at every look at the clock, and so between any two waits
    assert measured(0.0, 0.0, 0.0, clock=lambda: float(next(looks)))[3] == pytest.approx(0.03)


@pytest.mark.skipif(not getattr(sys, "_is_gil_enabled", lambda: True)(), reason="needs CPython's GIL")
def test_the_heartbeat_runs_beside_the_site(byte_site):
    """One call that keeps the interpreter to itself, twice as long each time, until the fixture's heartbeat
    has seen it: during such a call no other thread runs (CPython with its GIL), as on a machine that stands
    still, but the process computes. Only a heartbeat that never notices one or the other fails this, however
    slow the machine. Next to other programs the process is not let run for a part of each call, too, and what the
    heartbeat says about that must be no more than it was."""
    n, waited = 2**20, 0.0
    while byte_site.held_up <= PACE_SLACK_S or byte_site.stopped > waited + byte_site.held_up / 2:
        byte_site.held_up = byte_site.stopped = 0.0
        began, worked = time.perf_counter(), time.process_time()
        sum(range(n))
        computed = time.process_time() - worked
        waited = time.perf_counter() - began - computed
        assert computed < 2, "the process stood still for 2 s and the heartbeat missed it"
        time.sleep(0.05)  # the heartbeat's turn
        n *= 2


class TestTheClockOfTheSearches:
    @pytest.fixture
    def machine(self):
        return SimpleNamespace(now=5.0, lost=0.0)

    def test_every_search_has_the_one_that_stands_still_with_the_computer(self, machine, computers_time):
        from reel_lens import cut_short, frames, sheets

        for machine.now in (5.0, 7.5):  # the last beat was long ago
            assert [module.time.monotonic() for module in (cut_short, frames, sheets)] == [machine.now + BEAT_S] * 3

    @pytest.mark.parametrize("clock, lost, shows", [(5.0, 0.0, 5.0), (5.004, 0.0, 5.004), (9.0, 0.0, 5.01), (9.004, 4.0, 5.004)])
    def test_it_runs_between_two_beats(self, clock, lost, shows):
        """Were it to go on with every beat only, a search that gets a thousandth of its time would not notice."""
        assert without_standstills(SimpleNamespace(now=5.0, lost=lost), lambda: clock) == pytest.approx(shows)

    @pytest.mark.parametrize("seen_by_the_clock", [0.0, 4.0], ids=["after the clock was read", "before it"])
    def test_a_standstill_while_it_is_read_does_not_put_it_back(self, seen_by_the_clock):
        """Regression: a deadline set right then had passed two seconds before."""
        seen = SimpleNamespace(now=5.0, lost=0.0)

        def clock() -> float:
            seen.lost = 4.0
            return 5.004 + seen_by_the_clock

        assert 5.004 <= without_standstills(seen, clock) <= 5.01


@pytest.mark.parametrize(
    "tries, passes",
    [
        ([(1.6, 0.0)], True),
        ([(3.0, 0.0)], False),
        ([(9.3, 0.0)], False),
        ([(9.3, 2.0)], False),
        ([(3.05, PACE_SLACK_S)], False),
        ([(9.3, 7.5), (1.6, 0.0)], True),
        ([(9.3, 7.5), (9.3, 0.0)], False),
        ([(9.3, 7.5), (9.3, 7.5), (1.6, 0.0)], True),
        ([(9.3, 7.5), (9.3, 7.5), (9.3, 7.5)], False),
    ],
    ids=[
        "in time",
        "as long as the bound",
        "the machine ran",
        "the machine stood still, but not for long enough",
        "a timer is this inexact",
        "the machine stood still once",
        "too long again while the machine ran",
        "the machine stood still twice",
        "the machine stood still every time",
    ],
)
def test_a_call_that_took_too_long_is_made_again_only_when_the_machine_stood_still(tries, passes, excused):
    """Each try: how long it took, and how long the process was not let run meanwhile. The bound is 3 s, and before the
    first try the machine stood still for a minute, which excuses nothing."""
    site, left = ByteSite(Path("."), "http://127.0.0.1:1"), list(tries)
    site.stopped = 60.0

    def timed(call, limit_s):
        took, stopped = left.pop(0)  # nothing left: a try too many
        site.stopped = max(site.stopped, stopped)
        return call(), took

    if passes:
        assert ends_in_time(site, lambda n: n, 3.0, timed, lambda _: 0.0) == len(tries) - 1
    else:
        with pytest.raises(AssertionError, match=rf"try {len(tries)} took \d\.\d\d s, not under 3\.00 s, and gave {len(tries) - 1}\."):
            ends_in_time(site, lambda n: n, 3.0, timed, lambda _: 0.0)
    assert not left, "a try was not made"
    assert [said[:10] for said in excused()] == [f"try {n} took" for n in range(1, len(tries))]


def test_what_python_warns_of_meanwhile_is_not_put_down_to_the_computer(excused):
    warnings.warn("unclosed <socket.socket fd=11>", ResourceWarning, stacklevel=1)
    warnings.warn("try 1 took 9.30 s", Excused, stacklevel=1)
    assert excused() == ["try 1 took 9.30 s"]


@pytest.mark.parametrize("took, waited, passes", [(4.4, 1.5, True), (4.5, 1.5, False), (4.4, 0.0, False)])
def test_a_call_on_a_busy_computer_is_in_time_when_it_would_have_been_alone(took, waited, passes, excused):
    site = ByteSite(Path("."), "http://127.0.0.1:1")
    try:
        assert ends_in_time(site, lambda n: n, 3.0, lambda call, _: (call(), took), lambda _: waited) == 0 and passes
    except AssertionError as late:
        assert not passes and f"try 1 took {took:.2f} s" in str(late) and f"waited about {waited:.2f} s for a core" in str(late)
    assert len(excused()) == passes


@pytest.mark.parametrize("stopped, waited, passes", [(4.0, 1.5, True), (4.0, 1.3, False), (0.0, 1.5, False)])
def test_a_busy_computer_can_stand_still_too(stopped, waited, passes, excused):
    """Regression: neither of the two alone explained the 8.4 s, so a call that was in time without both failed."""
    site, left = ByteSite(Path("."), "http://127.0.0.1:1"), [8.4, 1.6]

    def timed(call, limit_s):
        site.stopped = stopped
        return call(), left.pop(0)

    try:
        assert ends_in_time(site, lambda n: n, 3.0, timed, lambda _: waited) == 1 and passes
    except AssertionError as late:
        assert not passes and "try 1 took 8.40 s" in str(late)
    assert len(excused()) == passes and len(left) == 1 - passes


def test_what_has_to_be_quick_is_held_to_its_bound(machine):
    with pytest.raises(AssertionError, match=r"^took \d+\.\d\d s, not under 0\.2 s"):
        quick(machine, lambda: time.sleep(0.4), 0.2)
    assert quick(machine, lambda: "there", 5) == "there"


@pytest.mark.parametrize("told", [True, False], ids=["told", "measured"])
@pytest.mark.parametrize("took, tries, passes", [
    (0.61, [0.7, 0.5, 0.6], True),  # the red run on Windows
    (0.90, [0.5, 0.5, 0.5], True),
    (0.96, [0.5, 0.5, 0.5], False),  # half a second more than this computer needs
    (0.96, [0.9, 0.5, 0.9], False),  # by the quickest try, as what is held to the bound
    (0.55, [0.05, 0.05, 0.05], False),  # an ordinary computer: no more than the bound was
])
def test_a_slow_computer_is_told_from_a_wait(monkeypatch, excused, took, tries, passes, told):
    """On a clock this test moves: what a computer needs without reel-lens is taken off, and nothing else."""
    now, left = [0.0], [*tries]

    def alone():
        seconds = left.pop(0)
        now[0] += seconds + 5 * told  # only a part of it counts, which it says then
        return seconds if told else SimpleNamespace(returncode=0)  # what it gives besides is no time

    monkeypatch.setattr("conftest.time", SimpleNamespace(perf_counter=lambda: now[0]))
    assert slow_here(took, 0.45, alone, len(tries)) is passes and not left
    assert len(excused()) == passes


def test_what_has_to_be_quick_can_be_as_slow_as_the_computer(machine, excused):
    """The same work alone is asked for only where the bound is not kept, and a wait stays one."""
    alone = []
    assert quick(machine, lambda: "there", 5, 4, lambda: alone.append(1)) == "there" and not alone
    assert quick(machine, lambda: time.sleep(0.4), 0.2, 0.3, lambda: time.sleep(0.4)) is None
    assert "are what this computer takes without reel-lens" in excused()[-1]
    with pytest.raises(AssertionError, match=r"^took \d+\.\d\d s, not under 0\.2 s"):
        quick(machine, lambda: time.sleep(0.4), 0.2, 0.3, lambda: alone.append(1))
    assert len(alone) in (5, 10, 15)  # it is made again where the computer stands still
    with pytest.raises(AssertionError, match=r"^took \d+\.\d\d s, not under 0\.3 s"):
        quick(machine, lambda: time.sleep(0.4), 0.3, 0.1, lambda: 0.2)  # in the bound without the computer's part, but not in `rest`


@pytest.mark.parametrize("took, waited, passes", [(2.9, 0.0, True), (3.0, 0.0, False), (4.4, 1.5, True), (4.5, 1.5, False)])
def test_in_good_time_takes_off_only_the_wait_for_a_core(monkeypatch, took, waited, passes, excused):
    monkeypatch.setattr("conftest.crowded_out", lambda computed: 10 * computed)
    assert in_good_time(took, waited / 10, 3.0) is passes
    assert len(excused()) == (passes and took >= 3)


@pytest.mark.parametrize("own, closing, stopped, crowd, tries, passes", [
    ([1.7] * 2, [2.2], 0.0, 0.0, 2, True),  # the red run on Windows
    ([1.7], [], 0.0, 0.0, 1, True),
    ([3.7], [], 0.0, 0.0, 1, False),  # reel-lens itself is late
    ([3.7], [2.2], 0.0, 0.0, 1, False),
    ([1.7, 3.7], [2.2], 0.0, 0.0, 2, False),  # and that was hidden, because its deadline ran on while the file closed
    ([1.7] * 3, [2.2] * 3, 0.0, 0.0, 3, True),  # a disk that is always slow
    ([1.7, 1.7, 3.7], [2.2] * 3, 0.0, 0.0, 3, False),
    ([1.7], [2.2], 0.0, 1.5, 1, True),  # a computer that is busy too, which is reason enough
    ([3.7], [2.2], 0.0, 1.5, 1, False),  # only the longer of the two counts
    ([1.7] * 2, [2.2], 2.2, 0.0, 2, True),  # all of it stood still, which already is a reason: only one of them counts
    ([1.7] * 2, [2.2], 0.1, 0.0, 2, True),  # a part of it stood still
    ([3.5, 1.7], [2.2], 2.0, 0.0, 2, True),
    ([3.7], [2.2], 0.1, 0.0, 1, False),
])
def test_the_wait_for_a_lock_file_to_close_is_taken_off(
    monkeypatch, tmp_path, excused, own, closing, stopped, crowd, tries, passes
):
    """On a clock this test moves, for each try: how long the call takes on its own, and how long its lock file takes to
    close."""
    site, now, left, made, close = ByteSite(Path("."), "http://127.0.0.1:1"), [0.0], [*closing], [], os.close

    def slow(fd: int) -> None:
        now[0] += left.pop() if left else 0.0
        close(fd)

    def call(n: int) -> int:
        with file_lock(tmp_path / "a.lock", 5, "this test"):
            now[0] += own[n]
        site.file_waits.append((-1, 60.0))  # another thread's: the call didn't wait for it
        site.stopped = stopped if n == 0 else 0.0
        site.lost += site.stopped
        made.append(n)
        return n

    def timed(call, limit_s):
        began = now[0]
        return call(), now[0] - began

    monkeypatch.setattr(os, "close", slow)
    time_files(site, monkeypatch, clock=lambda: now[0], worked=lambda: 0.0)
    site.file_waits.append((threading.get_ident(), 60.0))  # from before the call: excuses nothing
    site.lost = 60.0  # this too, and it takes nothing away
    if passes:
        assert ends_in_time(site, call, 3.6, timed, lambda _: crowd) == tries - 1
        assert len(excused()) == len(closing)
    else:
        file = closing[tries - 1] if len(closing) >= tries else 0.0
        told = rf"^try {tries} took {own[-1] + file:.2f} s, not .*, and the call {max(0.0, file - stopped):.2f} s for small files"
        with pytest.raises(AssertionError, match=told):
            ends_in_time(site, call, 3.6, timed, lambda _: crowd)
    assert len(made) == tries


@pytest.mark.parametrize("computing", [0.0, 1.0], ids=["", "another thread keeps the interpreter to itself"])
def test_only_a_small_file_can_make_the_call_wait(tmp_path, computing):
    """On clocks this test moves: every call here takes 2.2 s. A pipe can wait for what is at its other end, and a large
    file takes as long as its size asks for."""
    site, now, busy = ByteSite(Path("."), "http://127.0.0.1:1"), [0.0], [0.0]

    def slow(call):
        def one(*args, **options):
            now[0] += 2.2
            busy[0] += 2.2 * computing
            return call(*args, **options)

        return one

    def waits(name: str, *what, **options) -> int:
        site.file_waits.clear()
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(os, name, slow(getattr(os, name)))
            time_files(site, patch, clock=lambda: now[0], worked=lambda: busy[0])
            with contextlib.suppress(OSError):
                got.append(getattr(os, name)(*what, **options))
        assert all(found == (threading.get_ident(), pytest.approx(2.2)) for found in site.file_waits)
        return len(site.file_waits)

    long, got = not computing, []
    small, large, folder = tmp_path / "small", tmp_path / "large", tmp_path / "folder"
    assert waits("open", small, os.O_RDWR | os.O_CREAT) == waits("open", str(small), os.O_RDWR) == long
    first, second = got
    assert waits("write", first, b"proof") == waits("ftruncate", first, 0) == long and small.stat().st_size == 0
    assert not waits("ftruncate", first, 2**20) and not waits("write", second, bytes(2**20)), "a small file until then"
    os.ftruncate(first, 2**20 - 1)
    assert not waits("write", second, b"no")
    os.ftruncate(first, 0)
    assert not waits("fsync", first), "who calls it wants to wait for the disk"
    os.close(second)
    assert waits("mkdir", folder / "a") == long and not folder.exists(), "Python asks for the inner one of two new folders first"
    assert waits("mkdir", folder) == long and folder.is_dir()
    assert waits("close", first) == waits("rename", small, folder / "b") == waits("replace", folder / "b", small) == long
    large.touch()
    os.truncate(large, 2**20)
    (folder / "a").touch()
    assert not waits("open", large, os.O_RDWR) and not waits("close", got.pop())
    assert not waits("rename", large, folder / "b") and not waits("replace", folder / "b", large)
    reads, writes = os.pipe()
    assert not waits("write", writes, b"a") and not any(waits("close", end) for end in (reads, writes))
    if os.open in os.supports_dir_fd:
        at = os.open(folder, os.O_RDONLY)
        assert waits("open", "a", os.O_RDONLY, dir_fd=at) == waits("mkdir", "c", dir_fd=at) == waits("rmdir", "c", dir_fd=at) == long
        os.close(got.pop(-3))
        assert waits("rename", "a", "c", src_dir_fd=at, dst_dir_fd=at) == waits("rename", "c", "a", src_dir_fd=at, dst_dir_fd=at) == long
        os.close(at)
        os.mkfifo(folder / "pipe")
        assert not waits("open", folder / "pipe", os.O_RDWR) and not waits("close", got.pop())
        (folder / "pipe").unlink()
    assert waits("rmdir", folder) == long and folder.exists(), "one that fails in the end took as long"
    assert waits("remove", folder / "a") == waits("rmdir", folder) == waits("unlink", small) == waits("unlink", small) == long
    assert not waits("unlink", large) and not list(tmp_path.iterdir())


def _in_a_circle(path: Path, mode: str) -> None:
    kept = [open(path, mode)]
    kept.append(kept)


@pytest.mark.parametrize("mode, close", [
    ("wb", lambda path, mode: open(path, mode).close()),
    ("w", lambda path, mode: open(path, mode).close()),
    ("r+b", lambda path, mode: os.fdopen(os.open(path, os.O_RDWR), mode).close()),
    ("wb", lambda path, mode: path.open(mode) and None),  # nothing names it any more
    ("wb", lambda path, mode: _in_a_circle(path, mode) or gc.collect()),
], ids=["closed", "text", "of a descriptor", "let go", "found by the collector"])
@pytest.mark.filterwarnings("ignore::ResourceWarning")
def test_a_file_of_python_can_make_the_call_wait(monkeypatch, tmp_path, excused, mode, close):
    """In CI on Windows the call waited for the garbage collector, which closed a file (run 52845466926). On a clock this
    test moves: closing a file takes 2.2 s, whoever does it, and the rest of the call 1.7 s or 3.7 s."""
    site, now, python_open = ByteSite(Path("."), "http://127.0.0.1:1"), [0.0], io.open

    def slow(*args, **options):
        file = python_open(*args, **options)
        raw = getattr(file, "buffer", file).raw
        closed = raw.close

        def one():
            now[0] += 0 if raw.closed else 2.2
            closed()

        raw.close = one
        return file

    def timed(call, limit_s):
        began = now[0]
        return call(), now[0] - began

    def call(own: float, size: int = 0):
        def one(n):
            now[0] += own
            close(path, mode)

        path = tmp_path / "a"
        path.touch()
        if size:
            monkeypatch.setattr(os, "fstat", lambda fd: SimpleNamespace(st_mode=stat.S_IFREG, st_size=size))
        return ends_in_time(site, one, 3.6, timed, lambda _: 0.0)

    monkeypatch.setattr(io, "open", slow)
    time_files(site, monkeypatch, clock=lambda: now[0], worked=lambda: 0.0)
    call(1.3)
    assert not excused() and now == [pytest.approx(3.5)]
    call(1.7)
    assert len(excused()) == 3, "it takes as long every time"
    with pytest.raises(AssertionError, match=r"^try 1 took 5.90 s, not .*, and the call 2.20 s for small files"):
        call(3.7)  # reel-lens itself is late
    with pytest.raises(AssertionError, match=r"^try 1 took 3.90 s, not .*, and the call 0.00 s for small files"):
        call(1.7, 2**20)


@pytest.mark.parametrize("slow, use", [
    ("open", lambda path: open(path, "wb").close()),
    ("open", lambda path: open(path, "wb", 0).close()),
    ("open", lambda path: path.with_name("new").open("w").close()),
    ("open", lambda path: tempfile.TemporaryFile(dir=path.parent).close()),
    ("write", lambda path: path.write_bytes(b"the last bytes")),  # written when it closes, as those of a download are
    ("truncate", lambda path: open(path, "ab").truncate()),
], ids=["open", "without a buffer", "make", "tempfile", "write", "truncate"])
@pytest.mark.filterwarnings("ignore::ResourceWarning")
def test_every_step_at_a_file_of_python_can_make_the_call_wait(monkeypatch, tmp_path, slow, use):
    """In CI on Windows writing the last bytes of a stopped download took long (run 52880633310). On a clock this test moves:
    one step takes 2.2 s, and counts once."""
    site, now, python_open, os_open, held = ByteSite(Path("."), "http://127.0.0.1:1"), [0.0], io.open, os.open, []

    def waits(*args, **options):
        now[0] += 2.2
        held.append(slow)

    def opened(*args, **options):
        if slow == "open" and "opener" not in options:
            waits()
        file = python_open(*args, **options)
        if slow != "open":
            raw = getattr(file, "buffer", file).raw
            step = getattr(raw, slow)
            setattr(raw, slow, lambda *what: waits() or step(*what))
        return file

    monkeypatch.setattr(io, "open", opened)
    monkeypatch.setattr(os, "open", lambda *args, **options: waits() or os_open(*args, **options))
    time_files(site, monkeypatch, clock=lambda: now[0], worked=lambda: 0.0)
    use(tmp_path / "a")
    assert held == [slow] and site.file_waits == [(threading.get_ident(), pytest.approx(2.2))]


def test_much_to_write_is_no_slow_disk(monkeypatch, tmp_path):
    """A file is small only until a step makes it large."""
    site, clock = ByteSite(Path("."), "http://127.0.0.1:1"), itertools.count()
    time_files(site, monkeypatch, clock=lambda: next(clock), worked=lambda: 0.0)
    with open(tmp_path / "a", "wb") as file:
        site.file_waits.clear()
        file.write(bytes(2**20))
        file.truncate(2**20)
        file.truncate(0)
        assert not site.file_waits
        os.lseek(file.fileno(), 0, os.SEEK_SET)
        file.raw.write(b"a")
        file.truncate(1)
        assert len(site.file_waits) == 2
        file.truncate(2**20)
        assert len(site.file_waits) == 2


@pytest.mark.filterwarnings("ignore::ResourceWarning")
def test_timing_a_file_of_python_leaves_it_as_it_was(monkeypatch, tmp_path):
    """It closes once nothing names it any more, one without a buffer too, and counts once. A pipe never does. On a clock
    that goes on by a second whenever it is read."""
    site, clock = ByteSite(Path("."), "http://127.0.0.1:1"), itertools.count()
    time_files(site, monkeypatch, clock=lambda: next(clock), worked=lambda: 0.0)
    for buffering, waits in ((0, 0), (-1, 1)):
        file = open(tmp_path / "a", "wb", buffering)
        assert site.file_waits.pop() == (threading.get_ident(), 1)  # to open it
        fd = file.fileno()
        del file
        with pytest.raises(OSError):
            os.fstat(fd)
        assert site.file_waits == [(threading.get_ident(), 1)] * waits
        site.file_waits.clear()
    for fd, mode in zip(os.pipe(), ("rb", "wb"), strict=True):
        open(fd, mode).close()
    assert not site.file_waits
    with open(tmp_path / "a", "rb") as file:
        file.raw.close()
        file.raw.close()
    assert site.file_waits == [(threading.get_ident(), 1)] * 2  # opened and closed


def test_a_file_that_an_earlier_test_left_open_counts_too(tmp_path):
    """The collector closes it in the middle of a later call, which waits for it as for its own."""
    earlier, later, clock = types.SimpleNamespace(), types.SimpleNamespace(), itertools.count()
    with pytest.MonkeyPatch.context() as patch:
        time_files(earlier, patch, clock=lambda: next(clock), worked=lambda: 0.0)
        file, another = open(tmp_path / "a", "wb"), open(tmp_path / "b", "wb")
        earlier.file_waits.clear()
        another.close()
        assert len(earlier.file_waits) == 1
    with pytest.MonkeyPatch.context() as patch:
        time_files(later, patch)
        assert not later.file_waits
        file.close()
    assert later.file_waits == [(threading.get_ident(), 1)]


def test_an_ordinary_download_waits_for_no_file(byte_site, tmp_path):
    """What ends_in_time takes off for a file must be the exception. Of five downloads one shows it, on a slow computer too."""
    link, waits = offer(byte_site, "plain", lambda b: fmt(f"{b}/sized/1000")), []

    class Slow:
        def __fspath__(self) -> str:
            time.sleep(2 * STILL_S)
            return str(tmp_path / "a")

    for n in range(5):
        byte_site.file_waits.clear()
        dl.download(link, Settings(cache_dir=tmp_path / f"cache{n}"))
        waits.append(len(byte_site.file_waits))
    assert min(waits) == 0, waits
    (tmp_path / "a").touch()
    os.unlink(Slow())
    assert byte_site.file_waits, "the site keeps no time of its files"


def test_only_a_wait_for_a_core_counts_as_one(monkeypatch):
    """On clocks this test moves: how long the loop takes, and how much of it the process computes."""
    for share, waited in ((1.0, 0.0), (0.25, 6.0), (2.0, 0.0)):  # the last with a second thread that computes too
        now = [0.0]
        monkeypatch.setattr(time, "perf_counter", lambda: now[0])
        monkeypatch.setattr(time, "process_time", lambda: now.append(now.pop() + 0.01) or now[0] * share)
        assert crowded_out(2.0) == pytest.approx(waited, abs=0.2), share

    times = itertools.count()  # nine seconds of standstill in one of the three looks
    monkeypatch.setattr(time, "perf_counter", lambda: 9.0 * (next(times) > 2) + now[0])
    monkeypatch.setattr(time, "process_time", lambda: now.append(now.pop() + 0.01) or now[0])
    assert crowded_out(2.0) == pytest.approx(0.0, abs=0.2)


def test_a_call_waits_for_a_core_only_with_what_it_computed_itself(byte_site):
    """Not with the time on the clock, nor with what this process and its programs computed before the call. Else a real
    delay on a busy computer would pass for a wait."""
    program = [sys.executable, "-c", "import time\nwhile time.process_time() < 0.3: pass"]
    subprocess.run(program, check=True)
    asked = []

    def waits_and_computes(n: int):
        time.sleep(1.5)
        subprocess.run(program, check=True)

    with pytest.raises(AssertionError, match="^try [123] took"):
        ends_in_time(byte_site, waits_and_computes, 0.2, waited=lambda computed: asked.append(computed) or 0.0)
    assert 0 <= asked[0] < 1.5
    assert os.name == "nt" or asked[0] > 0.2  # Windows doesn't count the programs, others do in steps of 0.01 s


@pytest.mark.parametrize("reading", [0, 0.8], ids=["", "the code comes from a slow disk"])
def test_a_call_that_took_too_long_says_where_it_was(byte_site, monkeypatch, reading):
    """Only the call is kept waiting here, so the machine is no excuse. In many short waits, each of which a machine
    that stands still makes longer: so none of that hides in the 0.6 s. Around the call it can, and costs a try."""
    lines = traceback.format_stack
    monkeypatch.setattr(traceback, "format_stack", lambda *args: time.sleep(reading) or lines(*args))

    spent = []

    def kept_waiting(n: int):
        began = time.perf_counter()
        for _ in range(60):
            time.sleep(0.01)
        spent.append(time.perf_counter() - began)

    def attempt(_):
        with pytest.raises(AssertionError) as late:
            ends_in_time(byte_site, kept_waiting, 0.2, waited=lambda _: 0.0)  # its look at the computer would hide a missing wait
        said = re.match(r"(?s)try [12] took (\d+\.\d\d) s, not under 0\.20 s.*, in kept_waiting\n", str(late.value))
        assert said and float(said[1]) < spent[-1] + 0.4, late.value  # the call itself, without the reading

    undisturbed(byte_site, attempt)


@pytest.mark.parametrize("measure", ["late", "held_up"])
def test_a_download_stopped_while_the_site_fell_behind_is_tried_again(measure, excused):
    site, seen = ByteSite(Path("."), "http://127.0.0.1:1"), []

    def attempt(n: int):
        seen.append(n)
        if n == 0:
            setattr(site, measure, PACE_SLACK_S + 0.001)
            raise dl.DownloadError(SLOW_MESSAGE)
        return "the video"

    assert goes_through(site, attempt) == "the video"
    assert seen == [0, 1]
    assert len(excused()) == 1  # and so it doesn't stand in the sum of every run


def test_a_trickle_is_stopped_long_before_the_deadline(byte_site, tmp_path, progress_rule):
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "drip", lambda b: fmt(f"{b}/trickle/1024/0.1"))
    outcome = ends_in_time(byte_site, lambda n: dl.download(link, settings), progress_rule + 1)
    assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(SLOW_MESSAGE)
    assert cache_files(settings) == ["videos"]


def test_a_portrait_video_from_a_site_that_stalls_is_not_tried_again(byte_site, tmp_path, progress_rule):
    """Its smaller version would stall too."""
    message = refused(_portrait(byte_site, "trickle/1024/0.1"), Settings(cache_dir=tmp_path / "cache"))
    assert message.startswith(SLOW_MESSAGE)
    assert "/sized/1000" not in byte_site.sent


@pytest.mark.parametrize("protocol", ["m3u8_native", "https"], ids=["hls of hung fragments", "one hung file"])
def test_a_hung_site_is_stopped_long_before_the_deadline(byte_site, tmp_path, progress_rule, protocol):
    """Every read times out and is tried again, and yt-dlp skips an HLS fragment that failed all its tries
    and goes on with the next: 40 hung fragments took about 50 s each with the real timeout."""
    settings = Settings(cache_dir=tmp_path / "cache")
    url = "{b}/hls/stall/40.m3u8" if protocol == "m3u8_native" else "{b}/stall"
    link = offer(byte_site, "hung", lambda b: fmt(url.format(b=b), protocol))
    outcome = ends_in_time(byte_site, lambda n: dl.download(link, settings), progress_rule + 1.5)
    assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(SLOW_MESSAGE)
    assert cache_files(settings) == ["videos"]


def test_a_download_that_slows_down_later_is_stopped(byte_site, tmp_path, progress_rule):
    """Every window must bring its bytes, not only the first."""
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "fading", lambda b: fmt(f"{b}/fading/{256 * 1024}/1024/0.1"))
    outcome = ends_in_time(byte_site, lambda n: dl.download(link, settings), progress_rule + 1)
    assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(SLOW_MESSAGE)
    assert cache_files(settings) == ["videos"]


def test_a_download_above_the_progress_rule_goes_through(byte_site, tmp_path, progress_rule):
    """128 KiB/s, twice the minimum, for 2 s."""
    link = offer(byte_site, "steady", lambda b: fmt(f"{b}/paced/{256 * 1024}/16384/0.125"))
    meta = goes_through(byte_site, lambda n: dl.download(link, Settings(cache_dir=tmp_path / f"cache{n}")))
    assert meta.path.read_bytes() == bytes(256 * 1024)


def test_one_read_that_times_out_does_not_stop_a_download_above_the_progress_rule(byte_site, tmp_path, progress_rule):
    """A site that goes silent once in the middle of a file (a busy server, a lost packet, a slow CI machine)
    costs one read, which gives up after SOCKET_TIMEOUT_S, and one retry. With the real values that is 10 s
    and a 1 s pause in a window of 30 s, so a download above the rule keeps going; the scaled rule must
    keep that proportion."""
    link = offer(byte_site, "hiccup", lambda b: fmt(f"{b}/hiccup/{256 * 1024}/16384/0.125/{96 * 1024}"))

    def attempt(n: int):
        byte_site.hiccups.clear()
        return dl.download(link, Settings(cache_dir=tmp_path / f"cache{n}"))

    meta = goes_through(byte_site, attempt)
    assert meta.path.read_bytes() == bytes(256 * 1024)
    assert max(byte_site.hiccups) > 0, "no request asked for the rest"
    assert not byte_site.spoke_again, "a silent request ended, so the read did not have to time out"


def test_the_pause_before_a_retry_doubles_to_its_cap_and_ends_with_the_deadline(monkeypatch):
    """The real pauses, which the scaled rule above shrinks: 1 s, 2 s, 4 s, and never past the deadline. The test moves
    the clock: on a real one half a second from now can come out as 0.5000000000000568."""
    clock = Hand(monkeypatch)
    budget = dl.Budget(10**9, clock.now + 600, 30.0, 1)
    assert [budget.retry_pause(n) for n in range(4)] == [1.0, 2.0, 4.0, 4.0]
    clock.now += 599.5
    assert budget.retry_pause(2) == 0.5
    clock.now += 0.5
    assert budget.retry_pause(2) == 0.0


@pytest.mark.parametrize("protocol", ["m3u8_native", "m3u8"], ids=["hls", "hls an extractor gives to ffmpeg"])
def test_a_stalled_hls_stream_ends_within_the_deadline(byte_site, tmp_path, short_deadline, protocol):
    """Every fragment stalls; yt-dlp skips a fragment that failed and tries the next."""
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "stalled", lambda b: fmt(f"{b}/hls/stall/40.m3u8", protocol))
    outcome = ends_in_time(byte_site, lambda n: dl.download(link, settings), short_deadline + 1.5)
    assert isinstance(outcome, dl.DownloadError) and cache_files(settings) == ["videos"]
    if "Read timed out" in str(outcome) and not any(path.startswith("/stall") for path in byte_site.requests):
        if explained(byte_site, "the list of the fragments, which has 0.3 s too and is asked for once, came too late", 0.2):
            return
    assert str(outcome).startswith(time_message(1.5)), outcome


def test_ffmpeg_gives_up_on_a_stalled_site(byte_site, tmp_path, monkeypatch):
    """ffmpeg's own reads have no time limit unless told (-rw_timeout)."""
    monkeypatch.setattr(dl, "SOCKET_TIMEOUT_S", 0.3, raising=False)
    byte_site.fields = A_PART  # handed to ffmpeg, see above
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "ffstall", lambda b: fmt(f"{b}/hls/stall/2.m3u8", "m3u8_native"))
    outcome = ends_in_time(byte_site, lambda n: dl.download(link, settings), 10)
    assert isinstance(outcome, dl.DownloadError)
    assert cache_files(settings) == ["videos"]


@pytest.mark.parametrize("live", [False, True], ids=["a trickle", "a live stream that does not say so"])
def test_a_stream_handed_to_ffmpeg_ends_with_the_deadline(byte_site, tmp_path, monkeypatch, short_deadline, segment, live):
    """Regression: ffmpeg reports nothing until it is done, so it ran on until the size limit, a trickle for hours."""
    import yt_dlp.utils

    started, start = [], yt_dlp.utils.Popen.__init__
    monkeypatch.setattr(yt_dlp.utils.Popen, "__init__", lambda self, *a, **k: start(self, *a, **k) or started.append(self))
    byte_site.fields, byte_site.live = A_PART, live
    kind = f"file/{segment.name}" if live else f"parts/200/0.2/{segment.name}"
    link = offer(byte_site, "ffslow", lambda b: fmt(f"{b}/hls/{kind}/3.m3u8", "m3u8_native"))
    settings = Settings(cache_dir=tmp_path / "cache")
    outcome = ends_in_time(byte_site, lambda n: dl.download(link, settings), short_deadline + 1.5)
    assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(time_message(1.5))
    assert cache_files(settings) == ["videos"]
    assert started and all(process.returncode is not None for process in started), "it still runs"


def test_a_large_version_handed_to_ffmpeg_leaves_time_for_the_smaller_one(byte_site, tmp_path, fitting_deadline, segment):
    """The large version of a portrait video gets half of the time, whoever downloads it."""
    link = _portrait(byte_site, f"hls/parts/200/0.2/{segment.name}/3.m3u8", **A_PART)
    comes_in_time(byte_site, link, tmp_path, fitting_deadline + 1.6)


def test_a_smaller_version_handed_to_ffmpeg_ends_with_the_deadline_too(byte_site, tmp_path, short_deadline, segment):
    """It has a budget of its own, because the large version used up the first one."""
    byte_site.fields = A_PART
    slow = f"hls/parts/200/0.2/{segment.name}/3.m3u8"
    large = lambda b: fmt(f"{b}/{slow}", "m3u8_native", format_id="large", width=1080, height=1920)
    smaller = lambda b: fmt(f"{b}/{slow}", "m3u8_native", format_id="small", width=480, height=854)
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "both", large, smaller)
    outcome = ends_in_time(byte_site, lambda n: dl.download(link, settings), short_deadline + 1.5)
    assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(time_message(1.5))
    assert cache_files(settings) == ["videos"]


def test_two_downloads_at_once_keep_a_deadline_each(machine):
    """The class yt-dlp starts ffmpeg from is there once for the whole server, so each thread looks up its own budget."""
    import yt_dlp.utils
    from yt_dlp.downloader import external

    def attempt(n: int) -> None:
        both, took = threading.Barrier(2), {}

        def wait(deadline_s: float) -> None:
            start = time.monotonic()
            with dl.ffmpeg_keeps_the_deadline(dl.Budget(MIB, start + deadline_s, 30, MIB)):
                both.wait(10)
                with external.Popen([sys.executable, "-c", "import time; time.sleep(30)"]) as process:
                    try:
                        process.wait()
                    except yt_dlp.utils.DownloadCancelled:
                        process.kill()
                        took[deadline_s] = time.monotonic() - start

        threads = [threading.Thread(target=wait, args=(deadline_s,), daemon=True) for deadline_s in (1.0, 4.0)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(20)
        # Windows waits in whole milliseconds, so the wait can end just before the time by the clock.
        assert 0.9 < took[1.0] < 3 and 3.9 < took[4.0] < 6

    undisturbed(machine, attempt)


def test_the_deadline_holds_for_an_ffmpeg_without_the_other_limits(monkeypatch):
    """A yt-dlp built otherwise may start its programs without limits.Program."""
    import yt_dlp.utils
    from yt_dlp.downloader import external

    monkeypatch.setattr(external, "Popen", type("Plain", (subprocess.Popen,), {}))
    start = time.monotonic()
    with (
        dl.ffmpeg_keeps_the_deadline(dl.Budget(MIB, start + 1, 30, MIB)),
        external.Popen([sys.executable, "-c", "import time; time.sleep(30)"]) as process,
    ):
        with pytest.raises(yt_dlp.utils.DownloadCancelled):
            process.wait()
        process.kill()
    assert time.monotonic() - start < 10


def test_ffmpeg_gets_the_deadline_once_however_many_downloads_run(byte_site, tmp_path, capfd):
    from yt_dlp.downloader import external

    link = offer(byte_site, "plain", lambda b: fmt(f"{b}/sized/1000"))
    dl.download(link, small(tmp_path / "first"))
    first = external.Popen
    dl.download(link, small(tmp_path / "second"))
    assert external.Popen is first, "one class more for each download, until Python's recursion limit"
    assert "in an unknown way" not in capfd.readouterr().err, "our own class is known"


@pytest.mark.parametrize("change", ["wait takes more", "wait takes no timeout", "no subprocess.Popen"])
def test_a_yt_dlp_that_waits_for_ffmpeg_another_way_still_downloads(
    byte_site, tmp_path, monkeypatch, capfd, segment, change
):
    from yt_dlp.downloader import external
    from yt_dlp.utils import Popen

    class Wider(Popen):
        def wait(self, timeout=None, *, reason="made up"):
            return super().wait(timeout)

        def __exit__(self, *exc):
            self.wait(reason="new")
            return super().__exit__(*exc)

    class Narrower(Popen):
        def wait(self):
            return super().wait()

    class Holder:
        def __init__(self, *args, **kwargs):
            self.process = Popen(*args, **kwargs)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.process.__exit__(*exc)

        def wait(self):
            return self.process.wait()

        def kill(self, timeout=None):
            self.process.kill(timeout=timeout)

    changed = {"wait takes more": Wider, "wait takes no timeout": Narrower, "no subprocess.Popen": Holder}[change]
    monkeypatch.setattr(external, "Popen", changed)
    byte_site.fields = A_PART
    link = offer(byte_site, "ffnew", lambda b: fmt(f"{b}/hls/file/{segment.name}/2.m3u8", "m3u8_native"))
    assert 0 < dl.download(link, small(tmp_path)).path.stat().st_size <= LIMIT
    assert "starts ffmpeg in an unknown way" in capfd.readouterr().err


@pytest.mark.parametrize("change", ["no name", "no class", "no module"])
def test_a_yt_dlp_that_starts_ffmpeg_another_way_still_downloads(byte_site, tmp_path, monkeypatch, capfd, change):
    """The extension takes a new yt-dlp by itself, so a change there must not end every download."""
    import yt_dlp.downloader
    from yt_dlp.downloader import external

    if change == "no name":
        monkeypatch.delattr(external, "Popen")
    elif change == "no class":
        monkeypatch.setattr(external, "Popen", lambda *args, **kwargs: None)
    else:
        monkeypatch.delattr(yt_dlp.downloader, "external")
        monkeypatch.setitem(sys.modules, "yt_dlp.downloader.external", None)
    meta = dl.download(offer(byte_site, "plain", lambda b: fmt(f"{b}/sized/1000")), small(tmp_path))
    assert meta.path.stat().st_size == 1000
    assert "without the deadline" in capfd.readouterr().err


def test_pages_that_lead_on_and_on_end_with_the_deadline(byte_site, tmp_path, monkeypatch, short_deadline):
    """Regression: the deadline held for the download alone, not for the pages before it."""
    monkeypatch.setattr(dl, "SOCKET_TIMEOUT_S", 20)  # no page may end it: on a computer that stands still one comes late
    settings = Settings(cache_dir=tmp_path / "cache")
    # Asked for a page it doesn't know, yt-dlp loads all its extractors: seconds on some computers, and longer than the
    # short deadline. So a page that leads nowhere has them all loaded first, with time enough.
    (byte_site.root / "nowhere.html").write_text("<html><body>Nothing here</body></html>")
    with monkeypatch.context() as patient:
        patient.setattr(dl, "DOWNLOAD_DEADLINE_S", 60)
        outcome, _ = in_time(lambda: dl.download(f"{byte_site.url}/file/nowhere.html", settings), 60)
    assert "Unsupported URL" in str(outcome), outcome
    outcome = ends_in_time(byte_site, lambda n: dl.download(f"{byte_site.url}/refresh/0", settings), short_deadline + 2)
    assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(time_message(1.5))
    assert cache_files(settings) == ["videos"]


def drip(site: ByteSite, name: str, where: str, how: str) -> str:
    """The link of a video whose page, file or first fragment never gets to its end (see DRIPS)."""
    path = f"/drip/{403 if where == 'error page' else 200}/{urllib.parse.quote(how)}"
    if where == "file":
        return offer(site, name, fmt(site.url + path))
    if where == "fragment":
        return offer(site, name, fmt(f"{site.url}/hls{path}/3.m3u8", "m3u8_native"))
    site.first[name] = path
    return offer(site, name, fmt(f"{site.url}/sized/5000"))


@pytest.mark.parametrize("client", ["requests", "urllib"])
@pytest.mark.parametrize("where", ["page", "error page", "file", "fragment"])
def test_a_site_that_drips_does_not_hold_the_call(byte_site, tmp_path, monkeypatch, short_deadline, where, client):
    """Regression: the deadline was looked at between two requests and two blocks only, not while a site gets to its
    answer or a page is read."""
    from yt_dlp.networking.common import _REQUEST_HANDLERS

    monkeypatch.setattr(dl, "SOCKET_TIMEOUT_S", 20)  # longer than all of it may take: the site may be held up too
    if client == "urllib":  # what yt-dlp takes where the package requests is missing
        monkeypatch.delitem(_REQUEST_HANDLERS, "Requests")
    settings = Settings(cache_dir=tmp_path / "cache")
    rest = max(4, 2 * len(DRIPS) * plain_takes(byte_site, tmp_path))  # for all but the waiting, more on a slow computer
    links = {how: drip(byte_site, f"v{n}", where, how) for n, how in enumerate(DRIPS)}
    outcomes: dict[str, tuple] = {}

    def one(how: str) -> None:
        with suppress(AssertionError):  # those that are missing are named below
            outcomes[how] = in_time(lambda: dl.download(links[how], settings), short_deadline + rest + 6)

    threads = [threading.Thread(target=one, args=(how,)) for how in DRIPS]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert [how for how in DRIPS if how not in outcomes] == []
    for how, (outcome, took) in outcomes.items():
        assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(time_message(1.5)), (how, outcome)
        assert took < short_deadline + rest, how
    assert cache_files(settings) == ["videos"]


@pytest.mark.parametrize("how", ["the lines before the answer", "the size of a chunk"])
def test_a_video_whose_site_dripped_can_be_asked_for_again(byte_site, tmp_path, monkeypatch, fitting_deadline, how):
    """The lock of the video is free again, although the site still holds the connection of the first call. Every attempt
    has both calls: one that found the video of the last attempt in the cache would always be quick."""
    monkeypatch.setattr(dl, "SOCKET_TIMEOUT_S", 20)  # a busy computer lets the site send its next byte late

    def attempt(n: int) -> None:
        settings, before = Settings(cache_dir=tmp_path / f"cache{n}"), threading.enumerate()
        outcome, _ = in_time(lambda: dl.download(drip(byte_site, "clip", "file", how), settings), fitting_deadline + 10)
        assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(time_message(fitting_deadline))
        left = [t for t in threading.enumerate() if t.name == "reel-lens fetch" and t not in before]
        assert len(left) == (how == "the lines before the answer") and all(t.daemon for t in left)  # none holds up the exit
        link = offer(byte_site, "clip", lambda b: fmt(f"{b}/sized/5000"))
        worked = computing()
        outcome, took = in_time(lambda: dl.download(link, settings), fitting_deadline + 10)
        assert in_good_time(took, computing() - worked, fitting_deadline - 0.1), f"it took {took:.2f} s"
        assert isinstance(outcome, dl.VideoMeta) and outcome.path.stat().st_size == 5000, outcome
        assert all(t.is_alive() for t in left)  # it did not wait for the end of that connection

    undisturbed(byte_site, attempt)


@pytest.mark.parametrize("how", ["gzip", "chunks"])
def test_a_slow_answer_that_gets_to_its_end_is_read_whole(byte_site, tmp_path, monkeypatch, clip, how):
    """The lines before it and the answer itself each take longer than one read may, for the page and for the file.
    A pause of the site may be eight times as long as asked."""
    monkeypatch.setattr(dl, "SOCKET_TIMEOUT_S", 1.6)
    data = clip.read_bytes()
    (byte_site.root / "clip.mp4").write_bytes(data)
    slow = f"/coded/clip.mp4/{how}/0.2"
    byte_site.first["page"] = slow
    links = [offer(byte_site, "page", fmt(f"{byte_site.url}/file/clip.mp4")), offer(byte_site, "file", fmt(byte_site.url + slow))]

    def attempt(n: int) -> None:
        byte_site.requests.clear()
        settings = Settings(cache_dir=tmp_path / f"cache{n}")
        with ThreadPoolExecutor() as pool:
            for meta in pool.map(lambda link: dl.download(link, settings), links):
                assert meta.path.read_bytes() == data
        assert byte_site.requests.count(slow) == 2

    undisturbed(byte_site, attempt, (AssertionError, dl.DownloadError))


def test_an_answer_built_otherwise_is_read_as_it_is():
    """The place where everything that is received passes through belongs to Python and urllib3, not to yt-dlp's API."""
    budget = dl.Budget(MIB, time.monotonic() - 1, 30.0, 1)
    for fp in (None, io.BytesIO(b"abc")):
        answer = types.SimpleNamespace(fp=fp)
        assert dl.ends_with_the_deadline(answer, budget) is answer and answer.fp is fp
    assert dl.ends_with_the_deadline(None, budget) is None


# After the first answer of a file there come only empty ones, and yt-dlp asks for the next part each time.
HOLLOW = {
    "parts of one file": lambda b: fmt(f"{b}/hollow/600000", downloader_options={"http_chunk_size": 65536}),
    "fragments": lambda b: fmt(f"{b}/hls/hollow/70000/2000.m3u8", "m3u8_native"),
}


@pytest.mark.parametrize("stream", HOLLOW.values(), ids=HOLLOW.keys())
def test_answers_without_a_byte_are_not_asked_for_without_end(byte_site, tmp_path, stream):
    """Regression: no progress and no retry, so neither the deadline nor the rule for slow sites was looked at. The
    first of these asked the site hundreds of times a second for good, the second once for every fragment."""
    settings = Settings(cache_dir=tmp_path / "cache")
    outcome, _ = in_time(lambda: dl.download(offer(byte_site, "hollow", stream), settings), 30)
    assert isinstance(outcome, dl.DownloadError) and f"{dl.EMPTY_ANSWERS} requests in a row" in str(outcome)
    assert len(byte_site.requests) < dl.EMPTY_ANSWERS + 5 and cache_files(settings) == ["videos"]


def test_only_requests_for_the_video_are_counted(monkeypatch):
    """A long list of videos takes many pages before the first video is known."""
    import yt_dlp.utils

    clock = Hand(monkeypatch)
    budget = dl.Budget(MIB, clock.now + 600, 30.0, 1)
    for _ in range(dl.EMPTY_ANSWERS + 1):
        budget.request()
    budget.start()
    for _ in range(dl.EMPTY_ANSWERS):
        budget.request()
    with pytest.raises(yt_dlp.utils.DownloadCancelled):
        budget.request()
    assert budget.stopped == "empty"


def test_many_small_fragments_are_no_empty_answers(byte_site, tmp_path):
    many = f"hls/sized/10/{dl.EMPTY_ANSWERS + 50}.m3u8"  # zeros, so no .mp4: see test_a_pause_does_not_make_the_line_slow
    link = offer(byte_site, "small", lambda b: fmt(f"{b}/{many}", "m3u8_native", ext="mkv"))
    meta = dl.download(link, Settings(cache_dir=tmp_path / "cache"))
    assert meta.path.stat().st_size == 10 * (dl.EMPTY_ANSWERS + 50)


def test_waiting_for_another_call_ends_with_the_deadline(byte_site, tmp_path, short_deadline):
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "busy", lambda b: fmt(f"{b}/sized/5000"))
    (settings.cache_dir / "videos").mkdir(parents=True)
    with file_lock(settings.cache_dir / "videos" / "ByteSite-busy.mp4.lock", 1, "a test"):
        outcome = ends_in_time(byte_site, lambda n: dl.download(link, settings), short_deadline + 1)
    assert isinstance(outcome, dl.DownloadError) and "busy with downloading this video" in str(outcome)
    assert byte_site.total_sent() == 0


def test_waiting_for_another_call_does_not_count_against_the_progress_rule(byte_site, tmp_path, progress_rule):
    """The first window starts when this call downloads, not while it waits for another call's lock: the
    other call may end without a file after more than a window."""
    link = offer(byte_site, "after", lambda b: fmt(f"{b}/paced/{256 * 1024}/16384/0.125"))

    def attempt(n: int):
        settings = Settings(cache_dir=tmp_path / f"cache{n}")
        (settings.cache_dir / "videos").mkdir(parents=True)
        held, release = threading.Event(), threading.Event()

        def other_call():  # holds the lock for three windows, then ends without a file
            with file_lock(settings.cache_dir / "videos" / "ByteSite-after.mp4.lock", 5, "a test"):
                held.set()
                release.wait(10)

        threading.Thread(target=other_call, daemon=True).start()
        assert held.wait(5)
        timer = threading.Timer(3 * dl.PROGRESS_WINDOW_S, release.set)
        timer.start()
        try:
            return dl.download(link, settings)
        finally:
            timer.cancel()
            release.set()

    meta = goes_through(byte_site, attempt)
    assert meta.path.read_bytes() == bytes(256 * 1024)


@pytest.mark.parametrize("legacy", [False, True], ids=["requests", "urllib"])
def test_a_long_playlist_is_read_whole(byte_site, tmp_path, monkeypatch, legacy):
    """Only reads of a given size return after one receive: the HLS downloader reads its playlist with
    read() and must get all of it, with yt-dlp's urllib handler too."""
    build_options = dl.build_options

    def options_for_this_test(*args, **kwargs):
        options = build_options(*args, **kwargs)
        # The segments are zeros, which yt-dlp's m3u8 fixup cannot read where no ffprobe tells it so.
        options["fixup"] = "never"
        if legacy:
            options["compat_opts"] = {"prefer-legacy-http-handler"}
        return options

    monkeypatch.setattr(dl, "build_options", options_for_this_test)
    byte_site.playlist_padding = 800_000
    link = offer(byte_site, "long", lambda b: fmt(f"{b}/hls/sized/16384/4.m3u8", "m3u8_native"))
    meta = dl.download(link, Settings(cache_dir=tmp_path / "cache"))
    assert meta.path.stat().st_size == 4 * 16384


def test_the_messages_name_the_limit_and_the_setting_and_nothing_the_site_sent():
    assert dl.size_limit_message(1) == SIZE_MESSAGE
    assert dl.time_limit_message(600) == (
        "The download took longer than 10 minutes, so reel-lens stopped it and kept nothing of it. The site may be "
        "slow or not answering. Try again later, or save the video yourself and use watch_file."
    )


def test_the_deadline_is_the_longest_call_reel_lens_sets_up_itself():
    """An app that stops waiting does not stop the call, so the deadline bounds that work (see
    DOWNLOAD_DEADLINE_S); the longest wait reel-lens configures is the plugin of setup chatgpt."""
    from reel_lens import installer

    assert dl.DOWNLOAD_DEADLINE_S == installer.TOOL_TIMEOUT_SEC


def test_options_bound_blocks_retries_and_ffmpeg(tmp_path):
    settings = Settings(cache_dir=tmp_path, max_filesize_mb=3)
    opts = dl.build_options(settings, tmp_path, dl.Budget(3 * MIB, time.monotonic() + 1, 30, MIB))
    assert opts["buffersize"] == dl.BLOCK_BYTES and opts["noresizebuffer"] is True
    assert opts["external_downloader_args"]["ffmpeg_o"] == ["-fs", str(3 * MIB + 1)]
    assert opts["external_downloader_args"]["ffmpeg_i"][:2] == ["-rw_timeout", str(int(dl.SOCKET_TIMEOUT_S * 1e6))]
    assert set(opts["retry_sleep_functions"]) == {"http", "fragment", "extractor"}


@pytest.mark.skipif(sys.platform == "win32", reason="a stand-in for a file another program keeps open")
def test_a_folder_that_cannot_be_removed_is_left_to_the_cleanup(tmp_path, monkeypatch, capfd):
    folder = tmp_path / f"{dl.WORK_PREFIX}x"
    folder.mkdir()
    monkeypatch.setattr(dl.shutil, "rmtree", lambda *args, **kwargs: None)
    dl.remove_work_folder(folder, RuntimeError("stopped"))
    assert folder.exists()
    assert re.search(r"could not remove \.download-x yet; the cache cleanup removes it later", capfd.readouterr().err)
