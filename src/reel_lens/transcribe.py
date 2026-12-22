"""Speech to text with faster-whisper, fully local. Results are cached as JSON."""

from __future__ import annotations

import bisect
import hashlib
import json
import math
import re
import tempfile
import threading
import time
import zlib
from collections import Counter
from contextlib import ExitStack
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from pydantic import TypeAdapter

from .config import OWN_FILE_S, Settings
from .frames import open_media, packets, video_stream
from .locks import LockTimeout, file_lock
from .log import log
from .models import ensure_model
from .reader import load_audio

_LANGUAGE = re.compile(r"^[a-z]{2,3}$")
SAMPLE_RATE = 16000
# Bound extra silence from corrupt timestamps to 20 minutes (about 77 MB of float32).
MAX_PADDING_SAMPLES = 20 * 60 * SAMPLE_RATE
LENGTH_SLACK_S = 10.0  # sites round the length down, and a sound track often ends a little after the pictures
# Whisper invents words over music. Measured with the small model in December 2026: real speech
# had an average log probability between -0.10 and -0.18 per segment, invented text over music
# between -0.49 and -0.67. Segments below this line are marked as unsure, never dropped.
UNSURE_LOGPROB = -0.4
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
# Word times can be a few tenths of a second off the speech they belong to.
SEGMENT_SLACK_S = 0.3
# The check needs word times: segment times can run over speech Whisper left out (one English
# sentence over 4 to 11 s, a French one in between, in a self-made clip) and drift by seconds (7 s at
# the end of a self-made 4 min English clip). Measured with the small model on 4 CPU cores, first pass
# without and with word times: 4 min 45.3/48.9 s and 46.3/42.2 s, 10 min 118.3 s and 114.9 s (no
# difference beyond noise; the whole check cost 3.5 % at 4 min in the review), 20 min 198 s and 218 s
# (+10 %). Longer audio is not checked. On 4 cores the first pass of a 9:50 min clip already took
# 100.6 s, past RETRY_DEADLINE_S, so there only the number of unchecked places is reported; self-made
# 5, 7 and 8 min clips took about 80 s, so depending on the video time can run out from about 5 min.
CHECK_MAX_S = 600.0
# Word alignment can stretch a word over speech Whisper left out ("bought" over 3.8 s of French in a
# self-made clip). Spoken words were at most 1.18 s long in self-made English and German speech
# and in the reel above (median 0.28 s), so a longer word covers only its two ends.
LONG_WORD_S = 1.5
# Uncovered speech closer together than this is one part; shorter parts are breaths, laughs or a
# word Whisper dropped on purpose ("um") and are not reported.
MISSED_JOIN_S = 0.5
MISSED_MIN_S = 1.0
# Missed parts are packed into windows below Whisper's 30 s, a short silence between them, so that a
# few seconds of missed speech cost one pass instead of one per part. At most RETRY_LIMIT_S of missed
# speech per file is transcribed again, so the tool call stays within client time limits (Claude
# Desktop stops waiting after 180 s); the rest is reported as missed.
RETRY_WINDOW_S = 25.0
RETRY_SPACER_S = 0.5
RETRY_LIMIT_S = 120.0
# Second-pass text of one part is joined into lines of up to this length, like Whisper's own segments.
RETRY_LINE_S = 12.0
# No language check or second pass starts later than this after the transcription began; what is left
# is not checked instead of losing the whole call (Claude Desktop stops waiting after 180 s). Measured
# with the small model on 4 CPU cores: a language check about 1.2 s, one decode of up to 26 s of packed
# speech 1.6 to 13 s. With Whisper's retries at higher temperatures (no longer used, see _run_words) one
# decode took up to 58 s.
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
_models: dict[tuple[str, str, str], object] = {}
_lock = threading.Lock()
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


@dataclass(frozen=True)
class Missed:
    """Speech with no text in the transcript: another language or dialect, singing, or noise."""

    start: float
    end: float
    # What Whisper heard there, when it was sure enough.
    language: str | None = None


@dataclass(frozen=True)
class Transcript:
    language: str | None
    language_probability: float | None
    model: str
    segments: list[Segment]  # An empty list means no words. A missing list means an incomplete file.
    missed: list[Missed] = field(default_factory=list)
    # Places that may hold speech without text but that the second pass did not reach (time limit,
    # RETRY_LIMIT_S or an error): the transcript may be incomplete there.
    # None means the check itself failed before it could count the places.
    unchecked: int | None = 0


def normalize_language(language: str | None) -> str | None:
    if language is None:
        return None
    language = language.strip().lower()
    if not language or language == "auto":
        return None
    if not _LANGUAGE.match(language):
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
    # Earlier transcripts closed gaps in the audio timeline and may contain stale timestamps.
    return settings.cache_dir / "transcripts" / f"timeline2-{digest}-{model}-{language or 'auto'}.json"


_cached_transcript = TypeAdapter(Transcript)


def _load_cached(path: Path) -> Transcript | None:
    try:
        return _validated_transcript(path.read_bytes())
    except OSError:
        return None


def _validated_transcript(data: bytes | str) -> Transcript | None:
    # Check the same JSON on both paths. Dataclass constructors alone accept e.g. null text.
    try:
        cached = _cached_transcript.validate_json(data, strict=True, extra="forbid")
    except ValueError:
        return None
    probability = cached.language_probability
    if probability is not None and not 0 <= probability <= 1:
        return None
    for parts in (cached.segments, cached.missed):
        if any(not (0 <= part.start <= part.end and math.isfinite(part.end)) for part in parts):
            return None
    return cached


# Without REEL_LENS_WHISPER_COMPUTE: int8, the fastest on the CPUs we measured.
DEFAULT_COMPUTE_TYPE = "int8"
# CTranslate2 refuses a compute type the computer can't run efficiently while the model loads.
# Its Windows on ARM build (4.9.3) multiplies with OpenBLAS and has no int8 on the CPU
# (OpenNMT/CTranslate2#2099), so the default int8 made every transcript fail there.
_TYPE_REFUSED = re.compile(r"Requested \S+ compute type, but the target device or backend do not support")


def _model(settings: Settings):
    key = (settings.whisper_model, settings.whisper_device, settings.whisper_compute_type)
    with _lock:
        if key not in _models:
            from faster_whisper import WhisperModel

            path = ensure_model(settings.whisper_model, settings.cache_dir / "models")
            log(f"loading Whisper model '{settings.whisper_model}'")
            chosen = settings.whisper_compute_type
            try:
                model = WhisperModel(
                    str(path), device=settings.whisper_device, compute_type=chosen or DEFAULT_COMPUTE_TYPE
                )
            except ValueError as exc:
                if not _TYPE_REFUSED.search(str(exc)) or chosen == "auto":
                    raise
                if chosen is not None:
                    # A type the user chose is never replaced behind their back (as for the device).
                    raise ValueError(f"{exc} Set REEL_LENS_WHISPER_COMPUTE=auto or remove the setting.") from exc
                # 'auto': the fastest type this computer and CTranslate2 build support
                log(f"{exc} Using REEL_LENS_WHISPER_COMPUTE=auto instead.")
                model = WhisperModel(str(path), device=settings.whisper_device, compute_type="auto")
            _models[key] = model
        return _models[key]


def _checked(audio) -> bool:
    """Whether the audio is short enough for the check for missed speech (see CHECK_MAX_S)."""
    return len(audio) <= CHECK_MAX_S * SAMPLE_RATE


def _run(settings: Settings, audio, language: str | None):
    """Transcribe and consume the lazy segment generator here, so GPU errors surface inside the caller's try.
    Word times only where the check for missed speech needs them."""
    segments, info = _model(settings).transcribe(
        audio, language=language, vad_filter=True, beam_size=5, word_timestamps=_checked(audio)
    )
    return [s for s in segments if s.text and s.text.strip()], info


def _is_gpu_problem(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(word in text for word in ("cublas", "cudnn", "cudart", "cuda"))


def _remember_gpu_unusable(exc: Exception) -> None:
    """With device 'auto', CTranslate2 picks an NVIDIA GPU even when the CUDA libraries are missing,
    which is common on Windows (December 2026: 'cublas64_12.dll is not found'). Fall back to the CPU."""
    global _gpu_unusable
    _gpu_unusable = True
    log(f"GPU not usable ({exc}); using the CPU from now on")


def decode_audio(media: Path, limit_s: float = math.inf):
    """The first audio track as 16 kHz mono float32, the input Whisper expects. ValueError if it is over `limit_s`.

    We decode ourselves instead of handing faster-whisper a path: faster-whisper 1.2.1 opens
    files with av.open(..., metadata_errors=...), which PyAV 19 no longer accepts (TypeError,
    measured on Windows in December 2026).
    """
    import av
    import numpy as np

    chunks = []
    with open_media(media) as container:
        if not container.streams.audio:
            return np.zeros(0, dtype=np.float32)
        # Match the video clock used by frames_at. For audio-only files start at the audio origin.
        stream = video_stream(container) or container.streams.audio[0]
        origin = stream.start_time * stream.time_base if stream.start_time and stream.time_base else 0
        written = padded = 0

        def append(out):
            nonlocal written, padded
            if out.pts is not None and out.time_base is not None:
                position = round((out.pts * out.time_base - origin) * SAMPLE_RATE)
                gap = position - written
                # Millisecond container clocks can round adjacent packet times apart.
                if gap > 2 * SAMPLE_RATE // 1000:
                    if padded + gap > MAX_PADDING_SAMPLES:
                        raise ValueError("Audio timestamp gaps are too large. Please re-export the recording.")
                    chunks.append(np.zeros(gap, dtype=np.float32))
                    written += gap
                    padded += gap
            chunks.append(out.to_ndarray().reshape(-1))
            written += out.samples

        resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
        # A decode error closes container.decode()'s generator, losing all later
        # speech. Decode each packet separately so the next timestamp can restore the gap.
        for packet in packets(container, container.streams.audio[0]):
            try:
                frames = packet.decode()
            except av.error.InvalidDataError:
                continue
            for frame in frames:
                # Counted, because for some formats the stated length is only an estimate (MP3: from its start).
                if written / SAMPLE_RATE + frame.samples / max(frame.sample_rate, 1) > limit_s + LENGTH_SLACK_S:
                    raise _too_long(limit_s)
                for out in resampler.resample(frame):
                    append(out)
        for out in resampler.resample(None):
            append(out)
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32, copy=False)


def _too_long(limit_s: float) -> ValueError:
    most = OWN_FILE_S / 60
    limit = f"the limit (REEL_LENS_MAX_MINUTES, up to {most:g})" if limit_s < OWN_FILE_S else "the most reel-lens takes"
    return ValueError(f"the sound is longer than {limit_s / 60:g} minutes, {limit}. Cut the file into parts")


def _speech(audio) -> list[tuple[float, float]]:
    """Where someone speaks, in seconds, by Silero VAD (shipped with faster-whisper), with shorter
    pauses than Whisper's own filter so that a sentence between two others shows up on its own."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    if len(audio) == 0:
        return []
    chunks = get_speech_timestamps(audio, VadOptions(**SPEECH_CHECK))
    return [(chunk["start"] / SAMPLE_RATE, chunk["end"] / SAMPLE_RATE) for chunk in chunks]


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
    parts: list[tuple[float, float]] = []
    for start, end in pieces:
        if parts and start - parts[-1][1] < MISSED_JOIN_S:
            parts[-1] = (parts[-1][0], end)
        else:
            parts.append((start, end))
    return [(start, end) for start, end in parts if end - start >= MISSED_MIN_S]


def _detect_language(settings: Settings, audio) -> tuple[str, float]:
    language, probability, _all = _model(settings).detect_language(audio=audio)
    return language, probability


def _run_words(settings: Settings, audio, language: str | None):
    """Second pass: the audio holds only speech, so no VAD; word times map the text back to its part.
    One decode, no retries at higher temperatures (see FAILED_COMPRESSION): with them a 26 s window took 50 to 58 s
    on 4 CPU cores and still came back as one word with fifty repeated letters."""
    segments, _info = _model(settings).transcribe(
        audio, language=language, vad_filter=False, beam_size=5, word_timestamps=True, temperature=0.0
    )
    return [s for s in segments if s.text and s.text.strip()]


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
        windows, rest = _windows(missed_parts(_speech(audio), _spans(first)))
    except Exception as exc:  # the check must never cost the transcript itself
        log(f"check for missed speech skipped: {exc!r}")
        return [], [], None
    unchecked = len(rest)
    if rest:
        log(f"{len(rest)} parts of possibly missed speech left unchecked (limit {RETRY_LIMIT_S:.0f} s)")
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


def _complete(cached_file: Path) -> Transcript | None:
    """The cached transcript, if there is a complete one."""
    if not cached_file.is_file():
        return None
    cached = _load_cached(cached_file)
    # One with unchecked places (written before they were kept out of the cache) is made again.
    return cached if cached is not None and cached.unchecked == 0 else None


def transcribe(media: Path, settings: Settings, language: str | None = None) -> Transcript:
    """The transcript of media's first audio track, from the cache or made now, one call per file at a time."""
    language = normalize_language(language)
    cached_file = cache_path(settings, media, language)
    cached = _complete(cached_file)
    if cached is not None:
        return cached
    lock = settings.cache_dir / "locks" / f"{cached_file.name}.lock"  # the transcripts folder holds transcripts only
    with ExitStack() as held:
        try:
            lock.parent.mkdir(parents=True, exist_ok=True)
            held.enter_context(file_lock(lock, TRANSCRIPT_LOCK_WAIT_S, "transcribing this file"))
        except LockTimeout as exc:  # an OSError too, hence the order
            raise LockTimeout(f"{exc}; try again in a few minutes") from None
        except OSError as exc:  # the lock file cannot be made or opened, for example in a read-only cache
            log(f"transcribing without a lock: {exc}")
        else:
            cached = _complete(cached_file)  # made by the call this one waited for
            if cached is not None:
                return cached
        return _transcribe(media, settings, language, cached_file)


def _transcribe(media: Path, settings: Settings, language: str | None, cached_file: Path) -> Transcript:
    started = _clock()
    audio = load_audio(media, settings.max_duration_s)
    if len(audio) == 0:
        raise ValueError("The track yielded no audio samples. Check the sound and re-export the recording")
    run_settings = settings
    if settings.whisper_device == "auto" and _gpu_unusable:
        run_settings = replace(settings, whisper_device="cpu")
    try:
        segments, info = _run(run_settings, audio, language)
    except RuntimeError as exc:
        if not _is_gpu_problem(exc):
            raise
        if run_settings.whisper_device != "auto":
            raise RuntimeError(
                f"{exc}. The GPU needs NVIDIA's CUDA 12 and cuDNN 9 libraries. Install them or set "
                "REEL_LENS_WHISPER_DEVICE=cpu."
            ) from exc
        _remember_gpu_unusable(exc)
        run_settings = replace(settings, whisper_device="cpu")
        segments, info = _run(run_settings, audio, language)

    found = [
        Segment(
            start=round(s.start, 2),
            end=round(s.end, 2),
            text=s.text.strip(),
            unsure=getattr(s, "avg_logprob", 0.0) < UNSURE_LOGPROB,
        )
        for s in segments
    ]
    extra: list[Segment] = []
    missed: list[Missed] = []
    unchecked = 0
    if _checked(audio):
        extra, missed, unchecked = _second_pass(
            run_settings, audio, segments, info.language, started + RETRY_DEADLINE_S
        )
    else:
        log(f"no check for missed speech: the audio is longer than {CHECK_MAX_S / 60:.0f} min")
    transcript = Transcript(
        language=info.language,
        language_probability=round(info.language_probability, 3)
        if info.language_probability is not None
        else None,
        model=settings.whisper_model,
        segments=sorted(found + extra, key=lambda s: (s.start, s.end)),
        missed=missed,
        unchecked=unchecked,
    )
    if unchecked is None:
        return transcript  # No reliable count. Let the next call try the check again.
    if unchecked:
        # The check for missed speech did not get everywhere, mostly because the time ran out: on the
        # first call the model is loaded or even downloaded within the same 90 s. Cached, this transcript
        # would be the answer for good and no later call would check again.
        log(f"transcript not cached: {unchecked} places were not checked for missed speech; the next call checks again")
        return transcript
    data = json.dumps(asdict(transcript), ensure_ascii=False, indent=1)
    if _validated_transcript(data) is None:
        log("transcript not cached: the recogniser returned invalid transcript data")
        return transcript
    try:
        cached_file.parent.mkdir(parents=True, exist_ok=True)
        # Keep partial JSON out of concurrent reads. Replace on the same filesystem.
        with tempfile.TemporaryDirectory(dir=cached_file.parent) as directory:
            temporary = Path(directory) / "transcript.json"
            temporary.write_text(data, encoding="utf-8")
            temporary.replace(cached_file)
    except OSError as exc:
        log(f"could not cache transcript: {exc}")
    return transcript
