"""Which language is spoken, where the sound leaves Whisper in doubt: the text decides."""

import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from reel_lens import streams
from reel_lens import transcribe as tr
from reel_lens.config import Settings

RATE = tr.SAMPLE_RATE
CPU = Settings(cache_dir=Path("unused"), whisper_device="cpu")


class Whisper:
    """Hears the languages in `sounds_like` and rates its text in each as `reads` says: (likelihood, compression)."""

    def __init__(self, sounds_like: dict[str, float], reads: dict[str, tuple[float, float] | None]):
        self.sounds_like, self.reads = sounds_like, reads
        self.tried: dict[str, np.ndarray] = {}  # the sound each language was tried on
        self.wanted: list[str | None] = []  # the language of each transcription
        self.begun: list[str] = []  # the transcriptions whose lines were asked for
        self.together = None  # a barrier that all trials have to reach
        self.threads: set[int] = set()  # those of the trials
        self.no_speech = 0.1  # Whisper tells it before the language, so it is the same in each

    def transcribe(self, audio, language=None, **options):
        trial = "max_new_tokens" in options
        if trial:
            assert audio.dtype == np.float32 and options["beam_size"] == 5 and options["temperature"] == 0.0
            assert options["max_new_tokens"] == tr.LANGUAGE_TOKENS, "a text that repeats itself takes three times as long"
            self.tried[language] = audio
        else:
            self.wanted.append(language)
        found = language or max(self.sounds_like, key=self.sounds_like.get)

        def lines():
            if trial:
                self.threads.add(threading.get_ident())
            if trial and self.together:
                self.together.wait(timeout=10)
            if not trial:
                self.begun.append(found)
            if self.reads[found] is not None:
                likelihood, compression = self.reads[found]
                yield SimpleNamespace(
                    start=0.5, end=3.0, text=f" said in {found}", words=None,
                    avg_logprob=likelihood, compression_ratio=compression, no_speech_prob=self.no_speech,
                )
                assert not trial, "one line tells enough; the next 30 s would take as long again"

        info = SimpleNamespace(
            language=found,
            language_probability=1.0 if language else self.sounds_like[found],
            all_language_probs=None if language else sorted(self.sounds_like.items(), key=lambda one: -one[1]),
            duration_after_vad=len(audio) / RATE,
        )
        return lines(), info


@pytest.fixture
def voice(monkeypatch):
    """The voice check finds someone wherever the sound is not zero, in stretches without a pause."""

    asked = []

    def stretches(audio, _options=None, **_):
        asked.append(len(audio) // RATE)
        edges = np.flatnonzero(np.diff(np.concatenate([[0], audio != 0, [0]]).astype(int)))
        return [{"start": int(start), "end": int(end)} for start, end in edges.reshape(-1, 2)]

    monkeypatch.setattr("faster_whisper.vad.get_speech_timestamps", stretches)
    return asked


def _hear(monkeypatch, whisper, language=None, audio=None):
    monkeypatch.setattr(tr, "_model", lambda _settings: whisper)
    segments, info = tr._whisper(
        CPU, np.full(20 * RATE, 0.1, np.float32) if audio is None else audio, language, words=False, own_lines=True
    )
    return [segment.text.strip() for segment in segments], info


ACCENT = {"sl": 0.64, "en": 0.27, "it": 0.06, "la": 0.005}


def test_the_text_decides_when_the_sound_leaves_doubt(monkeypatch, voice):
    """Measured: English with an Italian accent. As Slovenian, Whisper repeated "kaj je tukaj pravič" to the end."""
    whisper = Whisper(ACCENT, {"sl": (-0.244, 10.0), "en": (-0.166, 1.5), "it": (-0.54, 1.5)})
    texts, info = _hear(monkeypatch, whisper)
    assert texts == ["said in en"]
    assert info.language == "en"
    assert info.language_probability is None  # neither the 27 % of the sound nor the 100 % of a language that was named
    assert info.duration_after_vad == 20  # the later parts of a recording take the language over by that
    assert set(whisper.tried) == {"sl", "en", "it"}
    assert whisper.begun == ["en"], "nothing is transcribed twice"


def test_a_language_stays_when_its_text_is_the_likeliest(monkeypatch, voice):
    """Welsh stays Welsh."""
    whisper = Whisper({"cy": 0.72, "en": 0.27}, {"cy": (-0.4, 1.6), "en": (-0.9, 1.6)})
    texts, info = _hear(monkeypatch, whisper)
    assert (texts, info.language, info.language_probability) == (["said in cy"], "cy", 0.72)
    assert whisper.wanted == [None]


@pytest.mark.parametrize("compression", [2.1, 20.0])
def test_a_text_that_repeats_itself_is_never_the_likeliest(monkeypatch, voice, compression):
    whisper = Whisper({"cy": 0.72, "en": 0.27}, {"cy": (-0.05, compression), "en": (-0.4, 1.6)})
    assert _hear(monkeypatch, whisper)[1].language == "en"


def test_a_dense_text_counts(monkeypatch, voice):
    whisper = Whisper({"cy": 0.72, "en": 0.27}, {"cy": (-0.9, 1.5), "en": (-0.1, 1.9)})
    assert _hear(monkeypatch, whisper)[1].language == "en"


@pytest.mark.parametrize("likelihood,language", [(-0.44, "fr"), (-0.46, "br")])
@pytest.mark.parametrize("own", [(-0.3, 3.3), (-0.9, 1.5)], ids=["repeats itself", "unlikely"])
def test_another_language_needs_a_good_text_not_only_a_better_one(monkeypatch, voice, own, likelihood, language):
    """Regression: Breton is so little known to Whisper that it repeats itself, and then any other text was better. Three
    speakers of twelve became French, with sentences that look real."""
    whisper = Whisper({"br": 0.65, "fr": 0.2}, {"br": own, "fr": (likelihood, 1.5)})
    texts, info = _hear(monkeypatch, whisper)
    assert (texts, info.language) == ([f"said in {language}"], language)


@pytest.mark.parametrize("own,other", [(-1.4, -1.2), (-0.47, -0.43)], ids=["both unlikely", "nearly as good"])
def test_the_language_of_the_sound_needs_no_good_text(monkeypatch, voice, own, other):
    whisper = Whisper({"br": 0.45, "fr": 0.45}, {"br": (own, 1.5), "fr": (other, 1.5)})
    assert _hear(monkeypatch, whisper)[1].language == "br"


@pytest.mark.parametrize("no_speech,language", [(0.69, "ru"), (0.71, "nn")])
def test_a_noise_gets_no_other_language(monkeypatch, voice, no_speech, language):
    """Regression: of 30 noises the voice check takes for speech, 14 became the language in which Whisper invents best.
    "Редактор субтитров" was likelier than the same letter over and over."""
    whisper = Whisper({"nn": 0.36, "ru": 0.05}, {"nn": (-0.1, 12.5), "ru": (-0.32, 1.2)})
    whisper.no_speech = no_speech
    texts, info = _hear(monkeypatch, whisper)
    assert (texts, info.language) == ([f"said in {language}"], language)


@pytest.mark.parametrize("reading", [None, (-0.1, 9.0)], ids=["no text", "repeats itself"])
def test_without_a_text_in_any_language_the_sound_decides(monkeypatch, voice, reading):
    whisper = Whisper({"cy": 0.72, "en": 0.27}, {"cy": reading, "en": reading})
    info = _hear(monkeypatch, whisper)[1]
    assert (info.language, info.language_probability) == ("cy", 0.72)


def test_the_sound_counts_when_the_texts_are_as_good(monkeypatch, voice):
    """Some speech reads the same in both, because Whisper writes English although it was told Slovenian."""
    for chance, ahead, language in (
        (0.4, 0.059, "sl"), (0.4, 0.061, "en"),  # as probable: LANGUAGE_LEAD
        (0.2, 0.094, "sl"), (0.2, 0.096, "en"),  # half as probable: 0.05 * log(2) more
    ):
        whisper = Whisper({"sl": 0.4001, "en": chance}, {"sl": (-0.3, 1.5), "en": (-0.3 + ahead, 1.5)})
        assert _hear(monkeypatch, whisper)[1].language == language, (chance, ahead)


@pytest.mark.parametrize("likelier", ["ur", "ne", "sq", "ta"])
def test_a_language_whisper_hardly_learnt_never_takes_over(monkeypatch, voice, likelier):
    """Measured: Bengali, 74 % by the sound; the text in Nepali was rated likelier. And Hindi, 62 %, against Urdu.
    Kannada, 52 % by the sound, became Tamil, whose text was rated -0.34."""
    likely = (-0.1, 1.5)
    whisper = Whisper({"hi": 0.6, likelier: 0.2, "en": 0.1}, {"hi": (-0.7, 1.5), likelier: likely, "en": (-0.9, 1.5)})
    assert _hear(monkeypatch, whisper)[1].language == "hi"
    assert set(whisper.tried) == {"hi", "en"}
    whisper = Whisper({likelier: 0.6, "en": 0.2}, {likelier: likely, "en": (-0.9, 1.5)})
    assert _hear(monkeypatch, whisper)[1].language == likelier, "it can keep its place"


def test_a_clear_language_costs_nothing(monkeypatch, voice):
    whisper = Whisper({"de": tr.LANGUAGE_SURE, "en": 0.15}, {"de": (-0.9, 1.5), "en": (-0.1, 1.5)})
    texts, info = _hear(monkeypatch, whisper)
    assert (texts, info.language, info.language_probability) == (["said in de"], "de", tr.LANGUAGE_SURE)
    assert (whisper.tried, whisper.wanted) == ({}, [None])


def test_a_language_the_call_names_is_taken(monkeypatch, voice):
    whisper = Whisper(ACCENT, {"sl": (-0.9, 1.5), "en": (-0.1, 1.5)})
    texts, _ = _hear(monkeypatch, whisper, language="sl")
    assert (texts, whisper.tried, whisper.wanted) == (["said in sl"], {}, ["sl"])


def test_only_likely_languages_are_tried(monkeypatch, voice):
    likely = (-0.1, 1.5)
    whisper = Whisper({"sl": 0.4, "en": 0.2, "it": 0.1, "pl": 0.09}, {"sl": likely, "en": likely, "it": likely})
    _hear(monkeypatch, whisper)
    assert set(whisper.tried) == {"sl", "en", "it"}
    whisper = Whisper({"sl": 0.7, "en": 0.04, "it": 0.039}, {"sl": likely, "en": likely})
    _hear(monkeypatch, whisper)
    assert set(whisper.tried) == {"sl", "en"}
    whisper = Whisper({"sl": 0.7, "en": 0.039}, {"sl": likely})
    _hear(monkeypatch, whisper)
    assert whisper.tried == {}  # nothing to compare with


def test_the_languages_are_tried_at_the_same_time(monkeypatch, voice):
    likely = (-0.1, 1.5)
    whisper = Whisper(ACCENT, {"sl": likely, "en": likely, "it": likely})
    whisper.together = threading.Barrier(3)
    assert _hear(monkeypatch, whisper)[1].language == "sl"
    assert not whisper.together.broken


@pytest.mark.parametrize("takes", [1, 4])
def test_one_thread_tries_them_where_the_model_takes_one_at_a_time(monkeypatch, voice, takes):
    """Each thread has the encoder hear the sound for itself. On a single core that was 20 s in one of three languages."""
    likely = (-0.1, 1.5)
    whisper = Whisper(ACCENT, {"sl": likely, "en": likely, "it": likely})
    whisper.model = SimpleNamespace(num_workers=takes)
    whisper.together = threading.Barrier(3 if takes == 4 else 1)
    assert _hear(monkeypatch, whisper)[1].language == "sl"
    assert len(whisper.tried) == 3 and len(whisper.threads) == (3 if takes == 4 else 1)


def test_they_are_tried_on_the_first_30_s_of_speech(monkeypatch, voice):
    """As Whisper does to tell the language, however much music or silence comes before and between."""
    audio = np.zeros(300 * RATE, np.float32)
    for number, second in enumerate((10, 100, 200, 250)):
        audio[second * RATE : (second + 12) * RATE] = (number + 1) / 10
    whisper = Whisper(ACCENT, {"sl": (-0.9, 1.5), "en": (-0.1, 1.5), "it": (-0.9, 1.5)})
    _hear(monkeypatch, whisper, audio=audio)
    speech = whisper.tried["en"]
    assert len(speech) == 30 * RATE
    assert [round(float(speech[second * RATE]), 1) for second in (0, 11, 12, 23, 24, 29)] == [0.1, 0.1, 0.2, 0.2, 0.3, 0.3]
    assert voice == [60, 120, 240], "ten minutes of sound are not looked through for half a minute of speech"


def test_without_the_other_languages_the_sound_decides(monkeypatch, voice):
    """faster-whisper may stop telling them."""
    for others in (None, []):
        info = SimpleNamespace(language="cy", language_probability=0.5, all_language_probs=others)
        assert tr._language_by_text(None, np.zeros(RATE, np.float32), info) == "cy"
    del info.all_language_probs
    assert tr._language_by_text(None, np.zeros(RATE, np.float32), info) == "cy"


def test_a_model_without_a_probability_is_not_doubted(monkeypatch, voice):
    whisper = Whisper(ACCENT, {"sl": (-0.9, 1.5), "en": (-0.1, 1.5), "it": (-0.9, 1.5)})
    heard = whisper.transcribe

    def unsaid(*args, **options):
        lines, info = heard(*args, **options)
        info.language_probability = None
        return lines, info

    whisper.transcribe = unsaid
    assert _hear(monkeypatch, whisper)[1].language == "sl"


def test_sound_in_which_nobody_is_found_is_tried_as_it_is(monkeypatch, voice):
    whisper = Whisper(ACCENT, {"sl": None, "en": None, "it": None})
    _hear(monkeypatch, whisper, audio=np.zeros(40 * RATE, np.float32))
    assert len(whisper.tried["en"]) == 30 * RATE


def test_an_error_on_the_graphics_card_still_leads_to_the_processor(monkeypatch, voice):
    whisper = Whisper(ACCENT, {})

    def broken(self, language):
        raise RuntimeError("Library cublas64_12.dll is not found")

    whisper.reads = type("Reads", (), {"__getitem__": broken})()
    with pytest.raises(RuntimeError, match="cublas"):
        _hear(monkeypatch, whisper)


def test_a_place_is_compared_with_the_subtitles_in_its_own_language(monkeypatch, voice):
    """Else the subtitles of a talk with an accent never fit, and Whisper has to transcribe all of it."""
    whisper = Whisper(ACCENT, {"sl": (-0.9, 1.5), "en": (-0.1, 1.5), "it": (-0.9, 1.5)})
    monkeypatch.setattr(tr, "_model", lambda _settings: whisper)
    segments, language = tr._decode_words(CPU, np.full(20 * RATE, 0.1, np.float32), None)
    assert ([segment.text for segment in segments], language) == ([" said in en"], "en")
    assert whisper.begun == ["en"]
    segments, language = tr._decode_words(CPU, np.full(20 * RATE, 0.1, np.float32), "sl")
    assert ([segment.text for segment in segments], language) == ([" said in sl"], "sl")


@pytest.mark.parametrize("runs", [1, 4])
def test_the_rest_of_a_long_recording_follows_the_text(monkeypatch, voice, runs):
    """The language is told once, and the parts after the first are heard in it."""
    monkeypatch.setattr(streams, "how_many", lambda *_, **__: runs)
    whisper = Whisper(ACCENT, {"sl": (-0.9, 1.5), "en": (-0.1, 1.5), "it": (-0.9, 1.5)})
    monkeypatch.setattr(tr, "_model", lambda _settings: whisper)
    lines, told = tr._run_in_pieces(CPU, np.full(1500 * RATE, 0.1, np.float32), None)
    assert (told.language, tr._probability(told)) == ("en", None)
    assert whisper.wanted[:2] == [None, "en"] and set(whisper.wanted[1:]) == {"en"} and len(whisper.wanted) > 2
    assert {line.text for line in lines} == {"said in en"} and len(lines) == len(whisper.wanted) - 1
