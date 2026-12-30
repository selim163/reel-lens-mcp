"""Speech to text with faster-whisper, fully local. Results are cached as JSON."""

from __future__ import annotations

import bisect
import hashlib
import json
import math
import os
import re
import tempfile
import threading
import time
import unicodedata
import weakref
import zlib
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from contextvars import ContextVar
from copy import copy, deepcopy
from dataclasses import asdict, dataclass, field, replace
from fractions import Fraction
from functools import partial
from inspect import signature
from itertools import chain, islice
from pathlib import Path
from types import SimpleNamespace

from . import IMPORT, long_audio, streams, waiting

try:
    from pydantic import TypeAdapter
except ModuleNotFoundError as exc:
    exc.add_note(IMPORT)
    raise

from .config import LONGEST_MINUTES, Settings, cache_folder
from .frames import file_start, open_media, packets
from .locks import LockTimeout, file_lock
from .log import log
from .models import ensure_model, model_bytes
from .reader import load_audio
from .sounds import KINDS, Sound, hear, open_model
from .subtitles import PLACE_S, Heard, Line, Subtitles, misfit, places, spoken, texts, words

_LANGUAGE = re.compile(r"[a-z]{2,3}")
waiting.prepare()  # CTranslate2 reads it when it is loaded, which importing this module does not do
SAMPLE_RATE = long_audio.SAMPLE_RATE
# Bound extra silence from corrupt timestamps to 20 minutes (about 77 MB of float32).
MAX_PADDING_SAMPLES = 20 * 60 * SAMPLE_RATE
# Samples beyond this, as a multiple of full volume, are damage and become silence. FFmpeg's AAC decoder turns some
# damaged packets into samples 100,000 times as loud as full volume, and Whisper's spectrogram counts everything far
# below the loudest moment as silence, so one such packet took all speech with it; one NaN did as well. Sound mastered
# too loud stays as it is (a limit at full volume cost 1.5 % more wrong words at 2.5 times full volume, tiny model).
LOUDEST = 8.0
# Below this no voice is found: on speech made quieter step by step, the voice check still heard nearly all of it at a
# peak of 0.002 and nothing at 0.0007. Screen recordings without a microphone have a track of zeros.
SILENT = 0.0005
# Whisper invents words over music. Measured with the small model in December 2026: real speech
# had an average log probability between -0.10 and -0.18 per segment, invented text over music
# between -0.49 and -0.67. Segments below this line are marked as unsure, never dropped.
UNSURE_LOGPROB = -0.4
# Whisper tells the language by 30 s of speech.
LANGUAGE_S = 30.0
# It took 43 of 163 people who speak English with an accent in the European Parliament for speakers of another language,
# often Slovenian, Finnish or Welsh, and wrote nonsense for most of them (small model, December 2026). All but one of the
# 43 were below this probability. So were 6 % of the recordings in 16 large languages and a quarter of those in 48.
LANGUAGE_SURE = 0.8
# A hundredth of a second more or less at the end of the sound moved it by up to 0.17, and among 1,217 recordings the
# language only where it was below 0.6 (see _hears_its_beginning_once).
LANGUAGE_CERTAIN = 0.85
# Then the text decides between up to three languages, each with at least this probability (see _language_by_text).
LANGUAGES_TRIED = 3
LANGUAGE_POSSIBLE = 0.04
# How much likelier the text in another language has to be, and what the sound still counts: a language half as probable
# needs 0.035 more. Among 1,087 recordings no right language became a wrong one with this lead, and four with 0.02.
LANGUAGE_LEAD = 0.06
LANGUAGE_WEIGHT = 0.05
# Enough text to decide by: 48 to 50 tokens come of it, because CTranslate2 halves the number. Up to its end, a text that
# repeats itself took 13 s on one core, and the decision was the same.
LANGUAGE_TOKENS = 100
# Such a short text repeats itself from this compression ratio on. In the right language it was 1.7 at most.
LANGUAGE_REPEATS = 2.0
# Another language needs a text that is good, not only better than one that repeats itself. In a language Whisper learnt
# little of, that was easy: Breton became French, Khmer became Thai, with sentences that look real. Of 86 recordings in
# small languages whose language was right, 10 became wrong without this limit and none with it. Real English with an
# accent was rated -0.14 to -0.50; 34 of 37 were above it.
LANGUAGE_LIKELY = -0.45
# Above this Whisper hears no speech, and another language would only be the one it invents in best: of 30 noises that its
# voice check takes for speech, 14 got the credits of Russian, French or German subtitles. Of 229 recordings of speech one
# was above it.
LANGUAGE_NO_SPEECH = 0.7
# Only these can take the place of what the sound said: Whisper learnt each from over 150 hours of speech (figure 11 of its
# paper, arXiv:2212.04356). For the others its rating means little: it finds Bengali speech likelier in Hindi letters, and
# Kannada and Telugu as likely in Tamil ones (136 hours) as Tamil. Urdu (104 hours) is the same speech as Hindi in other
# letters. The paper also says why English sounds Welsh to it: most of its 9,000 hours of Welsh were English.
WELL_LEARNT = frozenset(
    "ar ca cs da de el en es fi fr he hu id it ja ko ms nl no pl pt ro ru sv th tr uk vi zh".split()
)
# Bytes read from the start and from the end of a file for its transcript cache key.
CACHE_SAMPLE_BYTES = 64 * 1024
# Whisper picks one language for the whole clip and can leave out speech in another language or a
# dialect without a trace. Measured with the small model in December 2026 on a 28 s reel that switches
# between English and Swiss German: it heard English (86 %) and returned only the three English
# sentences; the three Swiss German parts of 4 to 5 s in between were missing. A finer voice activity
# check than Whisper's own finds such parts, and they are transcribed again without the rest, in the
# language Whisper hears in them (there German, 80 %, as approximate standard German). What still has
# no text is reported as missed.
SPEECH_CHECK = {"min_silence_duration_ms": 300, "speech_pad_ms": 100, "min_speech_duration_ms": 250}
SPEECH_CHECK_BYTES = 280 * 1024**2  # what it takes for long_audio.LONGEST_S of sound
# Word times can be a few tenths of a second off the speech they belong to.
SEGMENT_SLACK_S = 0.3
# Before it the sound is levelled (_levelled): each half second to this loudness (a voice at normal level), at most
# this many times as loud, and not where there is next to nothing.
LEVEL_BLOCK = SAMPLE_RATE // 2
LEVEL = 0.1
MOST_GAIN = 100.0
NOTHING_THERE = 0.0003
# The check needs word times: segment times can run over speech Whisper left out (one English
# sentence over 4 to 11 s, a French one in between, in a self-made clip) and drift by seconds (7 s at
# the end of a self-made 4 min English clip). Measured with the small model on 4 CPU cores, first pass
# without and with word times: 4 min 45.3/48.9 s and 46.3/42.2 s, 10 min 118.3 s and 114.9 s (no
# difference beyond noise; the whole check cost 3.5 % at 4 min in the review), 20 min 198 s and 218 s
# (+10 %). In longer audio nothing is transcribed again (see LEFT_OUT_S).
CHECK_MAX_S = 600.0
# Word alignment can stretch a word over speech Whisper left out ("bought" over 3.8 s of French in a
# self-made clip). Spoken words were at most 1.18 s long in self-made English and German speech
# and in the reel above (median 0.28 s), so a longer word covers only its two ends.
LONG_WORD_S = 1.5
# Uncovered speech closer together than this is one part; shorter parts are breaths, laughs or a
# word Whisper dropped on purpose ("um") and are not reported.
MISSED_JOIN_S = 0.5
MISSED_MIN_S = 1.0
# In longer audio the places without a line are only named, from this much speech on, with the pauses not counted.
# Segment times are not as exact as word times. A meeting of three hours had 13 places of 5 to 46 s without a line and
# at most 0.6 s of speech in them.
LEFT_OUT_S = 5.0
# A shorter pause belongs to a place. Who interprets, reads aloud or teaches a language makes long ones, and eleven
# minutes in a language Whisper can't write fell into 32 places at every pause of 2 s.
LEFT_OUT_PAUSE_S = 15.0
# Missed parts are packed into windows below Whisper's 30 s, a short silence between them, so that a
# few seconds of missed speech cost one pass instead of one per part. At most RETRY_LIMIT_S of missed
# speech per file is transcribed again, so that a clip full of it does not cost a second transcription;
# the rest is counted as not checked.
RETRY_WINDOW_S = 25.0
RETRY_SPACER_S = 0.5
RETRY_LIMIT_S = 120.0
# Second-pass text of one part is joined into lines of up to this length, like Whisper's own segments.
RETRY_LINE_S = 12.0
# No language check or second pass starts later than this after the first pass ended; what is left is not
# checked. This bounds what the search costs on a slow computer. No call waits for it: a call answers in
# time with the text so far (see background.py). Until December 2026 the time ran from the start of the
# transcription, to fit into the 180 s Claude Desktop waits, so the search often ended before it began: with
# the small model on 4 CPU cores it found nothing in self-made clips of 7:30, 9:42 and 9:48 min (first pass
# 97, 106 and 191 s) and now finds 4 of 9, 5 of 13 and 3 of 26 sentences in other languages, in 18 to 45 s.
RETRY_DEADLINE_S = 90.0
# A second-pass line is dropped when this share of its runs of REPEAT_RUN words is already in
# first-pass text less than REPEAT_NEAR_S away (see _repeats). Runs, not single words: a new sentence in
# the same language shares many single words with its neighbours ("und du hast es ...").
REPEAT_SHARE = 0.6
REPEAT_RUN = 3
REPEAT_NEAR_S = 10.0
_WORD = re.compile(r"\w+")
# In the clip's own language, the same new line of at least this many words in two parts is Whisper
# repeating itself (seen: four parts of French speech transcribed as English all got one invented
# English line); such parts count as missed. In another language a sentence may well come twice.
LOOP_WORDS = 3
# Below this language probability Whisper can't tell a part's language. Such parts used to be transcribed
# in the clip's own language, which invented text over French speech in self-made clips.
RETRY_LANGUAGE_SURE = 0.5
# Whisper's own signs of a failed decode, faster-whisper's defaults for retrying at a higher temperature:
# text that repeats itself (compression ratio above 2.4) or a very low average log probability. The
# ratio is taken per line, not over the whole decode as Whisper does: parts of one language sit side by
# side there, and a clip that says the same sentence in several places gave a decode of seven correct
# French lines a ratio of 2.45 (independent review). One looped line had 6.4, single sentences 0.7 to 0.9.
FAILED_COMPRESSION = 2.4
FAILED_LOGPROB = -1.0
# A site's subtitles are compared with the sound from this length on. Below it that saves about 10 s for a video with
# subtitles, 46 s above it, and Whisper's own text has slightly fewer mistakes.
SUBTITLES_MIN_S = 600.0
# So many of its places are heard at a time, with half of the threads each. Four at a time were hardly faster, and then the
# first place, which has to wait for its own thread alone, takes 1.3 s longer. Most subtitles that do not fit fail there.
PLACES_AT_A_TIME = 2
SUBTITLE_PAUSE_S = 1.0
SUBTITLE_CHARS = 400
SENTENCE_ENDS = (".", "!", "?", "…", "。", "！", "？", "।", "؟", "۔")
# A loaded model is most of what the server holds in memory, and an app keeps the server running all day, Claude
# Desktop even two of them. Measured in December 2026 with `small` on Linux after a one-minute transcript: 928 MB,
# 151 MB without the model. Loading it again takes a second, so it goes when nobody has needed it for this long.
MODEL_IDLE_S = 300.0
_models: dict[tuple[str, str, str], object] = {}
_loaded_for: dict[tuple[str, str, str], int] = {}  # for how many runs at a time a model is loaded; not here: for one
_lock = threading.Lock()
_transcriptions = 0  # running now; they hold on to their model
_idle: threading.Timer | None = None  # frees the models when it ends
_idle_lock = threading.Lock()  # for the two above
_gpu_unusable = False
_clock = time.monotonic


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str
    unsure: bool = False
    # Set when a second pass found this speech after the first one left it out: the language
    # it was transcribed in.
    language: str | None = None
    # Only set for an unsure line: somebody speaks or sings there (sounds.py), so it is not invented over music.
    # None: nobody listened for it.
    voice: bool | None = None


@dataclass(frozen=True)
class Missed:
    """Speech with no text in the transcript: another language or dialect, singing, or noise."""

    start: float
    end: float
    # What Whisper heard there, when it was sure enough.
    language: str | None = None


@dataclass(frozen=True)
class Stopped:
    """Where a transcript stops although the sound goes on."""

    at: float
    # "length": more than reel-lens takes (Settings.longest_sound_s). "memory": more than the free memory was enough for.
    reason: str


@dataclass(frozen=True)
class Transcript:
    language: str | None  # None from a track that is silent throughout
    language_probability: float | None
    model: str
    segments: list[Segment]  # An empty list means no words. A missing list means an incomplete file.
    missed: list[Missed] = field(default_factory=list)
    # Places that may hold speech without text but that the second pass did not reach (time limit,
    # RETRY_LIMIT_S or an error): the transcript may be incomplete there.
    # None means the check itself failed before it could count the places.
    unchecked: int | None = 0
    stopped: Stopped | None = None
    # What else is to be heard (sounds.py). None: nobody listened for it, for example without a connection.
    sounds: list[Sound] | None = None
    # "subtitles" when the text is the site's and not Whisper's. `model` is then the one that compared them with
    # the sound.
    source: str | None = None


@dataclass(frozen=True)
class _Heard:
    """The pieces of a long recording that were heard to their end, as they wait on the disk for the run that goes on
    behind them. The first four fields are those of every transcript, by which cache.py knows it as one."""

    language: str | None
    language_probability: float | None
    model: str
    segments: list[Segment]
    heard_to: int  # these and the next two: see Progress
    listened_s: float
    sure_of_language: bool


class Abandoned(Exception):
    """Nobody has asked for this transcript for a while, so the work on it ends."""


@dataclass
class Progress:
    """What a running transcription has so far, for a caller that does not wait for its end.

    The transcribing thread writes it, others read it. `segments` holds the first pass as it comes, in
    order, from the start of the audio.
    """

    # Asked before every segment is added; False ends the transcription with Abandoned.
    wanted: Callable[[], bool] = lambda: True
    language: str | None = None
    language_probability: float | None = None
    segments: list[Segment] = field(default_factory=list)
    began: float | None = None  # when Whisper started to listen (time.monotonic()); None: not yet
    heard_all: bool = False  # only the check for missed speech and the sounds are left
    missed: list[Missed] = field(default_factory=list)  # of a long recording, once `heard_all`
    stopped: Stopped | None = None  # where the transcript will stop, if not at the end
    whole: Transcript | None = None  # the site's subtitles, when they fit: only the sounds are left
    comparing: bool = False  # the site has subtitles, and nobody knows yet whether they fit the sound
    # A long recording is heard in pieces (long_audio.py). The first `kept` segments come from those heard to their end,
    # which is at the sample `heard_to`, after `listened_s` of work.
    heard_to: int = 0
    kept: int = 0
    listened_s: float = 0.0
    sure_of_language: bool = False  # by enough speech, so that later pieces take it over
    # Seconds heard of each part that several runs work on, by the sample it begins with. Its text waits for the parts
    # before it, but it counts for how long the rest takes.
    working_on: dict[int, float] = field(default_factory=dict)
    save: Callable[[Progress], None] = lambda _: None  # called with every piece that was heard to its end

    def begin(self, info) -> None:
        """A run starts, or starts again on the CPU after the GPU failed. In a long recording: the run of one piece."""
        if not self.sure_of_language:
            self.language, self.language_probability = info.language, _probability(info)
        self.segments, self.heard_all = self.segments[: self.kept], False
        if self.began is None or not self.heard_to:
            self.began = time.monotonic()

    def add(self, segment: Segment) -> None:
        self.check_wanted()
        self.segments.append(segment)

    def ahead(self) -> float:
        """Seconds heard behind the text so far."""
        reached = self.segments[-1].end * SAMPLE_RATE if self.segments else 0
        return sum(seconds for begin, seconds in list(self.working_on.items()) if begin >= reached)

    def check_wanted(self) -> None:
        if not self.wanted():
            raise Abandoned

    def keep(self, segments: list[Segment], heard_to: int) -> None:
        """A piece was heard to its end. `segments`: those of all pieces so far."""
        self.segments, self.kept, self.heard_to = list(segments), len(segments), heard_to
        if self.began is not None:
            self.listened_s = time.monotonic() - self.began
        self.save(self)

    def go_on_from(self, heard: _Heard) -> None:
        """Take over the pieces another run left on the disk. Others read along, so the text comes last."""
        self.language, self.language_probability = heard.language, heard.language_probability
        self.sure_of_language, self.listened_s = heard.sure_of_language, heard.listened_s
        self.began = time.monotonic() - heard.listened_s
        self.heard_to, self.kept = heard.heard_to, len(heard.segments)
        self.segments = list(heard.segments)

    def start_anew(self) -> None:
        """Forget what go_on_from() took over, because it can't belong to this sound."""
        self.segments, self.kept, self.heard_to, self.listened_s = [], 0, 0, 0.0
        self.began, self.sure_of_language = None, False

    def rest(self) -> Progress:
        """For the run that goes on where this one ended: behind the last piece that was heard to its end."""
        if not self.heard_to:
            return Progress()
        began = time.monotonic() - self.listened_s
        return replace(self, segments=self.segments[: self.kept], began=began, heard_all=False, stopped=None)


# What the transcription in this thread reports to, if somebody follows it (see background.py).
following: ContextVar[Progress | None] = ContextVar("following", default=None)


def normalize_language(language: str | None) -> str | None:
    if language is None:
        return None
    language = language.strip().lower()
    if not language or language == "auto":
        return None
    if not _LANGUAGE.fullmatch(language):
        raise ValueError(f"language must be a code like 'de' or 'en', got {language!r}")
    return language


def cache_path(settings: Settings, media: Path, language: str | None) -> Path:
    stat = media.stat()
    # "missed" marks transcripts that went through the check for missed speech; older ones are made anew.
    # A readable link can resolve to a filename with undecodable bytes. Preserve their
    # distinct surrogate values in the hash without changing keys for ordinary paths.
    key = f"{media.resolve()}|{stat.st_size}|{stat.st_mtime_ns}|missed|"
    identity = hashlib.sha256(key.encode("utf-8", "surrogatepass"))
    # A file re-saved at the same size can keep its timestamp: some tools copy it, and FAT drives
    # count only every 2 seconds. The start and the end of a video file usually hold its index,
    # which changes with the content, so they are part of the key too (a quick read, not a full hash).
    with media.open("rb") as file:
        identity.update(file.read(CACHE_SAMPLE_BYTES))
        if stat.st_size > CACHE_SAMPLE_BYTES:
            file.seek(max(stat.st_size - CACHE_SAMPLE_BYTES, CACHE_SAMPLE_BYTES))
            identity.update(file.read(CACHE_SAMPLE_BYTES))
    # Different custom repository names can give the same filename below. Include the
    # exact name in the digest for those models, keeping existing built-in cache keys.
    if "/" in settings.whisper_model:
        identity.update(b"\0model\0" + settings.whisper_model.encode("utf-8"))
    digest = identity.hexdigest()[:16]
    model = re.sub(r"[^A-Za-z0-9._-]", "_", settings.whisper_model)
    # Earlier transcripts closed gaps in the audio timeline (those named timeline2- only where the sound starts
    # before the picture) and may contain stale timestamps.
    return settings.cache_dir / "transcripts" / f"timeline3-{digest}-{model}-{language or 'auto'}.json"


def cached_transcripts(settings: Settings, media: Path) -> list[Path]:
    """The transcripts of media in the cache, in every language and with every built-in model."""
    kind, digest, _ = cache_path(settings, media, None).name.split("-", 2)
    return sorted((settings.cache_dir / "transcripts").glob(f"{kind}-{digest}-*.json"))


SAVING_PREFIX = ".reel-lens-"  # of the folder a transcript is written in; cache.py knows it by this name
_cached_transcript = TypeAdapter(Transcript)
_cached_pieces = TypeAdapter(_Heard)


def _load_cached(path: Path) -> Transcript | None:
    try:
        return _validated_transcript(path.read_bytes())
    except OSError:
        return None


def _possible(probability: float | None, *parts: Iterable) -> bool:
    """Whether a probability and the times of all parts can be true."""
    if probability is not None and not 0 <= probability <= 1:
        return False
    return all(0 <= part.start <= part.end and math.isfinite(part.end) for part in chain(*parts))


def _all_codes(*languages: str | None) -> bool:
    """Whether these are codes. The report names them outside the block of untrusted data."""
    return all(language is None or _LANGUAGE.fullmatch(language) for language in languages)


def _pieces_path(cached_file: Path) -> Path:
    """Where the pieces of an unfinished transcript wait. cached_transcripts() and cache.py find it as a transcript, so
    it is deleted with those; no one reads it as a whole one, because it has a name and fields of its own."""
    return cached_file.with_suffix(".unfinished.json")


def pieces_on_disk(cached_file: Path) -> _Heard | None:
    """What an earlier run heard of a long recording before its server ended."""
    try:
        heard = _cached_pieces.validate_json(_pieces_path(cached_file).read_bytes(), strict=True, extra="forbid")
    except (OSError, ValueError):
        return None
    possible = 0 < heard.heard_to <= LONGEST_MINUTES * 60 * SAMPLE_RATE and 0 <= heard.listened_s < math.inf
    # Only the check for missed speech names the language of a line, and it does not look at long recordings.
    ours = _all_codes(heard.language) and all(segment.language is None for segment in heard.segments)
    return heard if possible and ours and _possible(heard.language_probability, heard.segments) else None


def _save_pieces(cached_file: Path, model: str, progress: Progress) -> None:
    heard = _Heard(
        progress.language,
        progress.language_probability,
        model,
        progress.segments[: progress.kept],
        progress.heard_to,
        progress.listened_s,
        progress.sure_of_language,
    )
    _write(_pieces_path(cached_file), _cached_pieces.dump_json(heard))


def _validated_transcript(data: bytes | str) -> Transcript | None:
    # Check the same JSON on both paths. Dataclass constructors alone accept e.g. null text.
    try:
        cached = _cached_transcript.validate_json(data, strict=True, extra="forbid")
    except ValueError:
        return None
    sounds = cached.sounds or []
    if not _possible(cached.language_probability, cached.segments, cached.missed, sounds):
        return None
    # The report names these outside the block of untrusted data, so they must be our own words.
    ours = all(sound.kind in KINDS for sound in sounds) and cached.source in (None, "subtitles")
    named = _all_codes(cached.language, *(part.language for part in chain(cached.segments, cached.missed)))
    return cached if ours and named else None


# Without REEL_LENS_WHISPER_COMPUTE: int8, the fastest on the CPUs we measured.
DEFAULT_COMPUTE_TYPE = "int8"
# CTranslate2 refuses a compute type the computer can't run efficiently while the model loads.
# Its Windows on ARM build (4.9.3) multiplies with OpenBLAS and has no int8 on the CPU
# (OpenNMT/CTranslate2#2099), so the default int8 made every transcript fail there.
_TYPE_REFUSED = re.compile(r"Requested \S+ compute type, but the target device or backend do not support")


def _key(settings: Settings) -> tuple[str, str, str]:
    return (settings.whisper_model, settings.whisper_device, settings.whisper_compute_type)


def _hears_its_beginning_once(model) -> None:
    """Has a faster-whisper model keep what its encoder made of the last window, and use it when the same one comes again.

    faster-whisper 1.2.1 puts the first half minute through the encoder to find the language, and then once more to write
    it. With one thread for each of several runs that took 3 s, and the first line waited for it. For less than half a
    minute of sound the two windows differ by its last hundredth of a second, which is written without. Where Whisper is
    in doubt that can decide on the language, so it is asked again with it, as faster-whisper does."""
    kind = type(model)
    if not (hasattr(kind, "encode") and hasattr(kind, "detect_language")):
        return  # another faster-whisper: it only saves time
    import numpy as np

    this = weakref.ref(model)  # else the model would hold itself in memory when nobody needs it any more
    last = threading.local()  # each run has a window of its own
    half_a_minute = getattr(getattr(model, "feature_extractor", None), "nb_max_frames", 0)

    def once(features):
        window, output = getattr(last, "heard", (None, None))
        if window is None or not np.array_equal(window, features):
            output = kind.encode(this(), features)
            last.heard = features, output
        return output

    def language(*given, **named):
        features = named.get("features")
        if features is None:
            return kind.detect_language(this(), *given, **named)
        # A single frame is what is left where the voice check heard nobody. Whisper would name the language of silence,
        # always the same one, after half a second of work or more.
        if features.shape[-1] <= 1:
            return "en", 0.0, []
        in_one_window = features.shape[-1] <= half_a_minute
        found = kind.detect_language(this(), *given, **{**named, "features": features[..., :-1] if in_one_window else features})
        if found[1] >= LANGUAGE_CERTAIN:
            return found
        written = getattr(last, "heard", (None, None))
        if _hears_no_speech(this(), written[1]):
            return *found[:2], []  # no other language: its text could not win (see LANGUAGE_NO_SPEECH)
        if in_one_window:
            found = kind.detect_language(this(), *given, **named)
            last.heard = written
        return found

    model.encode, model.detect_language = once, language


def _hears_no_speech(model, encoded) -> bool:
    """Whether Whisper takes this for no speech: over music, often. It says so with its first step, before any language
    and any word, in a tenth of a second. The texts by which the language is decided take one or two."""
    try:
        begin = model.hf_tokenizer.token_to_id("<|startoftranscript|>")
        (first,) = model.model.generate(encoded, [[begin]], max_length=2, beam_size=1, return_no_speech_prob=True)
        return first.no_speech_prob > LANGUAGE_NO_SPEECH
    except Exception as exc:  # another faster-whisper: it only saves time
        log(f"looking for the language without knowing whether anyone speaks: {exc!r}")
        return False


def _gives_up_on_one_sign(model) -> None:
    """Has a faster-whisper model try only once more where all it writes for a window is one sign over and over.

    That happens over some noises and in languages it hardly knows. faster-whisper has it try five more times, each time
    more at random: a minute or more for a window. The first of them made "Oh" of a howl that was "Ooooo" before, and so
    may keep a long call. The later ones gave nothing readable in 57 windows (small model, December 2026). Where English is
    mixed into a language Whisper doesn't know, they sometimes wrote part of it, by chance and between far more invented
    words; that is given up. Such a window is then left without text, and up to CHECK_MAX_S the check for missed speech
    listens there again. Words that repeat themselves are tried again as before."""
    kind = type(model)
    asked = getattr(kind, "generate_with_fallback", None)
    if asked is None or [*signature(asked).parameters][1:] != ["encoder_output", "prompt", "tokenizer", "options"]:
        return  # another faster-whisper: it only saves time
    this = weakref.ref(model)  # see _hears_its_beginning_once

    def write(encoder_output, prompt, tokenizer, options):
        def tried(temperatures):
            return kind.generate_with_fallback(
                this(), encoder_output, prompt, tokenizer, replace(options, temperatures=temperatures)
            )

        def failed(result, likelihood, _temperature, compression) -> bool:  # as faster-whisper judges
            unlikely = likelihood < options.log_prob_threshold
            silent = result.no_speech_prob > options.no_speech_threshold
            return (compression > options.compression_ratio_threshold or unlikely) and not (unlikely and silent)

        first, others = tried(options.temperatures[:1]), options.temperatures[1:]
        if not others or not failed(*first):
            return first
        written, repeats = first[0].sequences_ids, first[3] > options.compression_ratio_threshold
        one_sign = repeats and _one_sign(tokenizer.decode(written[0]))
        again = tried(others[:1] if one_sign else others)
        if not failed(*again):
            return again
        if one_sign:
            # What faster-whisper passes over: surely no speech, and unlikely.
            return SimpleNamespace(sequences_ids=written, no_speech_prob=1.0), -math.inf, *again[2:]
        # None is good. faster-whisper takes the likeliest, if it can one that doesn't repeat itself.
        calm = [one for one in (first, again) if one[3] <= options.compression_ratio_threshold]
        best = max(calm or (first, again), key=lambda one: one[1])
        return best[0], best[1], again[2], best[3]

    model.generate_with_fallback = write


def _one_sign(text: str) -> bool:
    """Nothing but one letter, or one with the same vowel sign, as in Bengali and Kannada. The first may be another."""
    signs = Counter(c for c in text if not c.isspace() and unicodedata.category(c)[0] != "M")
    return bool(signs) and max(signs.values()) >= 0.95 * signs.total()


def _model(settings: Settings):
    key = _key(settings)
    with _lock:
        if key not in _models:
            from faster_whisper import WhisperModel

            path = ensure_model(settings.whisper_model, settings.cache_dir / "models")
            log(f"loading Whisper model '{settings.whisper_model}'")
            long_audio.share_heaps()
            chosen = settings.whisper_compute_type
            runs = _loaded_for.get(key, 1)
            threads = {"cpu_threads": streams.threads(runs), "num_workers": runs} if runs > 1 else {}
            try:
                model = WhisperModel(
                    str(path), device=settings.whisper_device, compute_type=chosen or DEFAULT_COMPUTE_TYPE, **threads
                )
            except ValueError as exc:
                if not _TYPE_REFUSED.search(str(exc)) or chosen == "auto":
                    raise
                if chosen is not None:
                    # A type the user chose is never replaced behind their back (as for the device).
                    raise ValueError(f"{exc} Set REEL_LENS_WHISPER_COMPUTE=auto or remove the setting.") from exc
                # 'auto': the fastest type this computer and CTranslate2 build support
                log(f"{exc} Using REEL_LENS_WHISPER_COMPUTE=auto instead.")
                model = WhisperModel(str(path), device=settings.whisper_device, compute_type="auto", **threads)
            _hears_its_beginning_once(model)
            _gives_up_on_one_sign(model)
            _models[key] = model
        return _models[key]


def _arrange(settings: Settings, runs: int) -> int:
    """Has _model() give a model for that many runs at a time, one of them on all threads, and says what it is for.

    CTranslate2 fixes that when it loads a model, which takes a second."""
    key = _key(settings)
    with _lock:
        if runs != _loaded_for.get(key, 1):
            if key in _models and _transcriptions > 1:
                return _loaded_for.get(key, 1)  # another transcription uses it, and two models take twice the memory
            _models.pop(key, None)
            _loaded_for[key] = runs
        return runs


def _on_the_processor(settings: Settings) -> bool:
    """Not on a graphics card, where one run keeps the card busy."""
    if settings.whisper_device == "auto":
        import ctranslate2

        return ctranslate2.get_cuda_device_count() == 0
    return settings.whisper_device == "cpu"


def _most_runs(settings: Settings) -> int:
    """How many runs of Whisper this computer can have at a time."""
    if not _on_the_processor(settings):
        return 1
    return streams.how_many(model_bytes(settings.whisper_model, settings.cache_dir / "models"), _key(settings) in _models)


@contextmanager
def _keeping_models() -> Iterator[None]:
    """For the time of a transcription: no model is freed before the last one is done and MODEL_IDLE_S have passed."""
    global _transcriptions, _idle
    with _idle_lock:
        _transcriptions += 1
        if _idle is not None:
            _idle.cancel()
            _idle = None
    try:
        yield
    finally:
        with _idle_lock:
            _transcriptions -= 1
            if _transcriptions == 0:
                _idle = threading.Timer(MODEL_IDLE_S, _free_models)
                _idle.daemon = True  # it must not keep the server alive
                _idle.start()


def _free_models() -> None:
    with _idle_lock:
        if _transcriptions or not _models:  # one began while the timer was already going off
            return
        _models.clear()
        long_audio.give_back()  # else 651 of the 928 MB stay on Linux
    log(f"Whisper model freed after {MODEL_IDLE_S / 60:g} minutes without a transcription")


def _checked(audio) -> bool:
    """Whether the audio is short enough for the check for missed speech (see CHECK_MAX_S)."""
    return len(audio) <= CHECK_MAX_S * SAMPLE_RATE


def _probability(info) -> float | None:
    return round(info.language_probability, 3) if info.language_probability is not None else None


def _segment(s, begin: float = 0.0) -> Segment:
    """One of Whisper's segments as it goes into the transcript. `begin`: where the sound Whisper got begins."""
    return Segment(
        start=round(begin + s.start, 2),
        end=round(begin + s.end, 2),
        text=s.text.strip(),
        unsure=getattr(s, "avg_logprob", 0.0) < UNSURE_LOGPROB,
    )


def _silent(audio) -> bool:
    """No reason to download and load a model."""
    return max(audio.max(), -audio.min()) < SILENT


def _whisper(settings: Settings, audio, language: str | None, words: bool, own_lines: bool):
    """What Whisper gives for the audio: a generator that does the work, and what it says about the language at once.

    `words`: with word times, which the check for missed speech needs. `own_lines`: Whisper sees its last lines while it
    writes the next. In long talks it can then slip into inexact lines and goes on in that style for minutes. Ten minutes
    of a real council meeting with the small model (December 2026) had 17.2 % wrong words with them and 9.4 % without."""
    model = _model(settings)

    def heard_in(language: str | None):
        return model.transcribe(
            audio, language=language, vad_filter=True, beam_size=5, word_timestamps=words, condition_on_previous_text=own_lines
        )

    return heard_in(language) if language else _heard_in_its_language(model, audio, heard_in)


def _heard_in_its_language(model, audio, heard_in: Callable[[str | None], tuple]):
    """What heard_in(None) gives, or heard_in() with the language of the text where the sound leaves Whisper in doubt."""
    segments, info = heard_in(None)
    if (info.language_probability or 1.0) < LANGUAGE_SURE:
        better = _language_by_text(model, audio, info)
        if better != info.language:
            log(f"the text says {better}, not {info.language} ({info.language_probability:.0%})")
            segments, info = heard_in(better)  # nothing was transcribed yet: Whisper begins when the first line is taken
            info.language_probability = None  # 1.0, as for a language that was named
    return segments, info


def _language_by_text(model, audio, info) -> str:
    """The language in which Whisper finds its own text likeliest: the one the sound said, or another it leaves possible.

    In a wrong one it translates badly, invents, or repeats itself. It finds repetitions likely, so such a text is out."""
    chances: dict[str, float] = {}
    for language, chance in sorted(getattr(info, "all_language_probs", None) or [], key=lambda one: -one[1]):
        if chance < LANGUAGE_POSSIBLE or len(chances) == LANGUAGES_TRIED:
            break
        if language == info.language or language in WELL_LEARNT:
            chances[language] = chance
    if len(chances) < 2:
        return info.language
    speech = _first_speech(audio)

    def likely(language: str) -> float:
        lines, _ = model.transcribe(
            speech,
            language=language,
            beam_size=5,
            temperature=0.0,
            condition_on_previous_text=False,
            max_new_tokens=LANGUAGE_TOKENS,
        )
        line = next(iter(lines), None)  # Whisper rates the 30 s as a whole, so the first line is enough
        if line is None or line.compression_ratio > LANGUAGE_REPEATS:
            return -math.inf
        if language != info.language and (line.avg_logprob < LANGUAGE_LIKELY or line.no_speech_prob > LANGUAGE_NO_SPEECH):
            return -math.inf
        return line.avg_logprob + LANGUAGE_WEIGHT * math.log(chances[language])

    # Where the model takes one at a time, one thread has the encoder hear the sound only once (_hears_its_beginning_once).
    runs = min(len(chances), getattr(getattr(model, "model", None), "num_workers", len(chances)))
    with ThreadPoolExecutor(runs) as pool:
        rated = dict(zip(chances, pool.map(likely, chances)))
    best = max(rated, key=rated.__getitem__)
    return best if rated[best] > rated[info.language] + LANGUAGE_LEAD else info.language


def _first_speech(audio):
    """The first LANGUAGE_S of speech, without the pauses: what Whisper tells the language by."""
    import numpy as np
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    most, look = int(LANGUAGE_S * SAMPLE_RATE), int(2 * LANGUAGE_S * SAMPLE_RATE)
    while True:
        found = get_speech_timestamps(audio[:look], VadOptions())
        if look >= len(audio) or sum(part["end"] - part["start"] for part in found) >= most:
            return np.concatenate([audio[part["start"] : part["end"]] for part in found] or [audio])[:most]
        look *= 2


def _with_text(segments: Iterable, most: float | None = None) -> Iterator:
    """The segments that say something. `most`: the length of the sound in seconds, for a part of a recording. Whisper
    gives its last line up to 3 s too much, and a short line behind it would count as told."""
    for segment in segments:
        if segment.text and segment.text.strip():
            if most is not None:
                segment.start, segment.end = min(segment.start, most), min(segment.end, most)
            yield segment


def _run(settings: Settings, audio, language: str | None, piece: bool = False):
    """Transcribe and consume the lazy segment generator here, so GPU errors surface inside the caller's try.

    `piece`: the audio is a piece of a long recording. It needs no word times, because the check for missed speech is
    for short audio only."""
    if _silent(audio):
        return [], SimpleNamespace(language=None, language_probability=None)
    if not piece:
        heard, info = _run_in_parts(settings, audio, language)
        if info is not None:
            return heard, info
    _arrange(settings, 1)
    segments, info = _whisper(settings, audio, language, words=_checked(audio) and not piece, own_lines=not piece)
    progress = following.get() or Progress()
    progress.begin(info)
    heard = []
    for segment in _with_text(segments, len(audio) / SAMPLE_RATE if piece else None):
        progress.add(_segment(segment, progress.heard_to / SAMPLE_RATE))
        heard.append(segment)
    return heard, info


def _run_in_parts(settings: Settings, audio, language: str | None):
    """What _run() gives for short audio, from parts that are heard at the same time, or ([], None) if one go is better."""
    progress = following.get() or Progress()
    heard, spoken = [], None
    try:
        for part in _several_at_a_time(settings, audio, spoken := _Spoken(language), short=True):
            heard += part.heard
            spoken.learn(part.info)
            spoken.tell(progress)
        return heard, spoken if spoken.parts else None
    except Abandoned:
        raise
    except Exception as exc:  # it only saves time
        log(f"transcribing in one go, because in parts it failed: {exc!r}")
        return [], None


def _usable(settings: Settings) -> Settings:
    """The settings without the graphics card, once it has turned out that it can't be used."""
    return replace(settings, whisper_device="cpu") if settings.whisper_device == "auto" and _gpu_unusable else settings


def _run_anyway(settings: Settings, audio, language: str | None, **how):
    """_run(), and once more on the CPU when the graphics card can't be used after all."""
    usable = _usable(settings)
    try:
        return _run(usable, audio, language, **how)
    except RuntimeError as exc:
        if not _is_gpu_problem(exc):
            raise
        if usable.whisper_device != "auto":
            raise RuntimeError(
                f"{exc}. The GPU needs NVIDIA's CUDA 12 and cuDNN 9 libraries. Install them or set "
                "REEL_LENS_WHISPER_DEVICE=cpu."
            ) from exc
        _remember_gpu_unusable(exc)
        return _run(_usable(settings), audio, language, **how)


class _Spoken:
    """The language of a recording that is heard in parts, as each part tells it.

    Whisper takes the language of a whole recording from its first LANGUAGE_S of speech. A part with less, such as ten
    minutes of music with a call in between, must not decide for the hours after it."""

    def __init__(self, named: str | None, language=None, language_probability=None, sure=False):
        self.named = named  # by the call
        self.language, self.language_probability, self.sure = language, language_probability, sure
        self.parts = 0
        self._most = 0.0

    @property
    def known(self) -> str | None:
        """What the next part is taken for; None: Whisper finds out."""
        return self.named or (self.language if self.sure else None)

    def learn(self, info) -> None:
        self.parts += 1
        speech = getattr(info, "duration_after_vad", 0.0) if info.language else 0.0
        if info.language and (self.language is None or (self.known is None and speech > self._most)):
            self.language, self.language_probability, self._most = info.language, info.language_probability, speech
        self.sure = self.sure or speech >= LANGUAGE_S

    def tell(self, progress: Progress) -> None:
        progress.language, progress.language_probability = self.language, _probability(self)
        progress.sure_of_language = self.sure


@dataclass
class _Part:
    """A part of a recording and what Whisper gave for it, with the times of the whole recording."""

    begin: int
    end: int
    info: object
    heard: list


def _at_its_place(segment, begin: int):
    """With the times of the whole recording, for a segment of the part that begins there."""
    segment = deepcopy(segment)
    for timed in (segment, *(getattr(segment, "words", None) or ())):
        timed.start += begin / SAMPLE_RATE
        timed.end += begin / SAMPLE_RATE
    return segment


def _several_at_a_time(settings: Settings, audio, spoken: _Spoken, begin: int = 0, short: bool = False) -> Iterator[_Part]:
    """The parts of a recording in their order, each when it was heard to its end, while several are heard at a time
    (streams.py). None at all where one after the other is better. The caller has `spoken` learn from them.

    Who follows gets a line as soon as all lines before it are there. `short`: heard as short audio is in one go."""
    most = _most_runs(settings)
    if most < 2:
        return
    waiting = long_audio.parts(audio, begin)
    first = list(islice(waiting, most))
    runs = _arrange(settings, 4 if len(first) > 2 else 2) if len(first) > 1 else 1
    if runs < 2:
        return
    log(f"transcribing {runs} parts at a time")
    progress = following.get() or Progress()
    spoken = copy(spoken)  # a part begins before the caller has the one before it

    def begun() -> Iterator[tuple[_Part, Iterable]]:
        for start, end in chain(first, waiting):
            sound = audio[start:end].astype("float32")
            if _silent(sound):
                yield _Part(start, end, SimpleNamespace(language=None, language_probability=None), []), ()
                continue
            segments, info = _whisper(settings, sound, spoken.known, words=short, own_lines=short)
            spoken.learn(info)
            yield _Part(start, end, info, []), segments

    def hear(begun: tuple[_Part, Iterable]) -> Iterator[_Part | object | None]:
        part, segments = begun
        yield part
        for segment in _with_text(segments, (part.end - part.begin) / SAMPLE_RATE):
            progress.working_on[part.begin] = segment.end
            yield _at_its_place(segment, part.begin)
        progress.working_on[part.begin] = (part.end - part.begin) / SAMPLE_RATE
        yield None

    part = None
    try:
        with closing(streams.in_order(begun(), hear, runs)) as news:
            for new in news:
                if new is None:
                    yield part
                elif isinstance(new, _Part):
                    if part is None:
                        progress.begin(new.info)
                    part = new
                else:
                    progress.add(_segment(new))
                    part.heard.append(new)
    finally:
        progress.working_on.clear()  # another run may follow, with one part after the other


def _run_in_pieces(settings: Settings, audio, language: str | None) -> tuple[list[Segment], SimpleNamespace]:
    """The lines of a long recording and what is known of its language. After a break it goes on where it was."""
    progress = following.get() or Progress()
    lines = progress.segments[: progress.kept]
    spoken = _Spoken(language, progress.language, progress.language_probability, progress.sure_of_language)
    for part in _pieces_heard(settings, audio, spoken, progress):
        progress.check_wanted()
        lines += [_segment(segment) for segment in part.heard]
        spoken.learn(part.info)
        spoken.tell(progress)
        if part.end < len(audio) or progress.stopped is None:  # else the sound was cut off here, maybe within a word
            progress.keep(lines, part.end)
        long_audio.give_back()
        log(f"heard {part.end / SAMPLE_RATE / 60:.0f} of {len(audio) / SAMPLE_RATE / 60:.0f} min")
    return lines, spoken


def _pieces_heard(settings: Settings, audio, spoken: _Spoken, progress: Progress) -> Iterator[_Part]:
    """The recording from where the last run ended, several parts at a time where that is faster, else piece by piece."""
    heard_to = progress.heard_to
    try:
        for part in _several_at_a_time(_usable(settings), audio, spoken, heard_to):
            yield part
            heard_to = part.end
    except Abandoned:
        raise
    except Exception as exc:  # it only saves time
        log(f"going on piece by piece, because several parts at a time failed: {exc!r}")
    for begin, end in long_audio.pieces(audio, heard_to):
        progress.check_wanted()
        heard, info = _run_anyway(settings, audio[begin:end].astype("float32"), spoken.known, piece=True)
        yield _Part(begin, end, info, [_at_its_place(segment, begin) for segment in heard])


def _is_gpu_problem(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(word in text for word in ("cublas", "cudnn", "cudart", "cuda"))


def _remember_gpu_unusable(exc: Exception) -> None:
    """With device 'auto', CTranslate2 picks an NVIDIA GPU even when the CUDA libraries are missing,
    which is common on Windows (December 2026: 'cublas64_12.dll is not found'). Fall back to the CPU."""
    global _gpu_unusable
    _gpu_unusable = True
    log(f"GPU not usable ({exc}); using the CPU from now on")


def _short_parts(frame):
    """The frame in parts of at most a minute of sound: in a file of 1 Hz, a single packet of 200 KB stands for 55 hours."""
    import av

    size = frame.sample_rate * 60
    if frame.samples <= size or size <= 0:
        yield frame
        return
    samples = frame.to_ndarray()
    width = 1 if frame.format.is_planar else frame.layout.nb_channels
    for start in range(0, frame.samples, size):
        part = av.AudioFrame.from_ndarray(
            samples[:, start * width : (start + size) * width].copy(), format=frame.format.name, layout=frame.layout.name
        )
        part.sample_rate = frame.sample_rate
        if start == 0:
            part.pts, part.time_base = frame.pts, frame.time_base
        yield part


def _form(frame) -> tuple[str, int, int]:
    return frame.format.name, frame.layout.nb_channels, frame.sample_rate


def decode_audio(media: Path, most_s: float) -> Iterator:
    """The first audio track as 16 kHz mono float32, a piece at a time, until there are `most_s` seconds of it.

    We decode ourselves instead of handing faster-whisper a path: faster-whisper 1.2.1 opens
    files with av.open(..., metadata_errors=...), which PyAV 19 no longer accepts (TypeError,
    measured on Windows in December 2026).
    """
    import av
    import numpy as np

    with open_media(media) as container:
        tracks = container.streams.audio
        if not tracks:
            return
        # Phones and cameras add sound in codecs FFmpeg does not know; those tracks have no codec context.
        track = next((track for track in tracks if track.codec_context is not None), None)
        if track is None:
            raise ValueError("The sound is in a format reel-lens cannot decode. Re-export the file with AAC sound")
        # The clock of the frames, so that a line and a picture with the same time belong together.
        origin = float(file_start(track) * SAMPLE_RATE)
        length = padded = 0
        # A long video has hundreds of thousands of packets. Each on its own through NumPy, they took longer than all the
        # decoding, so FFmpeg collects a second of them first.
        waiting, ticks = av.AudioFifo(), Fraction(1, SAMPLE_RATE)

        def collected():
            if waiting.samples:
                samples = waiting.read().to_ndarray().reshape(-1)
                damaged = ~(np.abs(samples) <= LOUDEST)  # true for NaN as well
                yield np.where(damaged, np.float32(0), samples) if damaged.any() else samples

        def placed(out):
            """The samples, behind the silence that is missing before them, once there is a second of them."""
            nonlocal length, padded
            clock = out.time_base
            if out.pts is not None and clock is not None:
                position = round(out.pts * clock.numerator * SAMPLE_RATE / clock.denominator - origin)
                gap = position - length
                # Millisecond container clocks can round adjacent packet times apart.
                if gap > 2 * SAMPLE_RATE // 1000:
                    if padded + gap > MAX_PADDING_SAMPLES:
                        raise ValueError("Audio timestamp gaps are too large. Please re-export the recording.")
                    yield from collected()
                    yield np.zeros(gap, dtype=np.float32)
                    length += gap
                    padded += gap
            # Sound that needs no conversion comes with the clock of its file, and AudioFifo takes one clock only.
            out.pts, out.time_base = None, ticks
            waiting.write(out)
            length += out.samples
            if waiting.samples >= SAMPLE_RATE:
                yield from collected()

        def new_resampler():
            return av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)

        def readable():
            """The packets up to where the file can't be read any more: what came before is still worth a transcript."""
            try:
                yield from packets(container, track)
            except av.FFmpegError as exc:
                if not length:
                    raise
                log(f"the sound can only be read up to {length / SAMPLE_RATE:.0f} s: {exc!r}")

        resampler = new_resampler()
        # A decode error closes container.decode()'s generator, losing all later
        # speech. Decode each packet separately so the next timestamp can restore the gap.
        for packet in readable():
            try:
                frames = packet.decode()
            except av.FFmpegError:
                # Not only "invalid data": the AAC decoder also answers a damaged packet with "not permitted".
                continue
            for frame in (part for frame in frames for part in _short_parts(frame)):
                try:
                    resampled = resampler.resample(frame)
                    if frame in resampled and _form(frame) != ("flt", 1, SAMPLE_RATE):
                        raise ValueError  # after sound that needs no conversion, PyAV hands on whatever follows as it is
                except ValueError:
                    # The sound changed its sample rate or channels, as recorded broadcasts do between programmes.
                    # The old resampler still holds about a millisecond, which goes with it.
                    fresh = new_resampler()
                    try:
                        resampled = fresh.resample(frame)
                    except ValueError:
                        continue  # no such sound exists: the frame comes from a damaged packet
                    resampler = fresh
                for out in resampled:
                    yield from placed(out)
                if length >= int(most_s * SAMPLE_RATE):
                    yield from collected()
                    return
        for out in resampler.resample(None):
            yield from placed(out)
        yield from collected()


def _levelled(audio):
    """The sound with its quiet parts made louder, so that the voice check hears someone who speaks far more quietly
    than another, as in an interview with one microphone.

    Next to a voice at normal level, with noise at -60 dB, it found 5 % of one 35 dB quieter and nothing at 40 dB; now 84 %
    of both. On 400 everyday noises (ESC-50) at three levels it finds no more speech than before.
    """
    import numpy as np

    count = len(audio) // LEVEL_BLOCK
    if not count:
        return audio
    blocks = audio[: count * LEVEL_BLOCK].reshape(count, LEVEL_BLOCK)
    loudness = np.sqrt(np.square(blocks).mean(axis=1))
    around = np.pad(loudness, 1)
    loudest = np.maximum(np.maximum(around[:-2], around[2:]), loudness)  # so that a pause stays one next to a voice
    gain = np.where(loudest < NOTHING_THERE, 1, np.clip(LEVEL / np.maximum(loudest, NOTHING_THERE), 1, MOST_GAIN))
    middles = (np.arange(count) + 0.5) * LEVEL_BLOCK
    return (audio * np.interp(np.arange(len(audio)), middles, gain)).astype(np.float32)


def _speech(audio) -> list[tuple[float, float]]:
    """Where someone speaks, in seconds, by Silero VAD (shipped with faster-whisper), with shorter
    pauses than Whisper's own filter so that a sentence between two others shows up on its own."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    piece = int(long_audio.LONGEST_S * SAMPLE_RATE)

    def spoken(begin: int):
        part = audio[begin : begin + piece].astype("float32", copy=False)
        for chunk in get_speech_timestamps(part, VadOptions(**SPEECH_CHECK)):
            yield begin, *((begin + chunk[edge]) / SAMPLE_RATE for edge in ("start", "end"))

    spans: list[tuple[float, float]] = []
    pieces = range(0, len(audio), piece)  # a long recording at once would take a multiple of its memory
    runs = streams.at_once(SPEECH_CHECK_BYTES) if len(pieces) > 1 else 1
    for begin, start, end in streams.in_order(pieces, spoken, runs):
        if begin and spans and start - spans[-1][1] < SPEECH_CHECK["min_silence_duration_ms"] / 1000:
            spans[-1] = (spans[-1][0], end)  # one sentence, cut at the end of a piece
        else:
            spans.append((start, end))
    return spans


def _spans(segments) -> list[tuple[float, float]]:
    """Where the transcript has text: word times when Whisper gives them, else segment times.
    A word longer than LONG_WORD_S counts with its two ends only."""
    spans: list[tuple[float, float]] = []
    for segment in segments:
        words = getattr(segment, "words", None)
        for start, end in [(w.start, w.end) for w in words] if words else [(segment.start, segment.end)]:
            if words and end - start > LONG_WORD_S:
                spans += [(start, start + LONG_WORD_S / 2), (end - LONG_WORD_S / 2, end)]
            else:
                spans.append((start, end))
    return spans


def missed_parts(speech: list[tuple[float, float]], spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Speech that no text covers, joined into parts and without the short ones."""
    covered = sorted((start - SEGMENT_SLACK_S, end + SEGMENT_SLACK_S) for start, end in spans)
    pieces: list[tuple[float, float]] = []
    for start, end in sorted(speech):
        for low, high in covered:
            if high <= start:
                continue
            if low >= end:
                break
            if low > start:
                pieces.append((start, low))
            start = max(start, high)
            if start >= end:
                break
        if start < end:
            pieces.append((start, end))
    return [(start, end) for start, end in _together(pieces, MISSED_JOIN_S) if end - start >= MISSED_MIN_S]


def _together(parts: Iterable[tuple[float, float]], pause: float) -> list[tuple[float, float]]:
    """The parts, those with less than `pause` between them as one."""
    joined: list[tuple[float, float]] = []
    for start, end in parts:
        if joined and start - joined[-1][1] < pause:
            joined[-1] = (joined[-1][0], end)
        else:
            joined.append((start, end))
    return joined


def _left_without_text(audio, lines: list[Segment]) -> list[Missed]:
    """Where the transcript of a long recording has no line although someone speaks for LEFT_OUT_S or longer.

    Whisper passes over what it takes for no speech, and _gives_up_on_one_sign over what it can't write. Only the places
    between the lines are listened to, by the voice check alone: 0.3 s for a meeting of three hours."""
    missed: list[Missed] = []
    try:
        reached = 0.0
        for line_start, line_end in [*sorted((s.start, s.end) for s in lines), (len(audio) / SAMPLE_RATE, math.inf)]:
            if line_start - reached >= LEFT_OUT_S:
                missed += _speaks_long(audio, reached, line_start)
            reached = max(reached, line_end)
    except Exception as exc:  # the check must never cost the transcript itself
        log(f"no look for speech without text: {exc!r}")
        return []
    return missed


def _speaks_long(audio, start: float, end: float) -> list[Missed]:
    """Where someone speaks for LEFT_OUT_S or longer in all from `start` to `end`, in as few places as fit."""
    spoken: list[tuple[float, float]] = []
    piece = int(long_audio.LONGEST_S * SAMPLE_RATE)
    for begin in range(int(start * SAMPLE_RATE), int(end * SAMPLE_RATE), piece):
        sound = audio[begin : min(begin + piece, int(end * SAMPLE_RATE))].astype("float32")
        if not _silent(sound):
            spoken += [(begin / SAMPLE_RATE + a, begin / SAMPLE_RATE + b) for a, b in _speech(_levelled(sound))]
    places = _together(spoken, LEFT_OUT_PAUSE_S)
    long = [(a, b) for a, b in places if sum(e - s for s, e in spoken if a <= s < b) >= LEFT_OUT_S]
    return [Missed(round(a, 2), round(b, 2)) for a, b in long]


def _detect_language(settings: Settings, audio) -> tuple[str, float]:
    language, probability, _all = _model(settings).detect_language(audio=audio)
    return language, probability


def _run_words(settings: Settings, audio, language: str | None):
    """Second pass: the audio holds only speech, so no VAD; word times map the text back to its part.
    One decode, no retries at higher temperatures (see FAILED_COMPRESSION): with them a 26 s window took 50 to 58 s
    on 4 CPU cores and still came back as one word with fifty repeated letters."""
    return _decode_words(settings, audio, language)[0]


def _decode_words(settings: Settings, audio, language: str | None):
    model = _model(settings)

    def heard_in(language: str | None):
        return model.transcribe(
            audio, language=language, vad_filter=False, beam_size=5, word_timestamps=True, temperature=0.0
        )

    segments, info = heard_in(language) if language else _heard_in_its_language(model, audio, heard_in)
    return [s for s in segments if s.text and s.text.strip()], info.language


def _windows(parts: list[tuple[float, float]]):
    """Missed parts packed into windows of up to RETRY_WINDOW_S of audio, one Whisper pass each,
    RETRY_LIMIT_S in total. Returns the windows and the parts (or ends of parts) left over."""
    windows: list[list[tuple[float, float]]] = []
    rest: list[tuple[float, float]] = []
    budget = RETRY_LIMIT_S
    used = 0.0
    for start, end in parts:
        stop = min(end, start + budget)
        if stop - start < MISSED_MIN_S:
            rest.append((start, end))
            continue
        budget -= stop - start
        if stop < end:
            rest.append((stop, end))
        if not windows or used + (stop - start) > RETRY_WINDOW_S:
            windows.append([])
            used = 0.0
        windows[-1].append((start, stop))
        used += stop - start
    return windows, rest


def _pack(audio, window: list[tuple[float, float]]):
    """The parts of one window back to back, RETRY_SPACER_S of silence between them, and where each starts."""
    import numpy as np

    spacer = np.zeros(round(RETRY_SPACER_S * SAMPLE_RATE), dtype=np.float32)
    pieces, offsets, position = [], [], 0
    for start, stop in window:
        if pieces:
            pieces.append(spacer)
            position += len(spacer)
        offsets.append(position / SAMPLE_RATE)
        piece = audio[round(start * SAMPLE_RATE) : round(stop * SAMPLE_RATE)]
        pieces.append(piece)
        position += len(piece)
    return np.concatenate(pieces).astype(np.float32, copy=False), offsets


def _place(window: list[tuple[float, float]], offsets: list[float], start: float, end: float):
    """Map a time span of the packed audio back to the video: (part index, start, end)."""
    index = max(bisect.bisect_right(offsets, (start + end) / 2) - 1, 0)
    low, high = window[index]
    shift = low - offsets[index]
    return index, min(max(start + shift, low), high), min(max(end + shift, low), high)


def _failed(segment) -> bool:
    """A second-pass segment Whisper itself would have retried for its log probability: no text."""
    return getattr(segment, "avg_logprob", 0.0) < FAILED_LOGPROB


def _repetitive(text: str) -> bool:
    """A line that repeats itself like a looped decode ("Amécaléééé…"), by Whisper's compression ratio."""
    data = text.encode("utf-8")
    return len(data) / len(zlib.compress(data)) > FAILED_COMPRESSION


def _lines(window: list[tuple[float, float]], offsets: list[float], segments) -> list[list]:
    """Second-pass text per part as [part index, start, end, text, unsure], at most RETRY_LINE_S a line.
    Words are placed one by one, because one Whisper segment can run across two parts."""
    lines: list[list] = []
    for segment in segments:
        if _failed(segment):
            continue
        unsure = getattr(segment, "avg_logprob", 0.0) < UNSURE_LOGPROB
        words = [(w.start, w.end, w.word) for w in (getattr(segment, "words", None) or [])]
        for word_start, word_end, word in words or [(segment.start, segment.end, segment.text)]:
            index, begin, finish = _place(window, offsets, word_start, word_end)
            last = lines[-1] if lines else None
            if last and last[0] == index and finish - last[1] <= RETRY_LINE_S:
                last[2] = max(last[2], finish)
                last[3] += word
                last[4] = last[4] or unsure
            else:
                lines.append([index, begin, finish, word, unsure])
    return [line for line in lines if line[3].strip()]


def _runs(words: list[str], size: int) -> list[tuple[str, ...]]:
    return [tuple(words[i : i + size]) for i in range(len(words) - size + 1)]


def _repeats(text: str, start: float, end: float, first) -> bool:
    """Whether a second-pass line only says again what the first pass has next to it. Word times can
    bunch up: in a self-made 21 min clip a 3.6 s sentence got all its words within its first second,
    so the rest of it looked like speech without text."""
    words = _WORD.findall(text.lower())
    if not words:
        return False
    size = min(REPEAT_RUN, len(words))
    nearby = [
        word
        for s in first
        if s.end >= start - REPEAT_NEAR_S and s.start <= end + REPEAT_NEAR_S
        for word in _WORD.findall(s.text.lower())
    ]
    known = set(_runs(nearby, size))
    runs = _runs(words, size)
    return sum(run in known for run in runs) >= REPEAT_SHARE * len(runs)


def _languages(settings: Settings, audio, window: list[tuple[float, float]], language: str | None, deadline: float):
    """The parts of a window grouped by the language to transcribe them in, {spoken: {part: reported}}
    with reported being what Whisper heard when it was sure, and the parts whose language Whisper can't
    tell (below RETRY_LANGUAGE_SURE). Each part is heard on its own, because a window packs parts from
    all over the clip. Measured with the small model on self-made clips of English with French sentences:
    packed, the eleven parts of an 8 min clip sounded French at 51 % although five sounded English on
    their own, and the window came back as nonsense; the six parts of a 4 min clip sounded French at
    35 %. One by one, French parts of over 2 s sounded French (53 to 82 %); shorter ones can sound
    English and are then reported as missed (see _new_lines)."""
    groups: dict[str, dict[tuple[float, float], str | None]] = {}
    unsure: list[tuple[float, float]] = []
    for part in window:
        _in_time(deadline)
        heard, probability = _detect_language(settings, _pack(audio, [part])[0])
        sure = probability >= RETRY_LANGUAGE_SURE
        if sure or not language:
            groups.setdefault(heard, {})[part] = heard if sure else None
        else:
            unsure.append(part)
    return groups, unsure


def _new_lines(parts: list[tuple[float, float]], offsets: list[float], segments, first, own: bool):
    """Second-pass lines worth showing, and the parts that still have no text. A part whose line only
    repeats the first pass is covered after all; one with only symbols ("♪") is not. In the clip's own
    language (`own`), which already left these parts out, neither is a line Whisper is unsure of nor one
    it wrote in another part too (LOOP_WORDS): on self-made clips every such line was invented, French
    heard as English."""
    lines = [
        line
        for line in _lines(parts, offsets, segments)
        if _WORD.search(line[3]) and not _repetitive(line[3]) and not (own and line[4])
    ]
    repeated = [line for line in lines if _repeats(line[3], line[1], line[2], first)]
    fresh = [line for line in lines if not _repeats(line[3], line[1], line[2], first)]
    key = [" ".join(_WORD.findall(line[3].lower())) for line in fresh]
    count = Counter(key)
    new = [line for line, k in zip(fresh, key) if not own or count[k] < 2 or len(k.split()) < LOOP_WORDS]
    covered = {line[0] for line in repeated + new}
    return new, [part for index, part in enumerate(parts) if index not in covered]


class _OutOfTime(Exception):
    pass


def _in_time(deadline: float) -> None:
    if _clock() > deadline:
        raise _OutOfTime


def _second_pass(settings: Settings, audio, first, language: str | None, deadline: float):
    """Transcribe speech the first pass (`first`, Whisper segments) left out again, in the language
    Whisper hears in it, until `deadline` (a _clock() time). Returns the new segments, the parts that
    still have no text, and how many parts were not checked (None if the check itself failed).
    Unchecked parts are not listed: word
    alignment can bunch a sentence's words at its start (seen in a self-made 21 min clip), so such a
    part may have its text after all."""
    try:
        audio = _levelled(audio)
        windows, rest = _windows(missed_parts(_speech(audio), _spans(first)))
    except Exception as exc:  # the check must never cost the transcript itself
        log(f"check for missed speech skipped: {exc!r}")
        return [], [], None
    unchecked = len(rest)
    if rest:
        log(f"{len(rest)} parts of possibly missed speech left unchecked (limit {RETRY_LIMIT_S:.0f} s)")
    if windows:
        _arrange(settings, 1)  # one window after the other
    extra: list[Segment] = []
    missed: list[Missed] = []
    for number, window in enumerate(windows):
        left = sum(len(w) for w in windows[number:])
        try:
            _in_time(deadline)
            groups, unsure = _languages(settings, audio, window, language, deadline)
            if unsure:
                log(f"{len(unsure)} missed parts in a language Whisper can't tell")
            missed += [Missed(round(a, 2), round(b, 2)) for a, b in unsure]
            left -= len(unsure)
            for spoken, reported in groups.items():
                _in_time(deadline)
                parts = list(reported)
                packed, offsets = _pack(audio, parts)
                segments = _run_words(settings, packed, spoken)
                new, empty = _new_lines(parts, offsets, segments, first, own=spoken == language)
                log(f"second pass over {len(parts)} missed parts in {spoken}: {len(new)} new lines")
                extra += [Segment(round(a, 2), round(b, 2), text.strip(), unsure, spoken) for _i, a, b, text, unsure in new]
                # A part the clip's own language left out twice: what Whisper heard there means little.
                heard = {part: None for part in parts} if spoken == language else reported
                missed += [Missed(round(a, 2), round(b, 2), heard[(a, b)]) for a, b in empty]
                left -= len(parts)
        except _OutOfTime:
            log(f"no time left for a second pass over {left} possibly missed parts")
            unchecked += left
            break
        except Exception as exc:
            log(f"second pass over missed speech stopped: {exc!r}")
            unchecked += left
            break
    return extra, sorted(missed, key=lambda m: m.start), unchecked


# How long a call waits while another reel-lens call transcribes the same file, then takes its transcript
# from the cache instead of transcribing it a second time. The other call can be a parallel tool call, the
# second server Claude Desktop starts, another app, or the same request asked again after the app stopped
# waiting: the first call runs on until its transcript is cached, and two runs on the same CPU cores made
# both slower, so the second call often ran out of time too. As long as the download lock (VIDEO_LOCK_WAIT_S).
TRANSCRIPT_LOCK_WAIT_S = 15 * 60


def finished(cached_file: Path, settings: Settings) -> Transcript | None:
    """The cached transcript, if there is a complete one, or one that goes as far as the settings allow. One that the free
    memory cut short is made again, because there may be more of it now."""
    if not cached_file.is_file():
        return None
    cached = _load_cached(cached_file)
    if cached is None or (cached.stopped is not None and cached.stopped.at < settings.longest_sound_s):
        return None
    # One with unchecked places (written before they were kept out of the cache) is made again.
    return cached if cached.unchecked == 0 else None


def transcribe(
    media: Path,
    settings: Settings,
    language: str | None = None,
    subtitles: Callable[[], Iterable[Subtitles]] | None = None,
) -> Transcript:
    """The transcript of media's first audio track, from the cache or made now, one call per file at a time.

    `subtitles` fetches the ones the site has, best first. The first that fit the sound (see subtitles.py) take the
    place of Whisper's transcript. A call that names a language wants to have it recognised, so they stay out."""
    language = normalize_language(language)
    cached_file = cache_path(settings, media, language)
    cached = finished(cached_file, settings)
    if cached is not None:
        return cached
    lock = settings.cache_dir / "locks" / f"{cached_file.name}.lock"  # the transcripts folder holds transcripts only
    with ExitStack() as held:
        try:
            cache_folder(settings, "locks")
            held.enter_context(file_lock(lock, TRANSCRIPT_LOCK_WAIT_S, "transcribing this file"))
        except LockTimeout as exc:  # an OSError too, hence the order
            raise LockTimeout(f"{exc}; try again in a few minutes") from None
        except OSError as exc:  # the lock file cannot be made or opened, for example in a read-only cache
            log(f"transcribing without a lock: {exc}")
        else:
            cached = finished(cached_file, settings)  # made by the call this one waited for
            if cached is not None:
                return cached
        with _keeping_models(), waiting.as_the_computer_allows():
            return _transcribe(media, settings, language, cached_file, subtitles if language is None else None)


def _most_seconds(settings: Settings) -> long_audio.Limit:
    """How much sound is transcribed at most, and what sets the limit."""
    needed = 0 if _key(_usable(settings)) in _models else model_bytes(settings.whisper_model, settings.cache_dir / "models")
    fits = long_audio.seconds_that_fit(needed)
    if not fits:
        raise MemoryError(f"Whisper's model '{settings.whisper_model}' does not fit into what is left")
    if fits < settings.longest_sound_s:
        return long_audio.Limit(fits, "memory", needed)
    return long_audio.Limit(settings.longest_sound_s, "length", needed)


def more_fits(transcript: Transcript | None, settings: Settings) -> bool:
    """Whether the free memory cut this transcript short and is now enough for much more, because the user closed other
    programs. Much more: the free memory goes up and down by itself, and 20 MB are ten minutes of sound."""
    if transcript is None or transcript.stopped is None or transcript.stopped.reason != "memory":
        return False
    try:
        most = _most_seconds(settings).seconds
    except MemoryError:
        return False
    return most >= min(2 * transcript.stopped.at, settings.longest_sound_s)


def _joined(lines: Sequence[Line]) -> list[Segment]:
    """Subtitles in lines as long as Whisper's: a site cuts them after a few words, and each cut costs a time."""
    whole: list[Segment] = []
    for line in lines:
        if not words(line.text):
            continue
        text = spoken(line.text)
        last = whole[-1] if whole else None
        if (
            last is not None
            and line.start - last.end < SUBTITLE_PAUSE_S
            and line.end - last.start <= RETRY_LINE_S
            and not last.text.endswith(SENTENCE_ENDS)
            and len(last.text) < SUBTITLE_CHARS
        ):
            whole[-1] = replace(last, end=round(line.end, 2), text=f"{last.text} {text}")
        else:
            whole.append(Segment(round(line.start, 2), round(line.end, 2), text))
    return whole


def _fitting(settings: Settings, audio, fetch: Callable[[], Iterable[Subtitles]]) -> Transcript | None:
    """The first of the site's subtitles that fit the sound, as a transcript. Whatever goes wrong, Whisper transcribes."""
    try:
        speech = None
        heard: dict[float, Heard] = {}
        for found in fetch():
            if speech is None:  # nobody needs it for a video without subtitles
                runs = _arrange(settings, min(_most_runs(settings), PLACES_AT_A_TIME))
                speech = _speech(audio)
            languages: list[str] = []
            with closing(_listen(settings, audio, speech, found.lines, heard, runs)) as places_heard:
                why_not = misfit(found.lines, _noting(places_heard, languages), speech)
            if why_not:
                log(f"the site's subtitles ({found.language}) are not used: {why_not}")
                continue
            log(f"the site's subtitles ({found.language}) fit the sound in {len(heard)} places")
            return Transcript(
                language=max(languages, key=languages.count),  # of as many places each, that of the first
                language_probability=None,
                model=settings.whisper_model,
                segments=_joined(found.lines),
                missed=[Missed(round(start, 2), round(end, 2)) for start, end in missed_parts(speech, texts(found.lines))],
                source="subtitles",
            )
    except Exception as exc:
        log(f"the site's subtitles could not be compared with the sound: {exc!r}")
        if settings.whisper_device == "auto" and _is_gpu_problem(exc):
            _remember_gpu_unusable(exc)
            return _fitting(replace(settings, whisper_device="cpu"), audio, fetch)
    return None


def _noting(places_heard: Iterable[Heard], languages: list[str]) -> Iterator[Heard]:
    """The places as they come, with their languages in the same order. `heard` has them as the threads were done."""
    for place in places_heard:
        languages.append(place.language)
        yield place


def _listen(
    settings: Settings,
    audio,
    speech: list[tuple[float, float]],
    lines: Sequence[Line],
    heard: dict[float, Heard],
    runs: int = 1,
) -> Iterator[Heard]:
    """What Whisper hears in a few places, after the first `runs` of them at a time. `heard` keeps them for the next
    subtitles."""

    def listen(start: float) -> Iterator[Heard]:
        if start not in heard:
            part = audio[round(start * SAMPLE_RATE) : round((start + PLACE_S) * SAMPLE_RATE)]
            segments, language = _decode_words(settings, part.astype("float32"), None)
            spoken = [w for segment in segments for w in segment.words or []]
            timed = [(start + (w.start + w.end) / 2, word) for w in spoken for word in words(w.word)]
            heard[start] = Heard(timed, language)
        yield heard[start]

    starts = places(speech, len(audio) / SAMPLE_RATE, lines)
    # Most subtitles that do not fit fail at the first place, so no other begins before that is clear.
    for some in (starts[:1], starts[1:]):
        yield from streams.in_order(some, listen, runs)


def _transcribe(
    media: Path,
    settings: Settings,
    language: str | None,
    cached_file: Path,
    subtitles: Callable[[], Iterable[Subtitles]] | None = None,
) -> Transcript:
    limit = _most_seconds(settings)
    progress = following.get() or Progress()
    before = pieces_on_disk(cached_file)
    if before is not None and before.heard_to > progress.heard_to:
        log(f"going on behind the {before.heard_to / SAMPLE_RATE / 60:.0f} min an earlier run heard")
        progress.go_on_from(before)
    progress.save = partial(_save_pieces, cached_file, settings.whisper_model)
    # From here on, because loading three hours of sound alone takes half a minute.
    progress.comparing = subtitles is not None
    audio = load_audio(media, limit)
    if len(audio) == 0:
        raise ValueError("The track yielded no audio samples. Check the sound and re-export the recording")
    long_audio.give_back()
    progress.check_wanted()  # the call may have failed since, and the model may still have to be downloaded
    if len(audio) >= int(limit.seconds * SAMPLE_RATE):
        # A run that goes on may find less free memory than the one before. What that one heard still counts.
        progress.stopped = Stopped(round(max(len(audio), progress.heard_to) / SAMPLE_RATE, 2), limit.reason)
        log(f"only the first {progress.stopped.at / 60:.0f} min are transcribed ({limit.reason})")
    elif progress.heard_to > len(audio):  # a file on the disk said so
        log("what an earlier run heard is longer than the sound, so it starts anew")
        progress.start_anew()
    # Not where only a part of the sound is there to compare them with, and not where Whisper has begun already.
    if (
        subtitles is not None
        and progress.stopped is None
        and not progress.heard_to
        and len(audio) >= SUBTITLES_MIN_S * SAMPLE_RATE
    ):
        fitting = _fitting(_usable(settings), audio, subtitles)
        if fitting is not None:
            progress.whole = fitting
            sounds = hear(audio, settings.cache_dir / "models")
            fitting = replace(fitting, sounds=None if sounds is None else sounds.sounds)
            _keep(cached_file, fitting)
            return fitting
    progress.comparing = False

    extra: list[Segment] = []
    missed: list[Missed] = []
    unchecked: int | None = 0
    if _checked(audio) and not progress.heard_to:
        models = settings.cache_dir / "models"
        with ThreadPoolExecutor(1) as beside:
            # In silence there is nothing to listen for, and the model would be downloaded for nothing.
            opened = None if _silent(audio) else beside.submit(open_model, models)
            said, info = _run_anyway(settings, audio, language)
            progress.heard_all = True
            lines = [_segment(segment) for segment in said]
            deadline = _clock() + RETRY_DEADLINE_S
            # Whisper names a language for everything but silence.
            sounds = beside.submit(hear, audio, models, opened) if info.language else None
            extra, missed, unchecked = _second_pass(_usable(settings), audio, said, info.language, deadline)
        heard = sounds and sounds.result()
    else:
        lines, info = _run_in_pieces(settings, audio, language)
        missed = progress.missed = _left_without_text(audio, lines)
        progress.heard_all = True
        log(f"missed speech is named, not transcribed again: the audio is longer than {CHECK_MAX_S / 60:.0f} min")
        heard = hear(audio, settings.cache_dir / "models") if info.language else None
    found = sorted(lines + extra, key=lambda s: (s.start, s.end))
    if heard is not None:
        found = [replace(s, voice=heard.voice_between(s.start, s.end)) if s.unsure else s for s in found]
    transcript = Transcript(
        language=info.language,
        language_probability=_probability(info),
        model=settings.whisper_model,
        segments=found,
        missed=missed,
        unchecked=unchecked,
        stopped=progress.stopped,
        sounds=None if heard is None else heard.sounds,
    )
    if unchecked is None:
        return transcript  # No reliable count. Let the next call try the check again.
    if unchecked:
        # The check for missed speech did not get everywhere: the time ran out, there was more of it than
        # RETRY_LIMIT_S, or it failed. Cached, this transcript would be the answer for good and no later
        # call would check again.
        log(f"transcript not cached: {unchecked} places were not checked for missed speech; the next call checks again")
        return transcript
    # A transcript that stops early can go on later, with more memory or a higher limit.
    if _keep(cached_file, transcript) and transcript.stopped is None:
        try:
            _pieces_path(cached_file).unlink(missing_ok=True)
        except OSError as exc:  # it does no harm: a finished transcript comes first
            log(f"could not delete the pieces of a finished transcript: {exc}")
    return transcript


def _keep(cached_file: Path, transcript: Transcript) -> bool:
    data = json.dumps(asdict(transcript), ensure_ascii=False, indent=1)
    if _validated_transcript(data) is None:
        log("transcript not cached: the recogniser returned invalid transcript data")
        return False
    return _write(cached_file, data.encode("utf-8"))


def _write(file: Path, data: bytes) -> bool:
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        # Keep partial JSON out of concurrent reads. Replace on the same filesystem.
        with tempfile.TemporaryDirectory(prefix=SAVING_PREFIX, dir=file.parent) as directory:
            temporary = Path(directory) / "transcript.json"
            temporary.write_bytes(data)
            temporary.replace(file)
    except OSError as exc:
        log(f"could not cache transcript: {exc}")
        return False
    return True
