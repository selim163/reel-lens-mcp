"""Download a video with yt-dlp into the local cache."""

from __future__ import annotations

import io
import math
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import Settings
from .locks import LockTimeout, file_lock
from .log import log

# How long a call waits while another reel-lens call downloads the same video (see download()).
VIDEO_LOCK_WAIT_S = 15 * 60


class DownloadError(Exception):
    """A video could not be downloaded. The message is meant for the model and the user."""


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
        raise DownloadError(hint) from exc
    if parsed.scheme not in ("http", "https"):
        raise DownloadError(not_a_link_message(url))
    # urlparse silently removes embedded tabs and line breaks, even inside the host.
    if (
        not parsed.hostname
        or port == 0
        or any(c.isspace() for c in parsed.netloc)
        or any(c in url for c in "\r\n\t")
    ):
        raise DownloadError(hint)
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
    system = shutil.which("ffmpeg")
    if system:
        return system
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


class _StderrLogger:
    """stdout carries the MCP protocol, so yt-dlp may only talk on stderr."""

    def debug(self, msg: str) -> None:
        pass

    def info(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        log(msg, "yt-dlp")

    def error(self, msg: str) -> None:
        log(msg, "yt-dlp")


def build_options(settings: Settings, target_dir: Path) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "outtmpl": str(target_dir / "%(extractor_key)s-%(id)s.%(ext)s"),
        "format": "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "playlist_items": "1",
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": _StderrLogger(),
        "restrictfilenames": True,
        "windowsfilenames": True,
        "updatetime": False,
        "max_filesize": settings.max_filesize_mb * 1024 * 1024,
    }
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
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


def read_cookie_file(path: Path) -> io.StringIO:
    """The user's cookies.txt as a copy in memory, which is all yt-dlp ever gets.

    Given the path, yt-dlp writes its cookie jar back to that file after every download: it replaces
    the user's file with its own version, creates the file when the path is wrong (so a typo goes
    unnoticed), and with REEL_LENS_COOKIES_FROM_BROWSER also set it writes every cookie of the
    browser profile, for all sites, in plain text into it. Given a text stream, yt-dlp reads from it
    and writes back into it, so nothing reaches the disk.
    """
    where = f"The cookies file {path} (REEL_LENS_COOKIES_FILE)"
    fix = "Export the cookies again in Netscape cookies.txt format, or fix or remove the setting."
    try:
        # yt-dlp opens cookie files as UTF-8 text too.
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise DownloadError(f"{where} does not exist. Check the path in the MCP server's settings.") from exc
    except UnicodeDecodeError as exc:
        raise DownloadError(f"{where} is not a text file. {fix}") from exc
    except OSError as exc:
        raise DownloadError(f"{where} cannot be read: {exc.strerror or exc}. {fix}") from exc
    text = text.removeprefix("\ufeff")  # some Windows editors save UTF-8 with a byte order mark
    if not NETSCAPE_HEADER.match(text):
        kind = "a JSON file" if text.lstrip()[:1] in ("[", "{") else "not in Netscape cookies.txt format"
        raise DownloadError(f"{where} is {kind}: its first line must be # Netscape HTTP Cookie File. {fix}")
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
        raise DownloadError("The link contains no downloadable video.")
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
WRITE_FAILURES = ("unable to open for writing", "unable to write data", "unable to create directory")


def explain_download_error(message: str, cookies_set: bool = False) -> str:
    text = message.removeprefix("ERROR: ").strip()
    lower = text.lower()
    hints = []
    if re.search(r"\b(?:http(?: error)?[ :]+429\b|429 too many|too many requests|rate[- ]limit)", lower):
        hints.append("The site may be limiting requests. Wait before trying again.")
    if any(word in lower for word in ("login", "log in", "cookies", "private")):
        if cookies_set:
            hints.append(
                "reel-lens already sends cookies (REEL_LENS_COOKIES_FROM_BROWSER or REEL_LENS_COOKIES_FILE). "
                "If the site requires a login, log in there again in that browser or export a fresh "
                "cookies.txt. Alternatively save the video yourself and use watch_file."
            )
        else:
            hints.append(
                "If the site requires a login, set REEL_LENS_COOKIES_FROM_BROWSER=firefox "
                "(you must be logged in there) or REEL_LENS_COOKIES_FILE to a cookies.txt export. "
                "Alternatively save the video yourself and use watch_file."
            )
    if "unsupported url" in lower:
        hints.append("yt-dlp does not know this site. Save the video yourself and use watch_file.")
    if "ffmpeg" in lower:
        hints.append(
            "ffmpeg is missing or broken. reel-lens brings its own copy through imageio-ffmpeg, so "
            "reinstall reel-lens first; otherwise install ffmpeg (winget install ffmpeg, brew install ffmpeg "
            "or your Linux package manager)."
        )
    if any(phrase in lower for phrase in WRITE_FAILURES):
        hints.append(FOLDER_HINT)
    return " ".join([text, *hints])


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
        raise DownloadError(LIVE_MESSAGES[status])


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


def cleanup_videos(settings: Settings, now: float | None = None) -> int:
    """Delete downloaded videos older than keep_hours (0 keeps everything). Returns the number removed.

    reel-lens is for looking at a video, not for collecting them, so downloads do not pile up.
    """
    if settings.keep_hours <= 0:
        return 0
    folder = settings.cache_dir / "videos"
    if not folder.is_dir():
        return 0
    cutoff = (time.time() if now is None else now) - settings.keep_hours * 3600
    removed = 0
    for item in folder.iterdir():
        try:
            if item.is_file() and item.stat().st_mtime < cutoff:
                item.unlink()
                removed += 1
        except OSError as exc:
            log(f"could not remove {item.name}: {exc}")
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
        raise DownloadError(f"Cannot use the download folder {target_dir}: {exc}. {FOLDER_HINT}") from exc
    return target_dir


def import_yt_dlp() -> Any:
    """Import yt-dlp with its plugin system switched off.

    yt-dlp loads "plugins" (Python code) from its config folders and from every folder on
    sys.path. They would run inside this server and can change what a site returns, so reel-lens
    always uses yt-dlp as shipped. yt-dlp reads the variable when the first YoutubeDL starts.
    """
    os.environ["YTDLP_NO_PLUGINS"] = "1"
    import yt_dlp

    return yt_dlp


def download(url: str, settings: Settings) -> VideoMeta:
    url = validate_url(url)
    yt_dlp = import_yt_dlp()

    target_dir = prepare_download_folder(settings)
    try:
        with yt_dlp.YoutubeDL(build_options(settings, target_dir)) as ydl:
            info = first_entry(ydl.extract_info(url, download=False))
            refuse_live(info)
            duration = info.get("duration")
            if duration and duration > settings.max_duration_s:
                raise DownloadError(duration_limit_message(duration, settings.max_duration_s))
            # A second server of the same app (Claude Desktop starts two), another app or a parallel
            # tool call may fetch this video right now. yt-dlp has no lock of its own: both would
            # write the same .part file and one would fail. After the wait, yt-dlp finds the
            # finished file and does not download it again.
            name = Path(ydl.prepare_filename(info)).name
            with file_lock(target_dir / f"{name}.lock", VIDEO_LOCK_WAIT_S, "downloading this video"):
                info = ydl.process_ie_result(info, download=True)
    except yt_dlp.utils.DownloadError as exc:
        cookies_set = bool(settings.cookies_file or settings.cookies_from_browser)
        raise DownloadError(explain_download_error(str(exc), cookies_set)) from exc
    except LockTimeout as exc:
        raise DownloadError(f"{exc.args[0].capitalize()}. Try again in a minute.") from exc

    path = pick_filepath(info)
    if path is None or not path.is_file():
        raise DownloadError(
            "yt-dlp finished but no video file was written. The file may exceed "
            f"{settings.max_filesize_mb} MB (REEL_LENS_MAX_FILESIZE_MB)."
        )
    return meta_from_info(info, path, url)
