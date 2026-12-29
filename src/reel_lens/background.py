"""Transcriptions that go on after the call that asked for them has answered.

An app stops waiting for a tool call after 30 seconds or a few minutes and tells no server how long that is,
while Whisper needs minutes for a long video on a CPU. So a transcription runs in a thread of its own, and a
call takes what is there when its time is up (`Settings.reply_seconds`): the whole transcript, or the text so
far. The report says what is missing and how to get it, and the next call follows the same run. It begins before the call
makes the still frames, which takes one to several seconds.

A call the app has cancelled changes nothing for the run: MCP cannot stop a tool's thread, and the next call
is likely to ask for the same file. A run nobody asks about any more ends by itself (`ABANDON_S`).

A long recording is heard in pieces, and a run that ends early keeps those it has finished: the next call goes on
behind them. They also go to the disk (transcribe.pieces_on_disk), in a file of their own that nobody takes for a
whole transcript, because the run ends with the server, and apps end that whenever they are closed. The transcript of
a short clip starts anew then.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TypeVar

from .config import Settings
from .download import drop_frames
from .log import log
from .reader import sound_process
from .transcribe import (
    Abandoned,
    Progress,
    Stopped,
    Transcript,
    cache_path,
    finished,
    following,
    more_fits,
    normalize_language,
    pieces_on_disk,
)

# A call waits at least this long for text, however long the download and the pictures took: a transcript from
# the cache is there at once, that of a short clip within seconds.
MIN_WAIT_S = 4.0
# A run nobody has asked about for this long ends at its next line: the user may have closed the chat. An app
# that wants the rest asks within seconds.
ABANDON_S = 600.0
# A finished transcript stays here this long after the last question about it. Most are in the cache too, but
# not one with places nobody checked (see transcribe._transcribe), whose rest must not cost a second run.
KEEP_S = 600.0
# How long the pieces of a long recording wait here for the next call, when the run ended early or the memory was not
# enough for all of it. They are text only, and as old as a downloaded video gets by default. Those on the disk wait as
# long as any transcript, but not every cache can be written to.
KEEP_PIECES_S = 24 * 3600.0

T = TypeVar("T")


@dataclass(frozen=True)
class Unfinished:
    """What a transcription has when a call's time is up."""

    # None: no text yet, because the model is loading or downloading, nobody has spoken so far, or another
    # reel-lens server is busy with this file.
    text: Transcript | None = None
    # `text` holds everything up to here, in seconds.
    reached: float = 0.0
    # Seconds heard behind that, by the runs that work on later parts at the same time.
    ahead: float = 0.0
    # Seconds since Whisper started to listen.
    listening_s: float = 0.0
    # The text goes to the end; only the check for speech it left out is still running.
    checking: bool = False
    # Where the transcript will stop although the sound goes on.
    stopped: Stopped | None = None
    # No text yet, because the site's subtitles are being compared with the sound.
    comparing: bool = False


@dataclass
class _Job:
    media: Path
    model: str
    language: str | None
    asked: float  # when a call last asked about it or stopped waiting for it, a time.monotonic() time
    waiting: int = 0  # calls that wait for it at the moment
    done: threading.Event = field(default_factory=threading.Event)
    progress: Progress = field(default_factory=Progress)
    result: Transcript | None = None
    error: BaseException | None = None


_jobs: dict[str, _Job] = {}
_guard = threading.Lock()


def follow(
    run: Callable[..., Transcript], media: Path, settings: Settings, language: str | None, until: float
) -> Transcript | Unfinished:
    """The transcript that run(media, settings, language) makes, or what it has at `until` (time.monotonic()).

    Raises what `run` raised, once: the call after that one tries again.
    """
    language = normalize_language(language)
    key = str(cache_path(settings, media, language))
    while True:
        now = time.monotonic()
        with _guard:
            job = _running(key, run, media, settings, language)
            job.waiting += 1
        job.done.wait(max(MIN_WAIT_S, until - now))
        with _guard:
            job.asked = time.monotonic()
            job.waiting -= 1
        if not job.done.is_set():
            return _so_far(job.progress, settings)
        if job.result is not None and job.result.unchecked is not None:
            return job.result
        with _guard:  # an error, or a check that failed: nothing to keep but the pieces heard before
            if _jobs.get(key) is job:
                del _jobs[key]
                if job.result is None and job.progress.heard_to:
                    # This call tells the error, the next one goes on. `waiting` counts for the job that has ended.
                    _jobs[key] = replace(job, error=Abandoned(), waiting=0)
        if job.result is not None:
            return job.result
        if not isinstance(job.error, Abandoned):
            raise job.error
        # It ended for want of questions just before this one came, so it starts anew.


@contextmanager
def expected(media: Path, settings: Settings, language: str | None) -> Iterator[None]:
    """For the time until begun(): has the process that will read the sound start now, if the transcript is still to be made.
    That takes 0.1 s or more, and it opens nothing before the transcription asks it to."""
    try:
        cached_file = cache_path(settings, media, normalize_language(language))
        wanted = str(cached_file) not in _jobs and finished(cached_file, settings) is None
    except Exception:  # follow() meets the same, and tells it
        wanted = False
    with sound_process(media) if wanted else nullcontext():
        yield


@contextmanager
def begun(run: Callable[..., Transcript], media: Path, settings: Settings, language: str | None) -> Iterator[bool]:
    """Has the transcription for which the call will wait with follow() begin now, while it still does something else.
    Gives whether Whisper keeps the computer busy meanwhile: not where the transcript is in the cache.

    When that fails, the call ends with its error, and nobody waits. Then the transcription ends before Whisper loads, or at
    its next line, unless another call has asked for it, too."""
    try:
        language = normalize_language(language)
        cached_file = cache_path(settings, media, language)
        key, busy = str(cached_file), finished(cached_file, settings) is None
        with _guard:
            before = _jobs.get(key)
            job = _running(key, run, media, settings, language)
            job.asked = before.asked if before else -math.inf
            job.waiting += 1
    except Exception as exc:  # follow() meets the same, and tells it with what the call has by then
        log(f"the transcription could not begin early: {exc!r}")
        yield False
        return
    try:
        yield busy
    finally:
        with _guard:
            job.waiting -= 1


def _running(key: str, run: Callable[..., Transcript], media: Path, settings: Settings, language: str | None) -> _Job:
    """The job for this file, which starts now if there is none or it can go on. The caller holds _guard."""
    now = time.monotonic()
    for other, old in list(_jobs.items()):
        if old.done.is_set() and not old.waiting and now - old.asked > (KEEP_PIECES_S if _has_pieces(old) else KEEP_S):
            del _jobs[other]
    job = _jobs.get(key)
    if job is None or (job.done.is_set() and (_goes_on(job) or more_fits(job.result, settings))):
        before = job.progress.rest() if job is not None else Progress()
        job = _jobs[key] = _start(run, media, settings, language, before)
    return job


def _goes_on(job: _Job) -> bool:
    """Whether the job ended early, its error is told, and the next one can go on behind the pieces it has."""
    return isinstance(job.error, Abandoned) and bool(job.progress.heard_to)


def _has_pieces(job: _Job) -> bool:
    """Whether a finished job holds pieces of a long recording that are nowhere else, because it ended early or was cut."""
    return bool(job.progress.heard_to) and (job.result is None or job.result.stopped is not None)


def within(seconds: float, work: Callable[[], T]) -> T | None:
    """What work() gives, or None when it takes longer than `seconds` or fails.

    No limit on a read ends a server that sends a byte now and then before its answer begins, so the wait ends here.
    The work may go on by itself: its thread is a daemon, and ends with the server at the latest."""
    given: list[T] = []

    def run() -> None:
        try:
            given.append(work())
        except Exception as exc:  # whatever it was for is done without it
            log(f"gave up on a fetch: {exc!r}")

    thread = threading.Thread(target=run, name="reel-lens fetch", daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        log(f"gave up on a fetch after {seconds:g} s")
    return given[0] if given else None


def language_asked(media: Path, settings: Settings, language: str | None) -> str | None:
    """The language the transcription was asked for whose rest a call wants.

    The call may leave out the language, or name the one Whisper found by itself, because the report tells
    it. Taken at its word, either would start a second run."""
    if language is None:
        media = media.resolve()
        with _guard:
            asked = [j.language for j in _jobs.values() if j.media == media and j.model == settings.whisper_model]
        return None if None in asked or not asked else asked[-1]
    named, detected = cache_path(settings, media, language), cache_path(settings, media, None)
    with _guard:
        if str(named) in _jobs:
            return language
        job = _jobs.get(str(detected))
    if finished(named, settings) is not None:
        return language
    found = (job.result or job.progress) if job is not None else finished(detected, settings)
    if found is None and pieces_on_disk(named) is None:
        found = pieces_on_disk(detected)
    if isinstance(found, Transcript) and found.source:
        return language  # the report says that naming it gets Whisper's own text instead of the site's
    return None if found is not None and found.language == language else language


def _start(
    run: Callable[..., Transcript], media: Path, settings: Settings, language: str | None, before: Progress
) -> _Job:
    job = _Job(media.resolve(), settings.whisper_model, language, asked=time.monotonic(), progress=before)
    job.progress.wanted = lambda: job.waiting > 0 or time.monotonic() - job.asked <= ABANDON_S

    def work() -> None:
        following.set(job.progress)  # a thread starts with a context of its own
        try:
            job.result = run(media, settings, language)
        except BaseException as exc:  # for the call that waits, or else for the next one
            if isinstance(exc, Abandoned):
                asked = "whose call failed" if job.asked == -math.inf else f"nobody has asked about for {ABANDON_S / 60:g} minutes"
                log(f"stopped a transcription {asked}")
            else:  # here and not only where it is told, because maybe no call ever asks for it
                log(f"transcription failed: {exc!r}")
            drop_frames(exc)  # they hold the sound of the whole video, and the error may stay for hours
            job.error = exc
        finally:
            job.done.set()

    threading.Thread(target=work, name="reel-lens transcription", daemon=True).start()
    return job


def _so_far(progress: Progress, settings: Settings) -> Unfinished:
    if progress.whole is not None:
        return Unfinished(progress.whole, reached=progress.whole.segments[-1].end, checking=True)
    checking = progress.heard_all  # read first: it never turns true before the last segment is there
    segments = list(progress.segments)
    if not segments:
        return Unfinished(stopped=progress.stopped, comparing=progress.comparing)
    missed = progress.missed if checking else []
    return Unfinished(
        Transcript(progress.language, progress.language_probability, settings.whisper_model, segments, missed),
        reached=segments[-1].end,
        ahead=progress.ahead(),
        listening_s=time.monotonic() - progress.began,
        checking=checking,
        stopped=progress.stopped,
    )
