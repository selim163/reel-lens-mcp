"""What `reel-lens-mcp` tells a person at a terminal. An AI app starts it without arguments and talks over a pipe.

Standard library only: launch.py uses this before the parts of the server are there.
"""

from __future__ import annotations

import sys

from . import __version__

REPO_URL = "https://github.com/selim163/reel-lens-mcp"
USAGE = f"""usage: reel-lens-mcp [--help | --version]
       reel-lens-mcp setup chatgpt [--dry-run] [--remove]
       reel-lens-mcp --doctor [--network]
       reel-lens-mcp --clear-cache

reel-lens is an MCP server: an AI app such as Claude Code or Claude Desktop starts it
and talks to it over stdin and stdout. Started without arguments, it waits for that app.
--doctor shows what it finds on this computer (yt-dlp, JavaScript runtime, certificates,
cache, Whisper); --network also tries the connection to YouTube, Hugging Face and PyPI.
--clear-cache deletes the downloaded videos and the transcripts; the Whisper models stay.
Setup for each app: {REPO_URL}#quick-start
"""
WAITING = (
    f"reel-lens-mcp {__version__} is running and waits for an MCP client on stdin. "
    "Add it to your AI app instead (reel-lens-mcp --help); press Ctrl+C to quit."
)


def command_line(args: list[str]) -> int:
    """Answer --help and --version. Everything goes to stderr, like the server's own messages."""
    if args in (["--version"], ["-V"]):
        sys.stderr.write(f"reel-lens-mcp {__version__}\n")
        return 0
    if args in (["--help"], ["-h"]):
        sys.stderr.write(USAGE)
        return 0
    sys.stderr.write(f"reel-lens-mcp: unknown argument: {' '.join(args)}\n\n{USAGE}")
    return 2


def stdin_is_terminal() -> bool:
    """True when a person started the server at a terminal, not an MCP client with a pipe."""
    try:
        if sys.stdin is None or not sys.stdin.isatty():
            return False
        if sys.platform != "win32":
            return True
        # Windows calls every character device a tty, the NUL that `< NUL` gives included;
        # only a real console answers GetConsoleMode.
        import ctypes
        import msvcrt
        from ctypes import wintypes

        get_console_mode = ctypes.WinDLL("kernel32").GetConsoleMode
        get_console_mode.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        get_console_mode.restype = wintypes.BOOL
        handle = msvcrt.get_osfhandle(sys.stdin.fileno())
        return bool(get_console_mode(handle, ctypes.byref(wintypes.DWORD())))
    except (AttributeError, OSError, ValueError):
        return False
