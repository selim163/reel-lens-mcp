import json

import pytest

from reel_lens import transcribe as tr
from reel_lens.config import Settings


def test_normalize_language():
    assert tr.normalize_language(None) is None
    assert tr.normalize_language(" DE ") == "de"
    assert tr.normalize_language("auto") is None
    for bad in ("deutsch", "d", "de-DE", "12"):
        with pytest.raises(ValueError):
            tr.normalize_language(bad)


def test_cache_path_is_stable_and_keyed(tmp_path, clip):
    settings = Settings(cache_dir=tmp_path)
    first = tr.cache_path(settings, clip, "de")
    assert first == tr.cache_path(settings, clip, "de")
    assert first != tr.cache_path(settings, clip, None)
    assert first != tr.cache_path(Settings(cache_dir=tmp_path, whisper_model="medium"), clip, "de")


def _speech_is_the_text_in_the_file(monkeypatch):
    """Fake recogniser: the "speech" is the text at the start and end of the file."""
    from types import SimpleNamespace

    def words(media):
        return media.read_bytes().decode("ascii").replace("\0", " ").split()

    def run(_settings, audio, _language):
        info = SimpleNamespace(language="en", language_probability=1.0)
        return [SimpleNamespace(start=0, end=1, text=" ".join(audio))], info

    monkeypatch.setattr(tr, "load_audio", words)
    monkeypatch.setattr(tr, "_run", run)


@pytest.mark.parametrize(
    ("edit", "keep_time"),
    [("start", False), ("middle", False), ("start", True), ("end", True)],
    ids=["start-same-second", "middle-same-second", "start-same-timestamp", "end-same-timestamp"],
)
def test_cache_tells_same_size_edits_apart(tmp_path, monkeypatch, edit, keep_time):
    """Regression: the cache key was path, size and whole seconds, so a file re-saved at the same size
    within the same second (or by a tool that keeps the timestamp) returned the old transcript."""
    import os

    _speech_is_the_text_in_the_file(monkeypatch)
    settings = Settings(cache_dir=tmp_path / "cache")
    media = tmp_path / "take.mp4"
    padding = "\0" * 100_000  # longer than a sample, so the middle part is never read
    words = {"start": "first take", "middle": "scene one", "end": "ends here"}
    stamp = 1_800_000_000_200_000_000  # nanoseconds

    def save(parts, nanoseconds):
        media.write_bytes(padding.join(parts.values()).encode("ascii"))
        os.utime(media, ns=(nanoseconds, nanoseconds))
        return " ".join(parts.values())

    first = save(words, stamp)
    assert tr.transcribe(media, settings).segments[0].text == first

    edits = {"start": "second go!", "middle": "scene two", "end": "ends now!"}
    assert len(edits[edit]) == len(words[edit])  # same file size
    second = save({**words, edit: edits[edit]}, stamp if keep_time else stamp + 500_000_000)
    assert tr.transcribe(media, settings).segments[0].text == second

    def no_model(*_args):
        raise AssertionError("an unchanged file must be read from the cache")

    monkeypatch.setattr(tr, "_run", no_model)
    assert tr.transcribe(media, settings).segments[0].text == second


def test_cached_transcript_skips_the_model(tmp_path, clip, monkeypatch):
    settings = Settings(cache_dir=tmp_path)
    path = tr.cache_path(settings, clip, None)
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "language": "de",
                "language_probability": 0.9,
                "model": "small",
                "segments": [{"start": 0.0, "end": 1.0, "text": "aus dem Cache"}],
            }
        ),
        encoding="utf-8",
    )

    def no_model(_settings):
        raise AssertionError("the model must not load when a cached transcript exists")

    monkeypatch.setattr(tr, "_model", no_model)
    result = tr.transcribe(clip, settings)
    assert result.segments[0].text == "aus dem Cache"


def test_fresh_transcript_is_written_to_cache(tmp_path, clip, monkeypatch):
    class FakeSegment:
        def __init__(self, start, end, text):
            self.start, self.end, self.text = start, end, text

    class FakeInfo:
        language = "en"
        language_probability = 0.8766

    class FakeModel:
        def transcribe(self, *_args, **kwargs):
            assert kwargs["vad_filter"] is True
            return iter([FakeSegment(0.0, 1.234, " hello "), FakeSegment(1.3, 2.0, "  ")]), FakeInfo()

    monkeypatch.setattr(tr, "_model", lambda _settings: FakeModel())
    settings = Settings(cache_dir=tmp_path)
    result = tr.transcribe(clip, settings, "en")
    assert [s.text for s in result.segments] == ["hello"]
    assert result.segments[0].end == 1.23
    assert result.language_probability == 0.877
    assert tr.cache_path(settings, clip, "en").is_file()


@pytest.mark.parametrize("failure", ["directory", "replace"])
def test_cache_write_failure_keeps_transcript(tmp_path, clip, monkeypatch, capsys, failure):
    from types import SimpleNamespace

    settings = Settings(cache_dir=tmp_path)
    target = tr.cache_path(settings, clip, None)
    if failure == "directory":
        target.parent.write_text("occupied", encoding="utf-8")
    else:
        target.mkdir(parents=True)  # a directory cannot be replaced by the temporary file
    segment = SimpleNamespace(start=0, end=1, text="still available")
    info = SimpleNamespace(language="en", language_probability=1.0)
    monkeypatch.setattr(tr, "_run", lambda *_: ([segment], info))

    result = tr.transcribe(clip, settings)

    assert result.segments[0].text == "still available"
    captured = capsys.readouterr()
    assert not captured.out
    assert "could not cache transcript" in captured.err
    if failure == "replace":
        assert list(target.parent.iterdir()) == [target]


def test_model_is_loaded_from_the_resumable_download(tmp_path, monkeypatch):
    """Regression (Windows, Dec 2026): huggingface_hub's own download hung forever on a stalled
    connection. The model must come from models.ensure_model and be opened as a local folder."""
    import faster_whisper

    calls = {}

    def fake_ensure(model, root):
        calls["ensure"] = (model, root)
        return tmp_path / "model-folder"

    class FakeWhisper:
        def __init__(self, path, **kwargs):
            calls["whisper"] = (path, kwargs)

    monkeypatch.setattr(tr, "ensure_model", fake_ensure)
    monkeypatch.setattr(faster_whisper, "WhisperModel", FakeWhisper)
    monkeypatch.setattr(tr, "_models", {})
    settings = Settings(cache_dir=tmp_path, whisper_model="medium")
    tr._model(settings)
    assert calls["ensure"] == ("medium", tmp_path / "models")
    path, kwargs = calls["whisper"]
    assert path == str(tmp_path / "model-folder")
    assert "download_root" not in kwargs

def test_audio_is_decoded_by_us_and_passed_as_samples(tmp_path, clip, monkeypatch):
    """Regression (Windows, Dec 2026): faster-whisper 1.2.1 opens paths with an argument PyAV 19
    rejects, so every transcript failed. Whisper must get 16 kHz mono float32 samples instead."""
    import numpy as np

    seen = {}

    class FakeInfo:
        language = "en"
        language_probability = 0.5

    class FakeModel:
        def transcribe(self, audio, **_kwargs):
            seen["audio"] = audio
            return iter([]), FakeInfo()

    monkeypatch.setattr(tr, "_model", lambda _settings: FakeModel())
    tr.transcribe(clip, Settings(cache_dir=tmp_path))
    audio = seen["audio"]
    assert isinstance(audio, np.ndarray) and audio.dtype == np.float32 and audio.ndim == 1
    assert 3.8 * tr.SAMPLE_RATE <= len(audio) <= 4.3 * tr.SAMPLE_RATE
    assert 0.15 < float(np.abs(audio).max()) < 0.3, "the 440 Hz test tone has amplitude 0.2"


def test_load_audio_of_a_silent_file_is_empty(silent_clip):
    assert tr.load_audio(silent_clip).size == 0

def _segment(text):
    return type("S", (), {"start": 0.0, "end": 1.0, "text": text})()


def test_missing_cuda_libraries_fall_back_to_cpu(tmp_path, clip, monkeypatch):
    """Regression (Windows, Dec 2026): with device 'auto' CTranslate2 chose the NVIDIA GPU although
    cublas64_12.dll was missing, and every transcript failed. reel-lens must fall back to the CPU."""
    devices = []

    class FakeInfo:
        language = "de"
        language_probability = 0.9

    class FakeModel:
        def __init__(self, device):
            self.device = device

        def transcribe(self, _audio, **_kwargs):
            devices.append(self.device)

            def lazy():  # faster-whisper raises the CUDA error only while iterating
                if self.device == "auto":
                    raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
                yield _segment("Hallo")

            return lazy(), FakeInfo()

    monkeypatch.setattr(tr, "_model", lambda s: FakeModel(s.whisper_device))
    monkeypatch.setattr(tr, "_gpu_unusable", False)
    settings = Settings(cache_dir=tmp_path)
    assert [s.text for s in tr.transcribe(clip, settings, "de").segments] == ["Hallo"]
    assert devices == ["auto", "cpu"]
    tr.transcribe(clip, settings, "en")
    assert devices == ["auto", "cpu", "cpu"], "after one failure the GPU is not tried again"


def test_explicit_cuda_error_explains_the_fix(tmp_path, clip, monkeypatch):
    class FakeModel:
        def transcribe(self, _audio, **_kwargs):
            raise RuntimeError("Library cudnn_ops64_9.dll is not found")

    monkeypatch.setattr(tr, "_model", lambda _s: FakeModel())
    monkeypatch.setattr(tr, "_gpu_unusable", False)
    with pytest.raises(RuntimeError, match="REEL_LENS_WHISPER_DEVICE=cpu"):
        tr.transcribe(clip, Settings(cache_dir=tmp_path, whisper_device="cuda"), "de")


def test_other_runtime_errors_are_not_hidden(tmp_path, clip, monkeypatch):
    class FakeModel:
        def transcribe(self, _audio, **_kwargs):
            raise RuntimeError("out of memory")

    monkeypatch.setattr(tr, "_model", lambda _s: FakeModel())
    monkeypatch.setattr(tr, "_gpu_unusable", False)
    with pytest.raises(RuntimeError, match="out of memory"):
        tr.transcribe(clip, Settings(cache_dir=tmp_path), "de")

def test_music_hallucinations_are_marked_unsure_not_dropped(tmp_path, clip, monkeypatch):
    """Practice test (Dec 2026): over music Whisper invented sentences with avg_logprob about -0.5,
    real speech stayed above -0.2. Low-confidence segments must be flagged, never hidden."""

    def seg(text, logprob):
        return type("S", (), {"start": 0.0, "end": 1.0, "text": text, "avg_logprob": logprob})()

    class FakeInfo:
        language = "en"
        language_probability = 0.6

    class FakeModel:
        def transcribe(self, _audio, **_kwargs):
            return iter([seg("real words", -0.12), seg("three monkeys have won", -0.55)]), FakeInfo()

    monkeypatch.setattr(tr, "_model", lambda _settings: FakeModel())
    monkeypatch.setattr(tr, "_gpu_unusable", False)
    settings = Settings(cache_dir=tmp_path)
    result = tr.transcribe(clip, settings, "en")
    assert [(s.text, s.unsure) for s in result.segments] == [("real words", False), ("three monkeys have won", True)]
    cached = tr.transcribe(clip, settings, "en")
    assert [s.unsure for s in cached.segments] == [False, True], "the flag survives the JSON cache"