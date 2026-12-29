"""Settings, read once from environment variables."""

from __future__ import annotations

import os
import stat
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path


def _expanded_path(name: str, value: str) -> Path:
    try:
        return Path(value).expanduser()
    except (RuntimeError, KeyError, OSError, ValueError):
        raise ValueError(f"Could not resolve the home directory. Set {name} to an absolute path.") from None


def _default_cache_dir() -> Path:
    """~/.cache/reel-lens on every system.

    Not %LOCALAPPDATA% on Windows: Claude Desktop is an MSIX app there, and Windows silently
    redirects AppData writes of its child processes into the app's private package folder.
    The cache would be hidden, and Claude Code and Claude Desktop would each download the
    Whisper model separately.
    """
    override = os.environ.get("REEL_LENS_CACHE")
    if override:
        return _expanded_path("REEL_LENS_CACHE", override)
    base = os.environ.get("XDG_CACHE_HOME") or _expanded_path("REEL_LENS_CACHE", "~/.cache")
    return Path(base) / "reel-lens"


def _int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a whole number, got {raw!r}") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}, got {value}")
    return value


def _optional(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


# A call answers after this many seconds, with the transcript so far and how to get the rest, instead of
# waiting for Whisper. Apps give up on a call after 30 seconds or more (docs/clients.md) and tell no server
# when. Not much less either, or a short clip needs a second call: a 30 s reel took up to 20 s on 4 CPU cores.
REPLY_SECONDS = 25
# So much of the sound of a file is transcribed at least, however short the videos are that may be downloaded: a stream of
# a whole day in front of the computer. The sound takes 115 MB per hour, and where the memory is not enough for all of
# it, less is read (long_audio.seconds_that_fit). Before there was a limit, and with the sound in single precision, an
# audiobook of 20 hours filled 9 GB.
LONGEST_SOUND_S = 12 * 3600
LONGEST_MINUTES = 24 * 60  # what the user can set
LENGTH_SLACK_S = 10  # sites round the length down, and a sound track often ends a little after the pictures


# Servers in the user's own network that links may lead to. Not a part of Settings: addresses.py looks at every
# connection of the process and reads it itself.
LOCAL_SERVERS = "REEL_LENS_LOCAL_SERVERS"


@dataclass(frozen=True)
class Settings:
    cache_dir: Path
    whisper_model: str = "small"
    whisper_device: str = "auto"
    # None: REEL_LENS_WHISPER_COMPUTE is not set, so int8, or the fastest type the computer has
    # where int8 is missing (transcribe._model). A value that is set is used as it is.
    whisper_compute_type: str | None = None
    cookies_from_browser: str | None = None
    cookies_file: Path | None = None
    max_duration_s: int = 240 * 60
    max_filesize_mb: int = 500
    frame_max_side: int = 1024
    max_frames: int = 24
    keep_hours: int = 24
    update_hours: int = 24
    reply_seconds: int = REPLY_SECONDS
    from_link: bool = False  # whether the file at hand is a download, also when it is opened by its path

    @property
    def longest_sound_s(self) -> int:
        """So much of the sound is transcribed. A shorter limit for links does not cut the user's own files short."""
        return self.max_duration_s + LENGTH_SLACK_S if self.from_link else max(self.max_duration_s, LONGEST_SOUND_S)

    @classmethod
    def from_env(cls) -> Settings:
        cookies_file = _optional("REEL_LENS_COOKIES_FILE")
        return cls(
            cache_dir=_default_cache_dir(),
            whisper_model=_optional("REEL_LENS_WHISPER_MODEL") or "small",
            whisper_device=_optional("REEL_LENS_WHISPER_DEVICE") or "auto",
            whisper_compute_type=_optional("REEL_LENS_WHISPER_COMPUTE"),
            cookies_from_browser=_optional("REEL_LENS_COOKIES_FROM_BROWSER"),
            cookies_file=_expanded_path("REEL_LENS_COOKIES_FILE", cookies_file) if cookies_file else None,
            max_duration_s=_int_env("REEL_LENS_MAX_MINUTES", 240, 1, LONGEST_MINUTES) * 60,
            max_filesize_mb=_int_env("REEL_LENS_MAX_FILESIZE_MB", 500, 1, 4000),
            frame_max_side=_int_env("REEL_LENS_FRAME_MAX_SIDE", 1024, 256, 2048),
            keep_hours=_int_env("REEL_LENS_KEEP_HOURS", 24, 0, 24 * 365),
            update_hours=_int_env("REEL_LENS_UPDATE_HOURS", 24, 0, 24 * 365),
            reply_seconds=_int_env("REEL_LENS_REPLY_SECONDS", REPLY_SECONDS, 1, 3600),
        )


def cache_folder(settings: Settings, name: str) -> Path:
    """The folder `name` in the cache, made if need be.

    The cache holds what was said in the user's own recordings, so other users of a Mac or a Linux computer can't look
    into the default one. A folder the user chose, also through a link, keeps the rights it has.
    """
    folder, cache = settings.cache_dir / name, settings.cache_dir
    folder.mkdir(parents=True, exist_ok=True)
    if os.name == "posix" and not os.environ.get("REEL_LENS_CACHE"):
        with suppress(OSError, ValueError):
            mode = cache.lstat().st_mode
            if cache == _default_cache_dir() and stat.S_ISDIR(mode) and mode & 0o077:
                cache.chmod(0o700)
    return folder
