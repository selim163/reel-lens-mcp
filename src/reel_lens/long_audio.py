"""Long sound: heard in pieces, so that an hour takes no more memory than ten minutes and a break loses little.

faster-whisper prepares the whole sound at once: with the model small that took 3.6 GB for an hour and 9.7 GB for three
(measured in December 2026 with 1.2.1). A computer with 8 or 16 GB swaps or gives up. So Whisper gets a long
recording in pieces of at most LONGEST_S, each cut off in a pause, and what a piece gave is kept (transcribe.Progress).
faster-whisper itself runs as it is. Where several parts are heard at a time (streams.py), parts() cuts smaller.

The sound of a long recording waits for its turn as half-precision numbers (Sound), 115 MB per hour. Where the computer
has too little free memory for all of it, only as much is read as fits (seconds_that_fit). With the model small, 11.8
hours took 2.7 GB most of the time and 3.7 GB for half a minute, with four parts heard at a time.
"""

from __future__ import annotations

import ctypes
import math
import os
import sys
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from weakref import WeakValueDictionary

from .log import log

SAMPLE_RATE = 16000
# The longest sound Whisper gets at once. As long as the check for missed speech goes (transcribe.CHECK_MAX_S).
LONGEST_S = 600.0
# How far from its place a cut may move to find a pause.
REACH_S = 60.0
# A pause that is safe to cut in: the voice check hears less than this probability of speech, for this long. A real
# recording of three hours with many speakers had one in each of 87 stretches of two minutes, the shortest 0.8 s.
# Measured on real voices in six languages, one after another almost without a gap, with noise, music or other voices
# mixed in, at 1989 places: no cut fell inside speech with noise as loud as the speech, or with music at half its
# loudness or less (1 % just below that, 9 % with music as loud as the speech). Where others talk as loud as the speaker,
# 95 % of the places have no such pause. What Whisper's own filter takes for one (0.35) put up to 25 % inside speech.
NO_VOICE = 0.2
PAUSE_MS = 500
QUIET_S = 0.2  # without such a pause, the quietest moment of this length
# Where several parts are heard at a time (streams.py), a piece is cut into four of them, or into two if they would get
# shorter than this, and into none if those would: 5 minutes of sound make four parts, 2:30 minutes two.
SHORTEST_PART_S = 75.0
PART_REACH_S = 30.0  # how far a cut between them may move to find a pause

# Memory for Whisper's work besides the model: for sound of up to SHORT_S, and for a whole piece. Measured with the
# models tiny (459 and 613 MB) and small (406 and 555 MB), rounded up.
SHORT_S = 300.0
SHORT_BYTES = 500 * 2**20
PIECE_BYTES = 750 * 2**20
# Windows and macOS don't end a program that takes much memory: they refuse it more, or make room on the disk. So up to
# this length nobody looks there how much is free. The minute is for a video from a link, which may be a little longer
# than its page says (config.LENGTH_SLACK_S). On every system a sound gets the memory for this length first, and for all
# it may have only when it turns out longer: Windows counts memory when it is asked for, also for a sound of 11 minutes.
UNWATCHED_S = 4 * 3600.0 + 60
# What a longer sound leaves free: Claude Desktop runs two servers, which don't know of each other, and what the other
# one adds to a recording of 12 hours at the same moment is 0.92 GB.
OTHER_SERVER_BYTES = 2**30
PROC = Path("/proc")
GROUPS = Path("/sys/fs/cgroup")
M_ARENA_MAX = -8  # from glibc's malloc.h


@dataclass
class Limit:
    """How much of a sound is heard, and what sets the limit (transcribe.Stopped.reason). Sound lowers it when the memory
    is not enough after all."""

    seconds: float
    reason: str = "length"
    model_bytes: int = 0  # of a model that has to be loaded for it


class _Filling:
    """How many samples are still to come into a block for more than UNWATCHED_S."""

    left = 0


# These blocks, as long as somebody holds them: several long recordings may wait for their turn at once.
_long_ones: WeakValueDictionary[_Filling, Any] = WeakValueDictionary()
_long_ones_lock = threading.RLock()


class Sound:
    """Collects the samples of a recording, as many as the limit allows: as they are for sound that is heard in one go,
    and for a longer one as half-precision numbers in one block, with a relative error of 0.05 %."""

    def __init__(self, limit: Limit):
        self.limit = limit
        self.most = int(limit.seconds * SAMPLE_RATE)
        self.length = 0
        self._parts: list = []
        self._block = None
        self._filling = _Filling()

    @property
    def full(self) -> bool:
        return self.length >= self.most

    def add(self, samples) -> None:
        import numpy as np

        samples = samples[: self.most - self.length]
        end = self.length + len(samples)
        if self._block is None and end > LONGEST_S * SAMPLE_RATE:
            # The system hands out the memory only when it is written to.
            self._block = np.empty(min(max(end, int(UNWATCHED_S * SAMPLE_RATE)), self.most), dtype=np.float16)
            if self._parts:
                np.concatenate(self._parts, out=self._block[: self.length], casting="same_kind")
            self._parts = []
        elif self._block is not None and end > len(self._block):
            self._grow()
            samples = samples[: self.most - self.length]
            end = self.length + len(samples)
        if self._block is None:
            self._parts.append(samples)
        else:
            self._block[self.length : end] = samples
        self.length = end
        self._filling.left = self.most - end

    def _grow(self) -> None:
        """Take the memory for all the sound may have. Where that is no longer enough, because of other recordings for
        example, or the system refuses it, the sound ends earlier, and what is there of it stays."""
        import numpy as np

        with _long_ones_lock:
            has = len(self._block)
            fits = seconds_that_fit(self.limit.model_bytes, self._block.nbytes)
            most = int(max(has, min(self.most, fits * SAMPLE_RATE)))
            if most > has:
                try:
                    longer = np.empty(most, dtype=np.float16)
                except MemoryError:
                    most = has
                else:
                    longer[: self.length] = self._block[: self.length]
                    self._block = _long_ones[self._filling] = longer
                    self._filling.left = most - self.length
            if most < self.most:
                self.most = most
                self.limit.seconds, self.limit.reason = most / SAMPLE_RATE, "memory"

    def whole(self):
        """float32, the input Whisper expects, or float16 for a sound that is longer than one piece."""
        import numpy as np

        if self._block is not None:
            with _long_ones_lock:
                counted = _long_ones.pop(self._filling, None) is not None  # numpy resizes no array others refer to
                self._block.resize(self.length, refcheck=False)  # gives the rest back
                self._filling.left = 0
                if counted:
                    _long_ones[self._filling] = self._block
            return self._block
        return np.concatenate(self._parts) if self._parts else np.zeros(0, dtype=np.float32)


def pieces(audio, begin: int = 0) -> Iterator[tuple[int, int]]:
    """The sound from `begin` on as (start, end) in samples, in pieces of at most LONGEST_S and about the same length.

    It looks for a cut only when somebody asks for the next piece, so that the first words don't wait for it."""
    longest = int(LONGEST_S * SAMPLE_RATE)
    while (rest := len(audio) - begin) > longest:
        share = rest / math.ceil(rest / longest)
        start = begin + int(share - REACH_S * SAMPLE_RATE)
        end = start + _pause(audio[start : begin + int(min(share + REACH_S * SAMPLE_RATE, longest))])
        yield begin, end
        begin = end
    if begin < len(audio):
        yield begin, len(audio)


def parts(audio, begin: int = 0) -> Iterator[tuple[int, int]]:
    """pieces(), each cut into parts of about the same length, but only where somebody pauses, else a part gets longer.

    It looks for a cut only when somebody asks for the next part, as pieces() does."""
    for start, end in pieces(audio, begin):
        count = next((count for count in (4, 2) if end - start >= count * SHORTEST_PART_S * SAMPLE_RATE), 1)
        reach = min(PART_REACH_S * SAMPLE_RATE, 0.4 * (end - start) / count)
        places = [start + (end - start) * number / count for number in range(1, count)]
        for place in places:
            first = round(place - reach)
            pause = _safe_pause(audio[first : round(place + reach)].astype("float32"))
            if pause is not None:
                yield start, first + pause
                start = first + pause
        yield start, end


def _safe_pause(audio) -> int | None:
    """The middle of the longest pause, None if nobody pauses (loud music, others talking behind)."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    # The first two by position, because faster-whisper 1.1.0 names them onset and offset.
    options = VadOptions(NO_VOICE, NO_VOICE, min_speech_duration_ms=0, min_silence_duration_ms=PAUSE_MS, speech_pad_ms=0)
    voices = get_speech_timestamps(audio, options)
    # The voice check needs a moment to hear that somebody is in the middle of a word: the first second is no pause.
    ends = [SAMPLE_RATE, *(voice["end"] for voice in voices)]
    starts = [*(voice["start"] for voice in voices), len(audio)]
    length, middle = max((start - end, (start + end) // 2) for end, start in zip(ends, starts, strict=True))
    return middle if length >= PAUSE_MS * SAMPLE_RATE // 1000 else None


def _pause(audio) -> int:
    """The middle of the longest pause, or the quietest moment if there is none."""
    import numpy as np

    audio = audio.astype(np.float32)
    try:
        pause = _safe_pause(audio)
        if pause is not None:
            return pause
    except Exception as exc:  # a cut in the wrong place costs a word, no cut the transcript
        log(f"long audio: cutting at the quietest moment, because the voice check failed: {exc!r}")
    size = int(QUIET_S * SAMPLE_RATE)
    loudness = np.square(audio[: len(audio) // size * size]).reshape(-1, size).mean(axis=1)
    return int(loudness.argmin()) * size + size // 2


def seconds_that_fit(model_bytes: int, held: int = 0) -> float:
    """How much sound the free memory is enough for when a model of this size has to be loaded for it; 0: for none.
    `held`: what this sound has taken already, in bytes."""
    free = free_memory()
    if free is not None:
        fits = _enough_for(free + held - model_bytes)
        if fits <= UNWATCHED_S:
            return fits
    return max(UNWATCHED_S, _enough_for(_free_for_a_long_one(free, held) - model_bytes))


def _free_for_a_long_one(free: int | None, held: int) -> int:
    """What a sound of more than UNWATCHED_S may take, with Whisper, next to the others of that kind."""
    from . import doctor  # not at the start of the server: it needs a moment

    with _long_ones_lock:
        # Not items(): a recording somebody lets go of in another thread at that moment would break it off.
        others = [(kept.key.left * 2, block.nbytes) for kept in _long_ones.valuerefs() if (block := kept()) is not None]
    if free is None and sys.platform == "win32":
        has = doctor.windows_memory()
        free = has[1] if has else 0
    if free is None:  # macOS makes room by itself and doesn't say how much: a quarter of all is for them together
        return (doctor._memory() or 0) // 4 - sum(size for _, size in others)
    return free + held - OTHER_SERVER_BYTES - sum(left for left, _ in others)


def _enough_for(free: int) -> float:
    if free < SHORT_BYTES:
        return 0
    if free < PIECE_BYTES:
        return SHORT_S
    return LONGEST_S + (free - PIECE_BYTES) / (2 * SAMPLE_RATE)


def free_memory(swap: bool = True) -> int | None:
    """What this process can still take before Linux ends it without a word, in bytes, or, without `swap`, before the
    memory of programs moves to the disk.

    None where that is unknown, and on other systems: Windows refuses memory with an error, which reaches the report,
    and macOS makes room by itself."""
    try:
        about = dict(line.split(":", 1) for line in (PROC / "meminfo").read_text(encoding="ascii").splitlines())
        kinds_free = ("MemAvailable", "SwapFree") if swap else ("MemAvailable",)
        free = sum(int(about[name].split()[0]) * 1024 for name in kinds_free)
        groups = (PROC / "self/cgroup").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError, KeyError):
        return None
    for line in groups:
        _, kinds, own = line.split(":", 2)
        if not kinds:  # version 2 of the control groups
            top, names, prefix = GROUPS, ("memory.max", "memory.current"), ""
        elif "memory" in kinds.split(","):
            top, names, prefix = GROUPS / "memory", ("memory.limit_in_bytes", "memory.usage_in_bytes"), "total_"
        else:
            continue
        folder = top / own.lstrip("/")
        # A limit further up holds as well. A container may see its own group as the top one.
        for group in [folder, *folder.parents]:
            if not group.is_relative_to(top):
                break
            try:
                limit, used = (int((group / name).read_text(encoding="ascii")) for name in names)
                stat = dict(entry.split() for entry in (group / "memory.stat").read_text(encoding="ascii").splitlines())
                files = sum(int(stat.get(f"{prefix}{name}", 0)) for name in ("active_file", "inactive_file"))
            except (OSError, ValueError):  # no such group here, or "max"
                continue
            free = min(free, limit - used + files)  # the system drops read files when it needs the room
    return free


def share_heaps() -> None:
    """Keep the C library of most Linux systems from giving every thread a heap of its own, each as large as it ever was:
    ten minutes of sound heard in four runs at a time took 2.6 GB, and 1.7 GB with four heaps for all threads, in the
    same time (model small, December 2026). It has no effect once there are more than eight, so before Whisper begins."""
    if sys.platform == "linux" and "MALLOC_ARENA_MAX" not in os.environ:
        try:
            ctypes.CDLL(None).mallopt(M_ARENA_MAX, 4)
        except (OSError, AttributeError):  # another C library
            pass


def give_back() -> None:
    """Return freed memory to the system. The C library of most Linux systems keeps it: after a piece heard with the small
    model 420 MB, which the next piece then needed on top."""
    if sys.platform == "linux":
        try:
            ctypes.CDLL(None).malloc_trim(0)
        except (OSError, AttributeError):  # another C library
            pass
