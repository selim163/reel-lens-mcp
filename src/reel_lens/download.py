"""Download a video with yt-dlp into the local cache."""

from __future__ import annotations

import copy
import errno
import gc
import hashlib
import io
import json
import math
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
import unicodedata
from collections.abc import Callable, Iterator
from concurrent.futures import Future
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from functools import partial
from itertools import takewhile
from pathlib import Path
from typing import Any, NoReturn, TypeVar
from urllib.parse import urlparse, urlsplit, urlunsplit

from . import PYTHON, addresses, limits, pages
from .config import Settings, cache_folder
from .details import LISTS, Details, Lists, Position, Post, complete, details
from .extras import Offers, Read, offers
from .frames import CONTAINERS, FORMATS_SHOWN, TooMuch
from .gaps import Gap, Pieces, mark
from .locks import LockTimeout, file_lock
from .log import log
from .models import in_about, server_wait
from .photos import Photos, as_video_link
from .programs import find_program, on_path
from .proxy import PROXY_UNREADABLE, proxy_is_set, unreadable_proxy
from .reader import find_gap, probe, read_through
from .transcribe import cached_transcripts

# How long a call waits while another reel-lens call downloads the same video (see download()).
VIDEO_LOCK_WAIT_S = 15 * 60
ERROR_LIMIT = 2000  # shared with the final limit on every tool error in server.py

# How long one call may download, checked by yt-dlp's own hooks (see Budget). No server learns how long
# its app waits (Claude Desktop 180 s, the plugin of `setup chatgpt` 600 s, others in between), and a
# call the app gave up on keeps running: MCP SDK 2.3 runs a tool in a thread that a cancel does not stop.
# So the deadline bounds that work instead of fitting one app. A slow download an app gave up on still
# lands in the cache, and the app's next call waits for it and takes it from there instead of starting
# again (with 2 minutes, a download that needs longer would never succeed). 10 minutes is the longest
# call reel-lens sets up itself (installer.TOOL_TIMEOUT_SEC).
DOWNLOAD_DEADLINE_S = 600.0
# A download that brings less than PROGRESS_BYTES in PROGRESS_WINDOW_S (about 70 kbit/s) is stopped long
# before the deadline: a site that stalls, or sends a byte now and then, which no read timeout notices.
# The first window starts when the download does. Both rules and the size limit are checked whenever data
# arrives (see read_as_it_arrives) and before every retry. The deadline is also checked for the page: before every
# request (Budget.request), while one waits for its answer (in_time) and before everything that is received
# (ends_with_the_deadline). Reads that wait for data in between add at most SOCKET_TIMEOUT_S, and for HLS twice that
# (a fragment that failed all its tries is skipped without a retry, and the next fragment's first try runs before the
# next check).
PROGRESS_WINDOW_S = 30.0
PROGRESS_BYTES = 256 * 1024
# After this long the speed of a line, and the size of a video that comes in fragments, can be judged
# (see Budget.start).
LOOK_S = 3.0
# So many requests in a row may bring no part of the video. yt-dlp asks for the next part of a file or the next
# fragment at once when a server answers with nothing, without a retry and so without a look at the rules above.
EMPTY_ANSWERS = 100
# yt-dlp's default is 20 s. A read that gets no data for this long fails and is retried (resumed where
# it stopped), so a stalled site is noticed sooner and the deadline is overrun by less.
SOCKET_TIMEOUT_S = 10.0
# Through the Python API yt-dlp retries nothing (its command line retries 10 times). A few retries
# resume a dropped connection; the deadline bounds them, as each retry first asks Budget.retry_pause.
RETRIES = 3
# The pause before the first retry, doubled for each one after it, up to RETRY_PAUSE_MAX_S. Next to
# PROGRESS_WINDOW_S it is short: a read that timed out once, with its retry, costs 11 s of a 30 s window.
RETRY_PAUSE_S = 1.0
RETRY_PAUSE_MAX_S = 4.0
# yt-dlp writes a block before it calls the progress hook, so a download stopped at the size limit
# can leave one block over it on the disk. Its adaptive block size grows to 4 MiB (2.0 MiB on disk for
# a 1 MiB limit, measured with yt-dlp 2026.11.23); a fixed size bounds that. Over loopback a 40 MiB
# file came at 386 MiB/s adaptive and 332 MiB/s with 256 KiB, far above what a real connection carries.
BLOCK_BYTES = 256 * 1024
# The temporary folder of one download, inside the videos folder (see download()).
WORK_PREFIX = ".download-"
# The pauses before the next tries when that folder can't be deleted, two seconds in all (remove_work_folder).
REMOVE_AGAIN_S = (0.05, 0.1, 0.25, 0.6, 1.0)
NAME_TEMPLATE = "%(extractor_key)s-%(id)s.%(ext)s"
# These extractors can derive the id from the URL basename (_generic_id or equivalent).
# Different pages, folders and queries can all have the same basename.
BASENAME_EXTRACTORS = frozenset({
    "Generic", "HTML5MediaEmbed", "CamtasiaEmbed", "WordpressPlaylistEmbed",
    "WordpressMiniAudioPlayerEmbed", "Rtmp",
})
# Anyone can run a server of these programs, and it names its videos itself. yt-dlp knows hundreds of their addresses.
OPEN_SITES = frozenset({"PeerTube", "Nitter", "VideocampusSachsen", "Opencast", "Vidflex", "Viidea"})


class DownloadError(Exception):
    """A video could not be downloaded. The message is meant for the model and the user.

    kind names what went wrong in one word from KINDS, for counting and for the tests; the message says
    it in words.
    """

    # What the site told about the video before all its streams failed: a VideoMeta without a file.
    meta: VideoMeta | None = None
    # The two parts of a message about yt-dlp's error: what may help, in our words only, and yt-dlp's own text,
    # which can hold the site's words.
    advice: str = ""
    quote: str = ""

    def __init__(self, message: str, kind: str = "UNKNOWN_ERROR"):
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class VideoMeta:
    path: Path | None
    source: str
    site: str | None = None
    video_id: str | None = None
    title: str | None = None
    uploader: str | None = None
    caption: str | None = None
    duration: float | None = None
    upload_date: str | None = None
    view_count: int | None = None
    like_count: int | None = None
    comment_count: int | None = None
    # A partial result (see fallback()): "sound", "picture" or "both" is missing, because the full download
    # failed with the kind in missing_because.
    missing: str | None = None
    missing_because: str | None = None
    # The site's subtitles and preview images, fetched only when something is missing, and how to reach them.
    offers: Offers | None = field(default=None, repr=False, compare=False)
    trust: str = field(default="certifi", repr=False, compare=False)
    # The file holds the sound only, because the call asked for no frames.
    sound_only: bool = False
    note: str | None = None  # what the reader must know about the file itself, in our own words
    details: Details = Details()
    photos: Photos | None = None  # of a post without a video; `path` then holds its sound, or nothing
    gaps: tuple[Gap, ...] = ()  # where pieces of the stream did not come from the site


# A link in the middle of other text: what a share button copies along with it, a pasted message, Markdown.
LINK_IN_TEXT = re.compile(r"https?://\S+", re.IGNORECASE)
# What the sentence around a link puts behind it. A closing bracket belongs to the link if the link opened it.
AFTER_A_LINK = re.compile(r"[.,;:!?'*`…«»“”„‘’]")
BRACKETS = {")": "(", "]": "[", "}": "{"}
MEDIA_FILE = re.compile(
    r"\.(?:mp4|m4v|mov|mkv|webm|avi|flv|wmv|m?ts|mpe?g|ogv|gif|mp3|m4a|m4b|aac|ogg|opus|wav|flac|m3u8|mpd)(?:[?#]\S*)?$",
    re.IGNORECASE,
)


def _file_with_spaces(text: str, first: str) -> bool:
    """Whether `text` is one link to a file with spaces in its name (https://nas.example/my video.mp4), which yt-dlp takes
    as it is, and not the link `first` with a sentence behind it (https://vm.tiktok.com/abc/ from example.com)."""
    return (
        text.startswith(first)
        and MEDIA_FILE.search(text) is not None
        and MEDIA_FILE.search(first) is None
        and re.search(r"[?#]|/$", first) is None
        and text.count("://") == 1
        and len(text.splitlines()) == 1
    )


def link_in(text: str) -> str:
    """The first link in `text`, or `text` itself when it is one link or holds none.

    TikTok, Douyin and others copy a sentence with the link, and TikTok Lite adds a second one, to the app. The link
    ends at a space or, for scripts that write none, at the first wide character (https://v.douyin.com/abc/复制此链接).
    """
    text = (text or "").strip()
    found = LINK_IN_TEXT.search(text)
    if found is None or found[0] == text or _file_with_spaces(text, found[0]):
        return text
    if found.start() == 0 and " " not in text:  # a link broken in two by a line break: half of it leads elsewhere
        return text
    host = re.match(r"https?://([^/?#]+)", found[0], re.IGNORECASE)
    if host is None or not re.search(r"[.:]", host[1]):  # "http://local host/v" is one broken link, not two words
        return text
    link = "".join(takewhile(lambda char: unicodedata.east_asian_width(char) not in "WF", found[0]))
    if not re.match(r"https?://[^/]+/.", link, re.IGNORECASE):  # wide characters that belong to it: example.com/视频/1
        link = found[0]
    link = re.split(r"[<>\"]|\]\(", link)[0]
    while AFTER_A_LINK.match(link[-1]) or link.count(link[-1]) > link.count(BRACKETS.get(link[-1], link[-1])):
        link = link[:-1]
    return link


def validate_url(url: str) -> str:
    url = link_in(url)
    hint = "Check the host and port, then retry with the full HTTP or HTTPS video link."
    try:
        parsed = urlparse(url)
        port = parsed.port  # urllib validates the port only when it is read
    except ValueError as exc:
        raise DownloadError(hint, "INVALID_URL") from exc
    if parsed.scheme not in ("http", "https"):
        raise DownloadError(not_a_link_message(url), "INVALID_URL")
    # urlparse silently removes embedded tabs and line breaks, even inside the host.
    if (
        not parsed.hostname
        or port == 0
        or any(c.isspace() for c in parsed.netloc)
        or any(c in url for c in "\r\n\t")
    ):
        raise DownloadError(hint, "INVALID_URL")
    return url


# A drive letter, a UNC share, an absolute, home or relative path, or a file:// link.
LOCAL_PATH = re.compile(r"^(?:[a-zA-Z]:[\\/]|[\\/~]|\.{1,2}[\\/]|file:)", re.IGNORECASE)
# "www.example.com/reel/abc/", "example.com?v=1" or "localhost:8080/v": a host with a dot or a port,
# then a path, a query or nothing.
BARE_HOST = re.compile(r"^(?:[\w-]+(?:\.[\w-]+)+(?::\d+)?|[\w-]+:\d+)(?:[/?#]|$)")


def not_a_link_message(text: str) -> str:
    """Explain a rejected link without repeating it (it may hold anything, see validate_url)."""
    message = "Only http(s) links are supported, for example https://www.instagram.com/reel/<id>/."
    candidate = text.strip("\"'")  # "Copy as path" on Windows adds quotes
    if LOCAL_PATH.match(candidate) or "\\" in candidate:
        return f"{message} This looks like a file on this computer: call watch_file with its path instead."
    if "://" in candidate:
        return message
    if BARE_HOST.match(candidate):
        return (
            f"{message} If this is a web link, add https:// in front of it and try again. "
            "If it is a file on this computer, call watch_file with its path."
        )
    return f"{message} For a file on this computer, call watch_file with its path."


def find_ffmpeg() -> str | None:
    """System ffmpeg if installed, otherwise the binary shipped with imageio-ffmpeg."""
    system = on_path("ffmpeg")
    if system:
        return system
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def tell_where_ffmpeg_is(path: str | None) -> None:
    """Where yt-dlp asks without its options at hand whether there is an ffmpeg (FFmpegFD.available), it knows only one on
    the PATH. For that its command line sets this variable (yt-dlp issue 2191), and who uses it as a library has to do
    so too: with the ffmpeg reel-lens brings along, every part of a longer video ended with "ffmpeg is not installed"."""
    try:
        from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor

        FFmpegPostProcessor._ffmpeg_location.set(path)
    except Exception as exc:  # a yt-dlp built otherwise loads everything else as before
        log(f"this yt-dlp can't be told where ffmpeg is ({exc!r}); parts of longer videos may not load")


# The certificate lists yt-dlp can check a site's certificate against. "certifi" is Mozilla's list,
# which yt-dlp uses whenever certifi is installed (yt-dlp[default] installs it), and only that list:
# the computer's own trusted certificates and SSL_CERT_FILE are then ignored. "system" is this
# computer's list (Windows' certificate store; elsewhere OpenSSL's, which SSL_CERT_FILE and
# SSL_CERT_DIR change), yt-dlp's compat option no-certifi, and what Python's own HTTPS uses, the
# Whisper model download included. A proxy, VPN, antivirus or company network that re-signs HTTPS
# with its own certificate is usually trusted in the second list and never in the first.
CERT_SETTINGS = ("SSL_CERT_FILE", "SSL_CERT_DIR")


def trust_stores() -> list[str]:
    """The certificate lists to try, in order; a download tries the next only after a certificate error.

    yt-dlp's choice first, so nothing changes where it works, unless SSL_CERT_FILE or SSL_CERT_DIR is
    set: then the user or the network's administrator chose the certificates, and they come first.
    Certificate checks are never switched off.
    """
    try:
        import certifi  # noqa: F401
    except ImportError:  # yt-dlp falls back to the computer's list by itself
        return ["system"]
    if any(os.environ.get(name, "").strip() for name in CERT_SETTINGS):
        return ["system", "certifi"]
    return ["certifi", "system"]


# The JavaScript runtimes reel-lens lets yt-dlp use for YouTube's challenges, best first. yt-dlp enables
# only Deno by itself. Deno runs the scripts without file or network access, and yt-dlp runs Node.js
# (22 or newer) with its permission model, which also denies file access and child processes. Bun is
# left out (no restrictions at all, and deprecated in yt-dlp), and so is QuickJS (yt-dlp passes it the
# script as a temporary file, and versions before 2025 take minutes).
JS_RUNTIMES = ("deno", "node")


def js_runtime_options() -> dict[str, dict[str, str]]:
    """yt-dlp's js_runtimes option: the runtimes of JS_RUNTIMES that reel-lens found, each with its path.

    One that was not found is left out rather than given without a path, because yt-dlp then searches for
    it itself, in the working folder first (on Windows also through shutil.which). An empty dict tells
    yt-dlp there is none, and it says so ("No supported JavaScript runtime could be found").
    """
    runtimes: dict[str, dict[str, str]] = {}
    for name in JS_RUNTIMES:
        path = find_program(name)
        if path:
            runtimes[name] = {"path": path}
    return runtimes


class _StderrLogger:
    """stdout carries the MCP protocol, so yt-dlp may only talk on stderr.

    It also keeps the few facts from yt-dlp's messages that explain a later failure better than the
    error itself: that the browser reader skipped cookies, and that YouTube's challenges could not be
    solved because no JavaScript runtime was found or the solving failed. And it notes the pieces of a
    stream that yt-dlp goes on without.
    """

    decryption_failed = False
    js_runtime_missing = False
    challenge_failed = False

    def __init__(self) -> None:
        self.pieces = Pieces()

    def debug(self, msg: str) -> None:
        self.pieces.message(msg)
        # yt-dlp sends ordinary progress messages here too. Keep only the fact that its
        # browser reader skipped some cookies, never the message or any browser data.
        if msg.startswith("Extracted ") and re.fullmatch(
            r"Extracted [0-9]+ cookies from [a-z]+ \([1-9][0-9]* could not be decrypted\)", msg
        ):
            self.decryption_failed = True

    def info(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        if "No supported JavaScript runtime could be found" in msg:
            self.js_runtime_missing = True
        elif re.search(r"\b(?:signature|n) (?:challenge )?solving failed", msg, re.IGNORECASE):
            self.challenge_failed = True
        self._pass_on(msg)

    def error(self, msg: str) -> None:
        self._pass_on(msg)

    def _pass_on(self, msg: str) -> None:
        # Such a message can quote a part of the proxy's password.
        log(f"(a message left out) {PROXY_UNREADABLE}" if unreadable_proxy() else msg, "yt-dlp")


class Budget:
    """The bytes and the time one download() call may use, enforced through yt-dlp's hooks.

    yt-dlp calls progress() whenever it wrote data (direct files and every fragment of HLS, DASH and
    the like, after decompression) and once at the end of an ffmpeg download, and retry_pause() before
    every retry. Both raise DownloadCancelled once the call is over its limit, past its deadline, or
    brought less than window_bytes in the last window_s since start() or the first bytes of a file. The
    bytes are summed over every file of the call (video and audio), and bytes fetched again (a retry from
    the start, a fragment downloaded twice) count again. A report says how far a file is, and a try that starts
    over begins at zero, so its first report alone doesn't tell what it brought: read_as_it_arrives says that with
    arrived(). request() runs before every request and holds the deadline too, also while the page is read, and
    ends a row of answers without a byte.

    The large version of a video that also comes in a smaller one must leave room for that one (see start()).
    Its line is judged by the time between two blocks of a file alone. A wait the site asks for before the
    download (YouTube, for the length of an ad), the time to connect, a retry with its pause and ffmpeg's look
    at a finished file (PartCheck) say nothing about how fast the rest will come.
    """

    def __init__(self, limit_bytes: int, deadline: float, window_s: float, window_bytes: int):
        self.limit = limit_bytes
        self.end = self.deadline = deadline  # time.monotonic() values: of the call, and of what comes now
        self.window_s = window_s
        self.window_bytes = window_bytes
        self.files: dict[str, int] = {}  # how far each file is by its last report
        self.again = 0  # the bytes that came and are no longer part of those
        self.unreported = 0  # what was read of the current answer since the last report
        self.window: tuple[float, int] | None = None  # when the current window began, and the bytes then
        self.large: tuple[float, int] | None = None  # when it should be there, and the bytes before it
        self.page_s = self.began = 0.0  # how long the page took, and when the download began
        self.first: float | None = None  # when the first block came
        self.last: tuple[str, float] | None = None  # the file of the last block and its time, None after an error
        self.flowed, self.brought = 0.0, 0  # the seconds between two blocks of one file, summed, and their bytes
        self.empty = 0  # the requests for parts of the video since the last new bytes
        self.stopped: str | None = None  # "size", "time", "slow" or "empty" once it stopped the download

    def fetched(self) -> int:
        return self.again + sum(self.files.values())

    def start(self, large_by: float | None = None, page_s: float = 0.0) -> None:
        """The download begins: the first window starts now. Reading the page took `page_s` before that.

        With `large_by` it is the large version of a video that also comes in a smaller one. It is stopped as
        soon as it is clear that it is over the limit or will not be there by then (time.monotonic()), or at
        half of the limit or at that time if the site doesn't say how large it is. Once more than half of it has
        come it may finish, within half of the time left: to start over would take longer. So may one whose rest
        takes no longer than the page and the wait for the first bytes, which the smaller one needs once more.
        """
        now, fetched = time.monotonic(), self.fetched()
        self.window = (now, fetched)
        self.large = None if large_by is None else (large_by, fetched)
        self.page_s, self.began, self.first, self.last = page_s, now, None, None
        self.deadline = self.end if large_by is None else now + max(0.0, self.end - now) / 2

    def progress(self, status: dict[str, Any]) -> None:
        got = status.get("downloaded_bytes")  # missing only for a file already there, never in a new folder
        if got is not None:
            name = str(status.get("filename") or status.get("tmpfilename"))
            now, fetched, new = time.monotonic(), self.fetched(), name not in self.files
            self.again += max(0, self.files.get(name, 0) + self.unreported - got)
            self.files[name], self.unreported = got, 0
            if self.fetched() > fetched:
                self.empty = 0
            if self.last is not None and self.last[0] == name:
                self.flowed += now - self.last[1]
                self.brought += self.fetched() - fetched
            if new:  # until now nothing could come
                self.window = (now, self.fetched())
            self.last = (name, now)
            self.first = self.first or now
            if self.large is not None:
                self._look_ahead(got, status.get("total_bytes"), status.get("total_bytes_estimate"))
        self._check()

    def arrived(self, count: int) -> None:
        """A read brought `count` bytes, which the next report counts. ffmpeg reads by itself and only reports."""
        self.unreported += count

    def _look_ahead(self, got: int, size: int | None, estimate: float | None) -> None:
        """Whether the large version, of which `got` bytes are there, is worth going on with."""
        by, base = self.large
        now, fetched = time.monotonic(), self.fetched()
        total, half = size or estimate, fetched > self.limit / 2
        anew = self.page_s + self.first - self.began  # what a smaller version takes before its first block
        if not total:
            if half:
                self._stop("size")
            if now > max(by, self.first + anew):  # the rest may be short, so it gets as long as starting over takes
                self._stop("time")
            return
        looked, rest = self.flowed >= LOOK_S, max(0, total - got)
        if fetched + rest > self.limit and (size or looked or half):
            self._stop("size")
        if looked and fetched - base < rest:
            left = rest * self.flowed / max(1, self.brought)
            if now + left > by and left > anew:
                self._stop("time")

    def request(self) -> None:
        """Before every request of yt-dlp: one that brings nothing calls neither progress() nor retry_pause(), and so
        could the next and all after it. The rule for slow sites is left out, because a site may ask for a wait before
        the first request."""
        if time.monotonic() > self.deadline:
            self._stop("time")
        self.unreported = 0  # a list or a key, which no report follows
        if self.window is not None:  # the page is read, so now every request is for a part of the video
            self.empty += 1
            if self.empty > EMPTY_ANSWERS:
                self._stop("empty")

    def retry_pause(self, n: int = 0) -> float:
        self._check()
        self.last = None
        return min(RETRY_PAUSE_S * 2.0**n, RETRY_PAUSE_MAX_S, max(0.0, self.deadline - time.monotonic()))

    def _check(self) -> None:
        now, fetched = time.monotonic(), self.fetched()
        if fetched > self.limit:
            self._stop("size")
        if now > self.deadline:
            self._stop("time")
        if self.window is not None:
            began, base = self.window
            if fetched - base >= self.window_bytes:
                self.window = (now, fetched)
            elif now - began > self.window_s:
                self._stop("slow")

    def _stop(self, why: str) -> NoReturn:
        import yt_dlp.utils

        self.stopped = why
        raise yt_dlp.utils.DownloadCancelled(f"reel-lens stopped the download ({why})")


# The budget of the download that runs here, for the ffmpeg yt-dlp starts for it. Calls run in parallel threads.
_running: ContextVar[Budget | None] = ContextVar("running", default=None)


def _hook_ffmpeg() -> None:
    """Put a Popen that ends with the deadline where yt-dlp starts ffmpeg from. Raises when yt-dlp is built otherwise."""
    from yt_dlp.downloader import external

    popen = external.Popen
    if hasattr(popen, "keeps_the_deadline"):
        return
    # Another wait() may take no timeout, or do more than wait.
    if popen.wait not in (limits.Program.wait, limits.Program.__base__.wait):
        raise TypeError(f"{popen!r} waits in a way of its own")

    class Popen(popen):
        keeps_the_deadline = True

        def wait(self, timeout: float | None = None) -> int:
            running = _running.get()
            if timeout is not None or running is None or running.stopped:
                return super().wait(timeout)
            left = max(0.0, running.deadline - time.monotonic())
            try:  # with a timeout, wait() doesn't look at the memory
                return self.watch(left) if isinstance(self, limits.Program) else super().wait(left)
            except (limits.TooSlow, subprocess.TimeoutExpired):
                running._stop("time")

    external.Popen = Popen


@contextmanager
def ffmpeg_keeps_the_deadline(budget: Budget) -> Iterator[None]:
    """Where ffmpeg downloads, yt-dlp waits for it without a limit and offers no hook. When that wait raises, yt-dlp
    kills ffmpeg and waits for its end (FFmpegFD._call_downloader), so the wait is where the deadline goes in. A yt-dlp
    that starts ffmpeg in another way downloads as before, without the deadline: the Claude Desktop extension takes new
    versions by itself, so nothing that changes there may stop a download."""
    try:
        _hook_ffmpeg()
    except Exception as exc:
        log(f"this yt-dlp starts ffmpeg in an unknown way ({exc!r}); where ffmpeg downloads, it runs without the deadline")
    before = _running.set(budget)
    try:
        yield
    finally:
        _running.reset(before)


# What ffmpeg and ffprobe get before every file they read for yt-dlp: the demuxers media are opened with
# (frames.CONTAINERS), and the file system as the only place to read from.
READ_ONLY_CONTAINERS = ["-format_whitelist", ",".join(CONTAINERS), "-protocol_whitelist", "file"]
# yt-dlp's postprocessors that run ffmpeg on downloaded files with our options (merge video and sound,
# repair HLS, DASH and other downloads), by the keys of its postprocessor_args.
FFMPEG_POSTPROCESSORS = (
    "merger",
    "fixupm3u8",
    "fixupm4a",
    "fixupstretched",
    "fixupduplicatemoov",
    "fixuptimestamp",
    "fixupduration",
)
# How long ffmpeg or ffprobe may take to read the start of one downloaded file (PartCheck).
PART_CHECK_TIMEOUT_S = 60.0
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
UNSUPPORTED_DOWNLOAD = (
    f"The link gave a file that is not in a video or audio format reel-lens opens ({FORMATS_SHOWN}). Files that "
    "only point to further files, such as playlists, are not opened."
)
# How yt-dlp puts it when ffmpeg failed to fetch a stream, not to repair or merge one ("Postprocessing: ...").
FFMPEG_DOWNLOAD = re.compile(r"(?:ERROR: )?ffmpeg exited with code ")
UNKNOWN_ENCRYPTION = (
    "This video comes as a stream that is encrypted in a way reel-lens doesn't read (not AES-128). "
    "Save the video yourself and use watch_file."
)


class PartCheck:
    """Lets the ffmpeg and ffprobe that yt-dlp uses read each downloaded file before yt-dlp hands it to them.

    yt-dlp gives downloaded files to ffmpeg and ffprobe to merge video and sound or to repair a download,
    without naming a format, so they pick one from the content and from the name the site gave the file.
    Some of FFmpeg's formats name further files or addresses, and FFmpeg opens them. progress() runs when
    yt-dlp reports a file finished, before any merge or repair, and opens it the way yt-dlp's postprocessors
    will, with the same programs, but only in the formats of frames.CONTAINERS; when one of them refuses the
    file, the download stops and the file is never kept. These programs can be another build of FFmpeg than
    PyAV's (a system ffmpeg with DASH, while PyAV's has none), so PyAV cannot check this for them.
    """

    def __init__(self, programs: list[tuple[str, str]]):
        self.programs = programs
        self.refused: str | None = None
        # Every file that finished and passed: (path, vcodec, acodec) as yt-dlp knew them.
        self.finished: list[tuple[Path, str | None, str | None]] = []

    def progress(self, status: dict[str, Any]) -> None:
        filename = status.get("filename")
        if status.get("status") != "finished" or not filename:
            return
        problem = too_large(Path(filename)) or check_part(self.programs, Path(filename))
        if problem:
            import yt_dlp.utils

            self.refused = problem
            raise yt_dlp.utils.DownloadCancelled(problem)
        info = status.get("info_dict") or {}
        self.finished.append((Path(filename), info.get("vcodec"), info.get("acodec")))


def too_large(path: Path) -> str | None:
    """Why no program should read this downloaded file, or None, also when it can't be read here."""
    import av

    try:
        read_through(path)
    except TooMuch as exc:
        return str(exc)
    except (av.FFmpegError, OSError, ValueError):
        pass  # check_part and the analysis say what is wrong with it
    return None


def part_check_programs(ydl: Any) -> list[tuple[str, str]]:
    """The ffmpeg and ffprobe yt-dlp will run on downloaded files, found the way yt-dlp finds them."""
    from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor

    found = FFmpegPostProcessor(ydl)
    programs = []
    if found.available:
        programs.append(("ffmpeg", found.executable))
    if found.probe_available and found.probe_basename == "ffprobe":
        programs.append(("ffprobe", found.probe_executable))
    return programs


def check_part(programs: list[tuple[str, str]], path: Path) -> str | None:
    """Why the file must not be handed to these programs, or None.

    The file goes in as file:<path>, the way yt-dlp passes it. ffmpeg copies nothing (-t 0) into no file
    (-f null); ffprobe only names the format. Both read just enough to pick a format and its streams, and
    FFmpeg refuses a format that is not on the list before it reads anything for it, with the message
    looked for here (libavformat/demux.c since 2016). A program that cannot open the file at all has read
    nothing it names, and yt-dlp's own runs of it on the same file pick the same format, so that is left
    to them and to the analysis, which report it as before. A run that does not end in time may still be
    picking a format, so it counts as a refusal.
    """
    source = "file:" + str(path)
    for kind, program in programs:
        if kind == "ffprobe":
            command = [program, "-hide_banner", "-loglevel", "error", *READ_ONLY_CONTAINERS]
            command += ["-show_entries", "format=format_name", "-of", "csv=p=0", source]
        else:
            command = [program, "-hide_banner", "-nostdin", "-loglevel", "error", *READ_ONLY_CONTAINERS]
            command += ["-i", source, "-t", "0", "-c", "copy", "-f", "null", "-"]
        try:
            with limits.Program(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,  # never this process's stdout, which carries the MCP protocol
                stderr=subprocess.PIPE,
                creationflags=NO_WINDOW,
            ) as run:
                _, said = run.communicate(timeout=PART_CHECK_TIMEOUT_S)
        except limits.TooSlow:
            return f"{kind} took longer than {PART_CHECK_TIMEOUT_S:g} s to read the start of the downloaded file."
        except TooMuch as exc:
            return str(exc)
        except OSError as exc:
            log(hide_home(f"could not start {kind} to check {path.name}: {exc}"))
            continue
        text = said.decode("utf-8", "replace")
        if "not on whitelist" in text:
            return UNSUPPORTED_DOWNLOAD
        if run.returncode != 0:
            last = (text.strip().splitlines() or [f"exit code {run.returncode}"])[-1]
            log(hide_home(f"{kind} could not read {path.name}: {last}"))
    return None


def read_as_it_arrives(response: Any, arrived: Callable[[int], None] | None = None) -> Any:
    """Make response.read(n) return what one receive brings instead of waiting for n bytes. arrived() gets the size of
    everything that is read.

    yt-dlp's downloaders read BLOCK_BYTES at a time and call the progress hooks after each block, so a
    site that sent less than a block, but something within every SOCKET_TIMEOUT_S, was never checked
    again: at one byte every 9.9 s a block takes 30 days. urllib3 and http.client have read1(), which
    returns after one receive. Without it (another HTTP library of yt-dlp) reads stay as they are.
    """
    fp = getattr(response, "fp", None)
    read, read1 = getattr(fp, "read", None), getattr(fp, "read1", None)
    if read is None or read1 is None:
        return response

    def read_some(amt: int | None = None, *args: Any, **kwargs: Any) -> bytes:
        if amt is None or amt < 0 or args or set(kwargs) - {"decode_content"}:
            data = read(amt, *args, **kwargs)
        else:
            data = read1(amt, **kwargs)
        if arrived:
            arrived(len(data))
        return data

    fp.read = read_some
    return response


def ends_with_the_deadline(response: Any, budget: Budget) -> Any:
    """Look at the deadline before everything that is received of response.

    A page is read in one go, and a file that comes in chunks or compressed can bring byte after byte without one of
    its own, so no hook is called. Every receive goes through the socket's file, whose readinto() is replaced here. No
    thread is needed for that, so a large file loads as fast as before. In a library that is built otherwise the file is
    not found, and the reads stay as they are.
    """
    fp = getattr(response, "fp", None)
    try:
        socket_file = getattr(fp, "_fp", fp).fp.raw  # urllib3 keeps http.client's answer in _fp
        receive = socket_file.readinto
    except AttributeError:  # also an answer without a body
        return response

    def receive_in_time(buffer: Any) -> int | None:
        if time.monotonic() > budget.deadline:
            budget._stop("time")
        return receive(buffer)

    socket_file.readinto = receive_in_time
    return response


def output_template(folder: Path, name: str = NAME_TEMPLATE) -> str:
    """yt-dlp's output template for a file in folder.

    yt-dlp reads the whole template, folder included: a % starts a field (a cache folder named
    100%(id)s sent the file to 100clip/videos, outside the cleanup), so % is written as %%.
    It also expands environment variables ($HOME) in it; planned_file() catches that.
    """
    return os.path.join(str(folder).replace("%", "%%"), name)


def format_choice(limit: int, portrait: bool = True, one_file: bool = False) -> str:
    """yt-dlp's format selection: the best version with at most 1080 pixels on its short side.

    A limit on the height alone took 480x854 of a portrait video that also came as 1080x1920, a fifth of the
    pixels. So portrait videos are chosen by their width, everything else, also when the site tells no width, by its
    height. Where the site tells sizes, a version over the limit (in bytes) would be refused after the
    choice, although a smaller one is there. A tenth of the limit is left for the sound. Sizes nobody knows
    pass, and when nothing fits, the choice goes by the height alone and the limit gives its message.
    `portrait=False` chooses by the height alone from the start, for the smaller version of a portrait video;
    `one_file` takes only what has picture and sound in one file (see fallback()).
    """
    room = limit * 9 // 10
    fits = f"[filesize<=?{room}][filesize_approx<=?{room}]"
    sizes = [f"[height<=1080]{fits}", "[height<=1080]", ""]
    if portrait:
        sizes.insert(0, f"[aspect_ratio<1][width<=1080]{fits}")
    return "/".join(f"b{size}" if one_file else f"bv*{size}+ba/b{size}" for size in sizes)


def has_smaller_version(info: dict[str, Any]) -> bool:
    """Whether the choice by the height alone would have taken a smaller version of this portrait video."""
    width, height = info.get("width") or 0, info.get("height") or 0
    return 0 < width < height > 1080 and any(
        0 < (other.get("height") or 0) <= 1080 and other.get("vcodec") != "none" for other in info.get("formats") or ()
    )


def build_options(
    settings: Settings, target_dir: Path, budget: Budget | None = None, trust: str = "certifi"
) -> dict[str, Any]:
    """yt-dlp's options for one download; trust is one of trust_stores()."""
    limit = settings.max_filesize_mb * 1024 * 1024
    opts: dict[str, Any] = {
        "outtmpl": output_template(target_dir),
        "format": format_choice(limit),
        "merge_output_format": "mp4",
        "noplaylist": True,
        "playlist_items": "1",
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": _StderrLogger(),
        "restrictfilenames": True,
        "updatetime": False,
        # Refuses a file whose Content-Length is over the limit before fetching it. A stream without
        # that header, a compressed one and every fragmented or ffmpeg download pass it: Budget.
        "max_filesize": limit,
        "buffersize": BLOCK_BYTES,
        "noresizebuffer": True,
        "socket_timeout": SOCKET_TIMEOUT_S,
        "retries": RETRIES,
        "fragment_retries": RETRIES,
        # HLS goes through yt-dlp's own downloader, which the budget sees block by block. ffmpeg, the
        # choice of a few extractors for HLS, reports nothing until it is done, and on a stalled site it
        # waits for every segment in turn.
        "external_downloader": {"m3u8": "native"},
        # Where ffmpeg still downloads (yt-dlp hands it streams its own downloader cannot read): it stops
        # writing once the file is over the limit (-fs; such a file is never kept, see download()), and a
        # read that gets no data for SOCKET_TIMEOUT_S fails (-rw_timeout, in microseconds). The deadline ends it
        # too (ffmpeg_keeps_the_deadline). It opens HTTP and HTTPS only (httpproxy, tcp and tls belong to them),
        # through the proxy it gets from addresses.py, and reads no lists (HLS, DASH) but those of lists_for_a_part.
        "external_downloader_args": {
            "ffmpeg_i": [
                *("-rw_timeout", str(int(SOCKET_TIMEOUT_S * 1_000_000))),
                *("-protocol_whitelist", "http,https,httpproxy,tcp,tls,crypto,data"),
                *("-format_whitelist", ",".join(CONTAINERS)),
            ],
            "ffmpeg_o": ["-fs", str(limit + 1)],
        },
        "js_runtimes": js_runtime_options(),
    }
    if trust == "system":
        opts["compat_opts"] = ["no-certifi"]
    if budget is not None:
        opts["progress_hooks"] = [budget.progress]
        opts["retry_sleep_functions"] = {kind: budget.retry_pause for kind in ("http", "fragment", "extractor")}
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
    # Behind PartCheck, which also covers ffprobe (yt-dlp passes no arguments to its ffprobe runs). What ffmpeg writes ends
    # just over the limit here too, because it can be more than what it reads.
    opts["postprocessor_args"] = {f"{key}+ffmpeg_i": READ_ONLY_CONTAINERS for key in FFMPEG_POSTPROCESSORS}
    opts["postprocessor_args"] |= {f"{key}+ffmpeg_o": ["-fs", str(limit + 1)] for key in FFMPEG_POSTPROCESSORS}
    if settings.cookies_from_browser:
        opts["cookiesfrombrowser"] = (settings.cookies_from_browser,)
    if settings.cookies_file:
        opts["cookiefile"] = read_cookie_file(settings.cookies_file)
    return opts


# What http.cookiejar expects on the first line of a cookies.txt.
NETSCAPE_HEADER = re.compile("#( Netscape)? HTTP Cookie File")
HTTPONLY = "#HttpOnly_"


def cookie_line_ok(line: str) -> bool:
    """Whether yt-dlp and then http.cookiejar both load this cookies.txt line without complaint.

    Both quote a line they reject, cookie value included: yt-dlp prints it to stderr (which MCP
    hosts keep in their log files) and http.cookiejar puts it into the error that reaches the model.
    The rules mirror yt-dlp's YoutubeDLCookieJar.load and http.cookiejar's MozillaCookieJar.
    """
    entry = line.removeprefix(HTTPONLY)
    if entry.startswith("#") or not entry.strip():
        # A comment or blank line for yt-dlp; http.cookiejar strips the prefix once more.
        return not entry.startswith(HTTPONLY)
    try:
        entry.encode("latin-1")  # HTTP headers are Latin-1; anything else fails the request itself
    except UnicodeEncodeError:
        return False
    fields = entry.split("\t")
    if len(fields) != 7:
        return False
    domain, domain_flag, _path, _secure, expires = fields[:5]
    # http.cookiejar turns the expiry into int(float(...)): over 308 digits that is infinite and fails.
    if expires and not (re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", expires) and math.isfinite(float(expires))):
        return False
    if entry.removesuffix("\n").strip().startswith(("#", "$")):
        return True  # http.cookiejar skips it
    return (domain_flag == "TRUE") == domain.startswith(".")


def usable_cookie_lines(text: str) -> tuple[str, list[int]]:
    """The cookies.txt without the lines cookie_line_ok rejects, and the numbers of those lines."""
    kept, skipped = [], []
    for number, line in enumerate(io.StringIO(text), start=1):
        if number == 1 or cookie_line_ok(line):
            kept.append(line)
        else:
            skipped.append(number)
    return "".join(kept), skipped


def hide_home(text: str, home: str | None = None, ignore_case: bool | None = None) -> str:
    """The text with the user's home folder written as ~.

    A path in a message carries the user name, and the model, and with it its provider, reads the
    message. Written as ~ the path still says where to look. A folder that only starts like the home
    folder (/home/al in /home/alice) stays, and so does everything when the home folder is no more
    than a root or a drive.
    home and ignore_case are the computer's own unless given (Windows ignores case in paths).
    """
    if home is None:
        try:
            home = str(Path.home())
        except (RuntimeError, KeyError, OSError):  # no home folder to be found on this computer
            return text
    home = home.rstrip("/\\")
    if not re.search(r"[\\/]", home):  # empty, "/" or a bare drive: every path would change
        return text
    if ignore_case is None:
        ignore_case = sys.platform == "win32"
    # As typed, with forward slashes (yt-dlp and URLs) and with doubled backslashes (repr of a path).
    spellings = {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}
    # Not part of a longer name: no name character before it, none after it (a full stop ends a sentence).
    pattern = rf"(?<![\w.-])(?:{'|'.join(map(re.escape, spellings))})(?![\w-]|\.\w)"
    return re.sub(pattern, "~", text, flags=re.IGNORECASE if ignore_case else 0)


def read_cookie_file(path: Path) -> io.StringIO:
    """The user's cookies.txt as a copy in memory, which is all yt-dlp ever gets.

    Given the path, yt-dlp writes its cookie jar back to that file after every download: it replaces
    the user's file with its own version, creates the file when the path is wrong (so a typo goes
    unnoticed), and with REEL_LENS_COOKIES_FROM_BROWSER also set it writes every cookie of the
    browser profile, for all sites, in plain text into it. Given a text stream, yt-dlp reads from it
    and writes back into it, so nothing reaches the disk.
    """
    where = f"The cookies file {hide_home(str(path))} (REEL_LENS_COOKIES_FILE)"
    fix = "Export the cookies again in Netscape cookies.txt format, or fix or remove the setting."
    try:
        # yt-dlp opens cookie files as UTF-8 text too.
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        message = f"{where} does not exist. Check the path in the MCP server's settings."
        raise DownloadError(message, "COOKIES_ERROR") from exc
    except UnicodeDecodeError as exc:
        raise DownloadError(f"{where} is not a text file. {fix}", "COOKIES_ERROR") from exc
    except OSError as exc:
        raise DownloadError(f"{where} cannot be read: {exc.strerror or exc}. {fix}", "COOKIES_ERROR") from exc
    text = text.removeprefix("\ufeff")  # some Windows editors save UTF-8 with a byte order mark
    if not NETSCAPE_HEADER.match(text):
        kind = "a JSON file" if text.lstrip()[:1] in ("[", "{") else "not in Netscape cookies.txt format"
        message = f"{where} is {kind}: its first line must be # Netscape HTTP Cookie File. {fix}"
        raise DownloadError(message, "COOKIES_ERROR")
    # Skipped like yt-dlp does, but named by number only, never by content.
    usable, skipped = usable_cookie_lines(text)
    if skipped:
        shown = ", ".join(map(str, skipped[:10])) + (" and more" if len(skipped) > 10 else "")
        log(f"cookies file: skipped line {shown}, not in cookies.txt format")
    return io.StringIO(usable)


def first_entry(info: dict[str, Any], which: int = 1, others: int = 0) -> dict[str, Any]:
    """Posts with several videos come back as a playlist, of which yt-dlp picked video number `which` (playlist_items).
    A channel comes back as a list of its tabs, each a list again: then the first video of the first one.
    `others`: how many items without a video `Lists` left out."""
    if info.get("_type") in LISTS:
        entry = next((entry for entry in info.get("entries") or [] if entry), None)
        if entry is not None and entry.get("_type") in LISTS:
            if which > 1:
                raise DownloadError(
                    "Behind this link are several lists of videos (a channel, for example), so `number` can't pick one. "
                    "Give the link of one list or video.",
                    "VIDEO_UNAVAILABLE",
                )
            return first_entry(entry)
        if entry is not None:
            return entry
        videos = info.get("playlist_count") if isinstance(info.get("playlist_count"), int) else None
        if others and not videos:
            raise DownloadError(
                "The link contains no video that yt-dlp finds. It is probably a post with photos only "
                f"({others} item{'' if others == 1 else 's'}), which reel-lens can't show.",
                "VIDEO_UNAVAILABLE",
            )
        if which > 1:
            there = f"has only {videos} video{'' if videos == 1 else 's'}" if videos else "has fewer videos"
            raise DownloadError(f"There is no video number {which}: what is behind the link {there}.", "VIDEO_UNAVAILABLE")
        raise DownloadError("The link contains no downloadable video.", "VIDEO_UNAVAILABLE")
    if which > 1:
        raise DownloadError("There is only one video behind this link: leave `number` out.", "VIDEO_UNAVAILABLE")
    return info


def list_position(info: dict[str, Any], which: int, others: int, photos: int = 0) -> Position | None:
    """Which of the videos in yt-dlp's answer `info` was picked, or None when the link leads to a single video.
    `photos`: how many of the `others` are photos reel-lens can show."""
    if info.get("_type") not in LISTS:
        return None
    count = info.get("playlist_count")
    of_lists = any(entry and entry.get("_type") in LISTS for entry in info.get("entries") or [])
    return Position(which, count if isinstance(count, int) else None, max(0, others - photos), of_lists, photos)


def wanted_photos(post: Post, which: int) -> Photos | None:
    """The photos a call with `number=which` asks for: in a post, the numbers go on after its videos. None for a video."""
    if not post.photos:
        return None
    first = 1 if post.in_a_list else which - post.videos
    if first < 1:
        return None
    if first > len(post.photos):
        there = f"{len(post.photos)} photo{'' if len(post.photos) == 1 else 's'}"
        if post.videos:
            there = f"{post.videos} video{'' if post.videos == 1 else 's'} and {there}"
        raise DownloadError(f"There is no number {which}: the post has {there}.", "VIDEO_UNAVAILABLE")
    return Photos(post.photos, first, post.videos, post.in_a_list, dict(post.info.get("http_headers") or {}))


def _day(timestamp: Any) -> str | None:
    """The day of a post in yt-dlp's form, 20231224."""
    try:
        return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y%m%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def only_photos(post: Post, photos: Photos, url: str, trust: str, exc: DownloadError) -> VideoMeta:
    """The answer for photos without a file: the post has no sound, it failed with `exc`, or the photos before these
    came with it."""
    info = {**post.info, "upload_date": _day(post.info.get("timestamp"))}
    if info.get("title") == f"Video by {info.get('channel')}":  # yt-dlp's own words for a post without a title
        info["title"] = None
    meta = replace(meta_from_info(info, None, url), photos=photos, trust=trust)
    if photos.first > 1 or not info.get("formats"):
        return meta
    log(f"only the photos of this post: {exc}")
    return replace(meta, missing="sound", missing_because=exc.kind)


def pick_filepath(info: dict[str, Any]) -> Path | None:
    for item in info.get("requested_downloads") or []:
        candidate = item.get("filepath") or item.get("_filename")
        if candidate:
            return Path(candidate)
    candidate = info.get("filepath") or info.get("_filename")
    return Path(candidate) if candidate else None


FOLDER_HINT = (
    "Check that reel-lens's download folder can be created and written to and that the disk has space, "
    "or set REEL_LENS_CACHE to an empty folder of its own in the MCP server's settings. Alternatively save the "
    "video yourself and use watch_file."
)
def folder_message(folder: Path, exc: OSError) -> str:
    return hide_home(f"Cannot use the download folder {folder}: {exc}. {FOLDER_HINT}")


WRITE_FAILURES = ("unable to open for writing", "unable to write data", "unable to create directory")


# yt-dlp ends the message of an error it does not expect with this sentence. Its advice (report it
# to yt-dlp, run `yt-dlp -U`) cannot be followed from inside reel-lens, and reports to yt-dlp are the
# maintainer's to make, so the sentence goes and update_note() says what helps.
BUG_REPORT_FOOTER = re.compile(
    r"please report this issue on\b.*?(?:\byt-dlp\s+-U\b\.?|$)", re.IGNORECASE | re.DOTALL
)
# The browser names yt-dlp's cookiesfrombrowser knows (yt_dlp.cookies.SUPPORTED_BROWSERS).
CHROMIUM_BROWSERS = ("brave", "chrome", "chromium", "edge", "opera", "vivaldi", "whale")
BROWSERS = (*CHROMIUM_BROWSERS, "firefox", "safari")
USE_FIREFOX = (
    "Firefox is the reliable choice: log in to the site there and set REEL_LENS_COOKIES_FROM_BROWSER=firefox, "
    "or export a cookies.txt and set REEL_LENS_COOKIES_FILE."
)


def browser_cookie_hint(lower: str, browser: str | None) -> str | None:
    """What to do about one of the messages yt-dlp gives when it cannot read the browser's cookies, else None.

    Read in yt-dlp's cookies.py (2026.11.23): the messages of a Chromium browser's locked database
    on Windows (issue 7271), of cookies Windows would not decrypt (issue 10927, the App-Bound
    Encryption of Chrome 130 and newer), of a missing profile and of a browser it does not know.
    """
    if "could not copy chrome cookie database" in lower:
        return (
            "reel-lens could not read the browser's cookies because the browser keeps its cookie database "
            "locked while it runs (Chrome, Edge and other Chromium browsers do on Windows). Close the browser "
            f"completely, also in the system tray, and try again. If that does not help: {USE_FIREFOX}"
        )
    if "failed to decrypt with dpapi" in lower:
        return (
            "Windows would not decrypt the browser's cookies for reel-lens: Chrome, Edge and other Chromium "
            "browsers (version 130 and newer) store some cookies in a way yt-dlp cannot read. " + USE_FIREFOX
        )
    if "unsupported platform" in lower and browser == "safari":
        return f"Safari's cookies can only be read on a Mac. {USE_FIREFOX}"
    denied = ("operation not permitted", "permission denied", "[errno 1]", "[errno 13]")
    if browser == "safari" and any(reason in lower for reason in denied):
        return (
            "macOS blocked access to Safari's cookies. The app that starts reel-lens may need Full Disk Access "
            "in System Settings under Privacy & Security. This gives the app broad access to your files. "
            "If you prefer to leave that permission off, use another browser. " + USE_FIREFOX
        )
    if "unsupported browser" in lower:
        return (
            "REEL_LENS_COOKIES_FROM_BROWSER must be exactly one of "
            f"{', '.join(BROWSERS)}: in lowercase, without a profile or anything else. {USE_FIREFOX}"
        )
    if re.search(r"could not find .{0,40}\bcookies database\b", lower):
        which = f"the {browser} profile" if browser else "the browser profile"
        return (
            f"reel-lens cannot find {which} with the cookies. Check that the browser is installed and that you "
            f"logged in to the site in it (reel-lens reads the browser's default profile). {USE_FIREFOX}"
        )
    return None


GENERIC_COOKIE_HINT = (
    "A browser that is running can keep its cookie database locked: close it completely, also in the "
    "system tray, and try again. If that does not help, export a cookies.txt and set REEL_LENS_COOKIES_FILE, "
    "or remove the cookie settings if the site needs no login."
)


def _with_hints(text: str, hints: list[str]) -> str:
    """Reserve room for the advice after choosing it from the full error.

    Hide home paths before cutting one in half. Count lone surrogates as the six characters
    the server sends for each, or its final length check could still cut off the advice.
    """

    def error_text(value: str) -> str:
        return hide_home(value).encode("utf-8", "backslashreplace").decode("utf-8")

    detail = error_text(text)
    suffix = " " + error_text(" ".join(hints)) if hints else ""
    room = ERROR_LIMIT - len(suffix)
    if room <= 0:
        advice = suffix[1:]
        return advice if len(advice) <= ERROR_LIMIT else advice[: ERROR_LIMIT - 1] + "…"
    if len(detail) > room:
        detail = detail[: room - 1] + "…"
    return detail + suffix


def explain_cookie_load_error(message: str, browser: str | None = None) -> str:
    """The message of yt-dlp's error when it could not load the cookies it was given, with a hint.

    Not a login wall: the site was never asked, so "log in there again" would send the user the
    wrong way. yt-dlp's text for this is whatever the failing step says (a missing profile, a locked
    or damaged database, cookies it cannot decrypt), so the known ones get their own hint and any
    other the general one.
    """
    text = message.removeprefix("ERROR: ").strip()
    hint = browser_cookie_hint(text.lower(), browser)
    if hint is None:
        which = f"the cookies of {browser}" if browser else "the cookies it was given"
        hint = f"reel-lens could not load {which}. {GENERIC_COOKIE_HINT}"
    return _with_hints(text, [hint])


def yt_dlp_age_days(version: str, today: date | None = None) -> int | None:
    """Days since the release a yt-dlp version number names (2026.11.23, nightly 2026.12.7.232651.dev0)."""
    match = re.match(r"(\d{4})\.(\d{1,2})\.(\d{1,2})", version)
    try:
        released = date(*map(int, match.groups())) if match else None
    except ValueError:
        released = None
    if released is None:
        return None
    # UTC, the clock of the release dates: a computer far east is a day ahead of them for hours.
    today = today or datetime.fromtimestamp(time.time(), timezone.utc).date()
    return max((today - released).days, 0)


def running_as_extension() -> bool:
    """Whether the Claude Desktop extension started this server, not uvx or pip.

    The extension runs `uv run --directory <folder> server/main.py`, so the program is
    <folder>/server/main.py, next to the extension's manifest.json, and uv's environment is
    <folder>/.venv. Measured on the unpacked extension (see tests/test_download.py).
    """
    candidates = []
    main_file = getattr(sys.modules.get("__main__"), "__file__", None)
    if main_file:
        candidates.append(Path(main_file).parent.parent)  # <folder>/server/main.py
    candidates.append(Path(sys.prefix).parent)  # <folder>/.venv
    for folder in candidates:
        try:
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            if (
                manifest["name"] == "reel-lens"
                and manifest["server"]["type"] == "uv"
                and (folder / "server" / "main.py").is_file()
            ):
                return True
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return False


def yt_dlp_update_note(version: str, extension: bool | None = None, today: date | None = None) -> str:
    """Which yt-dlp this is, how old, and how to get a newer one the way this install can."""
    days = yt_dlp_age_days(version, today)
    if days is None:
        age = ""
    elif days == 0:
        age = " (released today)"
    else:
        age = f" ({days} day{'' if days == 1 else 's'} old)"
    if running_as_extension() if extension is None else extension:
        way = (
            "The extension fetches new releases itself, a day after they appear, and installs them at the next "
            "start: quit Claude Desktop completely (also from the system tray), open it again and retry."
        )
    else:
        way = (
            f"Run `uvx --python={PYTHON} --refresh reel-lens-mcp --version` once (uvx) or "
            "`pip install --upgrade yt-dlp` in reel-lens's environment (pip), restart your AI app and retry."
        )
    return (
        f"This yt-dlp is {version}{age}. Sites change, and a newer yt-dlp may fix this. {way} "
        "If it still fails, yt-dlp may have no fix yet."
    )


def current_update_note() -> str | None:
    try:
        import_yt_dlp()
        from yt_dlp.version import __version__
    except Exception:  # an install too broken to report its version still gets the plain error
        return None
    return yt_dlp_update_note(__version__)


def cut_bug_report_footer(text: str) -> tuple[str, bool]:
    """The text without yt-dlp's "please report this issue" sentence, and whether it was there.

    The sentence starts at its fixed words; the separator before it (whitespace, one ; or .) is cut
    with rstrip, not by the expression: a pattern that began with the optional whitespace took cubic
    time on a long run of spaces, and the site writes this text.
    """
    match = BUG_REPORT_FOOTER.search(text)
    if match is None:
        return text, False
    head = text[: match.start()].rstrip()
    if head.endswith((";", ".")):
        head = head[:-1].rstrip()
    return (head + text[match.end() :]).strip(), True


# What went wrong, in one word, for DownloadError.kind. The message says it in words; these are for
# counting failures (scripts/video_corpus.py) and for the tests.
KINDS = (
    "LOCAL_ADDRESS",
    "UNCHECKED_PROGRAM",
    "SSL_CERTIFICATE_ERROR",
    "PROXY_ERROR",
    "DNS_ERROR",
    "NETWORK_TIMEOUT",
    "CONNECTION_ERROR",
    "HTTP_403",
    "HTTP_429",
    "HTTP_5XX",
    "BOT_CHECK",
    "AUTHENTICATION_REQUIRED",
    "AGE_RESTRICTED",
    "PRIVATE_VIDEO",
    "GEO_RESTRICTED",
    "VIDEO_UNAVAILABLE",
    "LIVE_STREAM",
    "DRM_PROTECTED",
    "FORMAT_UNAVAILABLE",
    "JAVASCRIPT_RUNTIME_MISSING",
    "JAVASCRIPT_CHALLENGE_FAILED",
    "UNSUPPORTED_URL",
    "INVALID_URL",
    "FFMPEG_ERROR",
    "UNSUPPORTED_MEDIA",
    "INSUFFICIENT_DISK_SPACE",
    "CACHE_FOLDER_ERROR",
    "COOKIES_ERROR",
    "DOWNLOAD_LIMIT_EXCEEDED",
    "DURATION_LIMIT_EXCEEDED",
    "BUSY",
    "EXTRACTOR_ERROR",
    "UNKNOWN_ERROR",
)
# Errors a newer yt-dlp may fix because the site changed. Everything about the connection, the computer or
# the video's own state is not among them: an update changes nothing there and sends the user the wrong way.
UPDATE_KINDS = {
    "EXTRACTOR_ERROR",
    "UNSUPPORTED_URL",
    "FORMAT_UNAVAILABLE",
    "HTTP_403",
    "JAVASCRIPT_CHALLENGE_FAILED",
}
# Kinds an update never fixes, whatever yt-dlp says: it adds its "please report this issue" sentence to
# certificate and proxy errors as to bugs (ExtractorError checks the exact class of network errors).
# Other errors with that sentence may be an extractor's fault and still get the note.
NO_UPDATE_KINDS = {
    "SSL_CERTIFICATE_ERROR",
    "PROXY_ERROR",
    "LOCAL_ADDRESS",
    "UNCHECKED_PROGRAM",
    "DNS_ERROR",
    "NETWORK_TIMEOUT",
    "CONNECTION_ERROR",
    "HTTP_429",
    "HTTP_5XX",
    "INSUFFICIENT_DISK_SPACE",
    "CACHE_FOLDER_ERROR",
    "FFMPEG_ERROR",
}
# Kinds where YouTube's challenges matter: without a JavaScript runtime its formats go missing or fail.
CHALLENGE_KINDS = {"FORMAT_UNAVAILABLE", "HTTP_403", "JAVASCRIPT_CHALLENGE_FAILED", "EXTRACTOR_ERROR"}
# What the connection kinds mean and what helps, without the advice to update yt-dlp.
NETWORK_HINTS = {
    "SSL_CERTIFICATE_ERROR": (
        "The site's certificate is not trusted on this computer. Usually a proxy, VPN, antivirus program or company "
        "network re-signs HTTPS with its own certificate. Ask whoever runs it for its root certificate (a .pem or .crt "
        "file) and set SSL_CERT_FILE to that file in the MCP server's settings, then restart the app; if the "
        "computer's date and time are wrong, correct them first. reel-lens never switches certificate checks off."
    ),
    "PROXY_ERROR": (
        "The proxy this computer is set to use (HTTPS_PROXY, ALL_PROXY or the system settings) refused or dropped the "
        "connection. Check the proxy, or in a company or cloud network ask for the site to be allowed."
    ),
    "DNS_ERROR": (
        "The site's name could not be looked up. Check the internet connection, VPN or DNS settings, then retry."
    ),
    "NETWORK_TIMEOUT": "The site did not answer in time. Check the connection and retry in a moment.",
    "CONNECTION_ERROR": (
        "The connection was refused or cut. Check the internet connection, VPN or firewall, then retry in a moment."
    ),
    "HTTP_5XX": "The site had a server error. Wait a moment and retry.",
    "VIDEO_UNAVAILABLE": (
        "The site says it does not have this video. Probably it was deleted or hidden, or the link is incomplete: "
        "check it in a browser."
    ),
    "INSUFFICIENT_DISK_SPACE": (
        "The disk is full: free some space, or set REEL_LENS_CACHE to a folder on another drive."
    ),
    "GEO_RESTRICTED": (
        "The video is blocked where this computer connects from. reel-lens does not get around such blocks."
    ),
    "BOT_CHECK": (
        "YouTube wants this connection to prove it is not a bot. It asks that mostly of cloud servers, VPNs and "
        "busy shared networks: retry later or from another network. Cookies of a browser logged in to YouTube "
        "(REEL_LENS_COOKIES_FROM_BROWSER=firefox) can help, but YouTube may limit an account used this way."
    ),
    "DRM_PROTECTED": "The video is protected by DRM, which reel-lens does not get around.",
    "HTTP_403": (
        "The site refused the download. Sites do that when a link expired, to networks they limit (cloud servers, "
        "VPNs) and when yt-dlp no longer fetches the video the way the site expects."
    ),
}
JS_RUNTIME_HINT = (
    "YouTube needs a JavaScript runtime for most videos, and none was found: install Deno (deno.com) or "
    "Node.js 22 or newer, then restart your AI app. reel-lens also looks in their usual install folders."
)
HTTP_STATUS = re.compile(r"\bhttp error (\d{3})\b")
DNS_SIGNS = (
    "name or service not known",
    "nodename nor servname",
    "temporary failure in name resolution",
    "getaddrinfo failed",
    "failed to resolve",
    "no address associated with hostname",
    "[errno 11001]",
    "[errno 11002]",
    "[errno -2]",
    "[errno -3]",
    "[errno 8]",
)
CONNECTION_SIGNS = (
    "connection reset",
    "connection aborted",
    "connection refused",
    "remote end closed",
    "remotedisconnected",
    "network is unreachable",
    "no route to host",
    "connection broken",
    "incompleteread",
    "[errno 104]",
    "[errno 111]",
    "[winerror 10054]",
    "[winerror 10061]",
    "[ssl:",
)


def failure_chain(exc: BaseException | None) -> list[BaseException]:
    """exc and the exceptions behind it, where yt-dlp keeps them (exc_info, cause) and where Python does."""
    found: list[BaseException] = []
    todo = [exc]
    while todo and len(found) < 20:
        item = todo.pop(0)
        if not isinstance(item, BaseException) or any(item is seen for seen in found):
            continue
        found.append(item)
        info = getattr(item, "exc_info", None)
        if isinstance(info, tuple) and len(info) > 1:
            todo.append(info[1])
        todo += [getattr(item, "cause", None), item.__cause__, item.__context__]
    return found


def _proxy_unreadable(exc: BaseException) -> bool:
    """Whether a request failed while a proxy setting holds no valid address, and neither an answer of the site nor
    a certificate error shows that there was a connection."""
    # Only yt-dlp's own classes: urllib3 calls the base of all its errors HTTPError.
    failed = [names for item in failure_chain(exc) if "RequestError" in (names := _class_names(item))]
    connected = any({"HTTPError", "SSLError"} & names for names in failed)
    return (isinstance(exc, ValueError) or bool(failed)) and not connected and unreadable_proxy()


def _class_names(item: BaseException) -> set[str]:
    """The names of the classes item is an instance of, so no module has to be imported to compare them."""
    return {klass.__name__ for klass in type(item).__mro__}


def classify_download_error(message: str, chain: list[BaseException] | tuple = ()) -> str:
    """One of KINDS for a yt-dlp error, from the exceptions behind it where there are any, else from its text.

    yt-dlp marks only plain network errors as expected, by their exact class: a certificate or proxy error
    gets its "please report this issue" sentence like a bug, so that sentence says nothing about the cause.
    """
    text, unexpected = cut_bug_report_footer(message.removeprefix("ERROR: ").strip())
    lower = text.lower()
    names = {name for item in chain for name in _class_names(item)}
    statuses = {getattr(item, "status", None) for item in chain if "HTTPError" in _class_names(item)}
    statuses |= {int(code) for code in HTTP_STATUS.findall(lower)}
    errnos = {getattr(item, "errno", None) for item in chain if isinstance(item, OSError)}
    if "OwnNetwork" in names:
        return "LOCAL_ADDRESS"
    if "OwnConnections" in names:
        return "UNCHECKED_PROGRAM"
    if names & {"CertificateVerifyError", "SSLCertVerificationError"} or "certificate verify failed" in lower:
        return "SSL_CERTIFICATE_ERROR"
    if "ProxyError" in names or "unable to connect to proxy" in lower or "tunnel connection failed" in lower:
        return "PROXY_ERROR"
    if errno.ENOSPC in errnos or "no space left on device" in lower or "not enough space on the disk" in lower:
        return "INSUFFICIENT_DISK_SPACE"
    if any(phrase in lower for phrase in WRITE_FAILURES):
        return "CACHE_FOLDER_ERROR"
    if names & {"gaierror", "NameResolutionError"} or any(sign in lower for sign in DNS_SIGNS):
        return "DNS_ERROR"
    if re.search(r"confirm you.?re not a bot", lower):
        return "BOT_CHECK"
    if "confirm your age" in lower or "age-restricted" in lower or "inappropriate for some users" in lower:
        return "AGE_RESTRICTED"
    if re.search(r"private video|(?:video|account|post|content|profile) is private", lower):
        return "PRIVATE_VIDEO"
    if re.search(r"not (?:be )?available (?:in your country|from your location)|geo.?restrict|in your country", lower):
        return "GEO_RESTRICTED"
    if 429 in statuses or re.search(r"\b429 too many|too many requests", lower):
        return "HTTP_429"
    if any(isinstance(code, int) and 500 <= code < 600 for code in statuses):
        return "HTTP_5XX"
    if 403 in statuses:
        return "HTTP_403"
    gone = r"video unavailable|has been removed|no longer available|does not exist"
    if statuses & {404, 410} or re.search(gone, lower):
        return "VIDEO_UNAVAILABLE"
    # urllib3's NewConnectionError (refused, unreachable) is a subclass of its ConnectTimeoutError.
    if "NewConnectionError" in names and "timed out" not in lower:
        return "CONNECTION_ERROR"
    if names & {"TimeoutError", "timeout", "ReadTimeoutError", "ConnectTimeoutError"} or "timed out" in lower:
        return "NETWORK_TIMEOUT"
    # A TLS handshake that failed for another reason than the certificate is a connection problem too.
    connection = {"ConnectionError", "RemoteDisconnected", "IncompleteRead", "ProtocolError", "SSLError"}
    if names & connection or any(sign in lower for sign in CONNECTION_SIGNS):
        return "CONNECTION_ERROR"
    if "drm" in lower.split() or "drm protected" in lower or "drm-protected" in lower:
        return "DRM_PROTECTED"
    if 401 in statuses or any(word in lower for word in ("login", "log in", "sign in", "cookies", "rate-limit")):
        return "AUTHENTICATION_REQUIRED"
    if "unsupported url" in lower:
        return "UNSUPPORTED_URL"
    if "requested format is not available" in lower or "no video formats found" in lower:
        return "FORMAT_UNAVAILABLE"
    if "challenge solving failed" in lower or "nsig extraction failed" in lower or "signature solving failed" in lower:
        return "JAVASCRIPT_CHALLENGE_FAILED"
    # yt-dlp starts the message of every failed postprocessor (merge, repair) with "Postprocessing:"; they
    # all run ffmpeg or ffprobe, whose own message often does not name them.
    if "ffmpeg" in lower or "postprocessing:" in lower or "PostProcessingError" in names:
        return "FFMPEG_ERROR"
    if "unable to extract" in lower or unexpected:
        return "EXTRACTOR_ERROR"
    return "UNKNOWN_ERROR"


def asked_wait(chain: list[BaseException] | tuple) -> str | None:
    """When the site wants the next request ("in about 2 minutes"), if one of the errors is a 429 or 503 that says so."""
    for item in chain:
        if "HTTPError" in _class_names(item) and getattr(item, "status", None) in (429, 503):
            seconds = server_wait(getattr(getattr(item, "response", None), "headers", None))
            if seconds:
                return in_about(seconds)
    return None


STREAM_GONE_HINT = (
    "The site lists this video, but the file behind it was gone. Such addresses expire: ask again, which reads the "
    "page anew, and if that fails too, check the video in a browser."
)


def explain_download_error(
    message: str,
    cookies_set: bool = False,
    *,
    browser: str | None = None,
    windows: bool | None = None,
    update_note: str | None = None,
    decryption_failed: bool = False,
    chain: list[BaseException] | tuple = (),
    js_runtime_missing: bool = False,
    tried: str | None = None,
    hints_only: bool = False,
    listed: bool = False,
) -> str:
    """The message of yt-dlp's error with hints that fit what went wrong.

    browser: the REEL_LENS_COOKIES_FROM_BROWSER setting; windows: None means this computer;
    update_note: the sentence to add when the error may mean yt-dlp is out of date; chain: the exceptions
    behind the error (failure_chain); js_runtime_missing: yt-dlp found no JavaScript runtime for YouTube;
    tried: a sentence on what reel-lens already tried, which goes before the advice; hints_only: without
    yt-dlp's message, which holds the words of the site's server; listed: the site had described the video
    before the error, so a 404 is about one of its files.
    """
    text = message.removeprefix("ERROR: ").strip()
    text, unexpected = cut_bug_report_footer(text)
    kind = classify_download_error(message, chain)
    lower = text.lower()
    if windows is None:
        windows = sys.platform == "win32"
    hints = [tried] if tried else []
    if kind == "VIDEO_UNAVAILABLE" and listed:
        hints.append(STREAM_GONE_HINT)
    elif kind in NETWORK_HINTS:
        hints.append(NETWORK_HINTS[kind])
    rate_limited = bool(
        re.search(r"\b(?:http(?: error)?[ :]+429\b|429 too many|too many requests|rate[- ]limit)", lower)
    )
    if rate_limited:
        hints.append("The site may be limiting requests. Wait before trying again.")
    asked = asked_wait(chain)
    if asked:
        hints.append(f"The site asks to try again {asked}.")
    login_words = any(word in lower for word in ("login", "log in", "sign in", "cookies", "private"))
    if login_words and kind != "BOT_CHECK":
        if decryption_failed:
            hints.append(
                "yt-dlp could not decrypt some browser cookies. If the site requires a login, "
                "the cookies it needs may be missing. " + USE_FIREFOX
            )
        elif cookies_set:
            hints.append(
                "reel-lens already sends cookies (REEL_LENS_COOKIES_FROM_BROWSER or REEL_LENS_COOKIES_FILE). "
                "If the site requires a login, log in there again in that browser or export a fresh "
                "cookies.txt. Alternatively save the video yourself and use watch_file."
            )
            if windows and browser in CHROMIUM_BROWSERS:
                hints.append(
                    f"{browser.capitalize()} on Windows often hides its cookies from other programs (it locks "
                    f"its cookie database and encrypts the cookies). {USE_FIREFOX}"
                )
        else:
            hints.append(
                "If the site requires a login, set REEL_LENS_COOKIES_FROM_BROWSER=firefox "
                "(you must be logged in there) or REEL_LENS_COOKIES_FILE to a cookies.txt export. "
                "Alternatively save the video yourself and use watch_file."
            )
    if "unsupported url" in lower:
        hints.append("yt-dlp does not know this site. Save the video yourself and use watch_file.")
    ffmpeg_broken = "ffmpeg" in lower
    if ffmpeg_broken:
        hints.append(
            "ffmpeg is missing or broken. reel-lens brings its own copy through imageio-ffmpeg, so "
            "reinstall reel-lens first; otherwise install ffmpeg (winget install ffmpeg, brew install ffmpeg "
            "or your Linux package manager)."
        )
    write_failed = kind in ("CACHE_FOLDER_ERROR", "INSUFFICIENT_DISK_SPACE") and any(
        phrase in lower for phrase in WRITE_FAILURES
    )
    if write_failed:
        hints.append(FOLDER_HINT)
    runtime_missing = js_runtime_missing and kind in CHALLENGE_KINDS
    if runtime_missing:
        hints.append(JS_RUNTIME_HINT)
    outdated = kind in UPDATE_KINDS or (unexpected and kind not in NO_UPDATE_KINDS)
    if update_note and outdated and not (runtime_missing or rate_limited or ffmpeg_broken or write_failed):
        hints.append(update_note)
    return _with_hints("" if hints_only else text, hints).strip()


def duration_limit_message(duration: float, limit_s: int) -> str:
    # Rounded up, so a video just over the limit never reads as exactly as long as the limit.
    minutes, seconds = divmod(math.ceil(duration), 60)
    length = f"{minutes} min {seconds} s" if seconds else f"{minutes} min"
    limit = limit_s // 60
    return (
        f"The video is {length} long; the limit is {limit} minute{'' if limit == 1 else 's'} "
        "(REEL_LENS_MAX_MINUTES)."
    )


LIVE_MESSAGES = {
    "is_live": "This is a live stream, which has no end to download. Try again after the stream has ended "
    "and its recording is online.",
    "is_upcoming": "This live stream has not started yet. Try again after it has ended and its recording "
    "is online.",
    "post_live": "This live stream has just ended and the site is still processing its recording. "
    "Try again later.",
}


def refuse_live(info: dict[str, Any]) -> None:
    """Live streams have no length, so REEL_LENS_MAX_MINUTES cannot stop them and max_filesize does
    not apply to the live downloaders: the download would run until the stream ends."""
    # is_live wins over a contradicting live_status: a stream that might be live is never started.
    status = "is_live" if info.get("is_live") else info.get("live_status")
    if status in ("is_live", "is_upcoming") or (status == "post_live" and not info.get("duration")):
        raise DownloadError(LIVE_MESSAGES[status], "LIVE_STREAM")


def id_of_one_site(ydl: Any, info: dict[str, Any]) -> bool:
    """Whether the id alone names this video: only one site can give it out.

    Some extractors take the address of any server (Mediasite), in a form of their own that a page writes
    ("peertube:<server>:<id>"), or with a server hidden behind it (Kaltura). There the link goes into the
    name of the file too.
    """
    key = info.get("extractor_key")
    if key in BASENAME_EXTRACTORS or key in OPEN_SITES:
        return False
    for address in {info.get("original_url"), info.get("webpage_url")} - {None}:
        parts = urlsplit(address)
        if parts.scheme not in ("http", "https") or "__youtubedl_smuggle" in parts.fragment:
            return False
        try:
            site = ydl.get_info_extractor(key)
            # One without addresses of its own (ElementorEmbed) reads the id from the page it was found in.
            if site._VALID_URL is False or site.suitable(urlunsplit(parts._replace(netloc="reel-lens.invalid"))):
                return False
        except KeyError:
            return False
    return True


def meta_from_info(
    info: dict[str, Any], path: Path | None, source: str, position: Position | None = None
) -> VideoMeta:
    return VideoMeta(
        path=path,
        source=source,
        site=info.get("extractor_key") or info.get("extractor"),
        video_id=info.get("id"),
        title=info.get("title"),
        uploader=info.get("uploader") or info.get("channel") or info.get("uploader_id"),
        caption=info.get("description"),
        duration=info.get("duration"),
        upload_date=info.get("upload_date"),
        view_count=info.get("view_count"),
        like_count=info.get("like_count"),
        comment_count=info.get("comment_count"),
        details=details(info, source, position),
    )


# <extractor>-<id>.<ext>.lock or <extractor>.<digest>.<ext>.lock, as _download_into names them.
OWN_LOCK = re.compile(r"\w+[-.].+\.\w+\.lock", re.ASCII)
# A proof says that reel-lens made a file or folder: JSON, in a video's lock file and in this file of a work folder.
WORK_PROOF = ".reel-lens"
PROOF_LIMIT = 256 * 1024  # bytes: a path has at most 32767 characters, and JSON needs at most 6 bytes for one


def video_name(path: Path) -> str:
    """A download's name without its extension, also for its lock file (Youtube-abc.mp4.lock)."""
    return Path(path.name.removesuffix(".lock")).stem


def _place(folder: Path) -> str:
    return os.path.normcase(os.path.realpath(folder))


def is_from_link(path: Path, settings: Settings) -> bool:
    """Whether the file lies where downloads are kept. The limits for links hold for it, however it is opened."""
    try:
        return os.path.samefile(os.path.dirname(os.path.realpath(path)), settings.cache_dir / "videos")
    except OSError:
        return False


def _proof(made: Path, info: os.stat_result | None = None) -> bytes:
    """The proof for made: its place and, once a video is complete, its size and time."""
    facts: dict[str, Any] = {"made_by": "reel-lens-mcp", "folder": _place(made.parent), "name": made.name}
    if info is not None:
        facts |= {"size": info.st_size, "mtime_ns": info.st_mtime_ns}
    return json.dumps(facts).encode()


def _parse_proof(data: bytes) -> dict[str, Any]:
    """What a proof says, {} for anything else."""
    try:
        facts = json.loads(data)
    except (ValueError, RecursionError):
        return {}
    return facts if isinstance(facts, dict) and facts.get("made_by") == "reel-lens-mcp" else {}


def _read_proof(path: Path) -> dict[str, Any]:
    """The proof in path, {} when it holds none. For a file in another folder than its own it proves nothing."""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > PROOF_LIMIT:
        return {}
    facts = _parse_proof(path.read_bytes())
    return facts if isinstance(facts.get("name"), str) else {}


def _write_proof(lock: Path, fd: int, proof: bytes) -> None:
    """Put proof into a video's lock file, open as fd, unless that is a link or holds something else.

    Without a proof the video stays until the user deletes it, so an error here does not cost the download.
    """
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        held = os.read(fd, PROOF_LIMIT)
        if not stat.S_ISREG(os.lstat(lock).st_mode) or (held and not _parse_proof(held)):
            log(f"{lock.name} is not from reel-lens, so the cleanup will not delete this video")
            return
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, proof)
    except OSError as exc:
        log(f"the cleanup will not delete this video: {exc}")


def as_left(video: Path, facts: dict[str, Any]) -> bool:
    """Whether video is still the file its proof was written for: not a link, the same size and the same time."""
    try:
        info = video.lstat()
    except (OSError, ValueError):  # ValueError: a forged name with a NUL or half a surrogate pair in it
        return False
    written = facts.get("mtime_ns")
    return (
        stat.S_ISREG(info.st_mode)
        and facts.get("size") == info.st_size
        and isinstance(written, int)
        and abs(written - info.st_mtime_ns) <= 2_000_000_000  # FAT drives keep times to 2 s
    )


def own_files(settings: Settings) -> tuple[dict[Path, dict[str, Any]], list[Path], list[Path]]:
    """What reel-lens provably put into the cache's videos folder: downloads with work folders, and lock files.

    Each download comes with its proof ({} for a work folder), so that whoever deletes it can look at it once more
    right before (as_left).

    REEL_LENS_CACHE, or a link in place of the default cache folder, can lead to a folder of the user's (their
    profile or a drive on Windows, where Videos and videos are the same folder), and nothing of theirs may be
    deleted. Names prove nothing: other programs also leave empty lock files next to a video. So only what a
    proof names counts, at the place the proof was written for and as it was left. When in doubt it stays, and
    so does every download of a version before 0.5.2, because those wrote no proof. The third list is what looks
    like reel-lens's without a proof: work folders, files with an empty lock file, and files whose proof was
    written in another folder (the cache was moved).
    """
    folder = settings.cache_dir / "videos"
    if not folder.is_dir():
        return {}, [], []
    place = _place(folder)
    downloads: dict[Path, dict[str, Any]] = {}
    locks: list[Path] = []
    unproven: list[Path] = []
    for item in sorted(folder.iterdir()):
        try:
            if item.name.startswith(WORK_PREFIX) and stat.S_ISDIR(item.lstat().st_mode):
                facts = _read_proof(item / WORK_PROOF) if (item / WORK_PROOF).is_file() else {}
                if facts.get("folder") == place and facts["name"] == item.name:
                    downloads[item] = {}
                else:
                    unproven.append(item)
            elif OWN_LOCK.fullmatch(item.name):
                facts = _read_proof(item)
                video = folder / facts.get("name", "")
                if facts and (video.name != facts["name"] or video_name(video) != video_name(item)):
                    continue  # it names a file this lock file does not belong to
                if facts.get("folder") == place:
                    locks.append(item)
                    if as_left(video, facts):  # two lock files can name one video
                        downloads[video] = facts
                elif facts and as_left(video, facts):
                    unproven.append(video)
                elif item.stat().st_size == 0 and item.with_suffix("").is_file():
                    unproven.append(item.with_suffix(""))
        except OSError as exc:
            log(f"left {item.name} alone: {exc}")
    return downloads, locks, unproven


# The videos download() gave to this server, with their size and time as as_left() compares them.
_answered: dict[Path, dict[str, Any]] = {}


def remember(video: Path) -> None:
    left = video.stat()
    _answered[video] = {"size": left.st_size, "mtime_ns": left.st_mtime_ns}


def is_download(path: Path, settings: Settings) -> bool:
    """Whether path is a video or a sound that reel-lens fetched from a link: in the cache's videos folder, still as it
    was left there, and either proven (own_files) or just answered with. Versions before 0.5.2 wrote no proof."""
    video = settings.cache_dir / "videos" / path.name
    try:
        if _place(path.parent) != _place(video.parent):
            return False
        return as_left(video, _answered.get(video, {})) or video in own_files(settings)[0]
    except OSError:
        return False


_told: set[Path] = set()  # what this server already said it leaves alone


def cleanup_videos(settings: Settings, now: float | None = None) -> int:
    """Delete downloaded videos older than keep_hours (0 keeps everything). Returns the number removed.

    reel-lens is for looking at a video, not for collecting them, so downloads do not pile up. A video's
    transcripts go with it: they are found by the file's time as well (transcribe.cache_path), so no later
    download of the same video would use them.
    """
    if settings.keep_hours <= 0:
        return 0
    cutoff = (time.time() if now is None else now) - settings.keep_hours * 3600
    removed = 0

    def remove_if_old(item: Path) -> bool:
        nonlocal removed
        try:
            if item.stat().st_mtime >= cutoff:
                return False
            if downloads.get(item) and not as_left(item, downloads[item]):  # another file took its place just now
                return False
            if item.is_dir():  # of a download whose server was killed: a running one is at most minutes old
                delete_work_folder(item)
            else:
                transcripts = [] if item.suffix == ".lock" else cached_transcripts(settings, item)
                item.unlink()
                for transcript in transcripts:
                    transcript.unlink(missing_ok=True)
        except OSError as exc:
            log(f"could not remove {item.name}: {exc}")
            return False
        removed += 1
        return True

    downloads, locks, unproven = own_files(settings)
    if new := [item for item in unproven if item not in _told]:
        _told.update(new)
        names = ", ".join(item.name for item in new[:5]) + (", …" if len(new) > 5 else "")
        log(
            f"left {len(new)} in {new[0].parent} alone, because nothing proves that reel-lens made them there "
            f"(versions before 0.5.2 left no proof, and a moved cache folder makes it void); delete them yourself if you don't need them: {names}"
        )
    kept = {video_name(item) for item in downloads if not remove_if_old(item)}
    for lock in locks:
        if video_name(lock) not in kept:  # it marks the video as ours for the next cleanup
            remove_if_old(lock)
    return removed


def prepare_download_folder(settings: Settings) -> Path:
    """Remove old downloads and check that a new one can be written, before anything is fetched.

    Otherwise a missing or read-only folder shows up only after yt-dlp has fetched the page, as a
    bare OS error without a way out.
    """
    try:
        cleanup_videos(settings)
    except OSError as exc:
        log(f"cache cleanup skipped: {exc}")
    target_dir = settings.cache_dir / "videos"
    try:
        cache_folder(settings, "videos")
        with tempfile.TemporaryFile(dir=target_dir):
            pass
    except OSError as exc:
        raise DownloadError(folder_message(target_dir, exc), "CACHE_FOLDER_ERROR") from exc
    return target_dir


def import_yt_dlp() -> Any:
    """Import yt-dlp with its plugin system switched off.

    yt-dlp loads "plugins" (Python code) from its config folders and from every folder on
    sys.path. They would run inside this server and can change what a site returns, so reel-lens
    always uses yt-dlp as shipped. yt-dlp reads the variable when the first YoutubeDL starts.
    """
    os.environ["YTDLP_NO_PLUGINS"] = "1"
    import yt_dlp

    addresses.watch()
    limits.watch_yt_dlp()
    return yt_dlp


# The sites yt-dlp has parts cut out at, by the names of its extractors. Named here, because a later yt-dlp, which the
# Claude Desktop extension takes by itself, may do so for other links too.
SITES_WITH_PARTS = frozenset({"YoutubeClip", "Digiview", "Omnyfm", "Onsen"})


def is_a_part(info: dict[str, Any]) -> bool:
    """Whether yt-dlp has ffmpeg cut the video out of a longer one."""
    return bool(info.get("section_start") or info.get("section_end"))


def lists_for_a_part(ydl: Any, info: dict[str, Any]) -> bool:
    """Lets ffmpeg read a list (HLS, DASH) when a part of a video is wanted that the site offers as one. Only ffmpeg can
    cut a part out, and yt-dlp asks for one at SITES_WITH_PARTS, such as for the clips of YouTube.

    Every other list yt-dlp hands to ffmpeg is HLS with a key method it does not know itself, which any page can have.
    Returns whether lists are read."""
    streams = info.get("requested_formats") or [info]
    if not is_a_part(info) or info.get("extractor_key") not in SITES_WITH_PARTS:
        return False
    if not any(str(stream.get("protocol")).startswith(("m3u8", "http_dash")) for stream in streams):
        return False
    options = ydl.params["external_downloader_args"]["ffmpeg_i"]
    options[options.index("-format_whitelist") + 1] = ",".join((*CONTAINERS, "hls", "dash"))
    return True


def open_checked(ydl: Any) -> Callable[..., Any]:
    """ydl.urlopen, which all of yt-dlp's requests go through, for addresses the rule in addresses.py lets through and
    for pages no larger than pages.py allows."""
    open_url = ydl.urlopen

    def urlopen(request: Any, *args: Any, **kwargs: Any) -> Any:
        url = str(getattr(request, "url", None) or getattr(request, "full_url", None) or request)
        try:
            addresses.check_link(url)
        except addresses.OwnNetwork as exc:
            try:
                from yt_dlp.networking.exceptions import TransportError

                error = TransportError(cause=exc)
            except (ImportError, TypeError):  # a later yt-dlp may have another form for it
                raise exc from None
            raise error from exc
        events = addresses.events()
        try:
            answer = open_url(request, *args, **kwargs)
        except Exception as exc:  # some extractors read the text that comes with an HTTP error
            pages.limited(getattr(exc, "response", None), ydl)
            raise
        if url[:4].lower() == "http" and addresses.events() == events:
            addresses.unseen()
        return pages.limited(answer, ydl)

    return urlopen


def size_limit_message(limit_mb: int) -> str:
    return (
        f"The download went over the limit of {limit_mb} MB (REEL_LENS_MAX_FILESIZE_MB, video and audio together), "
        "so reel-lens stopped it and kept nothing of it. Raise the limit in the MCP server's settings, or save the "
        "video yourself and use watch_file."
    )


def time_limit_message(deadline_s: float) -> str:
    took = f"{deadline_s / 60:g} minutes" if deadline_s >= 60 else f"{deadline_s:g} seconds"
    return (
        f"The download took longer than {took}, so reel-lens stopped it and kept nothing of it. The site may be "
        "slow or not answering. Try again later, or save the video yourself and use watch_file."
    )


def slow_message(window_bytes: int, window_s: float) -> str:
    return (
        f"The site sent less than {window_bytes // 1024} KB in {window_s:g} second{'' if window_s == 1 else 's'}, "
        "so reel-lens stopped the "
        "download and kept nothing of it. The site may be slow or not answering. Try again later, or save the "
        "video yourself and use watch_file."
    )


def empty_message(answers: int) -> str:
    return (
        f"The site answered {answers} requests in a row without a part of the video, so reel-lens stopped the "
        "download and kept nothing of it. Try again later, or save the video yourself and use watch_file."
    )


def budget_message(budget: Budget, settings: Settings) -> str:
    if budget.stopped == "size":
        return size_limit_message(settings.max_filesize_mb)
    if budget.stopped == "empty":
        return empty_message(EMPTY_ANSWERS)
    if budget.stopped == "slow":
        return slow_message(budget.window_bytes, budget.window_s)
    return time_limit_message(DOWNLOAD_DEADLINE_S)


def planned_file(ydl: Any, info: dict[str, Any], folder: Path) -> Path:
    """The file yt-dlp will write for info; it must be in folder.

    yt-dlp expands environment variables in the output template, so a cache folder whose path holds
    $HOME or $TEMP would send the download elsewhere, outside the cleanup.
    """
    planned = Path(ydl.prepare_filename(info))
    if os.path.normcase(os.path.abspath(planned.parent)) != os.path.normcase(os.path.abspath(folder)):
        raise DownloadError(
            hide_home(
                f"reel-lens cannot download into {folder.parent}: yt-dlp replaces environment variables ($NAME) "
                "in its path, so the video would land in another folder. Set REEL_LENS_CACHE to a folder whose path "
                "has no $ in it, in the MCP server's settings."
            ),
            "CACHE_FOLDER_ERROR",
        )
    return planned


def new_work_folder(target_dir: Path) -> Path:
    """A folder of its own for one download, with the proof that lets a later cleanup delete it."""
    work = Path(tempfile.mkdtemp(prefix=WORK_PREFIX, dir=target_dir))
    try:
        (work / WORK_PROOF).write_bytes(_proof(work))
    except OSError:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return work


def _is_folder(path: Path) -> bool:
    """Whether path itself is a folder, by the rule of shutil.rmtree: neither a link nor a junction (Windows) to one."""
    info = path.lstat()
    junction = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None)
    return stat.S_ISDIR(info.st_mode) and getattr(info, "st_reparse_tag", 0) != junction


def delete_work_folder(folder: Path) -> None:
    """Delete a work folder with everything in it, its proof last. Raises an OSError when something stays.

    Windows does not delete a file that another program holds open, such as a virus scanner. What stays then keeps
    the proof, and the next cleanup takes it. Without one it would stay for good, because nothing tells it from a
    folder of the user's. The proof is never written again: only new_work_folder may say that a folder is ours, and
    a full disk would not take it.
    """
    if not _is_folder(folder):
        raise OSError(f"{folder.name} is no folder of its own")
    failed: OSError | None = None
    for item in list(folder.iterdir()):
        try:
            if item.name != WORK_PROOF:
                shutil.rmtree(item) if _is_folder(item) else item.unlink()
        except FileNotFoundError:
            pass  # gone by itself: --clear-cache would take it for the whole folder
        except OSError as exc:
            failed = failed or exc
    if any(item.name != WORK_PROOF for item in folder.iterdir()):
        raise failed or OSError(f"{folder.name} is still in use")
    shutil.rmtree(folder)


def keep(
    path: Path | None, target_dir: Path, settings: Settings, lock: Path, lock_fd: int, name: str | None = None
) -> Path:
    """Move the finished download into the cache, as name if given, unless it is missing or over the limit.

    The last check whatever downloaded the file: a downloader the budget did not see, or a merge of
    video and audio, never leaves a file over the limit in the cache.
    """
    if path is None or not path.is_file():
        raise DownloadError(
            "yt-dlp finished but no video file was written. The file may exceed "
            f"{settings.max_filesize_mb} MB (REEL_LENS_MAX_FILESIZE_MB)."
        )
    if path.stat().st_size > settings.max_filesize_mb * 1024 * 1024:
        raise DownloadError(size_limit_message(settings.max_filesize_mb), "DOWNLOAD_LIMIT_EXCEEDED")
    final = target_dir / (name or path.name)
    _write_proof(lock, lock_fd, _proof(final, path.stat()))  # before the move, which keeps size and time
    try:
        os.replace(path, final)  # the same folder tree, so the file appears whole or not at all
    except OSError as exc:
        raise DownloadError(folder_message(target_dir, exc), "CACHE_FOLDER_ERROR") from exc
    return final


def keep_holes(ydl: Any, seconds: float) -> None:
    """Let the ffmpeg that merges or repairs a stream with missing pieces keep holes of up to `seconds`.

    MPEG-TS clocks may start anew at any time, so ffmpeg takes a jump of more than 10 s for that and closes the hole.
    Everything after it would come too early, and the picture no longer with its sound. `seconds` is counted from the
    usual length of a piece, and some are twice as long. More than needed would keep the jumps of new clocks as holes.
    """
    longest = [*READ_ONLY_CONTAINERS, "-dts_delta_threshold", f"{max(10.0, 2 * seconds + 2):.0f}"]
    ydl.params["postprocessor_args"] |= {f"{key}+ffmpeg_i": longest for key in FFMPEG_POSTPROCESSORS}


def find_gaps(found: Path | None, check: PartCheck, pieces: Pieces, substitute: bool, duration: float | None) -> list[Gap]:
    """What is missing in the finished file because yt-dlp went on without pieces of its streams. A `substitute` (see
    fallback()) is one of the downloaded files, everything else is made of all of them."""
    gaps = []
    for path, video, audio in check.finished:
        lost = pieces.lost.get(str(path))
        if lost and found is not None and (not substitute or path == found):
            what = "sound" if _has(video) is False else "picture" if _has(audio) is False else "picture and sound"
            try:
                gaps.append(find_gap(found, what, *lost, duration))
            except Exception as exc:  # that something is missing is known without the place
                log(f"could not look for the gaps: {exc!r}")
                gaps.append(Gap(what, len(set(lost[0])), lost[1], ()))
    return gaps


def drop_frames(failure: BaseException) -> None:
    """Free the frames that failure and its causes went through, so that files opened in them close.

    Clearing a frame drops its local variables but not the function it ran, and yt-dlp's fragment
    downloader keeps its open file in the closure of a progress hook. So the causes (yt-dlp's own
    exceptions, which reel-lens replaces by its message) also lose their tracebacks; failure keeps its own.
    """
    seen: set[int] = set()
    exc: BaseException | None = failure
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        traceback.clear_frames(exc.__traceback__)
        if exc is not failure:
            exc.__traceback__ = None
        exc = exc.__cause__ or exc.__context__


def remove_work_folder(folder: Path, failure: BaseException | None = None) -> None:
    """Delete the folder of one download with everything in it.

    A downloader that was stopped keeps its file open as long as the exception that stopped it holds
    its frames: Windows cannot delete an open file, and elsewhere a deleted one keeps its disk space
    until it is closed. So the frames go first.

    What holds a file open can also need a moment to let go: a program that was just ended, or a collection of
    another thread, during which gc.collect() does nothing.
    """
    if failure is not None:
        drop_frames(failure)
    for pause in (0, *REMOVE_AGAIN_S):
        time.sleep(pause)
        if failure is not None:
            gc.collect()
        with suppress(OSError):
            delete_work_folder(folder)
        if not folder.exists():
            return
    log(f"could not remove {folder.name} yet; the cache cleanup removes it later")


class _Untrusted(Exception):
    """A site's certificate failed the check against one certificate list; the next list may trust it."""


class _TooMuch(Exception):
    """The large version of a portrait video does not fit into the size limit ("size") or takes too long ("time");
    a smaller one exists."""


def smaller_note(info: dict[str, Any], why: str, settings: Settings) -> str:
    """For the report: the video came in a smaller version than the site has."""
    pixels = f" ({info['width']}x{info['height']})" if info.get("width") and info.get("height") else ""
    reason = {
        "size": f"is over the limit of {settings.max_filesize_mb} MB (REEL_LENS_MAX_FILESIZE_MB)",
        "time": "would have taken too long to download",
    }[why]
    return f"this is a smaller version{pixels} of the video, because the large one {reason}. Small text may be unreadable."


TRUST_NAMES = {"certifi": "yt-dlp's certificate list (certifi)", "system": "this computer's trusted certificates"}


def tried_trust_stores(stores: list[str]) -> str:
    """What reel-lens tried before it gave up on a certificate, for the message."""
    names = [TRUST_NAMES[store] for store in stores]
    if "system" in stores and any(os.environ.get(name, "").strip() for name in CERT_SETTINGS):
        names[stores.index("system")] += " with SSL_CERT_FILE or SSL_CERT_DIR"
    return f"reel-lens checked the certificate against {' and against '.join(names)}."


Tell = Callable[[str, str], None]


def say_nothing(what: str, value: str) -> None:
    pass


def download(url: str, settings: Settings, sound_only: bool = False, which: int = 1, tell: Tell = say_nothing) -> VideoMeta:
    """Download a video in this process. The server calls loader.download, which does it in another.

    `tell` gets ("folder", <path>) before each attempt, for whoever has to remove it if this process is ended, and
    ("listed", "") once the site has described the video.
    """
    url = validate_url(url)
    yt_dlp = import_yt_dlp()

    target_dir = prepare_download_folder(settings)
    # A portrait video's large version is worth waiting for as long as an app is sure to wait for the answer.
    large_by = time.monotonic() + settings.reply_seconds
    limit, deadline = settings.max_filesize_mb * 1024 * 1024, time.monotonic() + DOWNLOAD_DEADLINE_S
    budget = Budget(limit, deadline, PROGRESS_WINDOW_S, PROGRESS_BYTES)
    # A certificate error is tried once more with the other certificate list (trust_stores), never with
    # the same one and never without the check. Every other error ends the call: the same request again
    # would fail the same way, and yt-dlp already retried what a retry can fix (RETRIES). A portrait video
    # whose large version does not fit is tried once more in a smaller one, with what is left of the budget. Then
    # nothing is judged as a large version again (large_by is None). So both happen once at most.
    stores = trust_stores()
    number, smaller = 1, None
    while True:
        trust, post = stores[number - 1], Post()
        # Every attempt downloads into a folder of its own and moves only the finished file into the cache, so
        # nothing of a stopped or failed download stays behind: partial files, fragments, .ytdl files. The one
        # exception is a picture whose sound failed, kept under its own name as a partial result (fallback()).
        try:
            work = new_work_folder(target_dir)
        except OSError as exc:
            raise DownloadError(folder_message(target_dir, exc), "CACHE_FOLDER_ERROR") from exc
        tell("folder", str(work))
        try:
            tried, last = stores[:number], number == len(stores)
            with ffmpeg_keeps_the_deadline(budget):
                meta = _download_into(
                    work,
                    target_dir,
                    url,
                    settings,
                    budget,
                    yt_dlp,
                    trust,
                    tried,
                    last,
                    sound_only,
                    large_by,
                    smaller,
                    which,
                    post,
                    tell,
                )
        except _Untrusted as exc:
            remove_work_folder(work, exc)
            log(f"the site's certificate is not trusted by {TRUST_NAMES[trust]}; trying {TRUST_NAMES[stores[number]]}")
            number += 1
            continue
        except _TooMuch as exc:
            remove_work_folder(work, exc)
            log(f"the large version of this portrait video does not fit ({exc}); trying a smaller one")
            smaller, large_by = str(exc), None
            budget = Budget(max(0, limit - budget.fetched()), deadline, PROGRESS_WINDOW_S, PROGRESS_BYTES)
            continue
        except DownloadError as exc:  # also yt-dlp's way to say that a post has no video
            remove_work_folder(work, exc)
            photos = wanted_photos(post, which)
            if photos is None:
                raise
            return only_photos(post, photos, url, trust, exc)
        except BaseException as exc:
            remove_work_folder(work, exc)
            raise
        remove_work_folder(work)
        remember(meta.path)
        photos = wanted_photos(post, which)
        if photos and meta.missing == "picture":  # that of a video the post does not have
            meta = replace(meta, missing=None, missing_because=None)
        return replace(meta, photos=photos)


# Kinds of a connection that failed, before or after the first bytes.
CONNECTION_KINDS = {"PROXY_ERROR", "DNS_ERROR", "NETWORK_TIMEOUT", "CONNECTION_ERROR"}
# A full download that failed on one of its streams with one of these kinds is not the end: fallback()
# tries what still answers. Errors of the connection, the certificate, the size or the time end the call
# as before, because another stream from the same place would fail the same way. So does a failed merge:
# FFmpeg refuses parts that are not in a listed format (READ_ONLY_CONTAINERS), and such a part is no
# accident to work around.
PART_FAILURES = {"HTTP_403", "HTTP_5XX", "VIDEO_UNAVAILABLE", "FORMAT_UNAVAILABLE", "UNKNOWN_ERROR"}
SOUND_ONLY = "ba"
PARTIAL_REASONS = {
    "HTTP_403": "the site refused a stream (HTTP 403)",
    "HTTP_5XX": "the site's server failed on a stream (HTTP 5xx)",
    "VIDEO_UNAVAILABLE": "the site no longer had a stream",
    "FORMAT_UNAVAILABLE": "the site offered no matching stream",
    "UNKNOWN_ERROR": "a stream could not be downloaded",
}
# For a video's subtitles and preview images together, once something of it is missing (extras.py): at most this
# long, less when the answer is due before (Settings.reply_seconds), and a few seconds even when it is overdue.
EXTRAS_DEADLINE_S = 30.0
EXTRAS_MIN_S = 5.0


def _has(codec: str | None) -> bool | None:
    """Whether a stream has picture (vcodec) or sound (acodec); None when yt-dlp does not know."""
    return None if codec is None else codec != "none"


# What yt-dlp's format selection adds to the info besides the chosen format's own fields.
SELECTION_KEYS = {
    "requested_formats",
    "requested_downloads",
    "requested_subtitles",
    "format",
    "format_id",
    "filesize_approx",
    "stretched_ratio",
    "audio_channels",
    "_has_drm",
}


def _fresh(info: dict[str, Any]) -> dict[str, Any] | None:
    """A copy of extracted info that a later download attempt can select other formats from.

    extract_info() has already chosen formats and copied their fields into the info. Left there, yt-dlp
    downloads the old choice's streams again (requested_formats) or mixes the old stream's fields into the
    new one (a DASH address joined to another file's), so every field a format carries goes. A deep copy,
    because the downloaders change the formats too. None when the info cannot be copied: no fallback then.
    """
    try:
        copied = copy.deepcopy(info)
    except Exception as exc:
        log(f"no fallback for this download: {exc!r}")
        return None
    chosen = [*(copied.get("formats") or []), *(copied.get("requested_formats") or [])]
    for key in set().union(SELECTION_KEYS, *(f.keys() for f in chosen if isinstance(f, dict))) - {"formats"}:
        copied.pop(key, None)
    return copied


def _offers_sound_alone(formats: list[dict[str, Any]]) -> bool:
    """As yt-dlp's own choice of SOUND_ONLY sees it: of the sound tracks in an HLS list it knows no codec."""
    return any(_has(f.get("vcodec")) is False and _has(f.get("acodec")) is not False for f in formats)


def _usable(path: Path | None, missing: str | None, announced: float | None = None) -> bool:
    """Whether path opens and has the picture and sound a fallback promises (all but missing).

    announced: the video's length as the site gives it. A file that is clearly shorter is a preview or a
    piece, and nothing would say so. The 2 s and 10 % leave room for rounding and for a wrong length.
    """
    if path is None or not path.is_file():
        return False
    try:
        info = probe(path)
    except Exception as exc:
        log(f"{path.name} does not open: {exc}")
        return False
    if announced and info.duration and announced - info.duration > max(2.0, 0.1 * announced):
        log(f"{path.name} has only {info.duration:.0f} s of {announced:.0f} s")
        return False
    return (missing == "picture" or info.has_video) and (missing == "sound" or info.has_audio)


def fallback(
    ydl: Any,
    extracted: dict[str, Any],
    check: PartCheck,
    kind: str,
    one_file: str,
    start: Callable[[dict[str, Any]], None],
    sound_tried: bool = False,
) -> tuple[dict[str, Any], Path, str | None] | None:
    """What still answers after the full download of extracted failed with kind (one of PART_FAILURES).

    In this order: one file with picture and sound (chosen by `one_file`), when the site offers one besides the
    separate streams: many sites serve it from other addresses than those, such as YouTube's format 18;
    a picture-only part the failed download had already finished (the sound failed after it); the sound
    alone, when no picture arrived (unless it is what failed: sound_tried). Each must open with PyAV and have
    what it promises (a part PartCheck let through because FFmpeg could not read it at all is no picture),
    and a file fetched here must be about as long as the site says.
    Returns the info yt-dlp gave, the file and what is missing ("sound", "picture" or None), or None when
    nothing did. At most two more downloads, within the same Budget and PartCheck; a stop of either ends the call.
    `start` gets what was chosen before each of them begins.
    """
    import yt_dlp.utils

    formats = extracted.get("formats") or []
    pictures = [path for path, video, audio in check.finished if _has(video) and _has(audio) is False]
    separate = any(_has(f.get("vcodec")) is False for f in formats) and any(
        _has(f.get("acodec")) is False for f in formats
    )
    whole = [f for f in formats if _has(f.get("vcodec")) and _has(f.get("acodec"))]
    tries: list[tuple[str, str | None]] = []
    if separate and whole:
        tries.append((one_file, None))
    if not pictures and not sound_tried and _offers_sound_alone(formats):
        tries.append((SOUND_ONLY, "picture"))
    for spec, missing in tries:
        log(f"download failed ({kind}); trying format {spec}")
        ydl.format_selector = ydl.build_format_selector(spec)
        attempt = _fresh(extracted)
        if attempt is None:
            break
        try:
            info = ydl.process_ie_result(attempt, download=False)
            start({**info, "formats": whole})  # a smaller version among the streams may be refused as well
            info = ydl.process_ie_result(info, download=True)
        except yt_dlp.utils.DownloadError as exc:
            log(f"format {spec} failed too: {exc}")
            continue
        found = pick_filepath(info)
        if _usable(found, missing, extracted.get("duration")):
            return info, found, missing
    if pictures and _usable(pictures[-1], "sound"):
        log(f"download failed ({kind}); keeping the picture without its sound")
        return extracted, pictures[-1], "sound"
    return None


def choose_sound(ydl: Any, info: dict[str, Any]) -> dict[str, Any] | None:
    """info with the sound alone chosen, or None when the site offers it only together with the picture."""
    attempt = _fresh(info) if _offers_sound_alone(info.get("formats") or []) else None
    if attempt is None:
        return None
    chosen = ydl.format_selector
    ydl.format_selector = ydl.build_format_selector(SOUND_ONLY)
    try:
        return ydl.process_ie_result(attempt, download=False)
    except Exception as exc:  # the whole video holds the sound too
        ydl.format_selector = chosen
        log(f"the sound alone could not be chosen: {exc!r}")
        return None


def info_without_streams(ydl: Any, url: str, settings: Settings) -> dict[str, Any] | None:
    """The info of a video none of whose formats fit, which yt-dlp keeps to itself: it asks the site once more.

    YouTube answers so when it lists only preview images, for example to a computer without a JavaScript runtime.
    """
    ydl.params["ignore_no_formats_error"] = True
    try:
        info = first_entry(ydl.extract_info(url, download=False))
        refuse_live(info)
    except Exception as exc:  # the first error is the one to report
        log(f"nothing more to learn about this video: {exc!r}")
        return None
    drm = info.get("_has_drm") or any(f.get("has_drm") for f in info.get("formats") or [])
    too_long = (info.get("duration") or 0) > settings.max_duration_s
    return None if drm or too_long else info


T = TypeVar("T")


class TooSlow(TimeoutError):
    """The site was not done by the deadline."""


def in_time(deadline: float, work: Callable[[], T]) -> T:
    """What work() gives or raises, or TooSlow when it is not done by `deadline` (time.monotonic()).

    SOCKET_TIMEOUT_S begins anew with every byte, and a site can send one now and then where nobody looks at the clock:
    in the lines before its answer, in the size of a chunk, in one redirect after another. So the wait ends here, not
    the work: its thread goes on until the site lets go of it, or until the server ends.
    """
    given: Future[T] = Future()

    def run() -> None:
        try:
            given.set_result(work())
        except BaseException as exc:  # for the one who waits
            given.set_exception(exc)

    thread = threading.Thread(target=run, name="reel-lens fetch", daemon=True)
    thread.start()
    thread.join(max(0.0, deadline - time.monotonic()))
    if not given.done():
        raise TooSlow("the site is too slow")
    return given.result()


def web_address(url: str) -> bool:
    return urlparse(url).scheme in ("http", "https")  # yt-dlp's opener also takes data: and ftp:


def extras_deadline(due: float) -> float:
    """Until when the site is asked for more, for an answer that should go out at `due` (time.monotonic())."""
    now = time.monotonic()
    return min(now + EXTRAS_DEADLINE_S, max(due, now + EXTRAS_MIN_S))


@contextmanager
def site_reader(
    folder: Path,
    settings: Settings,
    trust: str = "certifi",
    deadline: float | None = None,
    allowed: Callable[[str], bool] = web_address,
) -> Iterator[Read]:
    """Fetches the subtitles and preview images in VideoMeta.offers and photos in this process, with yt-dlp's cookies,
    proxy and certificates. The server calls loader.site_reader, which does it in another. `folder`: one that is empty.
    `trust`: that of the VideoMeta. `deadline`: when all has to be there (time.monotonic()). `allowed`: whether an
    address may be read, asked for the one given and for the one a redirect ends at."""
    if deadline is None:
        deadline = extras_deadline(math.inf)
    yt_dlp = import_yt_dlp()
    from yt_dlp.networking import Request

    def read(url: str, headers: dict[str, str], limit: int) -> bytes:
        if not allowed(url):
            raise ValueError("not a web address")
        if time.monotonic() > deadline:
            raise TimeoutError("no time left for the site's subtitles and pictures")
        return in_time(deadline, partial(fetch, url, headers, limit))

    def fetch(url: str, headers: dict[str, str], limit: int) -> bytes:
        data = bytearray()
        try:
            answer = open_url(Request(url, headers=headers))
        except Exception as exc:
            if _proxy_unreadable(exc):
                raise ValueError(PROXY_UNREADABLE) from None
            raise
        with read_as_it_arrives(answer) as answer:
            if not allowed(answer.url):
                raise ValueError("redirected to an address not to read from")
            while block := answer.read(BLOCK_BYTES):
                data += block
                if len(data) > limit:
                    raise ValueError(f"more than {limit // 1024} KB")
                if time.monotonic() > deadline:
                    raise TimeoutError("the site is too slow")
        return bytes(data)

    with yt_dlp.YoutubeDL(build_options(settings, folder, None, trust)) as ydl:
        open_url = open_checked(ydl)
        yield read


def _download_into(
    work: Path,
    target_dir: Path,
    url: str,
    settings: Settings,
    budget: Budget,
    yt_dlp: Any,
    trust: str = "certifi",
    tried: list[str] | None = None,
    last: bool = True,
    sound_only: bool = False,
    large_by: float | None = None,
    smaller: str | None = None,
    which: int = 1,
    post: Post | None = None,
    tell: Tell = say_nothing,
) -> VideoMeta:
    """One attempt of download(). `large_by`: when a portrait video's large version should be there, or None when none
    is to be given up. `smaller`: why the large one was not there, so this attempt takes a smaller one. `post` gets the
    photos of the post, also when the attempt fails."""
    began = time.monotonic()
    check = PartCheck([])
    decryption_failed = False
    options: dict[str, Any] = {}
    missing: str | None = None
    because: str | None = None
    found: Path | None = None  # in the work folder, until it moves into the cache
    sound: dict[str, Any] | None = None  # the info with the sound alone chosen
    known: dict[str, Any] | None = None  # the info of a video whose streams failed
    position: Position | None = None
    gaps: list[Gap] = []
    listed = False  # whether the site has described the video
    a_part = False  # whether ffmpeg fetches because only a part is wanted, not because of a stream's encryption
    try:
        options = build_options(settings, work, budget, trust)
        tell_where_ffmpeg_is(options.get("ffmpeg_location"))
        options["playlist_items"] = str(which)
        if smaller:
            options["format"] = format_choice(budget.limit, portrait=False)
        with yt_dlp.YoutubeDL(options) as ydl:
            pieces = options["logger"].pieces
            pieces.clock_jump = partial(keep_holes, ydl)
            ydl.add_progress_hook(pieces.progress)
            ydl.add_progress_hook(check.progress)
            open_url = open_checked(ydl)

            def urlopen(*args: Any, **kwargs: Any) -> Any:  # all of yt-dlp's requests, for the page and the files
                budget.request()
                try:
                    answer = in_time(budget.deadline, partial(open_url, *args, **kwargs))
                except TooSlow:
                    budget._stop("time")
                except Exception as exc:  # some extractors read the page that comes with an HTTP error
                    ends_with_the_deadline(getattr(exc, "response", None), budget)
                    raise
                return ends_with_the_deadline(answer, budget)

            ydl.urlopen = urlopen
            post = post or Post()
            lists = Lists(ydl, post)
            complete(ydl, url, post)
            try:
                # yt-dlp reads the cookies the first time it needs them, which is the first request.
                # An error here is a cookie that could not be loaded, not the site asking for a login.
                ydl.cookiejar
                # Only the browser read can tell us this. Ignore later messages from extractors.
                decryption_failed = options["logger"].decryption_failed
            except yt_dlp.utils.DownloadError as exc:
                explained = explain_cookie_load_error(str(exc), settings.cookies_from_browser)
                raise DownloadError(explained, "COOKIES_ERROR") from exc
            try:
                answer = ydl.extract_info(as_video_link(url), download=False)
                info = first_entry(answer, which, lists.others)
                position = list_position(answer, which, lists.others, 0 if post.in_a_list else len(post.photos))
            except yt_dlp.utils.DownloadError as exc:
                if not post.photos and classify_download_error(str(exc), failure_chain(exc)) == "FORMAT_UNAVAILABLE":
                    known = info_without_streams(ydl, url, settings)
                raise
            listed = True
            tell("listed", "")
            refuse_live(info)
            duration = info.get("duration")
            if duration and duration > settings.max_duration_s:
                too_long = duration_limit_message(duration, settings.max_duration_s)
                raise DownloadError(too_long, "DURATION_LIMIT_EXCEEDED")
            extractor = info.get("extractor_key")
            if not id_of_one_site(ydl, info):
                # A change in the selected page URL gives a new key. Replacing a video element
                # on the same page with the same id can still reuse the file until cleanup.
                key = json.dumps([url, info.get("webpage_url") or url, info.get("id")])
                digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
                ydl.params["outtmpl"]["default"] = output_template(work, f"{extractor}.{digest}.%(ext)s")
            final = target_dir / planned_file(ydl, info, work).name
            whole_name = ydl.params["outtmpl"]["default"]
            sound = choose_sound(ydl, info) if sound_only and not final.is_file() else None
            if sound is not None:
                # Under a name of its own, so a later call that wants frames does not take it for the video.
                ydl.params["outtmpl"]["default"] = whole_name.removesuffix("%(ext)s") + "sound.%(ext)s"
                info = sound
                final = target_dir / planned_file(ydl, info, work).name
            # A second server of the same app (Claude Desktop starts two), another app or a parallel
            # tool call may fetch this video right now. yt-dlp has no lock of its own: both would
            # write the same .part file and one would fail. After the wait the finished file is
            # there and is not downloaded again. The wait ends with the call's own deadline.
            page_s = time.monotonic() - began
            wait_s = min(VIDEO_LOCK_WAIT_S, max(0.0, budget.deadline - time.monotonic()))
            lock = target_dir / f"{final.name}.lock"
            with file_lock(lock, wait_s, "downloading this video") as lock_fd:
                if not final.is_file():
                    if os.fstat(lock_fd).st_size == 0:  # else it may still prove an earlier merged video
                        _write_proof(lock, lock_fd, _proof(final))
                    # The downloaders read through it; the page was read before.
                    ydl.urlopen = lambda *args, **kwargs: pages.limited(
                        read_as_it_arrives(urlopen(*args, **kwargs), budget.arrived), ydl
                    )
                    check.programs = part_check_programs(ydl)
                    a_part = is_a_part(info)
                    lists_for_a_part(ydl, info)
                    large = large_by is not None and sound is None and has_smaller_version(info)
                    parts = info.get("requested_formats") or [info]
                    if large and sum(p.get("filesize") or p.get("filesize_approx") or 0 for p in parts) > budget.limit:
                        raise _TooMuch("size")  # a long sound can need more than the tenth format_choice() leaves
                    budget.start(large_by if large else None, page_s)
                    extracted = _fresh(info)
                    try:
                        info = ydl.process_ie_result(info, download=True)
                        found = pick_filepath(info)
                    except yt_dlp.utils.DownloadError as exc:
                        failed = classify_download_error(str(exc), failure_chain(exc))
                        result = None
                        if failed in PART_FAILURES and extracted and not check.refused and not budget.stopped:
                            ydl.params["outtmpl"]["default"] = whole_name
                            one_file = format_choice(budget.limit - budget.fetched(), not smaller, one_file=True)

                            def start(chosen: dict[str, Any]) -> None:  # what comes now has a time of its own
                                by = large_by if has_smaller_version(chosen) else None
                                budget.start(by, time.monotonic() - began)
                                pieces.restart()

                            result = fallback(ydl, extracted, check, failed, one_file, start, sound is not None)
                            sound = None
                            known = extracted
                        if result is None:
                            raise
                        info, found, missing = result
                        because = failed
                    gaps = find_gaps(found, check, pieces, because is not None, info.get("duration"))
                    if not gaps and (because is None or (missing is None and found.name == final.name)):
                        try:
                            final, found = keep(found, target_dir, settings, lock, lock_fd), None
                        except DownloadError as exc:
                            if budget.large and exc.kind != "CACHE_FOLDER_ERROR":  # over the limit by its Content-Length
                                raise _TooMuch("size") from exc
                            raise
            if found is not None:  # a substitute with a name of its own, so its proof goes into the lock of that name
                # What is not whole says so in its name, or a later call takes it for the whole video.
                part = {"picture": ".sound", "sound": ".picture"}.get(missing or "", "") + mark(gaps)
                final = target_dir / (f"{final.stem}{part}{found.suffix}" if part else found.name)
                lock = target_dir / f"{final.name}.lock"
                with file_lock(lock, wait_s, "downloading this video") as lock_fd:
                    if not final.is_file():
                        keep(found, target_dir, settings, lock, lock_fd, final.name)
    except (
        *(yt_dlp.utils.DownloadCancelled, yt_dlp.utils.DownloadError, yt_dlp.utils.UnavailableVideoError),
        *(addresses.OwnNetwork, addresses.OwnConnections),
    ) as exc:
        if check.refused:
            raise DownloadError(check.refused, "UNSUPPORTED_MEDIA") from exc
        if budget.large and budget.stopped in ("size", "time"):
            raise _TooMuch(budget.stopped) from exc
        if budget.stopped:
            raise DownloadError(budget_message(budget, settings), "DOWNLOAD_LIMIT_EXCEEDED") from exc
        if pages.is_refusal(exc):
            raise DownloadError(str(exc), "DOWNLOAD_LIMIT_EXCEEDED") from exc
        if isinstance(exc, yt_dlp.utils.DownloadCancelled):
            raise DownloadError(f"The download was cancelled: {exc}") from exc
        if _proxy_unreadable(exc):
            raise DownloadError(PROXY_UNREADABLE, "PROXY_ERROR") from None
        chain = failure_chain(exc)
        kind = classify_download_error(str(exc), chain)
        if kind in ("FFMPEG_ERROR", "UNKNOWN_ERROR") and (refused := addresses.refused_since(began, str(exc))):
            chain, kind = [refused], "LOCAL_ADDRESS"
        if kind == "SSL_CERTIFICATE_ERROR" and not last:
            raise _Untrusted() from exc
        logger = options.get("logger")
        cookies_set = bool(settings.cookies_file or settings.cookies_from_browser)
        explain = partial(
            explain_download_error,
            str(exc),
            cookies_set,
            browser=settings.cookies_from_browser,
            update_note=current_update_note(),
            decryption_failed=decryption_failed,
            chain=chain,
            js_runtime_missing=bool(getattr(logger, "js_runtime_missing", False)),
            tried=tried_trust_stores(tried or [trust]) if kind == "SSL_CERTIFICATE_ERROR" else None,
            listed=listed,
        )
        error = DownloadError(explain(), kind)
        error.advice = explain(hints_only=True)
        error.quote = cut_bug_report_footer(str(exc).removeprefix("ERROR: ").strip())[0]
        cause: BaseException | None = exc
        if kind in CONNECTION_KINDS and proxy_is_set():
            # Such a message names what the proxy setting gave as the host and the port: a company's own network,
            # or the user name and the start of the password when the setting is misspelled.
            answer = re.search(r"tunnel connection failed: (\d{3})\b", str(exc), re.IGNORECASE)
            told = f"{error.advice} The proxy answered HTTP {answer[1]}." if answer else error.advice
            error, cause = DownloadError(told, kind), None
            error.advice = told
        if kind in ("LOCAL_ADDRESS", "UNCHECKED_PROGRAM"):
            error = DownloadError(addresses.explain(chain), kind)
            error.advice = str(error)
        elif kind == "FFMPEG_ERROR" and not a_part and FFMPEG_DOWNLOAD.match(str(exc)):
            kind = "UNSUPPORTED_MEDIA"
            error = DownloadError(UNKNOWN_ENCRYPTION, kind)
            error.advice = UNKNOWN_ENCRYPTION
        if known is not None:
            facts = meta_from_info(known, None, url, position)
            error.meta = replace(facts, missing="both", missing_because=kind, offers=offers(known), trust=trust)
        raise error from cause
    except limits.TooSlow as exc:  # these two are of a program yt-dlp started
        raise DownloadError(time_limit_message(limits.LONGEST_SECONDS), "DOWNLOAD_LIMIT_EXCEEDED") from exc
    except TooMuch as exc:
        raise DownloadError(str(exc), "UNSUPPORTED_MEDIA") from exc
    except LockTimeout as exc:
        raise DownloadError(f"{exc.args[0].capitalize()}. Try again in a minute.", "BUSY") from exc
    except (yt_dlp.utils.YoutubeDLError, ValueError) as exc:  # yt-dlp does not wrap an error in a proxy's address
        if _proxy_unreadable(exc):
            raise DownloadError(PROXY_UNREADABLE, "PROXY_ERROR") from None
        raise
    meta = meta_from_info(info, final, url, position)
    return replace(
        meta,
        missing=missing,
        missing_because=because,
        offers=offers(known or info),
        trust=trust,
        sound_only=sound is not None,
        note=smaller_note(info, smaller, settings) if smaller and missing is None and sound is None else None,
        gaps=tuple(gaps),
    )
