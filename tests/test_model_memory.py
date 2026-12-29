"""The Whisper model leaves the memory when nobody has needed it for a while, and never before."""

import gc
import threading
import time
import wave
import weakref
from inspect import signature
from types import SimpleNamespace

import numpy as np
import pytest

from reel_lens import transcribe as tr
from reel_lens.config import Settings


@pytest.fixture
def whisper(monkeypatch, tmp_path):
    """faster-whisper replaced: which models were loaded (weak references), and what a run waits for."""
    import faster_whisper

    state = SimpleNamespace(loaded=[], runs=0, before_answer=lambda: None)

    class Model:
        def __init__(self, path, **_kwargs):
            state.loaded.append(weakref.ref(self))

        def transcribe(self, audio, **_kwargs):
            state.runs += 1
            state.before_answer()
            return iter([]), SimpleNamespace(language="en", language_probability=0.9)

    monkeypatch.setattr(faster_whisper, "WhisperModel", Model)
    monkeypatch.setattr(tr, "ensure_model", lambda name, root: root / name)
    monkeypatch.setattr(tr, "_models", {})
    monkeypatch.setattr(tr, "_idle", None)
    monkeypatch.setattr(tr, "_speech", lambda audio: [])
    monkeypatch.setattr(tr, "MODEL_IDLE_S", 0.1)
    yield state
    if tr._idle is not None:
        tr._idle.cancel()


def _copy(clip, folder, name):
    path = folder / name
    path.write_bytes(clip.read_bytes() + name.encode())  # another key in the transcript cache
    return path


def _gone(reference, within_s=5.0):
    until = time.monotonic() + within_s
    while reference() is not None and time.monotonic() < until:
        time.sleep(0.01)
    return reference() is None


def test_an_idle_model_is_freed_and_loaded_again_when_needed(whisper, clip, tmp_path):
    """Measured: the server held 1.0 GB for the rest of the day after one 30 s reel, 0.3 GB without the model."""
    settings = Settings(cache_dir=tmp_path / "cache")
    gc.disable()  # what the user gets back must not wait for the garbage collector
    try:
        tr.transcribe(_copy(clip, tmp_path, "a.mp4"), settings)
        assert _gone(whisper.loaded[0])
    finally:
        gc.enable()
    assert tr._models == {}
    tr.transcribe(_copy(clip, tmp_path, "b.mp4"), settings)
    assert len(whisper.loaded) == whisper.runs == 2


def test_a_model_stays_for_the_next_call_in_time(whisper, clip, tmp_path, monkeypatch):
    monkeypatch.setattr(tr, "MODEL_IDLE_S", 60.0)
    settings = Settings(cache_dir=tmp_path / "cache")
    tr.transcribe(_copy(clip, tmp_path, "a.mp4"), settings)
    first = tr._idle
    assert first.is_alive() and first.daemon, "it must not keep a server alive whose app has gone"
    tr.transcribe(_copy(clip, tmp_path, "b.mp4"), settings)
    assert len(whisper.loaded) == 1 and whisper.runs == 2
    first.join(5)
    assert not first.is_alive(), "the time counts from the last transcription, not from the first"
    assert tr._idle is not first and tr._idle.is_alive()


def test_a_model_in_use_is_never_freed(whisper, clip, tmp_path, monkeypatch):
    """A short clip ends while a long one is still being transcribed, for longer than the idle time."""
    settings = Settings(cache_dir=tmp_path / "cache")
    listening, go_on = threading.Event(), threading.Event()

    def long_one():
        listening.set()
        assert go_on.wait(10)

    whisper.before_answer = long_one
    errors = []

    def run():
        try:
            tr.transcribe(_copy(clip, tmp_path, "long.mp4"), settings)
        except BaseException as exc:
            errors.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    assert listening.wait(10)
    whisper.before_answer = lambda: None
    tr.transcribe(_copy(clip, tmp_path, "short.mp4"), settings)
    assert tr._idle is None, "nothing may count down while the other one runs"
    tr._free_models()  # a timer that went off just when the long one began
    assert whisper.loaded[0]() is not None and len(tr._models) == 1
    go_on.set()
    thread.join(10)
    assert not errors and len(whisper.loaded) == 1
    assert _gone(whisper.loaded[0])


def test_a_failed_transcription_frees_its_model_too(whisper, clip, tmp_path):
    def fail():
        raise MemoryError("out of memory")

    whisper.before_answer = fail
    with pytest.raises(MemoryError):
        tr.transcribe(_copy(clip, tmp_path, "a.mp4"), Settings(cache_dir=tmp_path / "cache"))
    assert _gone(whisper.loaded[0])


def test_a_cached_transcript_needs_no_model_and_starts_no_clock(whisper, clip, tmp_path):
    settings = Settings(cache_dir=tmp_path / "cache")
    media = _copy(clip, tmp_path, "a.mp4")
    tr.transcribe(media, settings)
    assert _gone(whisper.loaded[0])
    clock = tr._idle
    tr.transcribe(media, settings)
    assert len(whisper.loaded) == 1 and tr._idle is clock


def test_the_memory_goes_back_to_the_system_once_the_model_is_gone(whisper, clip, tmp_path, monkeypatch):
    """On Linux 651 of 928 MB stayed with the server otherwise."""
    there = []
    monkeypatch.setattr(tr.long_audio, "give_back", lambda: there.append([model() is not None for model in whisper.loaded]))
    tr.transcribe(_copy(clip, tmp_path, "a.mp4"), Settings(cache_dir=tmp_path / "cache"))
    tr._idle.join(5)
    assert there[-1] == [False]


def test_a_c_library_without_malloc_trim_costs_nothing(whisper, clip, tmp_path, monkeypatch, capsys):
    """musl (Alpine Linux) has none."""
    monkeypatch.setattr(tr.long_audio, "sys", SimpleNamespace(platform="linux"))  # for this module only
    monkeypatch.setattr(tr.long_audio.ctypes, "CDLL", lambda _name: SimpleNamespace())
    tr.transcribe(_copy(clip, tmp_path, "a.mp4"), Settings(cache_dir=tmp_path / "cache"))
    assert _gone(whisper.loaded[0])
    tr._idle.join(5)
    captured = capsys.readouterr()
    assert "Whisper model freed" in captured.err and captured.out == ""


class Encoder:
    """The part of a faster-whisper model that hears a window of half a minute."""

    def __init__(self):
        self.heard = []

    def encode(self, features):
        self.heard.append(float(features[0, 0]))
        return ("output for", float(features[0, 0]))

    def detect_language(self, features):
        return self.encode(features)


def test_the_same_window_is_encoded_once():
    """Regression: faster-whisper finds the language with the first half minute, forgets what the encoder made of it and
    has it encoded again for the text: 3 s on one thread, for which the first line waited."""
    model, windows = Encoder(), [np.full((80, 3000), n, dtype=np.float32) for n in range(3)]
    tr._hears_its_beginning_once(model)
    asked = [windows[n] for n in (0, 0, 1, 1, 2, 1)] + [windows[1][:, :2000]]
    assert [model.encode(window.copy())[1] for window in asked] == [0, 0, 1, 1, 2, 1, 1]
    assert model.heard == [0, 1, 2, 1, 1], "each other window, and one of another length, is encoded"


@pytest.mark.parametrize(
    "frames, sure, encoded",
    [(2001, 0.95, 1), (3000, 0.95, 1), (3001, 0.95, 1), (6001, 0.95, 1), (2001, 0.86, 1), (2001, 0.84, 2), (3001, 0.84, 1)],
)
def test_less_than_half_a_minute_is_encoded_once_too(frames, sure, encoded):
    """Regression: faster-whisper finds the language with one frame more than it writes with, so a short video, a place of
    the subtitles and the end of a recording were still encoded twice. In doubt they are, because that frame may decide."""
    from faster_whisper import WhisperModel
    from faster_whisper.audio import pad_or_trim

    class Short(Encoder):
        feature_extractor = SimpleNamespace(nb_max_frames=3000)

        def encode(self, features):
            self.heard.append(features.copy())
            return features

        def detect_language(self, audio=None, features=None, language_detection_segments=1):
            assert (audio, language_detection_segments) == (None, 2)
            window = self.encode(pad_or_trim(features[..., :3000]))
            return ("en" if np.array_equal(window, whole) else "de"), sure, []

    assert list(signature(WhisperModel.detect_language).parameters)[1:3] == ["audio", "features"]
    model, sound = Short(), np.random.default_rng(1).random((80, frames), dtype=np.float32)
    whole, written = pad_or_trim(sound), pad_or_trim(sound[:, : min(3000, frames - 1)])  # as in WhisperModel.generate_segments
    tr._hears_its_beginning_once(model)
    language = model.detect_language(features=sound, language_detection_segments=2)
    assert language == ("en" if sure < tr.LANGUAGE_CERTAIN or frames > 3000 else "de", sure, [])
    assert np.array_equal(model.encode(written), written), "what is written stays as it was"
    assert len(model.heard) == encoded


@pytest.fixture
def faster_whisper_itself(monkeypatch, tmp_path):
    """The code of faster-whisper and its voice check. Only what CTranslate2 does with a window is replaced."""
    import faster_whisper
    import tokenizers

    state = SimpleNamespace(encoded=0)

    def encode(_features, **_options):
        state.encoded += 1

    class Model(faster_whisper.WhisperModel):
        def __init__(self, _path, **_options):
            self.logger = faster_whisper.utils.get_logger()
            self.model = SimpleNamespace(
                is_multilingual=True, device="cpu", encode=encode, detect_language=lambda _heard: [[("<|en|>", 0.35)]]
            )
            signs = "en transcribe translate startoftranscript startoflm startofprev nospeech endoftext notimestamps"
            vocabulary = {word: number for number, word in enumerate(["?", *(f"<|{sign}|>" for sign in signs.split())])}
            self.hf_tokenizer = tokenizers.Tokenizer(tokenizers.models.WordLevel(vocabulary, unk_token="?"))
            self.feature_extractor = faster_whisper.feature_extractor.FeatureExtractor()
            self.frames_per_second = 100

    monkeypatch.setattr(faster_whisper, "WhisperModel", Model)
    monkeypatch.setattr(tr, "ensure_model", lambda name, root: root / name)
    monkeypatch.setattr(tr, "_models", {})
    return state


@pytest.mark.parametrize("sound, seconds", [("noise", 12), ("chord", 12), ("chord", 45), ("chord", 0.005)])
def test_a_video_without_a_voice_has_no_speech(faster_whisper_itself, tmp_path, sound, seconds):
    """Regression: where the voice check leaves nothing, one frame is left to find the language in. Without it
    faster-whisper stopped with "max() iterable argument is empty", and so did every call for such a video. The language of
    nothing is not looked for either: that took longer than all the rest for a song."""
    count = int(seconds * 16000)
    at = np.arange(count) / 16000
    waves = {
        "noise": np.random.default_rng(5).uniform(-0.2, 0.2, count),
        "chord": 0.2 * sum(np.sin(2 * np.pi * pitch * at) for pitch in (262, 330, 392)),
    }
    with wave.open(str(tmp_path / "sound.wav"), "wb") as file:
        file.setparams((1, 2, 16000, 0, "NONE", ""))
        file.writeframes((waves[sound] * 32767).astype("<i2").tobytes())
    transcript = tr.transcribe(tmp_path / "sound.wav", Settings(cache_dir=tmp_path / "cache", whisper_device="cpu"))
    assert (transcript.segments, transcript.language, transcript.language_probability) == ([], "en", 0.0)
    assert faster_whisper_itself.encoded == 0


def test_every_loaded_model_hears_the_beginning_once(monkeypatch, tmp_path):
    import faster_whisper

    class Model(Encoder):
        def __init__(self, path, **options):
            super().__init__()

    monkeypatch.setattr(faster_whisper, "WhisperModel", Model)
    monkeypatch.setattr(tr, "_models", {})
    monkeypatch.setattr(tr, "ensure_model", lambda name, root: root / name)
    model, window = tr._model(Settings(cache_dir=tmp_path, whisper_device="cpu")), np.ones((80, 3000), dtype=np.float32)
    model.encode(window)
    model.encode(window)
    assert model.heard == [1]


@pytest.mark.parametrize(
    "frames, sure, silent, encoded, asked",
    [
        (2001, 0.84, 0.71, 1, 1),
        (2001, 0.84, 0.69, 2, 1),
        (2001, 0.86, 0.71, 1, 0),
        (3001, 0.84, 0.71, 1, 1),
        (3001, 0.84, 0.69, 1, 1),
    ],
)
def test_of_what_is_no_speech_the_language_is_not_looked_for_again(frames, sure, silent, encoded, asked):
    """Regression: over music with a cry in it Whisper heard the window with one frame more, and wrote a text in up to three
    languages of which only the first could win: 1.9 s of 2.8 for 20 s."""
    steps = []

    def generate(window, prompts, **options):
        assert (window, prompts, options.pop("max_length")) == (("output for", 0.5), [[7]], 2)
        assert options == {"beam_size": 1, "return_no_speech_prob": True}
        steps.append(window)
        return [SimpleNamespace(no_speech_prob=silent)]

    class Model(Encoder):
        feature_extractor = SimpleNamespace(nb_max_frames=3000)
        hf_tokenizer = SimpleNamespace(token_to_id={"<|startoftranscript|>": 7}.get)
        model = SimpleNamespace(generate=generate)

        def detect_language(self, features):
            self.encode(features)
            return "en", sure, [("en", sure), ("de", 1 - sure)]

    model = Model()
    tr._hears_its_beginning_once(model)
    language, probability, others = model.detect_language(features=np.full((80, frames), 0.5, dtype=np.float32))
    assert (language, probability) == ("en", sure) and bool(others) != (asked and silent > 0.7)
    assert (len(model.heard), len(steps)) == (encoded, asked)


def test_a_model_that_can_not_tell_speech_costs_no_transcript(capsys):
    assert tr._hears_no_speech(Encoder(), None) is False
    assert "without knowing whether anyone speaks" in capsys.readouterr().err


def test_a_model_without_an_encoder_of_its_own_stays_as_it_is():
    """A later faster-whisper may name its methods otherwise. That costs time, and never a transcript."""
    for model in (object(), "model"):
        tr._hears_its_beginning_once(model)


def test_runs_at_the_same_time_keep_their_own_window():
    model, windows = Encoder(), [np.full((80, 3000), n, dtype=np.float32) for n in range(2)]
    tr._hears_its_beginning_once(model)
    model.encode(windows[0])
    other = threading.Thread(target=lambda: model.encode(windows[1]))
    other.start()
    other.join()
    model.encode(windows[0])
    assert model.heard == [0, 1]


def test_a_model_that_keeps_its_last_window_still_leaves_the_memory():
    model = Encoder()
    tr._hears_its_beginning_once(model)
    model.encode(np.zeros((80, 3000), dtype=np.float32))
    gone = weakref.ref(model)
    gc.disable()  # it must not wait for the next round of the garbage collector
    try:
        del model
        assert gone() is None
    finally:
        gc.enable()
