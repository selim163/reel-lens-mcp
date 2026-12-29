"""Which sounds and what music a video has, and when (the line "Sounds heard" of the report), and whether there is
a voice where Whisper was unsure.

Whisper writes down words and nothing else, so an AI could not say whether an audience laughs or when the
music starts. A small recogniser listens for the kinds in KINDS: CED-tiny (6 MB, trained on AudioSet), run with
onnxruntime, which faster-whisper brings along. models.py downloads it once and names its origin and licence.

Measured in December 2026 on 970 AudioSet clips of 10 s that had no part in choosing the kinds and their
limits: 88 % of the sounds it names are there, and it finds 60 % of them (music 95 %, laughter 37 %). It
takes 0.2 s per minute of speech on 4 CPU cores and 0.4 s per minute of music. In a test with 10 videos of a
minute each, an AI asked for the sounds got 58 % of them right with the line and 5 % without.

Every one of those clips has a sound in it. Hours of talk have few, so a rare mistake adds up there: in 42 hours of
meetings, lectures and podcasts in eleven languages the first version named singing 9 times an hour and birds 3
times, mostly by mistake. What stops that (the classes left out of KINDS, SPEECH_SHARE, AROUND_SHARE) was found in 14
of these hours, but for two details. In the other 28 singing is named 6 times instead of 229, birds 5 instead of 40.

Text Whisper is unsure about is often invented over music, but just as often somebody speaks or sings there.
The recogniser tells the two apart: of 26 clips without a voice and 35 with one that the report used to call
"probably music and little or no speech", it takes 2 of the first ("Oh", "Mm-hmm") and all of the second for a voice.

It never costs a transcript: without the model, without a connection or after any error the report is the one
without this line, and unsure text is judged as before.
"""

from __future__ import annotations

import math
import time
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path

from . import streams
from .log import log
from .models import SOUND_MODEL, FetchPolicy, ensure_model

SAMPLE_RATE = 16000
MODEL_FILE = "model.int8.onnx"


def _numbers(text: str) -> tuple[int, ...]:
    """ "1 4-6" as (1, 4, 5, 6)."""
    ends = [part.split("-") for part in text.split()]
    return tuple(n for part in ends for n in range(int(part[0]), int(part[-1]) + 1))


# Kind -> (score from which on it is named, the numbers of its classes among AudioSet's 527). Every limit was
# chosen on other clips so that 87 % of the kind's hits were right there. Kinds that did not get there are left
# out, because a wrong sound is worse than none: crying, screaming, whispering, crowd, cat, insects, car horn,
# telephone, fire, typing, door, glass, footsteps. So are bells, of which only 9 of 17 were right on the new clips.
# Seven classes belong to a kind by their names and are left out, because in long talk they stand for the talk itself:
# "Chuckle, chortle" (21), "Mantra" (31: an even voice), "Male singing" (32: a drawn-out "uh"), "Beatboxing" (218:
# breath and lips at the microphone), and "Bird" (111), "Pigeon, dove" (115) and "Coo" (116: murmuring, an echo).
# Real laughter, singing, music and birds have other classes too. Many birds don't, see BIRD_OR_TALK.
KINDS: dict[str, tuple[float, tuple[int, ...]]] = {
    "applause": (0.15, _numbers("61 63 67")),
    "laughter": (0.1, _numbers("16-20")),
    "coughing or sneezing": (0.35, _numbers("47-49")),
    "singing": (0.05, _numbers("27-30 33-37 254-255")),
    "music": (0.25, _numbers("137-177 179-199 208-217 219-253 256-282")),
    "dog": (0.65, _numbers("74-80")),
    "bird": (0.2, _numbers("112-114 117-121")),
    "poultry": (0.5, _numbers("98-107")),
    "farm animal": (0.8, _numbers("86-97")),
    "vehicle or engine": (0.7, _numbers("300-301 304-307 311-317 320-322 326-327 342-344 346 348-353")),
    "train": (0.3, _numbers("328-334 403 492")),
    "aircraft": (0.45, _numbers("335-340")),
    "siren or alarm": (0.35, _numbers("310 319 323-325 388 395-400")),
    "gunshot or explosion": (0.4, _numbers("426-436 466")),
    "water": (0.25, _numbers("125 288-295 297 303 370-372 374 444-446 448-453")),
    "wind or thunder": (0.2, _numbers("283-287")),
    "tools or machine": (0.3, _numbers("345 347 369 373 377 382 404-405 411-412 415 418-425")),
}
SPEECH = tuple(range(6))
# These three count for a bird where they are stronger than speech, window and surroundings added up. Without them
# 29 of 113 birds in 1927 clips were found, with them 44, and in 51 hours of talk they made two more reports.
BIRD_OR_TALK = (111, 115, 116)
# Singing also has to be at least this strong next to speech, the scores of the window and its surroundings added up.
# That is what makes its low limit possible, with which 65 % of the singing in the clips is found instead of 49 %.
SPEECH_SHARE = 0.5
# Or it goes on while somebody speaks: with this limit, and NEAR_SHARE of it in the window and in its surroundings.
# Without this way in, of 160 songs with speech over them just as loud, 5 were found instead of 31.
SUNG_UNDER_SPEECH = 0.1
# Kinds that go on for a while: what the AROUND_S with the window in their middle must reach by themselves, as a share
# of the limit. In talk, a window with nothing of the sound around it is mostly a mistake: of 19 times "music" that
# this drops in 27 hours, two other recognisers heard no music in 17. In videos with music running quietly under the
# talk it also drops real music (14 of 19 times in 9 other hours), but they have it named elsewhere.
AROUND_SHARE = {"music": 0.75, "bird": 0.25}
# Speech and singing: from this score on, somebody's voice is in the window. The scores of the window alone.
VOICE = (*SPEECH, *_numbers("27-37 254-255"))
VOICE_LIMIT = 0.1
# The recogniser hears WINDOW_S at a time, every STEP_S. Half of a score comes from the AROUND_S with the window
# in their middle: with the window alone 46.9 % of the sounds were found, with both 49.9 %.
WINDOW_S = 4
STEP_S = 2
AROUND_S = 10
# But the window itself must reach this share of a kind's limit, or a loud sound would be named up to 6 s before it
# starts and after it ends. In 161 self-made videos of a minute each, one time in ten was off by 6 s or more without
# this rule and by 3 s with it, and nearly as many sounds were found (59.6 instead of 60.4 %). At half of the limit
# complete silence next to music still counted as music.
NEAR_SHARE = 0.75
# Two hits of a kind this close together are one: applause has gaps.
GAP_S = 6
# Windows per run, so that a long video needs no more memory than a short one. The model's numbers are small integers
# scaled for a whole run, so a score near a limit can fall on the other side with another BATCH. In 81 minutes with 1, 4
# and 16 windows per run as many sounds were found (58 %) and right (86 %).
BATCH = 8
RUN_BYTES = 60 * 1024**2  # what each of several runs at a time needs

# The model's input: 64 mel bands over FFT_SIZE samples every HOP samples, in decibels, at most FLOOR_DB below the
# loudest value of the window.
FFT_SIZE = 512
HOP = 160
FRAMES_PER_S = SAMPLE_RATE // HOP
BANDS = 64
FLOOR_DB = 120

# The file has 6 MB. It is not worth a long wait: a connection that brings less than 1 MB in 10 s, twice, is left
# alone for RETRY_S. What has arrived stays, and the next try goes on from there.
POLICY = FetchPolicy(window_s=10.0, attempts=2, max_wait_s=5.0)
RETRY_S = 600.0
_no_model_until = 0.0
_clock = time.monotonic


@dataclass(frozen=True)
class Sound:
    """One of KINDS, heard from start to end (seconds)."""

    kind: str
    start: float
    end: float


@dataclass(frozen=True)
class Heard:
    sounds: list[Sound]  # kind by kind in the order of KINDS
    voice: list[bool]  # per window

    def voice_between(self, start: float, end: float) -> bool:
        """Is a voice in one of the windows that overlap this time?"""
        return any(there and STEP_S * n < end and STEP_S * n + WINDOW_S > start for n, there in enumerate(self.voice))


def open_model(models_root: Path):
    """The recogniser for hear(), which takes a tenth of a second and can be done before. None: it is not to be had."""
    global _no_model_until
    if _clock() < _no_model_until:
        return None
    try:
        path = ensure_model(SOUND_MODEL, models_root, POLICY) / MODEL_FILE
    except Exception as exc:
        _no_model_until = _clock() + RETRY_S
        why = str(exc).replace("Whisper model", "model")  # models.py speaks of the one it downloads most
        log(f"no sounds in the report, because their model is not there: {why}")
        return None
    try:
        return _session(path)
    except Exception as exc:
        log(f"no sounds in the report: {exc!r}")
        return None


def hear(audio, models_root: Path, opened: Future | None = None) -> Heard | None:
    """What is in `audio` (16 kHz mono samples). None: nobody listened. `opened`: what open_model() gives, if it was asked
    before."""
    session = opened.result() if opened else open_model(models_root)
    if session is None:
        return None
    try:
        started = _clock()
        scores, voice = _scores(audio, session, streams.at_once(RUN_BYTES))
        heard = Heard(_named(scores, len(audio) / SAMPLE_RATE), (voice >= VOICE_LIMIT).tolist())
        log(f"listened for sounds in {_clock() - started:.1f} s")
        return heard
    except Exception as exc:  # the line must never cost the transcript
        log(f"no sounds in the report: {exc!r}")
        return None


def _session(path: Path):
    """Made for each video and dropped after it: loading takes a moment, and nothing stays in memory."""
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 1  # for each of the runs that _scores has at a time
    options.enable_cpu_mem_arena = False  # it would keep the most each of them ever took
    return onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


def _mel_filters():
    """One triangle per band (rows) over the frequencies of the spectrum (columns)."""
    import numpy as np

    top = 2595 * math.log10(1 + SAMPLE_RATE / 2 / 700)
    corners = 700 * (10 ** (np.linspace(0, top, BANDS + 2) / 2595) - 1)
    away = corners[:, None] - np.linspace(0, SAMPLE_RATE / 2, FFT_SIZE // 2 + 1)[None]
    width = np.diff(corners)[:, None]
    return np.maximum(0, np.minimum(-away[:-2] / width[:-1], away[2:] / width[1:])).astype(np.float32)


def _spectrum(audio, start_s: int, seconds: int, filters):
    """The mel spectrum in decibels, (BANDS, seconds * FRAMES_PER_S + 1). Outside the sound there is silence."""
    import numpy as np

    first = start_s * SAMPLE_RATE - FFT_SIZE // 2
    part = np.zeros(seconds * SAMPLE_RATE + FFT_SIZE, dtype=np.float32)
    low, high = max(first, 0), min(first + len(part), len(audio))
    if low < high:
        part[low - first : high - first] = audio[low:high]
    frames = np.lib.stride_tricks.sliding_window_view(part, FFT_SIZE)[::HOP]
    window = np.hanning(FFT_SIZE + 1)[:-1].astype(np.float32)
    power = np.abs(np.fft.rfft(frames * window, axis=1)).astype(np.float32) ** 2
    return 10 * np.log10(np.maximum(filters @ power.T, 1e-10))


def _run(session, spectrum, seconds: int, starts: list[int]):
    """The model's scores (len(starts), 527) for the windows of `seconds` that start there in the spectrum."""
    import numpy as np

    frames = seconds * FRAMES_PER_S + 1
    batch = np.stack([spectrum[:, s * FRAMES_PER_S : s * FRAMES_PER_S + frames] for s in starts])
    batch = np.maximum(batch, batch.max(axis=(1, 2), keepdims=True) - FLOOR_DB)
    return session.run(None, {"feats": batch.astype(np.float32)})[0]


def _scores(audio, session, runs: int = 1):
    """A score per window (rows) and kind (columns, in the order of KINDS), and one per window for a voice."""
    import numpy as np

    count = max(math.ceil(len(audio) / SAMPLE_RATE / STEP_S) - WINDOW_S // STEP_S, 0) + 1
    filters = _mel_filters()
    limits = np.array([limit for limit, _classes in KINDS.values()])
    names = list(KINDS)
    singing, bird = names.index("singing"), names.index("bird")
    least_around = limits * [AROUND_SHARE.get(kind, 0) for kind in names]
    kinds = [list(classes) for _limit, classes in KINDS.values()]
    before = (AROUND_S - WINDOW_S) // 2

    def by_kind(scores):
        return np.stack([scores[:, classes].max(1) for classes in kinds], axis=1)

    def listen(first: int):
        starts = [STEP_S * n for n in range(min(BATCH, count - first))]
        spectrum = _spectrum(audio, STEP_S * first - before, starts[-1] + AROUND_S, filters)
        near = _run(session, spectrum, WINDOW_S, [before + s for s in starts])
        voice, near_speech, near_maybe = (near[:, some].max(1) for some in (VOICE, SPEECH, BIRD_OR_TALK))
        near = by_kind(near)
        # What is around the windows takes 5 of 7 parts of the time. Where they have nothing that can count, it doesn't
        # either. For a bird BIRD_OR_TALK can count, and only what is around tells whether it does.
        can_be = near.copy()
        can_be[:, bird] = np.maximum(near[:, bird], near_maybe)
        if not (can_be >= NEAR_SHARE * limits).any():
            yield np.zeros_like(near), voice
            return
        around = _run(session, spectrum, AROUND_S, starts)
        speech, maybe = near_speech + around[:, SPEECH].max(1), [near_maybe, around[:, BIRD_OR_TALK].max(1)]
        around = by_kind(around)
        for part, score in zip((near, around), maybe, strict=True):
            part[:, bird] = np.where(sum(maybe) > speech, np.maximum(part[:, bird], score), part[:, bird])
        both = near + around
        there = (near >= NEAR_SHARE * limits) & (around >= least_around)
        lasts = np.minimum(near, around)[:, singing] >= NEAR_SHARE * SUNG_UNDER_SPEECH
        lasts &= both[:, singing] >= 2 * SUNG_UNDER_SPEECH
        there[:, singing] &= lasts | (both[:, singing] >= SPEECH_SHARE * speech)
        yield np.where(there, both / 2, 0), voice

    rows, voice = zip(*streams.in_order(range(0, count, BATCH), listen, runs))
    return np.concatenate(rows), np.concatenate(voice)


def _named(scores, duration: float) -> list[Sound]:
    """The windows that reach the limit of a kind, joined where they touch or nearly do (GAP_S)."""
    heard: list[Sound] = []
    for column, (kind, (limit, _)) in enumerate(KINDS.items()):
        spans: list[list[float]] = []
        for n in (scores[:, column] >= limit).nonzero()[0].tolist():
            start, end = float(STEP_S * n), min(float(STEP_S * n + WINDOW_S), duration)
            if spans and start - spans[-1][1] <= GAP_S:
                spans[-1][1] = end
            else:
                spans.append([start, end])
        heard += [Sound(kind, start, round(end, 2)) for start, end in spans]
    return heard
