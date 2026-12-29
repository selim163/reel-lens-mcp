"""Where Whisper writes one sign over and over, it doesn't try the same window again and again."""

import gc
import logging
import weakref
from types import SimpleNamespace

import pytest
from faster_whisper import WhisperModel
from faster_whisper.transcribe import TranscriptionOptions
from hypothesis import example, given
from hypothesis import strategies as st

from reel_lens import transcribe as tr

LINE, REFRAIN = "The ferry leaves at nine and comes back in the evening.", "thank you very much " * 12
SIGNS = ["ლ " * 110, " R" + "r" * 219, "ව" * 220 + "\ufffd", "మా" + "రా" * 100]  # the third was cut off within a sign
OPTIONS = {
    "beam_size": 5, "best_of": 5, "patience": 1, "length_penalty": 1, "repetition_penalty": 1, "no_repeat_ngram_size": 0,
    "log_prob_threshold": -1.0, "no_speech_threshold": 0.6, "compression_ratio_threshold": 2.4,
    "condition_on_previous_text": True, "prompt_reset_on_temperature": 0.5, "initial_prompt": None, "prefix": None,
    "suppress_blank": True, "suppress_tokens": [-1], "without_timestamps": False, "max_initial_timestamp": 1.0,
    "word_timestamps": False, "prepend_punctuations": "", "append_punctuations": "", "multilingual": False,
    "max_new_tokens": None, "clip_timestamps": "0", "hallucination_silence_threshold": None, "hotwords": None,
}  # fmt: skip


class Model(WhisperModel):
    """faster-whisper with a CTranslate2 that writes what the test says: a (text, likelihood) for each temperature."""

    def __init__(self, writes, no_speech):
        self.max_length, self.time_precision, self.logger = 448, 0.02, logging.getLogger("faster_whisper")
        tried = self.tried = []

        def generate(_encoded, _prompts, sampling_temperature=0.0, **_):
            text, likelihood = writes[len(tried)]
            tried.append(sampling_temperature)
            return [SimpleNamespace(sequences_ids=[[text]], scores=[likelihood * 2], no_speech_prob=no_speech)]

        self.model = SimpleNamespace(generate=generate)


TOKENIZER = SimpleNamespace(decode=lambda tokens: "".join(tokens))
HOTTER = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)


def _write(writes, no_speech, temperatures=HOTTER, one_sign_rule=True):
    """What faster-whisper goes on with (result, likelihood, temperature, compression), and the temperatures tried."""
    model = Model(writes, no_speech)
    if one_sign_rule:
        tr._gives_up_on_one_sign(model)
    options = TranscriptionOptions(**OPTIONS, temperatures=list(temperatures))
    return model.generate_with_fallback(None, [1, 2, 3], TOKENIZER, options), model.tried


def _passed_over(result, likelihood, _temperature, _compression):
    """As faster-whisper decides it; else the reader would get the signs."""
    return result.no_speech_prob > OPTIONS["no_speech_threshold"] and likelihood < OPTIONS["log_prob_threshold"]


@pytest.mark.parametrize("no_speech", [0.8, 0.04], ids=["a noise", "a language it hardly knows"])
@pytest.mark.parametrize("signs", SIGNS)
def test_one_sign_over_and_over_is_tried_only_once_more(signs, no_speech):
    """Regression: ten seconds of an engine kept Whisper busy for 77 s, and half a minute of Khmer for 75. It wrote one sign
    220 times, tried five more times, and had something like "adaki δή meaning queer" in the end."""
    decided, tried = _write([(signs, -0.1)] * 2 + 4 * [(LINE, -0.9)], no_speech)
    assert tried == [0.0, 0.2]
    assert _passed_over(*decided)


def test_a_long_drawn_out_word_is_kept():
    decided, tried = _write([("O" + "o" * 219, -0.1), ("Oh", -0.5)], no_speech=0.5)
    assert (decided[0].sequences_ids, decided[2], tried) == ([["Oh"]], 0.2, [0.0, 0.2])


VOWEL_SIGNS = "\u17c6 " * 110  # Khmer, without a letter


@pytest.mark.parametrize(
    "first",
    [(REFRAIN, -0.2), ("la " * 120, -0.1), (LINE + "r" * 180, -0.1), (VOWEL_SIGNS, -0.1), (LINE, -2.5), (".", -1.5)],
)
def test_words_and_what_is_too_short_to_tell_are_tried_again(first):
    decided, tried = _write([first, (SIGNS[0], -0.1), (LINE, -0.3)], no_speech=0.5)
    assert (decided[0].sequences_ids, decided[2], tried) == ([[LINE]], 0.4, [0.0, 0.2, 0.4])


reading = st.tuples(st.sampled_from([LINE, REFRAIN, *SIGNS]), st.floats(-2.5, -0.05))


@example([(REFRAIN, -0.2), (REFRAIN, -2.0)] + 4 * [(LINE, -0.3)], 0.8, HOTTER)  # the second try says it is silence
@example([(REFRAIN, -0.2)] + 5 * [(REFRAIN, -0.9)], 0.1, HOTTER)  # none is good, and the first is the likeliest
@given(st.lists(reading, min_size=6, max_size=6), st.floats(0, 1), st.sampled_from([HOTTER, (0.0,)]))
def test_everything_else_comes_out_as_faster_whisper_has_it(writes, no_speech, temperatures):
    (ours, we_tried), (theirs, they_tried) = (_write(writes, no_speech, temperatures, rule) for rule in (True, False))
    if writes[0][0] in SIGNS and len(they_tried) > 2:
        assert _passed_over(*ours) and we_tried == [0.0, 0.2]
    else:
        assert (ours[0].sequences_ids, ours[0].no_speech_prob) == (theirs[0].sequences_ids, theirs[0].no_speech_prob)
        assert (ours[1:], we_tried) == (theirs[1:], they_tried)


def test_every_loaded_model_gives_up_on_one_sign(monkeypatch, tmp_path):
    class Loaded(Model):
        def __init__(self, path, **options):
            super().__init__([(SIGNS[0], -0.1)] * 6, no_speech=0.8)

    monkeypatch.setattr("faster_whisper.WhisperModel", Loaded)
    monkeypatch.setattr(tr, "_models", {})
    monkeypatch.setattr(tr, "ensure_model", lambda name, root: root / name)
    model = tr._model(tr.Settings(cache_dir=tmp_path, whisper_device="cpu"))
    model.generate_with_fallback(None, [1], TOKENIZER, TranscriptionOptions(**OPTIONS, temperatures=list(HOTTER)))
    assert model.tried == [0.0, 0.2]


def test_a_model_that_tries_in_another_way_stays_as_it_is():
    """A later faster-whisper may do it otherwise. That costs time, and never a transcript."""

    class Later:
        def generate_with_fallback(self, encoder_output, prompt, tokenizer, language, options):
            return "as it does it"

    for model in (object(), "model", Later()):
        tr._gives_up_on_one_sign(model)
    assert model.generate_with_fallback(None, [1], TOKENIZER, "en", None) == "as it does it"


def test_the_rule_does_not_hold_the_model_in_memory():
    model = Model([], 0.0)
    tr._gives_up_on_one_sign(model)
    gone = weakref.ref(model)
    gc.disable()  # it must not wait for the next round of the garbage collector
    try:
        del model
        assert gone() is None
    finally:
        gc.enable()
