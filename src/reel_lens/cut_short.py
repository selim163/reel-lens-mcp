"""Finds out when a file ends before the length it states: an interrupted copy, download or recording.

Such a file plays, and reel-lens showed its frames and text without a word about the missing rest.
"""

from __future__ import annotations

import time
from pathlib import Path

from . import reader
from .frames import file_start, open_media, video_stream
from .log import log

# These write the length into the file. In others FFmpeg works it out from the size or from the last packet, so a
# file that was cut short looks like a shorter one, and an MP3 with a varying bit rate like one that was cut short.
STATES_LENGTH = ("mov", "matroska", "avi", "asf", "flv", "wav", "flac")
# Tracks seldom end together, and some programs round the length up.
LEAST_MISSING = 3.0
LEAST_SHARE = 0.03
SEARCH_SECONDS = 2.0
STEPS = 6  # halvings before reading on: a 64th of the length is left to read


def data_ends(path: Path, duration: float) -> float | None:
    """When the data of the file ends if that is well before `duration`, its length as probe() gives it; else None.

    Only a look near the stated end in a whole file. None as well when it takes too long or nothing can be told:
    a wrong "incomplete" would be worse than none.
    """
    import av

    try:
        with open_media(path) as container:
            return _search(container, duration)
    except (av.FFmpegError, OSError, ValueError):
        return None


def _search(container, duration: float) -> float | None:
    import av

    if container.format.name.split(",")[0] not in STATES_LENGTH:
        return None
    missing = max(LEAST_MISSING, duration * LEAST_SHARE)
    track = video_stream(container) or next(iter(container.streams.audio), None)
    if track is None:
        return None
    start = float(file_start(track))
    deadline = time.monotonic() + SEARCH_SECONDS

    def times(moment: float):
        """When each packet ends, from the keyframe before `moment` to the end of the data. Not when it starts: a
        single picture can stay for the whole length."""
        try:
            container.seek(round((start + moment) * av.time_base))
            for packet in container.demux():
                if time.monotonic() > deadline:
                    raise TimeoutError
                if packet.pts is not None:
                    yield float((packet.pts + (packet.duration or 0)) * packet.time_base) - start
        except av.FFmpegError:
            return  # The data ends here, or cannot be read from here on.

    def goes_on_at(moment: float) -> bool:
        return any(at >= moment for at in times(moment))

    try:
        if goes_on_at(duration - missing):
            return None
        low, high = 0.0, duration - missing
        for _ in range(STEPS):
            middle = (low + high) / 2
            if goes_on_at(middle):
                low = middle
            else:
                high = middle
        end = max(times(low), default=0.0)
    except TimeoutError:
        return None
    return end if 0 < end < duration - missing else None


def shortened(path: Path, duration: float, expected: float | None) -> tuple[float, float | None]:
    """How long the file really lasts, and the length it should have if that is clearly more.

    `duration` is the length the file states, `expected` the one its site gives.
    """
    try:
        ends = reader.data_ends(path, duration)
    except (OSError, ValueError) as exc:
        log(f"nobody could look where the data of a file end: {exc}")
        ends = None
    should = max(duration, expected or 0)
    lasts = duration if ends is None else ends
    return lasts, should if should - lasts >= max(LEAST_MISSING, should * LEAST_SHARE) else None
