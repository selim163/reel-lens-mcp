"""Finds other programs: ffmpeg, uvx and uv in the folders PATH names, Deno and Node.js in a few more.

Not shutil.which, whose result also depends on the folder reel-lens was started in.

Standard library only: updater.py uses this before the server imports anything an update can change.
"""

from __future__ import annotations

import os
import re
import sys
import sysconfig
from pathlib import Path

from .log import log


def _path_folders() -> list[Path]:
    """The folders on PATH that name themselves: an empty or relative entry means the working folder.

    An AI app often starts reel-lens in a project folder, where anyone who wrote the project could have put
    a program of that name.
    """
    folders = [Path(entry.strip().strip('"')) for entry in os.environ.get("PATH", "").split(os.pathsep)]
    return [folder for folder in folders if folder.is_absolute()]  # an empty entry is "." too


def _first(name: str, folders: list[Path]) -> str | None:
    """The first file in folders that can be run, under its own name: name.exe on Windows, not a .bat or .cmd."""
    filename = f"{name}.exe" if sys.platform == "win32" else name
    for folder in folders:
        candidate = folder / filename
        try:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
        except (OSError, ValueError):
            continue
    return None


def on_path(name: str) -> str | None:
    """The full path of a program in one of PATH's absolute folders, links kept, or None."""
    return _first(name, _path_folders())


def find_program(name: str) -> str | None:
    """on_path, then next to this Python (as a package installs it), then where the usual installers put it."""
    scripts = Path(sysconfig.get_path("scripts"))
    return _first(name, [*_path_folders(), scripts, *known_folders(name)])


def known_folders(name: str, platform: str = sys.platform) -> list[Path]:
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


def leave_out_working_folder() -> None:
    """The same rule for what Windows looks up by a bare name. server.main() calls this first, and only once.

    Programs (yt-dlp starts rtmpdump and phantomjs that way): CreateProcess asks
    NeedCurrentDirectoryForExePath, which only looks whether the variable exists. Libraries (CTranslate2
    loads cublas64_12.dll that way for an NVIDIA GPU): after SetDllDirectory Windows searches the program's
    folder, the folder given here, its own folders and PATH, so CUDA on PATH is still found. The folder is
    System32, which is searched anyway; Microsoft documents an empty text for this too, but Wine ignores it,
    and there the rule can be tried without a Windows computer. SetDefaultDllDirectories would leave out PATH.
    Programs started from here inherit both. Other systems never search the working folder on their own.
    """
    if sys.platform != "win32":
        return
    import ctypes

    os.environ.setdefault("NoDefaultCurrentDirectoryInExePath", "1")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    system32 = ctypes.create_unicode_buffer(260)
    if not kernel32.GetSystemDirectoryW(system32, 260) or not kernel32.SetDllDirectoryW(system32):
        log(f"Windows kept its own search order for libraries: {ctypes.WinError(ctypes.get_last_error())}")
