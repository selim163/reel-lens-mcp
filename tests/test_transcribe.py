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


def test_custom_models_with_the_same_friendly_filename_keep_separate_transcripts(tmp_path, clip, monkeypatch):
    from types import SimpleNamespace

    calls = []

    def recognise(settings, audio, language):
        calls.append(settings.whisper_model)
        return [_segment(f"take {len(calls)}")], SimpleNamespace(language="en", language_probability=None)

    monkeypatch.setattr(tr, "_run", recognise)
    monkeypatch.setattr(tr, "_checked", lambda audio: False)
    # Both names become "example_lab_model" when the slash is replaced by an underscore.
    first = Settings(cache_dir=tmp_path, whisper_model="example_lab/model")
    second = Settings(cache_dir=tmp_path, whisper_model="example/lab_model")
    one = tr.transcribe(clip, first)
    two = tr.transcribe(clip, second)
    assert (one.model, one.segments[0].text) == (first.whisper_model, "take 1")
    assert (two.model, two.segments[0].text) == (second.whisper_model, "take 2")
    assert tr.transcribe(clip, first) == one
    assert tr.transcribe(clip, second) == two
    assert calls == [first.whisper_model, second.whisper_model]


def _speech_is_the_text_in_the_file(monkeypatch):
    """Fake recogniser: the "speech" is the text at the start and end of the file."""
    from types import SimpleNamespace

    def words(media, limit_s):
        return media.read_bytes().decode("ascii").replace("\0", " ").split()

    def run(_settings, audio, _language):
        info = SimpleNamespace(language="en", language_probability=1.0)
        return [SimpleNamespace(start=0, end=1, text=" ".join(audio))], info

    monkeypatch.setattr(tr, "load_audio", words)
    # This fixture passes words, not samples. Simulate a successful speech check too.
    monkeypatch.setattr(tr, "_speech", lambda audio: [(0.0, 1.0)])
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


def _timed_audio_clip(path, rate, times_ms):
    """A video starting at 2 s with 100 ms audio packets at known playback offsets."""
    from fractions import Fraction

    import av
    import numpy as np
    from PIL import Image

    with av.open(str(path), "w") as out:
        video = out.add_stream("mpeg4", rate=10)
        video.width = video.height = 64
        video.pix_fmt = "yuv420p"
        audio = out.add_stream("pcm_s16le", rate=rate)
        audio.layout = "mono"
        for tick in range(20, 30):
            frame = av.VideoFrame.from_image(Image.new("RGB", (64, 64), "blue"))
            frame.pts, frame.time_base = tick, Fraction(1, 10)
            out.mux(video.encode(frame))
        out.mux(video.encode())
        for offset in times_ms:
            samples = np.full((1, rate // 10), 8000, dtype=np.int16)
            packet = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
            packet.sample_rate = rate
            packet.pts, packet.time_base = 2000 + offset, Fraction(1, 1000)
            out.mux(audio.encode(packet))
        out.mux(audio.encode())
    return path


@pytest.mark.parametrize("rate", [16000, 48000])
def test_audio_timeline_keeps_delayed_start_and_gap(tmp_path, rate):
    path = _timed_audio_clip(tmp_path / "gap.mkv", rate, [200, 300, 700, 800])
    audio = tr.load_audio(path)
    assert len(audio) == 14400  # 0.9 s at 16 kHz, relative to the first video frame
    assert not audio[:3000].any()
    assert audio[4800] > 0.2
    assert not audio[6600:11000].any()
    assert audio[12800] > 0.2


def test_cover_art_does_not_set_the_audio_clock(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from fractions import Fraction
    from types import SimpleNamespace

    import av
    import numpy as np
    from av.stream import Disposition
    from conftest import make_video

    audio = make_video(tmp_path / "sound.mp4", seconds=1.5, with_video=False)
    expected = tr.load_audio(audio)
    original_open = av.open
    # Give the cover a different origin from the audio, independent of muxer defaults.
    cover = SimpleNamespace(disposition=Disposition.attached_pic, start_time=-1, time_base=Fraction(1, 1))

    @contextmanager
    def with_cover(*args, **kwargs):
        with original_open(*args, **kwargs) as media:
            streams = SimpleNamespace(video=[cover], audio=media.streams.audio)
            yield SimpleNamespace(streams=streams, decode=media.decode, demux=media.demux)

    monkeypatch.setattr(av, "open", with_cover)
    np.testing.assert_array_equal(tr.decode_audio(audio), expected)


def test_audio_timeline_ignores_millisecond_rounding(tmp_path):
    path = _timed_audio_clip(tmp_path / "jitter.mkv", 16000, [0, 101, 200, 301])
    assert len(tr.load_audio(path)) == 6400


def test_audio_timeline_bounds_padding_before_allocation(tmp_path):
    path = _timed_audio_clip(tmp_path / "jump.mkv", 16000, [0, 3_600_000])
    with pytest.raises(ValueError, match="timestamp gaps.*re-export"):
        tr.load_audio(path)


def test_audio_timeline_ignores_old_cached_timestamps(tmp_path, monkeypatch):
    from types import SimpleNamespace

    path = _timed_audio_clip(tmp_path / "cached.mkv", 16000, [200, 700])
    settings = Settings(cache_dir=tmp_path)
    current = tr.cache_path(settings, path, None)
    old = current.with_name(current.name.removeprefix("timeline2-"))
    old.parent.mkdir()
    old.write_text(json.dumps({
        "language": "en", "language_probability": 1, "model": "small",
        "segments": [{"start": 0, "end": 0.1, "text": "old timing"}],
    }), encoding="utf-8")
    info = SimpleNamespace(language="en", language_probability=1.0)
    monkeypatch.setattr(tr, "_run", lambda *_: ([], info))
    assert tr.transcribe(path, settings).segments == []
    assert old.exists() and current.exists()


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


@pytest.mark.parametrize("damage", ["invalid-json", "missing-field", "missing-segments", "invalid-segment"])
def test_unreadable_cache_is_rebuilt_once(tmp_path, clip, monkeypatch, damage):
    from types import SimpleNamespace

    settings = Settings(cache_dir=tmp_path)
    path = tr.cache_path(settings, clip, None)
    path.parent.mkdir()
    broken = {
        "invalid-json": "{",
        "missing-field": "{}",
        "missing-segments": json.dumps({"language": "en", "language_probability": 0.9, "model": "small"}),
        "invalid-segment": json.dumps({
            "language": "en", "language_probability": None, "model": "small", "segments": [{}],
        }),
    }
    path.write_text(broken[damage], encoding="utf-8")
    calls = []

    def recognise(*args):
        calls.append(1)
        return [_segment("recovered")], SimpleNamespace(language="en", language_probability=None)

    monkeypatch.setattr(tr, "_run", recognise)
    expected = tr.Transcript("en", None, "small", [tr.Segment(0, 1, "recovered")])
    assert tr.transcribe(clip, settings) == expected
    assert tr.transcribe(clip, settings) == expected
    assert len(calls) == 1


@pytest.mark.parametrize(
    "fields",
    [
        {"segments": [{"start": 0.0, "end": 1.0, "text": None}]},
        {"segments": [{"start": "0", "end": 1.0, "text": "old"}]},
        {"segments": [{"start": 0.0, "end": 1.0, "text": "old", "language": ["en"]}]},
        {"missed": [{"start": 1.0, "end": None}]},
        {"language_probability": "unknown"},
        {"segments": {}},
        {"unknown": True},
        {"language_probability": -0.01},
        {"segments": [{"start": -0.01, "end": 1.0, "text": "old"}]},
        {"language_probability": 15},
        {"segments": [{"start": 2.0, "end": 1.0, "text": "old"}]},
        {"missed": [{"start": 0.0, "end": float("inf")}]},
    ],
    ids=["null-text", "string-time", "list-language", "bad-missed-time", "bad-probability", "not-a-list",
         "extra-field", "negative-probability", "negative-start", "probability-range", "backwards", "infinite-end"],
)
def test_invalid_cached_values_are_rebuilt_once(tmp_path, clip, monkeypatch, fields):
    settings = Settings(cache_dir=tmp_path)
    path = tr.cache_path(settings, clip, None)
    path.parent.mkdir()
    data = {"language": "en", "language_probability": 1.0, "model": "small", "segments": []}
    path.write_text(json.dumps({**data, **fields}), encoding="utf-8")
    runs = _counted_runs(monkeypatch, [0])

    recovered = tr.transcribe(clip, settings)
    assert len(runs) == 1
    assert recovered.segments[0].text == "run 1"
    assert tr.transcribe(clip, settings) == recovered
    assert len(runs) == 1


def test_invalid_recogniser_times_are_not_cached(tmp_path, clip, monkeypatch, capsys):
    from types import SimpleNamespace

    settings = Settings(cache_dir=tmp_path)
    segment = SimpleNamespace(start=2.0, end=1.5, text="recognised words")
    info = SimpleNamespace(language="en", language_probability=1.0)
    monkeypatch.setattr(tr, "_run", lambda *_: ([segment], info))
    monkeypatch.setattr(tr, "_second_pass", lambda *_: ([], [], 0))

    result = tr.transcribe(clip, settings)
    assert result.segments[0].text == "recognised words"
    assert not tr.cache_path(settings, clip, None).exists()
    captured = capsys.readouterr()
    assert not captured.out
    assert "transcript not cached" in captured.err
    assert "recognised words" not in captured.err


def test_model_reuse_requires_same_model_device_and_precision(tmp_path, monkeypatch):
    from dataclasses import replace

    import faster_whisper

    loaded = []

    def load(path, *, device, compute_type):
        loaded.append((path, device, compute_type))
        return object()

    monkeypatch.setattr(tr, "_models", {})
    monkeypatch.setattr(tr, "ensure_model", lambda name, root: root / name)
    monkeypatch.setattr(faster_whisper, "WhisperModel", load)
    base = Settings(cache_dir=tmp_path, whisper_device="cpu")
    first = tr._model(base)
    for other in (
        replace(base, whisper_model="medium"),
        replace(base, whisper_device="cuda"),
        replace(base, whisper_compute_type="float32"),
    ):
        assert tr._model(other) is not first
    assert tr._model(base) is first
    assert loaded == [
        (str(tmp_path / "models" / name), device, precision)
        for name, device, precision in [
            ("small", "cpu", "int8"), ("medium", "cpu", "int8"),
            ("small", "cuda", "int8"), ("small", "cpu", "float32"),
        ]
    ]


INT8_REFUSED = "Requested int8 compute type, but the target device or backend do not support efficient int8 computation."


def _loader(monkeypatch, refuse):
    """faster_whisper.WhisperModel replaced: refuse(compute_type) gives the error to raise, or None."""
    import faster_whisper

    loaded = []

    def load(path, *, device, compute_type):
        loaded.append((device, compute_type))
        error = refuse(compute_type)
        if error is not None:
            raise error
        return f"model with {compute_type} on {device}"

    monkeypatch.setattr(tr, "_models", {})
    monkeypatch.setattr(tr, "ensure_model", lambda name, root: root / name)
    monkeypatch.setattr(faster_whisper, "WhisperModel", load)
    return loaded


def _no_int8(compute_type):
    return None if compute_type == "auto" else ValueError(INT8_REFUSED.replace("int8", compute_type))


def test_without_a_compute_type_one_the_computer_lacks_falls_back_to_the_fastest_it_has(
    tmp_path, monkeypatch, capsys
):
    """Regression (Windows on ARM, CTranslate2 4.9.3, Dec 2026): its CPU build multiplies with
    OpenBLAS and has no int8, so the default compute type made every transcript fail while the
    model loaded. CTranslate2's 'auto' takes the fastest type the computer has."""
    loaded = _loader(monkeypatch, _no_int8)
    settings = Settings(cache_dir=tmp_path, whisper_device="cpu")
    assert settings.whisper_compute_type is None
    assert tr._model(settings) == "model with auto on cpu"
    assert tr._model(settings) == "model with auto on cpu"  # loaded once, kept under the settings asked for
    assert loaded == [("cpu", "int8"), ("cpu", "auto")]
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "[reel-lens] loading Whisper model 'small'\n"
        f"[reel-lens] {INT8_REFUSED} Using REEL_LENS_WHISPER_COMPUTE=auto instead.\n"
    )
    # On the device asked for
    assert tr._model(Settings(cache_dir=tmp_path, whisper_device="cuda")) == "model with auto on cuda"
    assert loaded[-2:] == [("cuda", "int8"), ("cuda", "auto")]


@pytest.mark.parametrize("chosen", ["int8", "float16"])
def test_a_compute_type_the_user_set_is_never_replaced(tmp_path, monkeypatch, capsys, chosen):
    """As with REEL_LENS_WHISPER_DEVICE, only the default falls back. A refused setting stays an
    error, with what to do."""
    loaded = _loader(monkeypatch, _no_int8)
    refused = INT8_REFUSED.replace("int8", chosen)
    with pytest.raises(ValueError) as caught:
        tr._model(Settings(cache_dir=tmp_path, whisper_device="cpu", whisper_compute_type=chosen))
    assert str(caught.value) == f"{refused} Set REEL_LENS_WHISPER_COMPUTE=auto or remove the setting."
    assert loaded == [("cpu", chosen)]
    assert tr._models == {}
    assert capsys.readouterr().out == ""


def test_only_an_empty_or_missing_compute_type_counts_as_not_set(monkeypatch):
    monkeypatch.delenv("REEL_LENS_WHISPER_COMPUTE", raising=False)
    assert Settings.from_env().whisper_compute_type is None
    monkeypatch.setenv("REEL_LENS_WHISPER_COMPUTE", " ")
    assert Settings.from_env().whisper_compute_type is None
    monkeypatch.setenv("REEL_LENS_WHISPER_COMPUTE", "int8")
    assert Settings.from_env().whisper_compute_type == "int8"


@pytest.mark.parametrize(
    "error",
    [
        ValueError("Unsupported model binary version"),
        ValueError("Invalid compute type: int9"),  # CTranslate2's answer to a typo in REEL_LENS_WHISPER_COMPUTE
        ValueError("unsupported device tpu"),  # and to one in REEL_LENS_WHISPER_DEVICE
        ValueError("Requested device 1, but only 1 device is available"),  # made up: only its start is the same
        RuntimeError(INT8_REFUSED),  # the refusal's text, but not CTranslate2's kind of error for it
    ],
)
def test_other_model_load_errors_are_not_retried(tmp_path, monkeypatch, error):
    loaded = _loader(monkeypatch, lambda compute_type: error)
    with pytest.raises(type(error)) as caught:
        tr._model(Settings(cache_dir=tmp_path, whisper_device="cpu"))
    assert caught.value is error
    assert loaded == [("cpu", "int8")]
    assert tr._models == {}


def test_a_refused_auto_is_not_retried(tmp_path, monkeypatch):
    """With 'auto' itself refused there is nothing left to try."""
    def refuse_all(compute_type):
        return ValueError(INT8_REFUSED.replace("int8", compute_type))

    loaded = _loader(monkeypatch, refuse_all)
    with pytest.raises(ValueError) as caught:
        tr._model(Settings(cache_dir=tmp_path, whisper_device="cpu", whisper_compute_type="auto"))
    assert str(caught.value) == INT8_REFUSED.replace("int8", "auto")
    assert loaded == [("cpu", "auto")]
    # Without a setting: int8 refused, then 'auto' refused too, and that error comes back
    with pytest.raises(ValueError, match="^Requested auto compute type"):
        tr._model(Settings(cache_dir=tmp_path, whisper_device="cpu"))
    assert loaded[1:] == [("cpu", "int8"), ("cpu", "auto")]
    assert tr._models == {}


def _stub_audio_packets(monkeypatch, packets):
    """A track exists, but the decoder may yield nothing or signal a recoverable error."""
    from contextlib import nullcontext
    from types import SimpleNamespace

    import av

    class Packet:
        size = 1

        def __init__(self, item):
            self.item = item

        def decode(self):
            if isinstance(self.item, Exception):
                raise self.item
            return [self.item]

    track = SimpleNamespace(start_time=0)
    streams = SimpleNamespace(video=[], audio=[track])
    container = SimpleNamespace(streams=streams, demux=lambda stream: map(Packet, packets))
    monkeypatch.setattr(av, "open", lambda path, **options: nullcontext(container))


def test_empty_audio_track_returns_empty_samples(tmp_path, monkeypatch):
    import numpy as np

    _stub_audio_packets(monkeypatch, iter(()))
    samples = tr.decode_audio(tmp_path / "empty.mkv")
    assert samples.shape == (0,) and samples.dtype == np.float32


def test_audio_after_damaged_aac_packet_stays_on_the_video_clock(tmp_path):
    import av
    import numpy as np
    from conftest import make_video

    path = make_video(tmp_path / "damaged.mp4", seconds=3)
    clean = tr.load_audio(path)
    with av.open(str(path)) as video:
        packet = next(p for p in video.demux(audio=0) if p.pts is not None and p.pts >= tr.SAMPLE_RATE)
        start, size, offset = packet.pts, packet.size, packet.pos
        assert packet.time_base * tr.SAMPLE_RATE == 1 and packet.duration == 1024
    with path.open("r+b") as output:
        output.seek(offset)
        output.write(bytes(size))

    samples = tr.load_audio(path)
    assert len(samples) == len(clean)
    np.testing.assert_array_equal(samples[:start], clean[:start])
    assert not samples[start : start + 1024].any()
    assert np.abs(samples[2 * tr.SAMPLE_RATE :]).max() > 0.15


def test_empty_audio_packets_are_skipped(tmp_path):
    """Regression: Ogg and NUT keep empty packets, and FFmpeg's decoder refused the first one (EINVAL),
    which ended the transcript. Skipping it gives the audio of a file without that packet."""
    import numpy as np
    from conftest import empty_packets, make_video, with_empty_packets

    source = make_video(tmp_path / "tone.mp4", seconds=2, with_video=False)
    empty = with_empty_packets(source, tmp_path / "empty.nut")
    dropped = with_empty_packets(source, tmp_path / "dropped.nut", keep_empty=False)
    assert empty_packets(empty, "audio") > 5
    assert empty_packets(dropped, "audio") == 0
    np.testing.assert_array_equal(tr.load_audio(empty), tr.load_audio(dropped))


def test_damaged_packet_preserves_untimed_audio_on_both_sides(tmp_path, monkeypatch):
    import av
    import numpy as np

    def frame(value):
        samples = np.full((1, 160), value, dtype=np.float32)
        audio = av.AudioFrame.from_ndarray(samples, format="flt", layout="mono")
        audio.sample_rate = 16000
        return audio

    # The demuxer can still yield packets after a single packet fails to decode.
    packets = [frame(0.25), av.InvalidDataError(1, "bad packet"), frame(-0.5)]
    _stub_audio_packets(monkeypatch, iter(packets))
    samples = tr.decode_audio(tmp_path / "damaged.mkv")
    np.testing.assert_array_equal(samples, np.repeat([0.25, -0.5], 160))


def test_padding_budget_counts_all_gaps_and_allows_exact_limit(tmp_path, monkeypatch):
    # Two 50 ms gaps, each smaller than the budget, total 1600 samples.
    path = _timed_audio_clip(tmp_path / "two-gaps.mkv", 16000, [50, 200])
    monkeypatch.setattr(tr, "MAX_PADDING_SAMPLES", 1600)
    assert len(tr.decode_audio(path)) == 4800
    monkeypatch.setattr(tr, "MAX_PADDING_SAMPLES", 1599)
    with pytest.raises(ValueError, match="timestamp gaps.*re-export"):
        tr.decode_audio(path)


def test_confidence_boundary_and_normalized_language(tmp_path, clip, monkeypatch):
    from types import SimpleNamespace

    def recognise(settings, audio, language):
        assert language == "de"
        segments = [
            SimpleNamespace(start=0.126, end=1, text="at limit", avg_logprob=-0.4),
            SimpleNamespace(start=1, end=2, text="below", avg_logprob=-0.4001),
        ]
        return segments, SimpleNamespace(language=language, language_probability=None)

    monkeypatch.setattr(tr, "_run", recognise)
    result = tr.transcribe(clip, Settings(cache_dir=tmp_path), " DE ")
    assert result.segments == [
        tr.Segment(0.13, 1, "at limit", unsure=False),
        tr.Segment(1, 2, "below", unsure=True),
    ]


def test_audio_only_uses_first_track_origin(tmp_path):
    from fractions import Fraction

    import av
    import numpy as np

    path = tmp_path / "offset.mka"
    with av.open(str(path), "w", format="matroska") as out:
        stream = out.add_stream("pcm_s16le", rate=16000)
        stream.layout = "mono"
        samples = np.full((1, 1600), 8192, dtype=np.int16)
        frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
        frame.sample_rate = 16000
        frame.pts, frame.time_base = 32000, Fraction(1, 16000)
        out.mux(stream.encode(frame))
        out.mux(stream.encode())
    with av.open(str(path)) as video:
        track = video.streams.audio[0]
        assert track.start_time * track.time_base == 2
    np.testing.assert_array_equal(tr.load_audio(path), np.full(1600, 0.25))


@pytest.mark.parametrize(("gap_ms", "silence"), [(1, 0), (2, 0), (3, 48), (10, 160), (20, 320), (100, 1600)])
def test_audio_gaps_over_2_ms_are_filled_and_shorter_ones_are_not(tmp_path, gap_ms, silence):
    """The line between a rounded millisecond clock and a real gap is 2 ms: a gap of 10 ms is filled
    with silence, one of 1 ms is not. (A line at 20 or 100 ms used to pass every test.)"""
    path = _timed_audio_clip(tmp_path / "gap.mkv", 16000, [0, 100 + gap_ms])
    audio = tr.load_audio(path)
    assert len(audio) == 3200 + silence  # two packets of 100 ms at 16 kHz, plus the gap in samples
    assert not audio[1600 : 1600 + silence].any()
    assert audio[:1600].all() and audio[1600 + silence :].all()


def _counted_runs(monkeypatch, unchecked):
    """Fake recogniser that counts its runs; the check for missed speech leaves unchecked[0] places."""
    from types import SimpleNamespace

    runs = []

    def run(*_):
        runs.append(1)
        info = SimpleNamespace(language="en", language_probability=1.0)
        return [SimpleNamespace(start=0, end=1, text=f"run {len(runs)}")], info

    monkeypatch.setattr(tr, "_run", run)
    monkeypatch.setattr(tr, "_second_pass", lambda *_: ([], [], unchecked[0]))
    return runs


def test_transcript_with_unchecked_places_is_not_cached(tmp_path, clip, monkeypatch, capsys):
    """A check for missed speech that ran out of time (often on the first call, which also loads or
    downloads the model) was cached with its "not checked" note, and no later call checked again."""
    settings = Settings(cache_dir=tmp_path)
    cached = tr.cache_path(settings, clip, None)
    unchecked = [2]
    runs = _counted_runs(monkeypatch, unchecked)

    first = tr.transcribe(clip, settings)
    assert first.unchecked == 2 and first.segments[0].text == "run 1"
    assert not cached.exists()
    assert not cached.parent.exists() or not list(cached.parent.iterdir())
    captured = capsys.readouterr()
    assert not captured.out and "not cached" in captured.err

    unchecked[0] = 0  # this time the check gets through
    second = tr.transcribe(clip, settings)
    assert len(runs) == 2 and second.unchecked == 0 and second.segments[0].text == "run 2"
    assert json.loads(cached.read_text(encoding="utf-8"))["unchecked"] == 0

    assert tr.transcribe(clip, settings) == second and len(runs) == 2  # a complete one comes from the cache


def test_cached_transcript_with_unchecked_places_is_made_again(tmp_path, clip, monkeypatch):
    """Such a file from before this fix must not stay the answer for good."""
    import dataclasses

    settings = Settings(cache_dir=tmp_path)
    cached = tr.cache_path(settings, clip, None)
    cached.parent.mkdir(parents=True)
    old = tr.Transcript("en", 1.0, "small", [tr.Segment(0.0, 1.0, "from the cache")], [], 1)
    cached.write_text(json.dumps(dataclasses.asdict(old)), encoding="utf-8")
    runs = _counted_runs(monkeypatch, [0])

    result = tr.transcribe(clip, settings)
    assert len(runs) == 1 and result.unchecked == 0 and result.segments[0].text == "run 1"
    assert tr._load_cached(cached) == result

    cached.write_text(json.dumps(dataclasses.asdict(old)), encoding="utf-8")
    monkeypatch.setattr(tr, "_second_pass", lambda *_: ([], [], 1))
    again = tr.transcribe(clip, settings)  # still not checked everywhere: the old file is left as it is
    assert len(runs) == 2 and again.unchecked == 1
    assert tr._load_cached(cached) == old
