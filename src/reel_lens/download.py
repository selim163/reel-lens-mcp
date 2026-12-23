"""Download a video with yt-dlp into the local cache."""

from __future__ import annotations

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
import sysconfig
import tempfile
import time
import traceback
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from . import PYTHON, addresses, limits
from .config import Settings
from .frames import CONTAINERS, FORMATS_SHOWN, TooMuch, TooSlow
from .locks import LockTimeout, file_lock
from .log import log
from .programs import on_path
from .reader import read_through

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
# arrives (see read_as_it_arrives) and before every retry; reads that wait for data in between add at most
# SOCKET_TIMEOUT_S, and for HLS twice that (a fragment that failed all its tries is skipped without a
# retry, and the next fragment's first try runs before the next check).
PROGRESS_WINDOW_S = 30.0
PROGRESS_BYTES = 256 * 1024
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
NAME_TEMPLATE = "%(extractor_key)s-%(id)s.%(ext)s"
# These extractors can derive the id from the URL basename (_generic_id or equivalent).
# Different pages, folders and queries can all have the same basename.
BASENAME_EXTRACTORS = frozenset({
    "Generic", "HTML5MediaEmbed", "CamtasiaEmbed", "WordpressPlaylistEmbed",
    "WordpressMiniAudioPlayerEmbed", "Rtmp",
})


class DownloadError(Exception):
    """A video could not be downloaded. The message is meant for the model and the user.

    kind names what went wrong in one word from KINDS, for counting and for the tests; the message says
    it in words.
    """

    def __init__(self, message: str, kind: str = "UNKNOWN_ERROR"):
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class VideoMeta:
    path: Path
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


def validate_url(url: str) -> str:
    url = (url or "").strip()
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


def _known_folders(name: str, platform: str = sys.platform) -> list[Path]:
    """Where the usual installers put a JavaScript runtime, for apps that start reel-lens with a short PATH.

    A Mac app started from the Dock gets launchd's PATH (/usr/bin:/bin:/usr/sbin:/sbin), so Homebrew's
    and the official installers' folders are missing, and a program installed after the AI app started
    is not on the PATH it was given.
    """
    try:
        home: Path | None = Path.home()
    except (RuntimeError, KeyError, OSError):  # no home folder to be found on this computer
        home = None
    folders = []
    if home is not None and name == "deno":
        folders.append(home / ".deno" / "bin")  # Deno's install script
    if platform == "win32":
        for variable in ("ProgramFiles", "ProgramW6432"):
            base = os.environ.get(variable)
            if base and name == "node":
                folders.append(Path(base) / "nodejs")  # the official installer
        local = os.environ.get("LOCALAPPDATA")
        if local:
            folders.append(Path(local) / "Microsoft" / "WinGet" / "Links")
        if home is not None:
            folders.append(home / "scoop" / "shims")
        # Not Chocolatey's folder under ProgramData: without Chocolatey every account can create it and put a
        # node.exe there. Chocolatey puts that folder on the system PATH anyway.
    else:
        folders += [Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
        if home is not None:
            folders.append(home / ".local" / "bin")
    if home is not None and name == "node":
        folders.append(home / ".volta" / "bin")
        versions = home / ".nvm" / "versions" / "node"  # nvm: the newest version installed
        try:
            installed = sorted(
                (p for p in versions.iterdir() if re.fullmatch(r"v\d+\.\d+\.\d+", p.name)),
                key=lambda p: tuple(int(n) for n in p.name[1:].split(".")),
            )
        except OSError:
            installed = []
        folders += [p / "bin" for p in reversed(installed)]
    return folders


def _path_folders() -> list[Path]:
    """The folders on PATH that name themselves: an empty or relative entry means the working folder.

    Not shutil.which: on Windows it looks in the working folder first, and an AI app often starts
    reel-lens in a project folder, where anyone who wrote the project could have put a node.exe.
    """
    folders = []
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        folder = Path(entry.strip().strip('"'))
        if entry.strip() and folder.is_absolute():
            folders.append(folder)
    return folders


def find_program(name: str) -> str | None:
    """The path of a program: on PATH, next to this Python (as a package installs it), or in a usual folder.

    Only a file that can be run, under its own name (name.exe on Windows, not a .cmd or .bat that cmd.exe
    would read), and never from the working folder unless PATH names it.
    """
    scripts = Path(sysconfig.get_path("scripts"))
    suffix = ".exe" if sys.platform == "win32" else ""
    for folder in [*_path_folders(), scripts, *_known_folders(name)]:
        candidate = folder / f"{name}{suffix}"
        try:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
        except OSError:
            continue
    return None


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
    solved because no JavaScript runtime was found or the solving failed.
    """

    decryption_failed = False
    js_runtime_missing = False
    challenge_failed = False

    def debug(self, msg: str) -> None:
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
        log(msg, "yt-dlp")

    def error(self, msg: str) -> None:
        log(msg, "yt-dlp")


class Budget:
    """The bytes and the time one download() call may use, enforced through yt-dlp's hooks.

    yt-dlp calls progress() whenever it wrote data (direct files and every fragment of HLS, DASH and
    the like, after decompression) and once at the end of an ffmpeg download, and retry_pause() before
    every retry. Both raise DownloadCancelled once the call is over its limit, past its deadline, or
    brought less than window_bytes in the last window_s since start(). The bytes are summed over every
    file of the call (video and audio), and bytes fetched again (a retry from the start, a fragment
    downloaded twice) count again.
    """

    def __init__(self, limit_bytes: int, deadline: float, window_s: float, window_bytes: int):
        self.limit = limit_bytes
        self.deadline = deadline  # a time.monotonic() value
        self.window_s = window_s
        self.window_bytes = window_bytes
        self.files: dict[str, int] = {}
        self.again = 0
        self.window: tuple[float, int] | None = None  # when the current window began, and the bytes then
        self.stopped: str | None = None  # "size", "time" or "slow" once it stopped the download

    def fetched(self) -> int:
        return self.again + sum(self.files.values())

    def start(self) -> None:
        """The download begins (the page was read before): the first window starts now."""
        self.window = (time.monotonic(), self.fetched())

    def progress(self, status: dict[str, Any]) -> None:
        got = status.get("downloaded_bytes")  # missing only for a file already there, never in a new folder
        if got is not None:
            name = str(status.get("filename") or status.get("tmpfilename"))
            before = self.files.get(name, 0)
            self.again += max(0, before - got)
            self.files[name] = got
        self._check()

    def retry_pause(self, n: int = 0) -> float:
        self._check()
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

    def _stop(self, why: str) -> None:
        import yt_dlp.utils

        self.stopped = why
        raise yt_dlp.utils.DownloadCancelled(f"reel-lens stopped the download ({why})")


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

    def progress(self, status: dict[str, Any]) -> None:
        filename = status.get("filename")
        if status.get("status") != "finished" or not filename:
            return
        problem = too_large(Path(filename)) or check_part(self.programs, Path(filename))
        if problem:
            import yt_dlp.utils

            self.refused = problem
            raise yt_dlp.utils.DownloadCancelled(problem)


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
        except TooSlow:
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


def read_as_it_arrives(response: Any) -> Any:
    """Make response.read(n) return what one receive brings instead of waiting for n bytes.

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
            return read(amt, *args, **kwargs)
        return read1(amt, **kwargs)

    fp.read = read_some
    return response


def output_template(folder: Path, name: str = NAME_TEMPLATE) -> str:
    """yt-dlp's output template for a file in folder.

    yt-dlp reads the whole template, folder included: a % starts a field (a cache folder named
    100%(id)s sent the file to 100clip/videos, outside the cleanup), so % is written as %%.
    It also expands environment variables ($HOME) in it; planned_file() catches that.
    """
    return os.path.join(str(folder).replace("%", "%%"), name)


def build_options(
    settings: Settings, target_dir: Path, budget: Budget | None = None, trust: str = "certifi"
) -> dict[str, Any]:
    """yt-dlp's options for one download; trust is one of trust_stores()."""
    limit = settings.max_filesize_mb * 1024 * 1024
    opts: dict[str, Any] = {
        "outtmpl": output_template(target_dir),
        "format": "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b",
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
        # read that gets no data for SOCKET_TIMEOUT_S fails (-rw_timeout, in microseconds). It opens HTTP and
        # HTTPS only (httpproxy, tcp and tls belong to them), through the proxy it gets from addresses.py, and reads no
        # lists (HLS, DASH) but those of lists_for_a_part.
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


def first_entry(info: dict[str, Any]) -> dict[str, Any]:
    """Posts with several videos come back as a playlist; use the first video."""
    if info.get("_type") in ("playlist", "multi_video"):
        for entry in info.get("entries") or []:
            if entry:
                return entry
        raise DownloadError("The link contains no downloadable video.", "VIDEO_UNAVAILABLE")
    return info


def pick_filepath(info: dict[str, Any]) -> Path | None:
    for item in info.get("requested_downloads") or []:
        candidate = item.get("filepath") or item.get("_filename")
        if candidate:
            return Path(candidate)
    candidate = info.get("filepath") or info.get("_filename")
    return Path(candidate) if candidate else None


FOLDER_HINT = (
    "Check that reel-lens's download folder can be created and written to and that the disk has space, "
    "or set REEL_LENS_CACHE to another folder in the MCP server's settings. Alternatively save the "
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
    if "ffmpeg" in lower:
        return "FFMPEG_ERROR"
    if "unable to extract" in lower or unexpected:
        return "EXTRACTOR_ERROR"
    return "UNKNOWN_ERROR"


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
) -> str:
    """The message of yt-dlp's error with hints that fit what went wrong.

    browser: the REEL_LENS_COOKIES_FROM_BROWSER setting; windows: None means this computer;
    update_note: the sentence to add when the error may mean yt-dlp is out of date; chain: the exceptions
    behind the error (failure_chain); js_runtime_missing: yt-dlp found no JavaScript runtime for YouTube;
    tried: a sentence on what reel-lens already tried, which goes before the advice.
    """
    text = message.removeprefix("ERROR: ").strip()
    text, unexpected = cut_bug_report_footer(text)
    kind = classify_download_error(message, chain)
    lower = text.lower()
    if windows is None:
        windows = sys.platform == "win32"
    hints = [tried] if tried else []
    if kind in NETWORK_HINTS:
        hints.append(NETWORK_HINTS[kind])
    rate_limited = bool(
        re.search(r"\b(?:http(?: error)?[ :]+429\b|429 too many|too many requests|rate[- ]limit)", lower)
    )
    if rate_limited:
        hints.append("The site may be limiting requests. Wait before trying again.")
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
    return _with_hints(text, hints)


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


def meta_from_info(info: dict[str, Any], path: Path, source: str) -> VideoMeta:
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
    )


# <extractor>-<id>.<ext>.lock or <extractor>.<digest>.<ext>.lock, as _download_into names them.
OWN_LOCK = re.compile(r"\w+[-.].+\.\w+\.lock", re.ASCII)
# A proof says that reel-lens made a file or folder: JSON, in a video's lock file and in this file of a work folder.
WORK_PROOF = ".reel-lens"
PROOF_LIMIT = 256 * 1024  # bytes: a path has at most 32767 characters, and JSON needs at most 6 bytes for one


def _video_name(path: Path) -> str:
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


def _read_proof(path: Path, place: str) -> dict[str, Any]:
    """The proof in path if it is one for something in this place, else {}: a copy elsewhere proves nothing."""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > PROOF_LIMIT:
        return {}
    facts = _parse_proof(path.read_bytes())
    return facts if facts.get("folder") == place and isinstance(facts.get("name"), str) else {}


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


def _as_left(video: Path, facts: dict[str, Any]) -> bool:
    """Whether video is still the file its proof was written for: not a link, the same size and the same time."""
    try:
        info = video.lstat()
    except OSError:
        return False
    written = facts.get("mtime_ns")
    return (
        stat.S_ISREG(info.st_mode)
        and facts.get("size") == info.st_size
        and isinstance(written, int)
        and abs(written - info.st_mtime_ns) <= 2_000_000_000  # FAT drives keep times to 2 s
    )


def own_files(settings: Settings) -> tuple[list[Path], list[Path], list[Path]]:
    """What reel-lens provably put into the cache's videos folder: downloads with work folders, and lock files.

    REEL_LENS_CACHE, or a link in place of the default cache folder, can lead to a folder of the user's (their
    profile or a drive on Windows, where Videos and videos are the same folder), and nothing of theirs may be
    deleted. Names prove nothing: other programs also leave empty lock files next to a video. So only what a
    proof names counts, at the place the proof was written for and as it was left. When in doubt it stays, and
    so does every download of a version before 0.5.2, because those wrote no proof. The third list is what looks
    like reel-lens's without a proof: work folders, and files with an empty lock file.
    """
    folder = settings.cache_dir / "videos"
    if not folder.is_dir():
        return [], [], []
    place = _place(folder)
    downloads: list[Path] = []
    locks: list[Path] = []
    unproven: list[Path] = []
    for item in sorted(folder.iterdir()):
        try:
            if item.name.startswith(WORK_PREFIX) and stat.S_ISDIR(item.lstat().st_mode):
                proof = item / WORK_PROOF
                ours = proof.is_file() and _read_proof(proof, place).get("name") == item.name
                (downloads if ours else unproven).append(item)
            elif OWN_LOCK.fullmatch(item.name):
                facts = _read_proof(item, place)
                video = folder / facts.get("name", "")
                if facts and video.name == facts["name"] and _video_name(video) == _video_name(item):
                    locks.append(item)
                    if _as_left(video, facts) and video not in downloads:  # two lock files can name one video
                        downloads.append(video)
                elif item.stat().st_size == 0 and item.with_suffix("").is_file():
                    unproven.append(item.with_suffix(""))
        except OSError as exc:
            log(f"left {item.name} alone: {exc}")
    return downloads, locks, unproven


_told: set[Path] = set()  # what this server already said it leaves alone


def cleanup_videos(settings: Settings, now: float | None = None) -> int:
    """Delete downloaded videos older than keep_hours (0 keeps everything). Returns the number removed.

    reel-lens is for looking at a video, not for collecting them, so downloads do not pile up.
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
            # A folder is that of a download whose server was killed: a running one is at most minutes old.
            shutil.rmtree(item) if item.is_dir() else item.unlink()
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
            f"left {len(new)} in {new[0].parent} alone, because nothing proves that reel-lens made them (versions "
            f"before 0.5.2 left no proof); delete them yourself if you don't need them: {names}"
        )
    kept = {_video_name(item) for item in downloads if not remove_if_old(item)}
    for lock in locks:
        if _video_name(lock) not in kept:  # it marks the video as ours for the next cleanup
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
        target_dir.mkdir(parents=True, exist_ok=True)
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
    """ydl.urlopen, which all of yt-dlp's requests go through, for addresses the rule in addresses.py lets through."""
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
        answer = open_url(request, *args, **kwargs)
        if url[:4].lower() == "http" and addresses.events() == events:
            addresses.unseen()
        return answer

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


def budget_message(budget: Budget, settings: Settings) -> str:
    if budget.stopped == "size":
        return size_limit_message(settings.max_filesize_mb)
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


def keep(path: Path | None, target_dir: Path, settings: Settings, lock: Path, lock_fd: int) -> Path:
    """Move the finished download into the cache and return its new path, unless it is missing or over the limit.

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
    final = target_dir / path.name
    _write_proof(lock, lock_fd, _proof(final, path.stat()))  # before the move, which keeps size and time
    try:
        os.replace(path, final)  # the same folder tree, so the file appears whole or not at all
    except OSError as exc:
        raise DownloadError(folder_message(target_dir, exc), "CACHE_FOLDER_ERROR") from exc
    return final


def _drop_frames(failure: BaseException) -> None:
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
    """
    if failure is not None:
        _drop_frames(failure)
        gc.collect()
    shutil.rmtree(folder, ignore_errors=True)
    if folder.exists():
        log(f"could not remove {folder.name} yet; the cache cleanup removes it later")


class _Untrusted(Exception):
    """A site's certificate failed the check against one certificate list; the next list may trust it."""


TRUST_NAMES = {"certifi": "yt-dlp's certificate list (certifi)", "system": "this computer's trusted certificates"}


def tried_trust_stores(stores: list[str]) -> str:
    """What reel-lens tried before it gave up on a certificate, for the message."""
    names = [TRUST_NAMES[store] for store in stores]
    if "system" in stores and any(os.environ.get(name, "").strip() for name in CERT_SETTINGS):
        names[stores.index("system")] += " with SSL_CERT_FILE or SSL_CERT_DIR"
    return f"reel-lens checked the certificate against {' and against '.join(names)}."


def download(url: str, settings: Settings) -> VideoMeta:
    url = validate_url(url)
    yt_dlp = import_yt_dlp()

    target_dir = prepare_download_folder(settings)
    budget = Budget(
        settings.max_filesize_mb * 1024 * 1024,
        time.monotonic() + DOWNLOAD_DEADLINE_S,
        PROGRESS_WINDOW_S,
        PROGRESS_BYTES,
    )
    # A certificate error is tried once more with the other certificate list (trust_stores), never with
    # the same one and never without the check. Every other error ends the call: the same request again
    # would fail the same way, and yt-dlp already retried what a retry can fix (RETRIES).
    stores = trust_stores()
    for number, trust in enumerate(stores, start=1):
        # Every attempt downloads into a folder of its own and moves only the finished file into the cache, so
        # nothing of a stopped or failed download stays behind: partial files, fragments, .ytdl files, or the
        # video when its audio failed.
        try:
            work = new_work_folder(target_dir)
        except OSError as exc:
            raise DownloadError(folder_message(target_dir, exc), "CACHE_FOLDER_ERROR") from exc
        try:
            tried, last = stores[:number], number == len(stores)
            meta = _download_into(work, target_dir, url, settings, budget, yt_dlp, trust, tried, last)
        except _Untrusted as exc:
            remove_work_folder(work, exc)
            log(f"the site's certificate is not trusted by {TRUST_NAMES[trust]}; trying {TRUST_NAMES[stores[number]]}")
            continue
        except BaseException as exc:
            remove_work_folder(work, exc)
            raise
        remove_work_folder(work)
        return meta
    raise AssertionError("unreachable: the last attempt raises or returns")  # pragma: no cover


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
) -> VideoMeta:
    began = time.monotonic()
    check = PartCheck([])
    decryption_failed = False
    a_part = False  # whether ffmpeg fetches because only a part is wanted, not because of a stream's encryption
    options: dict[str, Any] = {}
    try:
        options = build_options(settings, work, budget, trust)
        tell_where_ffmpeg_is(options.get("ffmpeg_location"))
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.add_progress_hook(check.progress)
            ydl.urlopen = open_checked(ydl)
            try:
                # yt-dlp reads the cookies the first time it needs them, which is the first request.
                # An error here is a cookie that could not be loaded, not the site asking for a login.
                ydl.cookiejar
                # Only the browser read can tell us this. Ignore later messages from extractors.
                decryption_failed = options["logger"].decryption_failed
            except yt_dlp.utils.DownloadError as exc:
                explained = explain_cookie_load_error(str(exc), settings.cookies_from_browser)
                raise DownloadError(explained, "COOKIES_ERROR") from exc
            info = first_entry(ydl.extract_info(url, download=False))
            refuse_live(info)
            duration = info.get("duration")
            if duration and duration > settings.max_duration_s:
                too_long = duration_limit_message(duration, settings.max_duration_s)
                raise DownloadError(too_long, "DURATION_LIMIT_EXCEEDED")
            extractor = info.get("extractor_key")
            if extractor in BASENAME_EXTRACTORS:
                # A change in the selected page URL gives a new key. Replacing a video element
                # on the same page with the same id can still reuse the file until cleanup.
                key = json.dumps([url, info.get("webpage_url") or url, info.get("id")])
                digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
                ydl.params["outtmpl"]["default"] = output_template(work, f"{extractor}.{digest}.%(ext)s")
            final = target_dir / planned_file(ydl, info, work).name
            # A second server of the same app (Claude Desktop starts two), another app or a parallel
            # tool call may fetch this video right now. yt-dlp has no lock of its own: both would
            # write the same .part file and one would fail. After the wait the finished file is
            # there and is not downloaded again. The wait ends with the call's own deadline.
            wait_s = min(VIDEO_LOCK_WAIT_S, max(0.0, budget.deadline - time.monotonic()))
            lock = target_dir / f"{final.name}.lock"
            with file_lock(lock, wait_s, "downloading this video") as lock_fd:
                if not final.is_file():
                    if os.fstat(lock_fd).st_size == 0:  # else it may still prove an earlier merged video
                        _write_proof(lock, lock_fd, _proof(final))
                    urlopen = ydl.urlopen  # the downloaders read through it; the page was read before
                    ydl.urlopen = lambda *args, **kwargs: read_as_it_arrives(urlopen(*args, **kwargs))
                    check.programs = part_check_programs(ydl)
                    a_part = is_a_part(info)
                    lists_for_a_part(ydl, info)
                    budget.start()
                    info = ydl.process_ie_result(info, download=True)
                    final = keep(pick_filepath(info), target_dir, settings, lock, lock_fd)
    except (
        *(yt_dlp.utils.DownloadCancelled, yt_dlp.utils.DownloadError, yt_dlp.utils.UnavailableVideoError),
        *(addresses.OwnNetwork, addresses.OwnConnections),
    ) as exc:
        if check.refused:
            raise DownloadError(check.refused, "UNSUPPORTED_MEDIA") from exc
        if budget.stopped:
            raise DownloadError(budget_message(budget, settings), "DOWNLOAD_LIMIT_EXCEEDED") from exc
        if isinstance(exc, yt_dlp.utils.DownloadCancelled):
            raise DownloadError(f"The download was cancelled: {exc}") from exc
        chain = failure_chain(exc)
        kind = classify_download_error(str(exc), chain)
        if kind in ("FFMPEG_ERROR", "UNKNOWN_ERROR") and (refused := addresses.refused_since(began, str(exc))):
            chain, kind = [refused], "LOCAL_ADDRESS"
        if kind == "SSL_CERTIFICATE_ERROR" and not last:
            raise _Untrusted() from exc
        if kind in ("LOCAL_ADDRESS", "UNCHECKED_PROGRAM"):
            raise DownloadError(addresses.explain(chain), kind) from exc
        if kind == "FFMPEG_ERROR" and not a_part and FFMPEG_DOWNLOAD.match(str(exc)):
            raise DownloadError(UNKNOWN_ENCRYPTION, "UNSUPPORTED_MEDIA") from exc
        logger = options.get("logger")
        cookies_set = bool(settings.cookies_file or settings.cookies_from_browser)
        explained = explain_download_error(
            str(exc),
            cookies_set,
            browser=settings.cookies_from_browser,
            update_note=current_update_note(),
            decryption_failed=decryption_failed,
            chain=chain,
            js_runtime_missing=bool(getattr(logger, "js_runtime_missing", False)),
            tried=tried_trust_stores(tried or [trust]) if kind == "SSL_CERTIFICATE_ERROR" else None,
        )
        raise DownloadError(explained, kind) from exc
    except TooSlow as exc:  # these two are of a program yt-dlp started
        raise DownloadError(time_limit_message(limits.LONGEST_SECONDS), "DOWNLOAD_LIMIT_EXCEEDED") from exc
    except TooMuch as exc:
        raise DownloadError(str(exc), "UNSUPPORTED_MEDIA") from exc
    except LockTimeout as exc:
        raise DownloadError(f"{exc.args[0].capitalize()}. Try again in a minute.", "BUSY") from exc
    return meta_from_info(info, final, url)
