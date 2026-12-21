"""Finds other programs (ffmpeg, uvx, uv) in the folders PATH names, and only there.

Not shutil.which, whose result also depends on the folder reel-lens was started in.

Standard library only: updater.py uses this before the server imports anything an update can change.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .log import log


def on_path(name: str) -> str | None:
    """The full path of a program in one of PATH's absolute folders, links kept, or None.

    Only a file that can be run, under its own name: name.exe on Windows, not a .bat or .cmd.
    """
    filename = f"{name}.exe" if sys.platform == "win32" else name
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        folder = Path(entry.strip().strip('"'))
        if not folder.is_absolute():  # an empty entry is "." too
            continue
        candidate = folder / filename
        try:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
        except (OSError, ValueError):
            continue
    return None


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
