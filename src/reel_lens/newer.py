"""Tells the user that a newer reel-lens is out, or that theirs was withdrawn because of a fault.

uvx keeps the version it installed first, and the Claude Desktop extension holds one version, so without this a user stays
on a faulty version for good: tried with uv and a package of our own on a local index, a withdrawn version went on
running, and only a new installation took another one.

The question goes to PyPI, from where reel-lens was installed, only while a link is being downloaded anyway, once a day
(REEL_LENS_UPDATE_HOURS), and says nothing about the user or the video. Nothing is installed. No answer is no problem.
"""

from __future__ import annotations

import json
import re
import tempfile
import threading
import time
from pathlib import Path

from . import PYTHON, __version__
from .config import Settings
from .log import log

INDEX = "https://pypi.org/simple/reel-lens-mcp/"
ANSWER = "application/vnd.pypi.simple.v1+json"
HEADERS = {"Accept": ANSWER, "User-Agent": "reel-lens-mcp"}  # without the version, which is nobody's business
TIMEOUT_S = 5
MOST_BYTES = 5_000_000
TELL_AGAIN_S = 7 * 24 * 3600  # about a newer version; about a withdrawn one with every video
DOWNLOAD = "https://github.com/selim163/reel-lens-mcp/releases/latest"
_VERSION = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")  # final versions only, and nothing else from outside gets into a report
_FILE = re.compile(rf"reel_lens_mcp-({_VERSION.pattern})(?:-py3-none-any\.whl|\.tar\.gz)")
_lock = threading.Lock()


def _order(version: str) -> tuple[int, ...]:
    return tuple(map(int, version.split(".")))


def _read(path: Path) -> dict:
    try:
        known = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return known if isinstance(known, dict) else {}


def _write(path: Path, known: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # In one step, because a second server may read it.
        with tempfile.TemporaryDirectory(prefix=".saving-", dir=path.parent) as folder:
            new = Path(folder) / path.name
            new.write_text(json.dumps(known), encoding="utf-8")
            new.replace(path)
    except OSError as exc:
        log(f"could not note the newest version: {exc}")


def _file(settings: Settings) -> Path:
    return settings.cache_dir / "newest-version.json"


def _published(answer: object) -> tuple[str | None, list[str]]:
    """The newest version and the withdrawn ones. A version is withdrawn when all its files are."""
    files = answer.get("files") if isinstance(answer, dict) else None
    good, withdrawn = set(), set()
    for file in files if isinstance(files, list) else []:
        name = file.get("filename") if isinstance(file, dict) else None
        match = _FILE.fullmatch(name) if isinstance(name, str) else None
        if match:
            (withdrawn if file.get("yanked") else good).add(match[1])
    return max(good, key=_order, default=None), sorted(withdrawn - good, key=_order)


def _ask(settings: Settings) -> None:
    from .models import _open

    with _lock:
        path = _file(settings)
        known = _read(path)
        # Before the answer, so that a network that lets nothing through is not asked for every video.
        known["asked"] = time.time()
        _write(path, known)
        try:
            with _open(INDEX, TIMEOUT_S, HEADERS) as response:
                newest, withdrawn = _published(json.loads(response.read(MOST_BYTES)))
        except Exception as exc:
            log(f"could not ask PyPI for the newest reel-lens: {exc!r}")
            return
        if newest:
            _write(path, {**_read(path), "newest": newest, "withdrawn": withdrawn})


def ask(settings: Settings) -> threading.Thread | None:
    """Ask PyPI in the background if the last time is long enough ago."""
    asked = _read(_file(settings)).get("asked")
    since = time.time() - asked if isinstance(asked, (int, float)) else None
    # A clock that was wrong once, and lies in the future since, must not stop it for good.
    if not settings.update_hours or (since is not None and 0 <= since < settings.update_hours * 3600):
        return None
    thread = threading.Thread(target=_ask, args=(settings,), name="newest-version", daemon=True)
    thread.start()
    return thread


def _way(extension: bool) -> str:
    if extension:
        return f"download reel-lens.mcpb from {DOWNLOAD}, open it with Claude Desktop and restart Claude Desktop"
    return (
        f"run `uvx --python={PYTHON} --refresh reel-lens-mcp --version` once (uvx) or "
        "`pip install --upgrade reel-lens-mcp` in reel-lens's environment (pip), then restart the AI app"
    )


def note(settings: Settings, extension: bool, current: str = __version__) -> str | None:
    """What to tell the user about their version, if there is anything to tell now."""
    path = _file(settings)
    known = _read(path)
    newest, withdrawn = known.get("newest"), known.get("withdrawn")
    if not settings.update_hours or not _VERSION.fullmatch(current):
        return None
    if not isinstance(newest, str) or not _VERSION.fullmatch(newest) or newest == current:
        return None
    if isinstance(withdrawn, list) and current in withdrawn:
        return (
            f"Tell the user: this version of reel-lens ({current}) was withdrawn because of a fault. "
            f"To get {newest}: {_way(extension)}."
        )
    if _order(newest) < _order(current):
        return None
    told, now = known.get("told"), time.time()
    if isinstance(told, list) and len(told) == 2 and told[0] == newest and isinstance(told[1], (int, float)):
        if 0 <= now - told[1] < TELL_AGAIN_S:
            return None
    _write(path, {**known, "told": [newest, now]})
    return f"Tell the user once: reel-lens {newest} is out, this is {current}. To get it: {_way(extension)}."
