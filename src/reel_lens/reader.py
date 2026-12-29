"""Everything FFmpeg does with a media file, in a process of its own (see helper.py).

How much memory a file takes shows only while FFmpeg reads and decodes it, and nothing in the server can stop it there.
Where such a process doesn't start, the server reads files itself, as it did before there was one. Once one has begun,
only its answers count.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .frames import CoarseRest, Crop, Frame, MediaInfo, SceneSelection, TooMuch, TooSlow, UnsupportedFormat
from .gaps import Gap
from .helper import NEVER_BEGAN, TOO_LARGE, TOO_LATE, Ended, Failed, Helper, keep, no_room, serve, take
from .limits import MOST_BYTES, SYSTEM_BYTES, too_large, too_slow
from .log import log
from .long_audio import SAMPLE_RATE, Limit, Sound
from .sheets import Overview, Sheet

# How long the server waits, by the clock. Each is far more than the job takes on a slow computer or drive.
OPEN_SECONDS = 60.0
SCENES_SECONDS = 30.0  # the search ends itself after frames.SCAN_SECONDS, but not in the middle of a picture
SHEETS_SECONDS = 30.0  # the same with sheets.SECONDS
STILLS_SECONDS = 240.0  # most apps have given up on the call by then
READ_SECONDS = 600.0
# Reading a sound may take a quarter of its length, but no longer than for one of eight hours: 11.8 hours took 95 s on 4
# cores.
LONGEST_READ_S = 8 * 3600.0
BLOCK = 60 * SAMPLE_RATE  # samples of sound at a time, 4 MB

# Seen when an update, or cleaning uv's cache, took reel-lens away while the app was running.
NOT_STARTED = (
    "reel-lens can't start the process that reads media files any more. The file may be fine: restart the app that "
    "uses reel-lens, then try again."
)
NO_ROOM = (
    "The computer has no room for the process that reads media files just now ({}). The file may be fine: try again in a "
    "minute, or close other programs first."
)
ERRORS = {error.__name__: error for error in (TimeoutError, TooMuch, UnsupportedFormat)}  # any other is a ValueError


# --- in the server ---


def read_through(path: Path | str) -> None:
    """Like frames.read_through: once, before another program reads the file."""
    list(_ask(path, "read_through", READ_SECONDS))


def probe(path: Path | str) -> MediaInfo:
    """Like frames.probe."""
    [(info, _)] = _ask(path, "probe", OPEN_SECONDS)
    return MediaInfo(**info)


def pick_scenes(path: Path | str, duration: float, count: int, slowed: float = 1.0) -> SceneSelection | None:
    """Like frames.pick_scenes."""
    [(found, _)] = _ask(path, "pick_scenes", SCENES_SECONDS, duration, count, slowed)
    if not found:
        return None
    coarse = found.pop("coarse")
    return SceneSelection(**found, coarse=coarse and CoarseRest(**coarse))


def overview(
    path: Path | str,
    start: float,
    end: float,
    sheets: int,
    max_side: int,
    crop: Crop | None = None,
    short: bool = False,
    slowed: float = 1.0,
) -> Overview:
    """Like sheets.overview."""
    (facts, _), *made = _ask(
        path, "overview", SHEETS_SECONDS * slowed, start, end, sheets, max_side, crop, short, slowed
    )
    pages = [Sheet(jpeg=bytes(jpeg), **sheet) for sheet, jpeg in made]
    return Overview(pages, facts["gap"], facts["hole"] and tuple(facts["hole"]), facts["complete"], tuple(facts["once"]))


def extract_frames(path: Path | str, seconds: list[float], max_side: int, crop: Crop | None = None) -> list[Frame]:
    """Like frames.extract_frames. Raises TooSlow with the stills made so far."""
    made: list[Frame] = []
    try:
        for facts, jpeg in _ask(path, "extract_frames", STILLS_SECONDS, seconds, max_side, crop):
            made.append(Frame(jpeg=bytes(jpeg), **facts))
    except TooSlow:
        raise TooSlow(
            f"Decoding was stopped after {STILLS_SECONDS / 60:g} minutes, before all frames were ready. "
            "Ask for fewer frames at once.",
            made,
        ) from None
    return made


def data_ends(path: Path | str, duration: float) -> float | None:
    """Like cut_short.data_ends."""
    [(moment, _)] = _ask(path, "data_ends", OPEN_SECONDS, duration)
    return moment


def find_gap(path: Path | str, what: str, lost: list[int], total: int, duration: float | None) -> Gap:
    """Like gaps.find_gap."""
    [(found, _)] = _ask(path, "find_gap", READ_SECONDS, what, lost, total, duration)
    pairs = {name: tuple(map(tuple, found.pop(name))) for name in ("spans", "joined")}
    return Gap(**found, **pairs)


def load_audio(path: Path | str, limit: Limit | None = None):
    """The first audio track as 16 kHz mono, as much of it as the limit allows (8 hours without one): float32, the input
    Whisper expects, or float16 where it is too long for one go (see long_audio.py, also for when the limit changes)."""
    import numpy as np

    # It comes in blocks, so that the process holds no second copy of a long recording.
    limit = limit or Limit(8 * 3600)
    most_s = limit.seconds
    sound = Sound(limit)
    with closing(_ask(path, "load_audio", OPEN_SECONDS + min(most_s, LONGEST_READ_S) / 4, most_s)) as blocks:
        for _, samples in blocks:
            sound.add(np.frombuffer(samples, dtype=np.float32))
            if limit.seconds < most_s and sound.full:
                break  # the process would read on to the first limit
    return sound.whole()


_waiting: dict[str, Helper] = {}  # by file: started for load_audio, which mostly runs in another thread


@contextmanager
def sound_process(path: Path | str) -> Iterator[None]:
    """Start the process for load_audio now. It reads nothing before that, and ends with this block if nobody took it."""
    name = str(path)
    try:
        process = _start(name)
        if _waiting.setdefault(name, process) is not process:  # another call is about to read the same file
            process.close()
    except (OSError, Ended):
        pass  # load_audio tries it again, and tells why it can't
    try:
        yield
    finally:
        if left := _waiting.pop(name, None):
            left.close()


def _start(name: str) -> Helper:
    return Helper("reel_lens.reader", name, most=MOST_BYTES, system=SYSTEM_BYTES, unlimited=True)


def _ask(path: Path | str, job: str, seconds: float, *arguments) -> Iterator[tuple[Any, bytes | bytearray]]:
    """The results of a job. Raises what the job raised, PyAV's errors as ValueError, and TooMuch."""
    name = str(path)
    process = take(name) or (_waiting.pop(name, None) if job == "load_audio" else None)
    try:
        if not process:
            try:
                process = _start(name)
            except OSError as exc:
                raise TooMuch(NO_ROOM.format(exc.strerror) if no_room(exc) else NOT_STARTED) from exc
        yield from process.do(job, seconds, *arguments)
    except Failed as exc:
        raise ERRORS.get(exc.name, ValueError)(str(exc)) from None
    except Ended as exc:
        if exc.why == TOO_LATE:
            raise too_slow(seconds) from None
        if exc.why == TOO_LARGE:
            raise too_large() from None
        if exc.why != NEVER_BEGAN:
            log(f"the process that read a file ended with {exc}")
            unread = "FFmpeg can't read this file. If it plays locally, re-export it as MP4."
            raise TooMuch(unread if process.begun else NOT_STARTED) from None
        log(f"no process of its own for reading a file, so the server reads it: {exc}")
        yield from _do(name, job, *arguments)
    finally:
        # After read_through and load_audio comes another file or a long time without one.
        if process and job in ("read_through", "load_audio"):
            process.close()
        elif process:
            keep(name, process)


# --- in the process ---


def _do(path: str, job: str, *arguments) -> Iterator[tuple[Any, bytes]]:
    """Do a job: each result in a form JSON has, and the picture or sound that belongs to it."""
    from . import frames

    if job == "read_through":
        frames.read_through(path)
    elif job == "probe":
        yield asdict(frames.probe(path)), b""
    elif job == "data_ends":
        from .cut_short import data_ends

        yield data_ends(path, *arguments), b""
    elif job == "find_gap":
        from .gaps import find_gap

        yield asdict(find_gap(path, *arguments)), b""
    elif job == "pick_scenes":
        found = frames.pick_scenes(path, *arguments)
        yield found and asdict(found), b""
    elif job == "overview":
        from .sheets import overview

        found = overview(path, *arguments)
        yield {"gap": found.gap, "hole": found.hole, "complete": found.complete, "once": found.once}, b""
        for sheet in found.sheets:
            yield {name: value for name, value in vars(sheet).items() if name != "jpeg"}, sheet.jpeg
    elif job == "extract_frames":
        for frame in frames.stills(path, *arguments):
            yield {name: value for name, value in vars(frame).items() if name != "jpeg"}, frame.jpeg
    elif job == "load_audio":
        from .transcribe import decode_audio

        for samples in _blocks(decode_audio(path, *arguments)):
            yield None, samples.view("uint8")


def _blocks(parts: Iterator) -> Iterator:
    """Arrays, joined to at least BLOCK numbers: a decoder gives about a thousand at a time."""
    import numpy as np

    waiting, count = [], 0
    for part in parts:
        waiting.append(part)
        count += len(part)
        if count >= BLOCK:
            yield np.concatenate(waiting)
            waiting, count = [], 0
    if waiting:
        yield np.concatenate(waiting)


def main() -> None:
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # NumPy sets aside 40 MB for each, and nothing here needs them
    import av  # before serve() says that the process has begun: without FFmpeg it is of no use

    path = sys.argv[3]
    # FFmpeg says for some damaged parts of a file that it has no memory, and the jobs go on without them.
    serve(lambda *job: _do(path, *job), (av.FFmpegError, OSError, ValueError), every_memory_error=False)


if __name__ == "__main__":
    from reel_lens import reader as this  # not the copy named __main__, whose classes are others

    this.main()
