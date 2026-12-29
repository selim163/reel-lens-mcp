"""What a site still gives when it refuses a video's picture or sound: its subtitles and its preview images.

Subtitles can stand in for the missing sound. The preview images (a storyboard: small stills in a grid, which
players show above the time bar) can stand in for the missing picture. Neither is the video, so the report
names them as what they are. While the download works, only the subtitles of a longer video are fetched: they
spare Whisper the work if they fit the sound (see subtitles.py).
"""

from __future__ import annotations

import html
import io
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .frames import Frame, sample_times
from .log import log
from .transcribe import Segment

# Fetches a link the site gave, at most this many bytes: read(url, headers, limit).
Read = Callable[[str, dict[str, str], int], bytes]
CAPTION_BYTES = 5 * 1024 * 1024
SHEET_BYTES = 5 * 1024 * 1024
SHEET_PIXELS = 25_000_000  # 75 MB in memory; YouTube's largest sheets are 960 x 540
# A JPEG that comes sharper pass by pass has about ten passes. Each one goes over the whole picture.
JPEG_PASSES = 100
JPEG_PASS = re.compile(rb"\xff\xda\0[\x08\x0a\x0c\x0e][\x01-\x04]")  # how a pass begins, and how many colours it holds
PREVIEW_BYTES = 5 * 1024 * 1024  # all preview images of one answer; YouTube's take about 10 KB each
# Formats read here, best first. json3 is YouTube's own: its VTT repeats every line of automatic captions.
CAPTION_FORMATS = ("json3", "vtt", "srt")
# Both patterns fail within a few characters of where they start: one that may run to the end of the file from
# every character of it needs hours for a file made for that.
CUE = re.compile(r"((?:\d{1,3}:)?\d{1,2}:\d{2}[.,]\d{3})[ \t]+-->[ \t]+((?:\d{1,3}:)?\d{1,2}:\d{2}[.,]\d{3})")
TAG = re.compile(r"<[^<>\n]*>")


@dataclass(frozen=True)
class Track:
    """One subtitle file a site offers. automatic: written by the site's speech recognition."""

    language: str | None
    automatic: bool
    ext: str
    url: str | None
    data: str | None = None
    headers: dict[str, str] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class Storyboard:
    sheets: list[str]
    columns: int
    rows: int
    width: int  # of one image
    height: int
    per_second: float
    images: int
    headers: dict[str, str] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class Offers:
    tracks: list[Track]
    storyboard: Storyboard | None


@dataclass(frozen=True)
class Captions:
    language: str | None
    automatic: bool
    lines: list[Segment]


def offers(info: dict[str, Any]) -> Offers:
    """What yt-dlp's info of a video lists besides its streams. Never raises: this is the way out of an error."""
    try:
        tracks = _tracks(info)
    except (AttributeError, TypeError, ValueError) as exc:
        log(f"the site's subtitle list is not readable: {exc!r}")
        tracks = []
    boards = []
    for entry in info.get("formats") or []:
        try:
            board = _storyboard(entry, float(info.get("duration") or 0))
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            continue
        if board is not None:
            boards.append(board)
    return Offers(tracks, max(boards, key=lambda board: board.width * board.height, default=None))


def _base(language: str | None) -> str:
    return (language or "").lower().split("-")[0]


def _spoken(info: dict[str, Any]) -> str:
    """The language of the sound. yt-dlp keeps it with each stream (dubbed ones rank lower), and its choice of
    streams overwrites the video's own field."""
    sound = [entry for entry in info.get("formats") or [] if entry.get("acodec") != "none" and entry.get("language")]
    best = max(sound, key=lambda entry: entry.get("language_preference") or -1, default=info)
    return _base(best.get("language"))


def _tracks(info: dict[str, Any]) -> list[Track]:
    """At most two tracks to try: subtitles in the spoken language, then automatic captions in it.

    Without subtitles in it, or when nobody says which language is spoken, the first subtitles the site lists.
    Automatic captions translated into another language are never taken: a machine's guess at a guess.
    """
    written = {name: files for name, files in (info.get("subtitles") or {}).items() if name != "live_chat"}
    automatic = info.get("automatic_captions") or {}
    original = [name for name in automatic if name.endswith("-orig")]  # YouTube marks what was spoken
    spoken = _spoken(info) or (_base(original[0]) if original else "")
    if not original:
        original = [name for name in automatic if _base(name) == spoken] if spoken else list(automatic)
        original = original if spoken or len(original) == 1 else []
    same = [name for name in written if spoken and _base(name) == spoken]
    chosen = [(name, written[name], False) for name in same[:1]]
    chosen += [(name, automatic[name], True) for name in original[:1]]
    chosen += [(name, files, False) for name, files in written.items() if name not in same]
    tracks = []
    for name, files, by_machine in chosen:
        for ext in CAPTION_FORMATS:
            file = next((f for f in files if f.get("ext") == ext and f.get("protocol") in (None, "http", "https")), None)
            if file and (file.get("url") or file.get("data") is not None):
                language = None if name == "und" else name.removesuffix("-orig")
                headers = dict(file.get("http_headers") or info.get("http_headers") or {})
                tracks.append(Track(language, by_machine, ext, file.get("url"), file.get("data"), headers))
                break
    return tracks[:2]


def _storyboard(entry: dict[str, Any], duration: float) -> Storyboard | None:
    if entry.get("protocol") != "mhtml" or entry.get("has_drm") or duration <= 0:
        return None
    columns, rows, width, height = (int(entry[key]) for key in ("columns", "rows", "width", "height"))
    sheets = [fragment["url"] for fragment in entry["fragments"]]
    images = min(round(entry["fps"] * duration), columns * rows * len(sheets))
    if min(columns, rows, width, height, images) < 1:
        return None
    headers = dict(entry.get("http_headers") or {})
    return Storyboard(sheets, columns, rows, width, height, float(entry["fps"]), images, headers)


def captions(offered: Offers, read: Read) -> Captions | None:
    """The first of the offered subtitle files that can be fetched and has words in it."""
    for track in offered.tracks:
        try:
            text = track.data
            if text is None:
                text = read(track.url or "", track.headers, CAPTION_BYTES).decode("utf-8", "replace")
            lines = _json3(text) if track.ext == "json3" else _cues(text)
        except Exception as exc:  # whatever a site sends, the partial result stays
            log(f"subtitles ({track.language}) not usable: {exc!r}")
            continue
        if lines:
            return Captions(track.language, track.automatic, lines)
        log(f"subtitles ({track.language}) are empty")
    return None


def _json3(text: str) -> list[Segment]:
    lines = []
    for event in json.loads(text).get("events") or []:
        words = " ".join("".join(part.get("utf8") or "" for part in event.get("segs") or []).split())
        if words:
            start = event.get("tStartMs", 0) / 1000
            lines.append((start, start + event.get("dDurationMs", 0) / 1000, words))
    return _lines(lines)


def _cues(text: str) -> list[Segment]:
    """The cues of a WebVTT or SubRip file."""
    lines = []
    for block in re.split(r"\n[ \t]*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        cue = CUE.search(block)
        if cue:
            start, end = (_seconds(cue.group(n)) for n in (1, 2))
            body = block[cue.end() :].partition("\n")[2]  # the rest of the time line holds the cue's position
            lines.append((start, end, " ".join(html.unescape(TAG.sub("", body)).split())))
    return _lines(lines)


def _seconds(shown: str) -> float:
    total = 0.0
    for part in shown.replace(",", ".").split(":"):
        total = total * 60 + float(part)
    return total


def _lines(found: list[tuple[float, float, str]]) -> list[Segment]:
    """In order, without empty lines and direct repeats, each ending at the latest where the next one starts."""
    lines: list[Segment] = []
    for start, end, words in sorted(found, key=lambda line: line[0]):
        if not words:
            continue
        if lines and lines[-1].text == words and start - lines[-1].end < 0.5:
            lines[-1] = Segment(lines[-1].start, max(lines[-1].end, end), words)
            continue
        if lines and lines[-1].end > start:
            lines[-1] = Segment(lines[-1].start, start, lines[-1].text)
        lines.append(Segment(start, max(start, end), words))
    return lines


def site_picture(data: bytes):
    """A picture a site sent, as RGB. Pillow reads it in this process, which nothing can end, so one that would take too
    much memory or time is refused before."""
    from PIL import Image

    opened = Image.open(io.BytesIO(data), formats=("JPEG", "WEBP", "PNG"))
    if opened.width * opened.height > SHEET_PIXELS:
        raise ValueError(f"a picture of {opened.width} x {opened.height} pixels")
    # Not opened.format, which is MPO for a JPEG with a second picture in it.
    if data.startswith(b"\xff\xd8") and sum(1 for _ in JPEG_PASS.finditer(data)) > JPEG_PASSES:
        raise ValueError(f"a JPEG with more than {JPEG_PASSES} passes")
    return opened.convert("RGB")


def preview_images(offered: Offers, read: Read, duration: float, count: int, max_side: int) -> list[Frame]:
    """At most count images of the storyboard, spread evenly over the video. Fetches only the sheets it needs.

    The site chooses how large its images are, so they are scaled down to max_side like frames, and
    together they stay under PREVIEW_BYTES.
    """
    board = offered.storyboard
    if board is None:
        return []
    wanted = sorted({min(int(t * board.per_second), board.images - 1) for t in sample_times(duration, count)})
    frames: list[Frame] = []
    sheet, number = None, None
    total = 0
    for index in wanted:
        page, place = divmod(index, board.columns * board.rows)
        try:
            if page != number:
                sheet, number = None, page
                sheet = site_picture(read(board.sheets[page], board.headers, SHEET_BYTES))
            if sheet is None:
                continue
            row, column = divmod(place, board.columns)
            box = (column * board.width, row * board.height, (column + 1) * board.width, (row + 1) * board.height)
            if box[2] > sheet.width or box[3] > sheet.height:  # the last sheet can be shorter than announced
                continue
            image = sheet.crop(box)
            image.thumbnail((max_side, max_side))  # never enlarges
            out = io.BytesIO()
            image.save(out, "JPEG", quality=85)
            total += out.tell()
            if total > PREVIEW_BYTES:
                log(f"only {len(frames)} of {len(wanted)} preview images: together over {PREVIEW_BYTES // 1024} KB")
                break
            frames.append(Frame(index / board.per_second, out.getvalue(), *image.size))
        except Exception as exc:  # whatever a site sends, the partial result stays
            log(f"preview images {page + 1} not usable: {exc!r}")
    return frames
