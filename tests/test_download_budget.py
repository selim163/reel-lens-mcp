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

import gzip
import http.server
import os
import re
import shutil
import sys
import threading
import time
import urllib.parse
import urllib.request
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import brotli
import pytest

from reel_lens import download as dl
from reel_lens import limits
from reel_lens.config import Settings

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
    /parts/<name>  a file the test put there as gzip in parts of 64 KiB, one after the other
    /slow/<n>     n zero bytes without Content-Length, 16 KiB every 40 ms
    /trickle/<piece>/<pause>        zero bytes without Content-Length, <piece> bytes every <pause> s, no end
    /paced/<n>/<piece>/<pause>      n zero bytes with Content-Length, <piece> bytes every <pause> s
    /fading/<n>/<piece>/<pause>     n zero bytes at once, then as /trickle
    /hiccup/<n>/<piece>/<pause>/<at>  as /paced, but a request without Range sends nothing more after <at>
                  bytes until the test ends; a request with Range gets the rest
    /stall        headers, then nothing until the test ends
    /cut/<n>      Content-Length n, but the connection ends after 700,000 bytes; ignores Range
    /drop/<n>     Content-Length n, the first connection ends halfway; later ones answer Range
    /file/<name>  a file the test put there, with Content-Length
    /hls/<kind>/<count>.m3u8  an HLS playlist of <count> segments, each /<kind> (for example sized/262144)
                  (after site.playlist_padding bytes of comment lines)
    """

    def __init__(self, root: Path, url: str):
        self.root, self.url = root, url
        self.sent: dict[str, int] = {}
        self.pages: dict = {}
        self.done = threading.Event()
        self.lock = threading.Lock()
        self.fields: dict = {}  # more about every video, such as A_PART
        self.playlist_padding = 0  # bytes of comment lines before the segments of every playlist
        self.hiccups: list[int] = []  # where each /hiccup request started (its Range), in order
        self.spoke_again = False  # a /hiccup request that had gone silent ended before the test did
        self.late = 0.0  # the most a piece of a page with a pause came after its time, in seconds
        self.held_up = 0.0  # the longest this whole process stood still, in seconds (heartbeat keeps it)

    def page(self, name: str) -> str:
        return f"{self.url}/page/{name}"

    def total_sent(self) -> int:
        return sum(self.sent.values())


def heartbeat(site: ByteSite, clock=time.perf_counter, nap=time.sleep, every: float = 0.01) -> None:
    """Until the site closes: keeps in site.held_up how much later than asked the longest of its short waits
    came back, which is how long this whole process stood still.

    The pages measure only their own pauses. Before a page's first piece, between two requests and while
    /hiccup is silent no page measures, and a machine that is held up there keeps the bytes back just the
    same. The clock and the wait are the real ones (taken when this file is read), whatever a test puts in
    their place.
    """
    while not site.done.is_set():
        due = clock() + every
        nap(every)
        site.held_up = max(site.held_up, clock() - due)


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

        def zeros(self, n: int, pause: float = 0.0, piece: int = 64 * 1024) -> None:
            while n > 0 and not site.done.is_set():
                self.send(bytes(min(n, piece)))
                n -= piece
                if pause:
                    self.wfile.flush()
                    due = time.perf_counter() + pause  # not monotonic(): 15.6 ms steps on Windows before Python 3.13
                    time.sleep(pause)
                    site.late = max(site.late, time.perf_counter() - due)

        def head(self, length: int | None = None, **headers) -> None:
            self.send_response(200)
            if length is not None:
                self.send_header("Content-Length", str(length))
            for name, value in headers.items():
                self.send_header(name.replace("_", "-"), value)
            self.end_headers()

        def do_GET(self):
            path = urllib.parse.urlsplit(self.path).path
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
                elif kind == "parts":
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
                    if start:
                        self.send_response(206)
                        self.send_header("Content-Range", f"bytes {start}-{int(size) - 1}/{int(size)}")
                        self.send_header("Content-Length", str(int(size) - start))
                        self.end_headers()
                        self.zeros(int(size) - start, pause=pause, piece=int(piece))
                    else:
                        self.head(int(size))
                        self.zeros(int(at), pause=pause, piece=int(piece))
                        self.wfile.flush()
                        site.done.wait(60)  # no timer: one could run out before a read that was held up timed out
                        site.spoke_again |= not site.done.is_set()
                elif kind == "cut":
                    self.head(int(rest))
                    self.zeros(700_000)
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
                elif kind == "stall":
                    self.head()
                    self.wfile.flush()
                    site.done.wait(60)
                elif kind == "file":
                    data = (root / rest).read_bytes()
                    self.head(len(data))
                    self.send(data)
                elif kind == "hls":
                    segment, _, count = rest.rpartition("/")
                    lines = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:1", "#EXT-X-MEDIA-SEQUENCE:0"]
                    lines += ["#" + "x" * 79] * (site.playlist_padding // 80)
                    for i in range(int(count.removesuffix(".m3u8"))):
                        lines += ["#EXTINF:1.0,", f"{site.url}/{segment}?{i}"]
                    body = ("\n".join([*lines, "#EXT-X-ENDLIST"]) + "\n").encode()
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

    class ByteSiteIE(InfoExtractor):
        IE_NAME = "byte:site"
        _VALID_URL = r"http://127\.0\.0\.1:\d+/page/(?P<name>[^?#]+)"

        def _real_extract(self, url):
            name = self._match_valid_url(url)["name"]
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
    link = offer(byte_site, "parts", lambda b: fmt(f"{b}/parts/a.mp4"))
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
    original = limits.memory

    def memory(program=None):
        if program and program.args not in seen.all:
            seen.all.append(program.args)
        return 1 << 60 if program and seen.large in program.args else original(program)

    monkeypatch.setattr(limits, "memory", memory)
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


# --- the deadline ---


@pytest.fixture
def short_deadline(monkeypatch):
    monkeypatch.setattr(dl, "DOWNLOAD_DEADLINE_S", 1.5, raising=False)
    monkeypatch.setattr(dl, "SOCKET_TIMEOUT_S", 0.3, raising=False)
    return 1.5 + 2 * 0.3  # the bound download() promises (see DOWNLOAD_DEADLINE_S)


def time_message(seconds: float) -> str:
    return f"The download took longer than {seconds:g} seconds, so reel-lens stopped it and kept nothing of it"


def test_a_slow_stream_stops_at_the_deadline(byte_site, tmp_path, short_deadline):
    """Data keeps coming fast enough for the progress rule, so only the deadline ends it."""
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "slow", lambda b: fmt(f"{b}/slow/{CAP}"))
    outcome, took = in_time(lambda: dl.download(link, settings), 15)
    assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(time_message(1.5))
    assert took < short_deadline + 1
    assert cache_files(settings) == ["videos"]


@pytest.mark.parametrize("piece, pause", [(1024, 0.1), (1, 0.2)], ids=["10 KiB/s", "5 bytes/s"])
def test_a_trickle_under_one_block_stops_at_the_deadline(byte_site, tmp_path, short_deadline, piece, pause):
    """yt-dlp reads a block of 256 KiB before it calls the hooks. A site that sends less, but something
    before every read times out, was never checked again: at 10 KiB/s a block took 26 s, and at one byte
    every 9.9 s (the real timeout is 10 s) it would take 30 days."""
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "trickle", lambda b: fmt(f"{b}/trickle/{piece}/{pause}"))
    outcome, took = in_time(lambda: dl.download(link, settings), 10)
    assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(time_message(1.5))
    assert took < short_deadline + 1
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
    at most twice. It counts as such a try when a piece of the page came late (site.late) or the whole
    process stood still (site.held_up), for longer than PACE_SLACK_S. A download that is stopped although
    neither happened fails at once, and so does any other error.
    """
    for n in range(3):
        site.late = site.held_up = 0.0
        try:
            return attempt(n)
        except dl.DownloadError as exc:
            if n == 2 or max(site.late, site.held_up) <= PACE_SLACK_S or not str(exc).startswith(SLOW_MESSAGE):
                raise


@pytest.mark.parametrize(
    "late, held_up, message, tries",
    [
        (0.0, 0.0, SLOW_MESSAGE, 1),
        (0.02, 0.02, SLOW_MESSAGE, 1),
        (PACE_SLACK_S, PACE_SLACK_S, SLOW_MESSAGE, 1),
        (1.0, 1.0, "Another error", 1),
        (1.0, 0.0, SLOW_MESSAGE, 3),
        (0.0, 1.0, SLOW_MESSAGE, 3),
    ],
    ids=[
        "the site kept its pace",
        "a timer is this inexact",
        "the site was as late as it may be",
        "another error",
        "the site is late every time",
        "the process stands still every time",
    ],
)
def test_a_stopped_download_is_tried_again_only_when_the_site_fell_behind(late, held_up, message, tries):
    site, seen = ByteSite(Path("."), "http://127.0.0.1:1"), []

    def attempt(n: int):
        assert (site.late, site.held_up) == (0.0, 0.0), "what the try before measured was kept"
        seen.append(n)
        site.late, site.held_up = late, held_up
        raise dl.DownloadError(message)

    with pytest.raises(dl.DownloadError, match=message):
        goes_through(site, attempt)
    assert seen == list(range(tries))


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


def test_the_heartbeat_measures_how_long_the_process_stood_still():
    """On a clock this test moves: waits that come back on time are no hold-up (were they one, every stopped
    download would be tried again), and of several hold-ups the longest counts."""

    def held_up(*longer: float) -> float:  # how much longer than asked each wait takes; then the site closes
        site, now, left = ByteSite(Path("."), "http://127.0.0.1:1"), [0.0], list(longer)

        def nap(s: float) -> None:
            now[0] += s + left.pop(0)
            if not left:
                site.done.set()

        heartbeat(site, clock=lambda: now[0], nap=nap)
        assert not left
        return site.held_up

    assert held_up(0.0, 0.0, 0.0) == 0.0
    assert held_up(0.0, 0.25, 0.1, 0.0) == pytest.approx(0.25)


@pytest.mark.skipif(not getattr(sys, "_is_gil_enabled", lambda: True)(), reason="needs CPython's GIL")
def test_the_heartbeat_runs_beside_the_site(byte_site):
    """One call that keeps the interpreter to itself, twice as long each time, until the fixture's heartbeat
    has seen it: during such a call no other thread runs (CPython with its GIL), as on a machine that stands
    still. Only a heartbeat that never notices fails this, however slow the machine."""
    n = 2**20
    while byte_site.held_up <= PACE_SLACK_S:
        began = time.perf_counter()
        sum(range(n))
        assert time.perf_counter() - began < 2, "the process stood still for 2 s and the heartbeat missed it"
        time.sleep(0.05)  # the heartbeat's turn
        n *= 2


@pytest.mark.parametrize("measure", ["late", "held_up"])
def test_a_download_stopped_while_the_site_fell_behind_is_tried_again(measure):
    site, seen = ByteSite(Path("."), "http://127.0.0.1:1"), []

    def attempt(n: int):
        seen.append(n)
        if n == 0:
            setattr(site, measure, PACE_SLACK_S + 0.001)
            raise dl.DownloadError(SLOW_MESSAGE)
        return "the video"

    assert goes_through(site, attempt) == "the video"
    assert seen == [0, 1]


def test_a_trickle_is_stopped_long_before_the_deadline(byte_site, tmp_path, progress_rule):
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "drip", lambda b: fmt(f"{b}/trickle/1024/0.1"))
    outcome, took = in_time(lambda: dl.download(link, settings), 10)
    assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(SLOW_MESSAGE)
    assert took < progress_rule + 1
    assert cache_files(settings) == ["videos"]


@pytest.mark.parametrize("protocol", ["m3u8_native", "https"], ids=["hls of hung fragments", "one hung file"])
def test_a_hung_site_is_stopped_long_before_the_deadline(byte_site, tmp_path, progress_rule, protocol):
    """Every read times out and is tried again, and yt-dlp skips an HLS fragment that failed all its tries
    and goes on with the next: 40 hung fragments took about 50 s each with the real timeout."""
    settings = Settings(cache_dir=tmp_path / "cache")
    url = "{b}/hls/stall/40.m3u8" if protocol == "m3u8_native" else "{b}/stall"
    link = offer(byte_site, "hung", lambda b: fmt(url.format(b=b), protocol))
    outcome, took = in_time(lambda: dl.download(link, settings), 20)
    assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(SLOW_MESSAGE)
    assert took < progress_rule + 1.5
    assert cache_files(settings) == ["videos"]


def test_a_download_that_slows_down_later_is_stopped(byte_site, tmp_path, progress_rule):
    """Every window must bring its bytes, not only the first."""
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "fading", lambda b: fmt(f"{b}/fading/{256 * 1024}/1024/0.1"))
    outcome, took = in_time(lambda: dl.download(link, settings), 10)
    assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(SLOW_MESSAGE)
    assert took < progress_rule + 1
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


def test_the_pause_before_a_retry_doubles_to_its_cap_and_ends_with_the_deadline():
    """The real pauses, which the scaled rule above shrinks: 1 s, 2 s, 4 s, and never past the deadline."""
    budget = dl.Budget(10**9, time.monotonic() + 600, 30.0, 1)
    assert [budget.retry_pause(n) for n in range(4)] == [1.0, 2.0, 4.0, 4.0]
    assert 0 < dl.Budget(10**9, time.monotonic() + 0.5, 30.0, 1).retry_pause(2) <= 0.5


@pytest.mark.parametrize("protocol", ["m3u8_native", "m3u8"], ids=["hls", "hls an extractor gives to ffmpeg"])
def test_a_stalled_hls_stream_ends_within_the_deadline(byte_site, tmp_path, short_deadline, protocol):
    """Every fragment stalls; yt-dlp skips a fragment that failed and tries the next."""
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "stalled", lambda b: fmt(f"{b}/hls/stall/40.m3u8", protocol))
    outcome, took = in_time(lambda: dl.download(link, settings), 20)
    assert isinstance(outcome, dl.DownloadError) and str(outcome).startswith(time_message(1.5))
    assert took < short_deadline + 1.5
    assert cache_files(settings) == ["videos"]


def test_ffmpeg_gives_up_on_a_stalled_site(byte_site, tmp_path, monkeypatch):
    """ffmpeg's own reads have no time limit unless told (-rw_timeout)."""
    monkeypatch.setattr(dl, "SOCKET_TIMEOUT_S", 0.3, raising=False)
    byte_site.fields = A_PART  # handed to ffmpeg, see above
    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "ffstall", lambda b: fmt(f"{b}/hls/stall/2.m3u8", "m3u8_native"))
    outcome, took = in_time(lambda: dl.download(link, settings), 20)
    assert isinstance(outcome, dl.DownloadError)
    assert took < 10
    assert cache_files(settings) == ["videos"]


def test_waiting_for_another_call_ends_with_the_deadline(byte_site, tmp_path, short_deadline):
    from reel_lens.locks import file_lock

    settings = Settings(cache_dir=tmp_path / "cache")
    link = offer(byte_site, "busy", lambda b: fmt(f"{b}/sized/5000"))
    (settings.cache_dir / "videos").mkdir(parents=True)
    with file_lock(settings.cache_dir / "videos" / "ByteSite-busy.mp4.lock", 1, "a test"):
        outcome, took = in_time(lambda: dl.download(link, settings), 15)
    assert isinstance(outcome, dl.DownloadError) and "busy with downloading this video" in str(outcome)
    assert took < short_deadline + 1
    assert byte_site.total_sent() == 0


def test_waiting_for_another_call_does_not_count_against_the_progress_rule(byte_site, tmp_path, progress_rule):
    """The first window starts when this call downloads, not while it waits for another call's lock: the
    other call may end without a file after more than a window."""
    from reel_lens.locks import file_lock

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
