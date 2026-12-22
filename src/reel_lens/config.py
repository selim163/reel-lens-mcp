"""Settings, read once from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _expanded_path(name: str, value: str) -> Path:
    try:
        return Path(value).expanduser()
    except (RuntimeError, KeyError, OSError, ValueError):
        raise ValueError(f"Could not resolve the home directory. Set {name} to an absolute path.") from None


def _cache_dir() -> Path:
    """~/.cache/reel-lens on every system.

    Not %LOCALAPPDATA% on Windows: Claude Desktop is an MSIX app there, and Windows silently
    redirects AppData writes of its child processes into the app's private package folder.
    The cache would be hidden, and Claude Code and Claude Desktop would each download the
    Whisper model separately.
    """
    override = os.environ.get("REEL_LENS_CACHE")
    if override:
        return _expanded_path("REEL_LENS_CACHE", override)
    return default_cache_dir()


def default_cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or _expanded_path("REEL_LENS_CACHE", "~/.cache")
    return Path(base) / "reel-lens"


def is_default_cache_dir(folder: Path) -> bool:
    """True for the cache folder used without REEL_LENS_CACHE, where only reel-lens keeps files."""
    try:
        return folder == default_cache_dir()
    except ValueError:  # no home folder, so REEL_LENS_CACHE is set
        return False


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
    max_duration_s: int = 20 * 60
    max_filesize_mb: int = 500
    frame_max_side: int = 1024
    max_frames: int = 24
    keep_hours: int = 24

    @classmethod
    def from_env(cls) -> Settings:
        cookies_file = _optional("REEL_LENS_COOKIES_FILE")
        return cls(
            cache_dir=_cache_dir(),
            whisper_model=_optional("REEL_LENS_WHISPER_MODEL") or "small",
            whisper_device=_optional("REEL_LENS_WHISPER_DEVICE") or "auto",
            whisper_compute_type=_optional("REEL_LENS_WHISPER_COMPUTE"),
            cookies_from_browser=_optional("REEL_LENS_COOKIES_FROM_BROWSER"),
            cookies_file=_expanded_path("REEL_LENS_COOKIES_FILE", cookies_file) if cookies_file else None,
            max_duration_s=_int_env("REEL_LENS_MAX_MINUTES", 20, 1, 240) * 60,
            max_filesize_mb=_int_env("REEL_LENS_MAX_FILESIZE_MB", 500, 1, 4000),
            frame_max_side=_int_env("REEL_LENS_FRAME_MAX_SIDE", 1024, 256, 2048),
            keep_hours=_int_env("REEL_LENS_KEEP_HOURS", 24, 0, 24 * 365),
        )
