"""Everything yt-dlp does with a site, in a process of its own (see helper.py).

The site decides how much memory and time that takes, so the process has limits for both. Without such a process nothing
is fetched: the server never does it itself.
"""

from __future__ import annotations

import math
import os
import tempfile
import time
import types
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Union, get_args, get_origin, get_type_hints

from . import download as here
from .config import Settings
from .download import DownloadError, VideoMeta, validate_url, web_address
from .extras import Read
from .helper import NEVER_BEGAN, TOO_LARGE, TOO_LATE, Ended, Failed, Helper, keep, no_room, send, serve, take
from .log import log
from .photos import public_address

# Measured: yt-dlp takes 90 MB by itself, and 300 MB for a video of four hours in pieces of 1 second and 40 qualities.
# A piece can be a whole track, and yt-dlp holds it three times while it decrypts it: 490 MB took 1.5 GB. Deno, which
# solves YouTube's challenges for it, takes 290 MB for a player of 3 MB and 450 MB for one of 6 MB.
MOST_BYTES = 1 << 30
MOST_FOR_A_BYTE = 3  # of REEL_LENS_MAX_FILESIZE_MB, on top of that
PAGES_SECONDS = 120.0  # until the site has described the video, for each attempt; a page with 25 MB of JSON takes 8
SECONDS = here.DOWNLOAD_DEADLINE_S + 300.0  # for all of it: after the download comes joining video and audio
TEXT_LIMIT = 100_000  # characters of a title or a caption; report.py shows far fewer
NAME = "reel_lens.loader"
RULES = {rule.__name__: rule for rule in (web_address, public_address)}  # for the addresses site_reader may read


# --- in the server ---


def download(url: str, settings: Settings, sound_only: bool = False, which: int = 1) -> VideoMeta:
    """Like download.download."""
    url = validate_url(url)
    process = _start(settings)
    folder, listed = "", False  # of this attempt
    answer: dict[str, Any] = {}
    end = time.monotonic() + SECONDS
    try:
        for (what, value), _ in process.do("download", PAGES_SECONDS, _plain(settings), url, sound_only, which):
            if what == "folder":
                folder, listed = value, False
                process.until = min(end, time.monotonic() + PAGES_SECONDS)
            elif what == "listed":
                listed, process.until = True, end
            else:
                answer = {what: value}
        folder = ""
    except Failed as exc:
        folder = ""  # the process has removed it
        raise RuntimeError(str(exc)) from None
    except Ended as exc:
        raise _refusal(exc, listed, _most(settings)) from None
    finally:
        # What is missing, and photos, are asked for next.
        told = (answer.get("failed") or {}).get("meta") or answer.get("video") or {}
        if told.get("missing") or told.get("photos"):
            keep(NAME, process)
        else:
            process.close()
        if folder and _is_ours(Path(folder), settings) and Path(folder).name.startswith(here.WORK_PREFIX):
            here.remove_work_folder(Path(folder))
    if failed := answer.get("failed"):
        raise _error(failed)
    video = _made(VideoMeta, answer["video"])
    if video.path is not None:
        if not _is_ours(video.path, settings):
            raise RuntimeError(f"the download gave a file outside the cache: {video.path.name}")
        here.remember(video.path)
    return video


@contextmanager
def site_reader(
    meta: VideoMeta, settings: Settings, due: float = math.inf, allowed: Callable[[str], bool] = web_address
) -> Iterator[Read]:
    """Like download.site_reader, for an answer that should go out at `due` (time.monotonic())."""
    deadline = here.extras_deadline(due)
    process = take(NAME) or _start(settings)

    def read(url: str, headers: dict[str, str], limit: int) -> bytes:
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("no time left for the site's subtitles and pictures")
        try:
            what = (_plain(settings), folder, meta.trust, left, allowed.__name__, url, headers, limit)
            [(status, data)] = process.do("read", left + 1, *what)  # it looks at the clock itself, too
        except Failed as exc:
            if exc.name in ("TimeoutError", "TooSlow"):
                raise TimeoutError(str(exc)) from None
            raise type(exc.name, (Exception,), {})(str(exc)) from None  # the report gives its name
        except Ended as exc:
            if exc.why == TOO_LATE:
                raise TimeoutError("the site is too slow") from None
            raise _refusal(exc, True, _most(settings)) from None
        if status is not None:
            raise NotGiven(status)
        return bytes(data)

    try:
        with tempfile.TemporaryDirectory() as folder:
            yield read
    finally:
        process.close()


class NotGiven(Exception):
    """The site answered with this HTTP status."""

    def __init__(self, status: int):
        super().__init__(f"HTTP {status}")
        self.status = status


def _is_ours(path: Path, settings: Settings) -> bool:
    """Whether a file or folder the process names lies where downloads are kept."""
    try:
        return os.path.samefile(os.path.dirname(os.path.realpath(path)), settings.cache_dir / "videos")
    except OSError:
        return False


def _most(settings: Settings) -> int:
    return MOST_BYTES + MOST_FOR_A_BYTE * settings.max_filesize_mb * 1024 * 1024


def try_out(settings: Settings, seconds: float) -> tuple[int, bool]:
    """Start the process and have it do nothing, for --doctor: the memory it may take, and whether the system says how
    much it takes. Raises DownloadError where no link could be opened."""
    process = _start(settings)
    try:
        for _ in process.do("nothing", seconds, _plain(settings)):
            pass
    except Ended as exc:
        if exc.why == TOO_LATE:
            raise DownloadError(f"{NO_PROCESS} within {seconds:g} seconds.") from None
        if exc.why == TOO_LARGE:  # no site has sent anything yet
            raise DownloadError(f"{NO_PROCESS}: the system ended it, maybe because the memory ran out.") from None
        raise _refusal(exc, False, _most(settings)) from None
    finally:
        process.close()
    return _most(settings), process.measured


NO_PROCESS = "reel-lens could not start the process that downloads videos"


def _start(settings: Settings) -> Helper:
    try:
        return Helper(NAME, most=_most(settings))
    except Ended as exc:
        raise _refusal(exc, False, 0) from None
    except OSError as exc:
        then = "Try again in a minute, or close other programs first" if no_room(exc) else "Restart the app that uses reel-lens"
        raise DownloadError(f"{NO_PROCESS} ({exc}). {then}.") from exc


def _refusal(ended: Ended, listed: bool, most: int) -> DownloadError:
    if ended.why == TOO_LATE and listed:
        return DownloadError(here.time_limit_message(SECONDS), "DOWNLOAD_LIMIT_EXCEEDED")
    if ended.why == TOO_LATE:
        return DownloadError(
            f"The site did not describe the video within {PAGES_SECONDS / 60:g} minutes, so reel-lens stopped. It may be "
            "slow, or its page far larger than a video needs. Try again later, or save the video yourself and use "
            "watch_file.",
            "DOWNLOAD_LIMIT_EXCEEDED",
        )
    if ended.why == TOO_LARGE:
        return DownloadError(
            f"What the site sent for this video takes far more memory than a video needs (over {most / (1 << 30):.1f} GB), "
            "so reel-lens stopped and kept nothing of it. Save the video yourself and use watch_file.",
            "DOWNLOAD_LIMIT_EXCEEDED",
        )
    if ended.why == NEVER_BEGAN:
        return DownloadError(
            f"{NO_PROCESS} ({ended}). Without it nothing is downloaded. Restart the app that uses reel-lens. If that does "
            "not help, a security program on this computer may block it: allow reel-lens there, or save the video yourself "
            "and use watch_file."
        )
    log(f"the process of a download ended: {ended}")
    return DownloadError("The download ended unexpectedly. Try again, or save the video yourself and use watch_file.")


# --- to the other side and back: JSON has no paths, tuples and dataclasses ---


def _plain(settings: Settings) -> dict[str, Any]:
    return {name: _text(value) for name, value in asdict(settings).items()}


def _text(value: Any) -> Any:
    return str(value) if isinstance(value, Path) else value


def _video(meta: VideoMeta) -> dict[str, Any]:
    given = {name: _text(value) for name, value in asdict(meta).items()}
    return {name: value[:TEXT_LIMIT] if isinstance(value, str) else value for name, value in given.items()}


def _made(kind: Any, value: Any) -> Any:
    """`value` as a field of this type holds it."""
    inside = get_args(kind)
    if value is None:
        return None
    if get_origin(kind) in (Union, types.UnionType):
        return _made(next(one for one in inside if one is not type(None)), value)
    if is_dataclass(kind):
        fields = get_type_hints(kind)
        return kind(**{name: _made(fields[name], one) for name, one in value.items()})
    if get_origin(kind) is list:
        return [_made(inside[0], one) for one in value]
    if get_origin(kind) is tuple:
        each = inside[:1] * len(value) if inside[-1] is ... else inside
        return tuple(_made(one_kind, one) for one_kind, one in zip(each, value, strict=True))
    return Path(value) if kind is Path else value


def _failed(exc: DownloadError) -> dict[str, Any]:
    texts = {name: text[:TEXT_LIMIT] for name, text in {"text": str(exc), "advice": exc.advice, "quote": exc.quote}.items()}
    return {**texts, "kind": exc.kind, "meta": exc.meta and _video(exc.meta)}


def _error(failed: dict[str, Any]) -> DownloadError:
    error = DownloadError(failed["text"], failed["kind"])
    error.advice, error.quote, error.meta = failed["advice"], failed["quote"], _made(VideoMeta, failed["meta"])
    return error


# --- in the process ---

_folder: Path | None = None  # of the attempt that is under way
_reader: AbstractContextManager[Read] | None = None  # kept with its cookies and connections for the next address
_read: Read


def _do(job: str, given: dict[str, Any], *arguments: Any) -> Iterator[tuple[Any, bytes]]:
    paths = {name: Path(given[name]) for name in ("cache_dir", "cookies_file") if given[name]}
    settings = Settings(**{**given, **paths})
    if job == "nothing":
        return
    if job == "download":
        yield _download(settings, *arguments), b""
    else:
        yield _read_one(settings, *arguments)


def _download(settings: Settings, url: str, sound_only: bool, which: int) -> tuple[str, dict[str, Any]]:
    """The video or the error. On the way the server hears of each attempt's folder, and when the site has described
    the video."""

    def tell(what: str, value: str) -> None:
        global _folder
        if what == "folder":
            _folder = Path(value)
        send((what, value))

    try:
        return "video", _video(here.download(url, settings, sound_only, which, tell))
    except DownloadError as exc:
        return "failed", _failed(exc)


def _read_one(
    settings: Settings, folder: str, trust: str, seconds: float, rule: str, url: str, headers: dict[str, str], limit: int
) -> tuple[int | None, bytes]:
    global _reader, _read
    if _reader is None:
        _reader = here.site_reader(Path(folder), settings, trust, time.monotonic() + seconds, RULES[rule])
        _read = _reader.__enter__()
    try:
        return None, _read(url, headers, limit)
    except Exception as exc:
        if isinstance(status := getattr(exc, "status", None), int):
            return status, b""
        raise


def _tidy() -> None:
    """Remove what a download has brought so far, when nobody waits for it any more. What another program holds open
    stays until the next cleanup. So does everything on Windows when the server is killed: this process ends with it
    at once, by their job (limits._Job)."""
    with suppress(OSError):
        if _folder:
            here.delete_work_folder(_folder)


def main() -> None:
    serve(_do, expected=(ValueError, TimeoutError), at_the_end=_tidy)


if __name__ == "__main__":
    from reel_lens import loader as this  # not the copy named __main__, whose classes are others

    this.main()
