"""`reel-lens-mcp --clear-cache`: delete what reel-lens keeps of the videos, for a person at a terminal.

That is the downloaded videos and the transcripts, which hold what was said in them, also in a person's own
recordings. The models stay: they hold nothing of the videos and are a large download.
REEL_LENS_CACHE can name a folder that was in use before, so only what reel-lens provably wrote is deleted
(download.own_files, _transcripts, _locks). Whatever else lies in its folders stays and is named, for the person
to decide. Everything goes to stderr, like the server's own messages.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import sys
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

from . import parts
from .config import Settings
from .download import as_left, delete_work_folder, hide_home, own_files, video_name
from .locks import LockTimeout, file_lock
from .log import log
from .models import SOUND_MODEL, model_dir
from .transcribe import SAVING_PREFIX

# transcribe.cache_path; without "timeline2-" up to 0.4.0.
TRANSCRIPT_NAME = re.compile(r"(?:timeline\d+-)?[0-9a-f]{16}-.+\.json")
# What every version wrote into one. Other programs save words with times too, but not with these four.
TRANSCRIPT_KEYS = {"language", "language_probability", "model", "segments"}
# The folder a transcript is written in, as tempfile names it; a killed server leaves it behind. Up to 0.5.2
# the name did not say whose it was.
SAVING_NAME = re.compile(rf"(?P<ours>{re.escape(SAVING_PREFIX)})?(?(ours)|tmp)[a-z0-9_]{{8}}")
# A download works in a folder of its own and stops after 10 minutes (download.DOWNLOAD_DEADLINE_S), a merge
# included not much later. An older folder is one a killed server left behind.
RUNNING_S = 3600
FOLDERS = ("videos", "transcripts", "locks")
NAMES_SHOWN = 10  # per folder, of what stays


@dataclass
class Cleared:
    videos: int = 0
    transcripts: int = 0
    size: int = 0
    running: int = 0  # downloads that may still be going on
    kept: int = 0  # files the system would not delete, on Windows because an app has them open
    unproven: list[Path] = field(default_factory=list)  # what may be the user's own


def _entries(folder: Path) -> list[Path]:
    try:
        return sorted(folder.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return []


def _is(kind: Callable[[int], bool], item: Path, empty: bool = False) -> bool:
    """Whether item itself is a file (stat.S_ISREG) or folder (stat.S_ISDIR); a link is neither."""
    try:
        info = item.lstat()
    except OSError:
        return False
    return kind(info.st_mode) and not (empty and info.st_size)


def _is_transcript(file: Path) -> bool:
    try:
        words = json.loads(file.read_bytes()) if _is(stat.S_ISREG, file) else None
    except (OSError, ValueError, RecursionError):
        return False
    return isinstance(words, dict) and TRANSCRIPT_KEYS <= words.keys()


def _transcripts(folder: Path) -> list[Path]:
    """Files with the name and the content of a transcript, and the folders one is written in."""
    found = []
    for item in _entries(folder):
        if TRANSCRIPT_NAME.fullmatch(item.name):
            ours = _is_transcript(item)
        elif (saving := SAVING_NAME.fullmatch(item.name)) and _is(stat.S_ISDIR, item):
            inside = [inner.name for inner in _entries(item)]
            # A server killed in the middle leaves half a transcript, so there the name has to do.
            ours = inside == ["transcript.json"] and bool(saving["ours"] or _is_transcript(item / inside[0]))
        else:
            ours = False
        if ours:
            found.append(item)
    return found


def _locks(folder: Path) -> list[Path]:
    """The lock files of transcripts (transcribe.transcribe): empty, with the transcript's name."""
    return [
        item
        for item in _entries(folder)
        if item.name.endswith(".lock")
        and TRANSCRIPT_NAME.fullmatch(item.name.removesuffix(".lock"))
        and _is(stat.S_ISREG, item, empty=True)
    ]


def _delete(item: Path, result: Cleared, delete_folder: Callable[[Path], None] = shutil.rmtree) -> bool:
    try:
        size = sum(file.stat().st_size for file in [item, *item.rglob("*")] if file.is_file())
        delete_folder(item) if item.is_dir() else item.unlink()
    except FileNotFoundError:  # the cleanup of a running server was faster
        return False
    except OSError as exc:
        log(hide_home(f"could not delete {item}: {exc}"))
        result.kept += 1
        return False
    result.size += size
    return True


def _delete_lock(path: Path) -> None:
    """Its name is the video's or the transcript's. One that a call holds stays (locks.py)."""
    try:
        with file_lock(path, 0, path.name):
            pass
        path.unlink(missing_ok=True)
    except (LockTimeout, OSError):
        pass


def _running(item: Path, now: float) -> bool:
    try:
        return item.is_dir() and now - item.stat().st_mtime < RUNNING_S
    except FileNotFoundError:  # it has just finished
        return False


def clear(settings: Settings, now: float | None = None) -> Cleared:
    """Delete the videos and transcripts in the cache, whatever their age."""
    now = time.time() if now is None else now
    result = Cleared()
    downloads, locks, _ = own_files(settings)
    for item, proof in downloads.items():
        if _running(item, now):
            result.running += 1
        elif item.is_dir():
            _delete(item, result, delete_work_folder)
        elif as_left(item, proof):  # looked at once more: another file can have taken its place just now
            result.videos += _delete(item, result)
    transcripts = _transcripts(settings.cache_dir / "transcripts")
    transcript_locks = _locks(settings.cache_dir / "locks")
    for item in transcripts:
        result.transcripts += _delete(item, result)
    still, still_locks, _ = own_files(settings)
    left = {video_name(item) for item in still}  # their lock files mark them as ours
    for lock in [*locks, *transcript_locks]:
        if video_name(lock) not in left:
            _delete_lock(lock)
    ours = {*locks, *still, *still_locks, *transcripts, *transcript_locks}
    others = [item for name in FOLDERS for item in _entries(settings.cache_dir / name) if item not in ours]
    # A video of an earlier version has an empty lock file next to it, which needs no mention of its own.
    result.unproven = [item for item in others if item.suffix != ".lock" or item.with_suffix("") not in others]
    return result


def _size(folder: Path) -> int:
    """How much deleting it frees. uv gives most files a second name instead of a copy, so each file counts once."""
    files = {}
    for place, _, names in os.walk(folder):
        for name in names:
            with suppress(OSError):  # a running server may tidy up
                info = os.lstat(os.path.join(place, name))
                files[info.st_dev, info.st_ino] = info.st_size
    return sum(files.values())


def _count(number: int, what: str) -> str:
    return f"{number} {what}{'' if number == 1 else 's'}"


def main(args: list[str]) -> int:
    if args:
        sys.stderr.write("usage: reel-lens-mcp --clear-cache\n")
        return 2
    try:
        settings = Settings.from_env()
        result = clear(settings)
    except (ValueError, OSError) as exc:
        sys.stderr.write(hide_home(f"Nothing more was deleted: {exc}\n"))
        return 1
    lines = [
        f"Cache folder: {settings.cache_dir}",
        f"Deleted {_count(result.videos, 'video')} and {_count(result.transcripts, 'transcript')}, "
        f"{result.size / 1024**2:.1f} MB.",
    ]
    if result.running:
        lines.append(
            f"{_count(result.running, 'download')} still running or cut off within the last hour: not deleted. "
            "Run this again later."
        )
    if result.kept:
        lines.append(f"{_count(result.kept, 'file')} could not be deleted. Close your AI app and run this again.")
    if result.unproven:
        lines.append(
            "Not deleted, because nothing proves that reel-lens made them (versions before 0.5.2 left no proof with "
            "a video). If you don't need them, delete them yourself:"
        )
        for folder in dict.fromkeys(item.parent for item in result.unproven):
            names = [item.name for item in result.unproven if item.parent == folder]
            more = f", and {len(names) - NAMES_SHOWN} more" if len(names) > NAMES_SHOWN else ""
            lines.append(f"  {folder}: {', '.join(names[:NAMES_SHOWN])}{more}")
    models = settings.cache_dir / "models"
    downloaded = [item.name for item in _entries(models) if "--" in item.name and _is(stat.S_ISDIR, item)]
    if downloaded:  # as models.model_dir names them; a model of the user's can lie next to them
        too = " and the one that recognises sounds" if model_dir(models, SOUND_MODEL).name in downloaded else ""
        lines.append(
            f"The Whisper models{too} stay. They hold nothing of your videos; to free the space, delete "
            f"{', '.join(downloaded)} in {models}."
        )
    kept = settings.cache_dir / parts.FOLDER / parts.KEPT
    if _is(stat.S_ISDIR, kept):
        lines.append(
            f"The packages reel-lens runs with stay too, {_size(kept) / 1024**2:.0f} MB in {kept}, because uv keeps "
            "nothing in a cache of its own here. They hold nothing of your videos. To free the space, quit your AI app "
            "and delete that folder; the next start downloads them again."
        )
    lines.append("If your AI app sets REEL_LENS_CACHE, it uses that folder: run this with the same setting.")
    sys.stderr.write("\n".join(hide_home(line) for line in lines) + "\n")
    return 1 if result.kept else 0
