"""Pieces of a stream (HLS, DASH) that the site did not send, and which part of the video is missing with them."""

from __future__ import annotations

import hashlib
import re
import statistics
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .frames import file_start, open_media, video_stream

# What yt-dlp says when it goes on without a piece (FragmentFD.report_skip_fragment). It gives no other sign of it.
SKIPPED = re.compile(r"\[download\](?: fragment not found;)? Skipping fragment (\d{1,9}) \.\.\.")
# How long a piece may be, in seconds, where the site does not say how long the video is.
LONG_PIECE_S = 20.0


@dataclass(frozen=True)
class Gap:
    """What of a video is missing because `lost` of the `total` pieces of a stream did not come."""

    what: str  # "picture and sound", "picture" or "sound"
    lost: int
    total: int
    spans: tuple[tuple[float, float | None], ...]  # seconds in the file; None: until the end
    early: float = 0.0  # the beginning is missing: about how much too early everything after it is
    joined: tuple[tuple[float, float], ...] = ()  # where the file goes on without a hole, and what is missing there


class Pieces:
    """The pieces yt-dlp went on without, for each file. Its message doesn't name the file, and yt-dlp fetches one file
    after the other, so a piece belongs to the file that is finished next. `clock_jump` is told how far the clocks of
    the files so far jump at most over what is missing."""

    def __init__(self, clock_jump: Callable[[float], None] = lambda seconds: None) -> None:
        self.lost: dict[str, tuple[list[int], int]] = {}
        self.clock_jump = clock_jump
        self._longest = 0.0
        self.restart()

    def restart(self) -> None:
        """Forget the pieces of a file that did not get finished."""
        self._skipped: list[int] = []
        self._listed = self._came = 0

    def message(self, text: str) -> None:
        if found := SKIPPED.fullmatch(text):
            self._skipped.append(int(found[1]))

    def progress(self, status: dict[str, Any]) -> None:
        """Note the pieces a finished file lacks, counted without the header that streams of MP4 pieces start with. For
        HLS yt-dlp numbers the header like a piece but leaves it out of its `fragment_count`, for DASH it counts too.
        """
        self._listed = status.get("fragment_count") or self._listed
        self._came = status.get("fragment_index") or self._came  # how many came, not the number of the last
        if status.get("status") == "finished":
            if self._skipped:
                info = status.get("info_dict") or {}
                total = max(self._listed, self._came + len(self._skipped), *self._skipped)
                header = total > self._listed > 0 or _has_dash_header(info)
                lost, total = [number - header for number in self._skipped if number > header], total - header
                self.lost[str(status.get("filename"))] = (lost, total)
                piece = info["duration"] / total if info.get("duration") else LONG_PIECE_S
                self._longest = max(self._longest, *((b - a + 1) * piece for a, b in _runs(lost)), 0.0)
                self.clock_jump(self._longest)
            self.restart()


def _has_dash_header(info: dict[str, Any]) -> bool:
    """Whether the first piece of a DASH stream is a header. yt-dlp also takes this way for videos that a site has cut
    into files that play by themselves, and only a piece of the video has a length."""
    fragments = info.get("fragments")
    plays = isinstance(fragments, list) and bool(fragments) and "duration" in fragments[0]
    return info.get("protocol") == "http_dash_segments" and not plays


def mark(gaps: list[Gap]) -> str:
    """For the name of a file with gaps, the same for the same gaps, so that no call takes it for the whole video."""
    return f".gaps-{hashlib.sha256(repr(gaps).encode()).hexdigest()[:8]}" if gaps else ""


def _runs(numbers: list[int]) -> list[tuple[int, int]]:
    """Numbers in a row as (first, last)."""
    runs: list[tuple[int, int]] = []
    for number in sorted(set(numbers)):
        if runs and number == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], number)
        else:
            runs.append((number, number))
    return runs


def find_gap(path: Path, what: str, lost: list[int], total: int, duration: float | None) -> Gap:
    """Where in the finished file at path the lost pieces are missing. `duration` is what the site says.

    The file keeps its clock over a piece that is missing in the middle, so the hole shows between two packets. Only
    where the stream starts a new clock there does the file go on without one, and everything after it is too early.
    At the end the file is just shorter. Without the first piece it begins with the next one. How much is missing in
    these places is counted from the usual length of a piece.
    """
    with open_media(path) as container:
        stream = video_stream(container) if what == "picture" else next(iter(container.streams.audio), None)
        stream = stream or container.streams[0]
        start = float(file_start(stream))
        times = sorted(float(p.pts * p.time_base) - start for p in container.demux(stream) if p.pts is not None)
    steps = [(after - before, before, after) for before, after in zip(times, times[1:], strict=False)]
    usual = statistics.median(step for step, *_ in steps) if steps else 0.0
    end = times[-1] + usual if times else 0.0
    runs = _runs(lost)
    piece = duration / total if duration else end / max(1, total - sum(b - a + 1 for a, b in runs if a == 1 or b == total))
    early = runs[0][1] * piece if runs[0][0] == 1 else 0.0
    inner = [run for run in runs if run[0] != 1 and run[1] != total]
    # Pieces can be much shorter than usual. A picture that seldom changes has holes of its own, but shorter ones.
    least = min(piece / 2, max(0.25, 5 * usual))
    holes = sorted(((step, before + usual, after) for step, before, after in steps if step - usual > least), reverse=True)
    holes = sorted((begin, after) for _, begin, after in holes[: len(inner)])
    spans: list[tuple[float, float | None]] = []
    joined, before = [], early  # what is missing without a hole, and how much too early the file is by now
    while inner:
        a, b = inner.pop(0)
        at, long = (a - 1) * piece - before, (b - a + 1) * piece
        if holes and len(holes) <= len(inner):  # not every place has one: it belongs to the nearer of this and the next
            following = (inner[0][0] - 1) * piece - before - long
            here = abs(holes[0][0] - at) <= abs(holes[0][0] - following)
        else:
            here = bool(holes)
        if here:
            spans.append(holes.pop(0))
        else:
            joined.append((at, long))
            before += long
    if runs[-1][1] == total and runs[-1][0] != 1:
        spans.append((end, None))
    return Gap(what, len(set(lost)), total, tuple(spans), early, tuple(joined))
