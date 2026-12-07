"""Speech to text with faster-whisper, fully local. Results are cached as JSON."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import threading
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from .config import Settings
from .log import log
from .models import ensure_model

_LANGUAGE = re.compile(r"^[a-z]{2,3}$")
SAMPLE_RATE = 16000
# Bound extra silence from corrupt timestamps to 20 minutes (about 77 MB of float32).
MAX_PADDING_SAMPLES = 20 * 60 * SAMPLE_RATE
# Whisper invents words over music. Measured with the small model in December 2026: real speech
# had an average log probability between -0.10 and -0.18 per segment, invented text over music
# between -0.49 and -0.67. Segments below this line are marked as unsure, never dropped.
UNSURE_LOGPROB = -0.4
# Bytes read from the start and from the end of a file for its transcript cache key.
CACHE_SAMPLE_BYTES = 64 * 1024
_models: dict[tuple[str, str, str], object] = {}
_lock = threading.Lock()
_gpu_unusable = False


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str
    unsure: bool = False


@dataclass(frozen=True)
class Transcript:
    language: str | None
    language_probability: float | None
    model: str
    segments: list[Segment] = field(default_factory=list)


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
    identity = hashlib.sha256(f"{media.resolve()}|{stat.st_size}|{stat.st_mtime_ns}|".encode("utf-8"))
    # A file re-saved at the same size can keep its timestamp: some tools copy it, and FAT drives
    # count only every 2 seconds. The start and the end of a video file usually hold its index,
    # which changes with the content, so they are part of the key too (a quick read, not a full hash).
    with media.open("rb") as file:
        identity.update(file.read(CACHE_SAMPLE_BYTES))
        if stat.st_size > CACHE_SAMPLE_BYTES:
            file.seek(max(stat.st_size - CACHE_SAMPLE_BYTES, CACHE_SAMPLE_BYTES))
            identity.update(file.read(CACHE_SAMPLE_BYTES))
    digest = identity.hexdigest()[:16]
    model = re.sub(r"[^A-Za-z0-9._-]", "_", settings.whisper_model)
    # Earlier transcripts closed gaps in the audio timeline and may contain stale timestamps.
    return settings.cache_dir / "transcripts" / f"timeline2-{digest}-{model}-{language or 'auto'}.json"


def _load_cached(path: Path) -> Transcript | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Transcript(
            language=data["language"],
            language_probability=data["language_probability"],
            model=data["model"],
            segments=[Segment(**s) for s in data["segments"]],
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _model(settings: Settings):
    key = (settings.whisper_model, settings.whisper_device, settings.whisper_compute_type)
    with _lock:
        if key not in _models:
            from faster_whisper import WhisperModel

            path = ensure_model(settings.whisper_model, settings.cache_dir / "models")
            log(f"loading Whisper model '{settings.whisper_model}'")
            _models[key] = WhisperModel(
                str(path),
                device=settings.whisper_device,
                compute_type=settings.whisper_compute_type,
            )
        return _models[key]


def _run(settings: Settings, audio, language: str | None):
    """Transcribe and consume the lazy segment generator here, so GPU errors surface inside the caller's try."""
    segments, info = _model(settings).transcribe(audio, language=language, vad_filter=True, beam_size=5)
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


def load_audio(media: Path):
    """The first audio track as 16 kHz mono float32, the input Whisper expects.

    We decode ourselves instead of handing faster-whisper a path: faster-whisper 1.2.1 opens
    files with av.open(..., metadata_errors=...), which PyAV 19 no longer accepts (TypeError,
    measured on Windows in December 2026).
    """
    import av
    import numpy as np

    chunks = []
    with av.open(str(media)) as container:
        if not container.streams.audio:
            return np.zeros(0, dtype=np.float32)
        # Match the video clock used by frames_at. For audio-only files start at the audio origin.
        stream = container.streams.video[0] if container.streams.video else container.streams.audio[0]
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
        frames = container.decode(container.streams.audio[0])
        while True:
            try:
                frame = next(frames)
            except StopIteration:
                break
            except av.error.InvalidDataError:
                continue  # skip a damaged packet like faster-whisper does
            for out in resampler.resample(frame):
                append(out)
        for out in resampler.resample(None):
            append(out)
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32, copy=False)


def transcribe(media: Path, settings: Settings, language: str | None = None) -> Transcript:
    language = normalize_language(language)
    cached_file = cache_path(settings, media, language)
    if cached_file.is_file():
        cached = _load_cached(cached_file)
        if cached is not None:
            return cached

    audio = load_audio(media)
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
        segments, info = _run(replace(settings, whisper_device="cpu"), audio, language)

    transcript = Transcript(
        language=info.language,
        language_probability=round(info.language_probability, 3)
        if info.language_probability is not None
        else None,
        model=settings.whisper_model,
        segments=[
            Segment(
                start=round(s.start, 2),
                end=round(s.end, 2),
                text=s.text.strip(),
                unsure=getattr(s, "avg_logprob", 0.0) < UNSURE_LOGPROB,
            )
            for s in segments
        ],
    )
    try:
        cached_file.parent.mkdir(parents=True, exist_ok=True)
        # Keep partial JSON out of concurrent reads. Replace on the same filesystem.
        with tempfile.TemporaryDirectory(dir=cached_file.parent) as directory:
            temporary = Path(directory) / "transcript.json"
            temporary.write_text(json.dumps(asdict(transcript), ensure_ascii=False, indent=1), encoding="utf-8")
            temporary.replace(cached_file)
    except OSError as exc:
        log(f"could not cache transcript: {exc}")
    return transcript
