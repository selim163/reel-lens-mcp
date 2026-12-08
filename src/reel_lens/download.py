"""Download a video with yt-dlp into the local cache."""

from __future__ import annotations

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
        raise DownloadError(
            "Only http(s) links are supported, for example https://www.instagram.com/reel/<id>/"
        )
    # urlparse silently removes embedded tabs and line breaks, even inside the host.
    if (
        not parsed.hostname
        or port == 0
        or any(c.isspace() for c in parsed.netloc)
        or any(c in url for c in "\r\n\t")
    ):
        raise DownloadError(hint)
    return url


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
        opts["cookiefile"] = str(settings.cookies_file)
    return opts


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


def explain_download_error(message: str) -> str:
    text = message.removeprefix("ERROR: ").strip()
    lower = text.lower()
    hints = []
    if re.search(r"\b(?:http(?: error)?[ :]+429\b|429 too many|too many requests|rate[- ]limit)", lower):
        hints.append("The site may be limiting requests. Wait before trying again.")
    if any(word in lower for word in ("login", "log in", "cookies", "private")):
        hints.append(
            "If the site requires a login, set REEL_LENS_COOKIES_FROM_BROWSER=firefox "
            "(you must be logged in there) or REEL_LENS_COOKIES_FILE to a cookies.txt export. "
            "Alternatively save the video yourself and use watch_file."
        )
    if "unsupported url" in lower:
        hints.append("yt-dlp does not know this site. Save the video yourself and use watch_file.")
    if "ffmpeg" in lower:
        hints.append("ffmpeg is missing or broken. Install it (winget install ffmpeg) or reinstall reel-lens.")
    if any(phrase in lower for phrase in WRITE_FAILURES):
        hints.append(FOLDER_HINT)
    return " ".join([text, *hints])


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
            duration = info.get("duration")
            if duration and duration > settings.max_duration_s:
                raise DownloadError(
                    f"The video is {duration / 60:.0f} minutes long; the limit is "
                    f"{settings.max_duration_s // 60} minutes (REEL_LENS_MAX_MINUTES)."
                )
            # A second server of the same app (Claude Desktop starts two), another app or a parallel
            # tool call may fetch this video right now. yt-dlp has no lock of its own: both would
            # write the same .part file and one would fail. After the wait, yt-dlp finds the
            # finished file and does not download it again.
            name = Path(ydl.prepare_filename(info)).name
            with file_lock(target_dir / f"{name}.lock", VIDEO_LOCK_WAIT_S, "downloading this video"):
                info = ydl.process_ie_result(info, download=True)
    except yt_dlp.utils.DownloadError as exc:
        raise DownloadError(explain_download_error(str(exc))) from exc
    except LockTimeout as exc:
        raise DownloadError(f"{exc.args[0].capitalize()}. Try again in a minute.") from exc

    path = pick_filepath(info)
    if path is None or not path.is_file():
        raise DownloadError(
            "yt-dlp finished but no video file was written. The file may exceed "
            f"{settings.max_filesize_mb} MB (REEL_LENS_MAX_FILESIZE_MB)."
        )
    return meta_from_info(info, path, url)
