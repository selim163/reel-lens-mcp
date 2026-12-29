"""Speech that Whisper leaves out: found by a finer voice activity check, transcribed again, or reported.

A clip that switches between two languages (or a language and a dialect) used to lose the parts in
the second one without a trace. These tests fake the recogniser and the voice activity check, so they
run offline in a second; the integration test at the end uses the real model and espeak-ng speech.
"""

import dataclasses
import hashlib
import json
import os
import shutil
import subprocess
import zlib
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from reel_lens import transcribe as tr
from reel_lens.config import Settings

SR = tr.SAMPLE_RATE


def words(start, *texts, step=0.3):
    """Words one after another, each `step` seconds long."""
    return [SimpleNamespace(start=start + i * step, end=start + (i + 1) * step, word=f" {t}") for i, t in enumerate(texts)]


def segment(*items, logprob=-0.2, start=None, end=None, text=None):
    """A Whisper segment made of the given words (or, without words, of start, end and text)."""
    if items:
        return SimpleNamespace(
            start=items[0].start, end=items[-1].end, text="".join(w.word for w in items),
            avg_logprob=logprob, words=list(items),
        )
    return SimpleNamespace(start=start, end=end, text=text, avg_logprob=logprob, words=None)


class Recogniser:
    """Stands in for Whisper: a fixed first pass, then records every second pass."""

    def __init__(self, monkeypatch, *, seconds, speech, first, heard=("de", 0.9), second=None):
        self.detected: list[float] = []
        self.second_calls: list[tuple[float, str | None]] = []
        self.packed: list[np.ndarray] = []
        self.heard = heard
        self.second = second or (lambda audio: [])
        info = SimpleNamespace(language="en", language_probability=0.86)
        audio = np.zeros(round(seconds * SR), dtype=np.float32)
        monkeypatch.setattr(tr, "load_audio", lambda *_: audio)
        monkeypatch.setattr(tr, "_speech", lambda samples: list(speech), raising=False)
        monkeypatch.setattr(tr, "_run", lambda settings, samples, language, **_: (list(first), info))
        monkeypatch.setattr(tr, "_detect_language", self.detect, raising=False)
        monkeypatch.setattr(tr, "_run_words", self.run_words, raising=False)

    def detect(self, settings, audio):
        self.detected.append(round(len(audio) / SR, 2))
        if isinstance(self.heard, Exception):
            raise self.heard
        return self.heard(audio) if callable(self.heard) else self.heard

    def run_words(self, settings, audio, language):
        self.second_calls.append((round(len(audio) / SR, 2), language))
        self.packed.append(audio)
        return self.second(audio)


@pytest.fixture
def media(tmp_path):
    path = tmp_path / "mixed.mp4"
    path.write_bytes(b"not decoded: load_audio is replaced in these tests")
    return path


# Like the reel that showed the problem: English at 0-4, 9-14 and 19-23 s, another language between.
ENGLISH = [
    segment(*words(0.0, "one", "two", "three", "four", step=0.975)),
    segment(*words(8.8, "five", "six", "seven", "eight", step=1.225)),
    segment(*words(18.4, "nine", "ten", "eleven", "twelve", step=1.2)),
]
# Speech without a pause from 0.1 to 28 s. Uncovered: 4.2-8.5, 14.0-18.1, 23.5-28.0 (0.3 s slack).
PARTS = [(4.2, 8.5), (14.0, 18.1), (23.5, 28.0)]


def test_left_out_speech_is_transcribed_again_in_its_own_language(tmp_path, media, monkeypatch):
    """Regression: Whisper heard English and returned only the English sentences; the speech in
    between was missing from the transcript and nothing said so."""

    def second(audio):
        # The three parts packed back to back with 0.5 s of silence: they start at 0, 4.8 and 9.4 s.
        assert len(audio) == round((4.3 + 0.5 + 4.1 + 0.5 + 4.5) * SR)
        # One Whisper segment that runs across all three parts: its words go back to each.
        return [segment(*words(0.2, "Grüezi", "mitenand"), *words(5.0, "merci"), *words(9.6, "ade"))]

    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, second=second)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))

    assert fake.detected == [4.3, 4.1, 4.5], "each part's language on its own"
    assert fake.second_calls == [(13.9, "de")], "parts in one language are transcribed together"
    assert [(s.start, s.end, s.text, s.language) for s in result.segments] == [
        (0.0, 3.9, "one two three four", None),
        (4.4, 5.0, "Grüezi mitenand", "de"),
        (8.8, 13.7, "five six seven eight", None),
        (14.2, 14.5, "merci", "de"),
        (18.4, 23.2, "nine ten eleven twelve", None),
        (23.7, 24.0, "ade", "de"),
    ]
    assert result.missed == []
    assert result.language == "en", "the clip keeps the language of the first pass"


def test_speech_without_text_after_the_second_pass_is_reported(tmp_path, media, monkeypatch):
    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, heard=("de", 0.93))
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))

    assert fake.second_calls == [(13.9, "de")]
    assert [s.text for s in result.segments] == ["one two three four", "five six seven eight", "nine ten eleven twelve"]
    assert result.missed == [tr.Missed(start, end, "de") for start, end in PARTS]


def test_speech_in_a_language_whisper_cannot_tell_is_reported_not_transcribed(tmp_path, media, monkeypatch):
    """Regression (review of #63, round 2): such parts were transcribed in the clip's language, and in
    self-made clips with French sentences in 7 min of English that gave 3 and 7 invented English lines."""
    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, heard=("nn", 0.3))
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))

    assert fake.detected == [4.3, 4.1, 4.5]
    assert fake.second_calls == []
    assert [s.text for s in result.segments] == ["one two three four", "five six seven eight", "nine ten eleven twelve"]
    assert result.missed == [tr.Missed(start, end, None) for start, end in PARTS]
    assert result.unchecked == 0, "these parts were checked"


def test_unsure_language_is_used_when_the_clip_has_none(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(tr, "_speech", lambda audio: [(0.0, 3.0)])
    monkeypatch.setattr(tr, "_detect_language", lambda settings, audio: ("sw", 0.2))
    monkeypatch.setattr(tr, "_run_words", lambda settings, audio, language: calls.append(language) or [])
    audio = np.zeros(3 * SR, dtype=np.float32)
    extra, missed, unchecked = tr._second_pass(Settings(cache_dir=tmp_path), audio, [], None, tr._clock() + 60)
    assert calls == ["sw"] and extra == [] and missed == [tr.Missed(0.0, 3.0, None)] and unchecked == 0


def test_covered_speech_is_left_alone(tmp_path, media, monkeypatch):
    # Speech exactly where the words are, with ordinary pauses, a breath of 0.8 s and two
    # pieces of 0.6 s that are too short alone but closer together than 0.5 s.
    speech = [(0.0, 3.9), (8.8, 13.7), (18.4, 23.2), (24.0, 24.8)]
    fake = Recogniser(monkeypatch, seconds=28.3, speech=speech, first=ENGLISH)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))

    assert fake.detected == [] and fake.second_calls == [], "no second pass when nothing is missed"
    assert result.missed == []
    assert tr.missed_parts([(5.0, 5.6), (6.0, 6.6)], []) == [(5.0, 6.6)]
    assert tr.missed_parts([(5.0, 5.6), (6.2, 6.8)], []) == []


def rounded(parts):
    return [(round(a, 2), round(b, 2)) for a, b in parts]


def test_missed_parts_allow_for_word_times_a_little_off():
    spans = [(1.0, 2.0), (2.1, 3.0)]
    assert tr.missed_parts([(0.7, 3.3)], spans) == [], "0.3 s around words counts as covered"
    assert tr.missed_parts([(0.0, 3.3)], spans) == [], "0.7 s before the first word is too short"
    assert rounded(tr.missed_parts([(0.0, 6.0)], spans)) == [(3.3, 6.0)]
    assert rounded(tr.missed_parts([(0.0, 6.0)], [(4.0, 4.5)])) == [(0.0, 3.7), (4.8, 6.0)]
    assert rounded(tr.missed_parts([(5.0, 9.0), (0.0, 2.0)], [(4.0, 4.5), (7.0, 7.5)])) == [
        (0.0, 2.0), (5.0, 6.7), (7.8, 9.0)
    ], "speech in any order, a word inside a part"


def test_a_stretched_word_does_not_hide_left_out_speech():
    """Regression: in a self-made clip Whisper skipped a French sentence between two English ones,
    and word alignment stretched "bought" over it (4.74-8.50 s), so the time looked covered."""
    rest = words(8.5, "fresh", "bread", "at", "the", "bakery", "on", "the", "corner.", step=0.325)
    skipped = segment(*words(4.32, "I", step=0.42), SimpleNamespace(start=4.74, end=8.5, word=" bought"), *rest)
    spans = tr._spans([skipped])
    assert rounded(spans[:3]) == [(4.32, 4.74), (4.74, 5.49), (7.75, 8.5)]
    # French at 4.52-7.74 s, the English sentence at 8.14-11.12 s.
    assert rounded(tr.missed_parts([(4.52, 7.74), (8.14, 11.12)], spans)) == [(5.79, 7.45)]
    # Counted whole, the stretched word hid it.
    assert tr.missed_parts([(4.52, 7.74), (8.14, 11.12)], [(4.32, 4.74), (4.74, 8.5), (8.5, 11.1)]) == []
    # Without words, the segment's own times are all there is.
    assert tr._spans([segment(start=4.32, end=10.68, text="whole")]) == [(4.32, 10.68)]


def test_a_line_that_only_repeats_the_first_pass_is_dropped(tmp_path, media, monkeypatch):
    """Regression: in a self-made 21 min clip the words of a 3.6 s sentence were all placed in its first
    second, so its end looked like speech without text and the second pass wrote it out again."""
    bunched = segment(*words(222.27, "Please", "send", "me", "the", "report", "before", "the", "meeting",
                             "on", "Friday.", step=0.1))
    later = segment(*words(227.19, "We", "walked", "along", "the", "river", step=0.7))

    def second(audio):
        # One packed window: the end of the bunched sentence (223.57-226.2 s) at 0 s, then new speech
        # (231.4-233.3 s) at 3.13 s.
        return [segment(*words(0.1, "the", "meeting", "on", "Friday")), segment(*words(3.3, "Bonjour", "à", "tous"))]

    fake = Recogniser(monkeypatch, seconds=240.0, speech=[(222.2, 226.2), (231.4, 233.3)], first=[bunched, later],
                      heard=("en", 0.9), second=second)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))

    assert fake.second_calls == [(5.03, "en")]
    assert [(s.start, s.text, s.language) for s in result.segments if s.language] == [(231.57, "Bonjour à tous", "en")]
    assert result.missed == [], "the repeated part was transcribed after all"


def test_repeats_counts_runs_of_words_near_the_line():
    first = [segment(start=10.0, end=14.0, text="We walked along the river until the sun went down.")]
    assert tr._repeats(" until the sun went down", 14.5, 16.0, first)
    assert tr._repeats(" the river", 14.5, 16.0, first) and tr._repeats(" river", 14.5, 16.0, first)
    assert not tr._repeats(" Wir sind am Fluss entlang gelaufen", 14.5, 16.0, first)
    assert not tr._repeats(" until the sun went down", 30.0, 32.0, first), "too far away to be the same speech"
    assert not tr._repeats(" ♪", 14.5, 16.0, first) and not tr._repeats("", 14.5, 16.0, first)
    # Across two first-pass segments.
    split = [segment(start=10.0, end=12.0, text=" We walked along"), segment(start=12.0, end=14.0, text=" the river.")]
    assert tr._repeats(" walked along the river", 14.5, 16.0, split)


def test_a_new_sentence_in_the_same_language_is_not_taken_for_a_repeat():
    """Regression (review of #63): single words were compared, so a new sentence that shares its common
    words with the one next to it was dropped and its part counted as covered."""
    first = [segment(start=10.0, end=14.0, text=" Ich habe dir das Buch gegeben, und du hast es nicht gelesen.")]
    assert not tr._repeats(" Und du hast es mir nie zurückgegeben.", 14.5, 16.0, first)
    assert not tr._repeats(" Ich habe es nicht gewusst, und du?", 14.5, 16.0, first)
    first = [segment(start=10.0, end=14.0, text=" I told you that it was not the right day for a walk.")]
    assert not tr._repeats(" It was the day you did not tell me.", 14.5, 16.0, first)
    assert not tr._repeats(" it was so cool, really", 14.5, 16.0, first), "two common words are not enough"


def test_repeats_needs_runs_of_three_words_in_most_of_the_line():
    first = [segment(start=10.0, end=14.0, text=" Please bring the blue folder to the office on Monday.")]
    # One word changed: 5 of 8 runs of three words are known, more than REPEAT_SHARE.
    assert tr._repeats(" please bring the blue binder to the office on monday", 14.5, 16.0, first)
    # Exactly REPEAT_SHARE: 3 of 5 runs known.
    assert tr._repeats(" Please bring the blue folder by the", 14.5, 16.0, first)
    # Pairs of words are not enough: 4 of 5 pairs are known, 1 of 4 runs of three.
    assert not tr._repeats(" the office to the blue folder", 14.5, 16.0, first)


def test_repeats_looks_at_first_pass_text_on_both_sides():
    long_before = [segment(start=0.0, end=14.0, text=" We walked along the river until the sun went down.")]
    assert tr._repeats(" until the sun went down", 14.5, 16.0, long_before), "a long segment that ends nearby"
    after = [segment(start=17.0, end=20.0, text=" We walked along the river until the sun went down.")]
    assert tr._repeats(" until the sun went down", 14.5, 16.0, after), "word times bunch up, text can come later"


def test_a_loop_of_three_words_counts_whatever_the_case_and_punctuation(tmp_path, media, monkeypatch):
    def second(audio):  # the parts start at 0, 4.8 and 9.4 s of the packed audio
        return [segment(*words(0.2, "I", "see", "you.")), segment(*words(5.0, "i", "see", "you!")),
                segment(*words(9.6, "Yes"))]

    Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, heard=("en", 0.9), second=second)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))
    assert [s.text for s in result.segments if s.language] == ["Yes"]
    assert result.missed == [tr.Missed(4.2, 8.5), tr.Missed(14.0, 18.1)], "what Whisper heard there means little"


def test_a_long_first_pass_leaves_the_search_its_time(tmp_path, media, monkeypatch):
    """The search had to start within 90 s of the call, so after a long first pass (100.6 s for a clip of
    9:50 min), or the first download of the model, it did not run: 3 places unchecked, nothing cached."""
    now = [0.0]
    monkeypatch.setattr(tr, "_clock", lambda: now[0])
    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH,
                      second=lambda audio: [segment(*words(0.5, "hoi"))])
    audio, first_pass = tr.load_audio(media), tr._run

    def slow_load(*_):
        now[0] += 91.0
        return audio

    def slow_first_pass(*args):
        result = first_pass(*args)
        now[0] += 100.6
        return result

    monkeypatch.setattr(tr, "load_audio", slow_load)
    monkeypatch.setattr(tr, "_run", slow_first_pass)
    settings = Settings(cache_dir=tmp_path / "cache")
    result = tr.transcribe(media, settings)
    assert fake.detected == [4.3, 4.1, 4.5] and fake.second_calls == [(13.9, "de")]
    assert result.unchecked == 0 and tr.cache_path(settings, media, None).is_file()


def test_whisper_gives_word_times_where_the_check_needs_them(tmp_path, monkeypatch):
    seen = {}

    class Model:
        def transcribe(self, audio, **kwargs):
            seen.update(kwargs)
            return iter([]), SimpleNamespace(language="en", language_probability=1.0)

    monkeypatch.setattr(tr, "_model", lambda settings: Model())
    tr._run(Settings(cache_dir=tmp_path), np.full(600 * SR, 0.1, dtype=np.float32), None)
    assert seen["word_timestamps"] is True and seen["vad_filter"] is True
    tr._run(Settings(cache_dir=tmp_path), np.full(600 * SR + 1, 0.1, dtype=np.float32), None)
    assert seen["word_timestamps"] is False, "no check for long audio, so no word times either"
    seen.clear()
    tr._run_words(Settings(cache_dir=tmp_path), np.zeros(SR, dtype=np.float32), "de")
    assert seen["word_timestamps"] is True and seen["language"] == "de"
    assert seen["vad_filter"] is False, "the packed parts are all speech"


def test_in_audio_longer_than_ten_minutes_missed_speech_is_only_named(tmp_path, media, monkeypatch):
    """Word times cost 10 % on a 20 min clip (198 s against 218 s, small model, 4 CPU cores), and its
    first pass alone already took longer than the second pass may start."""
    fake = Recogniser(monkeypatch, seconds=600.01, speech=[(0.1, 28.0)], first=ENGLISH)
    monkeypatch.setattr(tr, "_speech", lambda samples: [(0.0, len(samples) / SR)])
    monkeypatch.setattr(tr, "load_audio", lambda *_: np.full(round(600.01 * SR), 0.1, dtype=np.float32))
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))
    assert fake.second_calls == [] and result.missed == [tr.Missed(23.2, 300.5), tr.Missed(323.7, 600.01)]
    assert len(result.segments) == 6, "heard in two pieces"

    fake = Recogniser(monkeypatch, seconds=600.0, speech=[(0.1, 28.0)], first=ENGLISH)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "other"))
    assert fake.second_calls == [(13.9, "de")]


def test_each_part_is_heard_on_its_own(tmp_path, media, monkeypatch):
    """Regression (review of #63): the missed parts of a window were given one language. Six French
    sentences in 4 min of English sounded French at 35 % packed and came back as invented English lines;
    ten French and one English sentence in 8 min sounded French at 51 % and came back as nonsense. One by
    one, most French parts sounded French."""

    def heard(audio):
        return {4.3: ("fr", 0.7), 4.1: ("en", 0.6), 4.5: ("fr", 0.4)}[round(len(audio) / SR, 2)]

    def second(audio):
        return [segment(*words(0.2, "Bonjour"))] if len(audio) == round(4.3 * SR) else []

    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, heard=heard, second=second)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))

    assert fake.detected == [4.3, 4.1, 4.5]
    # French alone, English alone; the part that is not surely French is not transcribed at all.
    assert fake.second_calls == [(4.3, "fr"), (4.1, "en")]
    assert [(s.text, s.language) for s in result.segments if s.language] == [("Bonjour", "fr")]
    assert result.missed == [tr.Missed(14.0, 18.1), tr.Missed(23.5, 28.0)]


def test_in_the_clip_language_an_unsure_line_is_no_text(tmp_path, media, monkeypatch):
    """Review of #63, round 3: French parts that sounded English on their own came back as invented
    English lines, all of them unsure."""

    def second(audio):  # the parts start at 0, 4.8 and 9.4 s of the packed audio
        return [segment(*words(0.2, "I", "make", "a", "living"), logprob=-0.6), segment(*words(5.0, "Fine"))]

    Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, heard=("en", 0.9), second=second)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))
    assert [s.text for s in result.segments if s.language] == ["Fine"]
    assert result.missed == [tr.Missed(4.2, 8.5), tr.Missed(23.5, 28.0)]

    # In another language an unsure line stays, marked: a reel's Swiss German came back like this.
    Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, heard=("de", 0.9), second=second)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "other"))
    assert [(s.text, s.unsure) for s in result.segments if s.language] == [("I make a living", True), ("Fine", False)]


def test_text_whisper_would_have_retried_is_no_text(tmp_path, media, monkeypatch):
    """Review of #63, round 2: with Whisper's retries at higher temperatures one window took 58 s and
    came back as one word of fifty repeated letters. The second pass decodes once, and a line that
    repeats itself or a segment Whisper is very unsure of counts as no text."""

    def second(audio):
        return [segment(*words(0.2, "Amécal" + "é" * 60)), segment(*words(5.0, "Hallo", "zusammen"), logprob=-1.2),
                segment(*words(9.6, "Tschüss"))]

    Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, second=second)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))
    assert [s.text for s in result.segments if s.language] == ["Tschüss"]
    assert result.missed == [tr.Missed(4.2, 8.5, "de"), tr.Missed(14.0, 18.1, "de")]


def test_the_same_sentence_in_several_parts_is_not_a_looped_decode(tmp_path, media, monkeypatch):
    """Review of #63, round 3: Whisper's compression ratio covers the whole decode, where parts of one
    language sit side by side; a clip that said the same French sentences in several places lost seven
    correct lines to it (2.45). Each line is judged on its own."""
    sentence = ("Le", "temps", "est", "doux", "aujourd'hui.")

    def second(audio):
        decoded = [segment(*words(0.2, *sentence)), segment(*words(5.0, *sentence)), segment(*words(9.6, *sentence))]
        for item in decoded:
            item.compression_ratio = 2.45
        return decoded

    Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, heard=("fr", 0.8), second=second)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))
    assert [s.text for s in result.segments if s.language] == ["Le temps est doux aujourd'hui."] * 3
    assert result.missed == []


def test_no_text_uses_the_limits_whisper_retries_at(monkeypatch):
    """faster-whisper 1.2.1 retries a decode whose compression ratio is above 2.4 or whose average log
    probability is below -1 (`compression_ratio > threshold`, `avg_logprob < threshold`); the second
    pass doesn't retry and takes such text as no text, with the same limits and the same comparisons."""
    # A long sentence compresses a little (1.14), a short one not at all (0.79): both are text.
    assert not tr._repetitive("Nous avons marché le long de la rivière jusqu'au petit pont de pierre, "
                              "puis nous sommes rentrés à la maison avant la pluie.")
    assert not tr._repetitive("Le temps est doux aujourd'hui.")
    assert tr._repetitive(" ".join(["ja"] * 12)), "2.69"
    assert tr._repetitive("Amécal" + "é" * 60), "6.68"
    line = " ".join(["ja"] * 12)
    data = line.encode()
    monkeypatch.setattr(tr, "FAILED_COMPRESSION", len(data) / len(zlib.compress(data)))
    assert not tr._repetitive(line), "only a ratio above the limit counts"

    assert not tr._failed(SimpleNamespace(avg_logprob=-1.0)), "only a log probability below the limit counts"
    assert tr._failed(SimpleNamespace(avg_logprob=-1.01))
    assert not tr._failed(SimpleNamespace()), "a segment without a log probability is text"


def test_a_language_whisper_hears_at_fifty_percent_counts_as_sure(tmp_path, media, monkeypatch):
    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, heard=("de", 0.5))
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))
    assert fake.second_calls == [(13.9, "de")]
    assert result.missed == [tr.Missed(start, end, "de") for start, end in PARTS]

    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, heard=("de", 0.49))
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "other"))
    assert fake.second_calls == []
    assert result.missed == [tr.Missed(start, end, None) for start, end in PARTS]


def test_the_voice_check_splits_speech_at_short_pauses(monkeypatch):
    """Whisper's own voice filter needs 2 s of silence to end a stretch of speech (faster-whisper 1.2.1,
    VadOptions), so a sentence between two others would merge with them; the check ends one at 300 ms."""
    from faster_whisper import vad

    seen = []

    def timestamps(audio, options):
        seen.append(options)
        return [{"start": 1600, "end": 32000}]

    monkeypatch.setattr(vad, "get_speech_timestamps", timestamps)
    assert tr._speech(np.zeros(SR * 3, dtype=np.float32)) == [(0.1, 2.0)]
    assert (seen[0].min_silence_duration_ms, seen[0].speech_pad_ms, seen[0].min_speech_duration_ms) == (300, 100, 250)
    assert vad.VadOptions().min_silence_duration_ms == 2000, "the default this check departs from"


def test_the_second_pass_decodes_once(tmp_path, monkeypatch):
    seen = {}

    class Model:
        def transcribe(self, audio, **kwargs):
            seen.update(kwargs)
            return iter([]), SimpleNamespace(language="de", language_probability=1.0)

    monkeypatch.setattr(tr, "_model", lambda settings: Model())
    tr._run_words(Settings(cache_dir=tmp_path), np.zeros(SR, dtype=np.float32), "de")
    assert seen["temperature"] == 0.0
    seen.clear()
    tr._run(Settings(cache_dir=tmp_path), np.full(SR, 0.1, dtype=np.float32), None)
    assert "temperature" not in seen, "the first pass keeps Whisper's retries"


def test_the_same_invented_line_in_several_parts_is_no_text(tmp_path, media, monkeypatch):
    """Regression (review of #63): heard as the clip's language, four parts of French speech all got one
    invented English line."""

    def second(audio):  # the parts start at 0, 4.8 and 9.4 s of the packed audio
        return [segment(*words(0.2, "I", "see", "the", "way")), segment(*words(5.0, "I", "see", "the", "way")),
                segment(*words(9.6, "Yes"))]

    Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, heard=("en", 0.9), second=second)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))
    assert [s.text for s in result.segments if s.language] == ["Yes"]
    assert result.missed == [tr.Missed(4.2, 8.5), tr.Missed(14.0, 18.1)], "what Whisper heard there means little"

    def twice_short(audio):
        return [segment(*words(0.2, "Yes", "yes")), segment(*words(5.0, "Yes", "yes"))]

    Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, heard=("en", 0.9), second=twice_short)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "short"))
    assert [s.text for s in result.segments if s.language] == ["Yes yes", "Yes yes"], "two words are no loop"

    # In another language than the clip's, a sentence may come twice.
    Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, second=second)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "other"))
    assert [s.text for s in result.segments if s.language] == ["I see the way", "I see the way", "Yes"]


def test_a_line_of_symbols_only_is_no_text(tmp_path, media, monkeypatch):
    """Review of #63: a line like "♪" counted as text, so its part was neither shown nor reported."""
    Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH,
               second=lambda audio: [segment(*words(0.2, "♪")), segment(*words(5.0, "..."))])
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))
    assert [s for s in result.segments if s.language] == []
    assert result.missed == [tr.Missed(start, end, "de") for start, end in PARTS]


def test_after_a_gpu_failure_the_second_pass_runs_on_the_cpu(tmp_path, media, monkeypatch):
    """Review of #63: the second pass must use the CPU settings the first pass fell back to, or it would
    load the GPU model again, fail and be skipped."""
    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH)
    info = SimpleNamespace(language="en", language_probability=0.86)

    def run(settings, samples, language):
        if settings.whisper_device == "auto":
            raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
        return list(ENGLISH), info

    devices = []
    monkeypatch.setattr(tr, "_run", run)
    monkeypatch.setattr(tr, "_gpu_unusable", False)
    monkeypatch.setattr(tr, "_run_words", lambda settings, audio, language: devices.append(settings.whisper_device) or [])
    monkeypatch.setattr(tr, "_detect_language", lambda settings, audio: devices.append(settings.whisper_device) or ("de", 0.9))
    tr.transcribe(media, Settings(cache_dir=tmp_path / "cache", whisper_device="auto"))
    assert devices == ["cpu"] * 4, "three language checks and one pass"
    assert fake.second_calls == []


def test_detect_language_reads_whisper(tmp_path, monkeypatch):
    class Model:
        def detect_language(self, audio):
            assert len(audio) == SR
            return "de", 0.8, [("de", 0.8), ("en", 0.1)]

    monkeypatch.setattr(tr, "_model", lambda settings: Model())
    assert tr._detect_language(Settings(cache_dir=tmp_path), np.zeros(SR, dtype=np.float32)) == ("de", 0.8)


def test_windows_stay_below_whisper_window_and_total_limit(monkeypatch):
    monkeypatch.setattr(tr, "RETRY_WINDOW_S", 10.0)
    monkeypatch.setattr(tr, "RETRY_LIMIT_S", 30.0)
    parts = [(0, 4), (5, 9), (10, 14), (20, 32), (40, 48), (50, 51.5)]
    windows, rest = tr._windows(parts)
    # 4 + 4 s fit one window, 4 more would make 12. A part longer than a window gets its own (Whisper
    # splits it itself). After 4 + 4 + 4 + 12 s, 6 s of the 30 s are left: the next part is cut there.
    assert windows == [[(0, 4), (5, 9)], [(10, 14)], [(20, 32)], [(40, 46)]]
    assert rest == [(46, 48), (50, 51.5)]


def test_windows_and_limit_keep_their_measured_sizes():
    """25 s a window stays below the 30 s Whisper hears at once; 120 s in total keep a call within
    Claude Desktop's 180 s."""
    windows, rest = tr._windows([(0, 13), (20, 33)])
    assert windows == [[(0, 13)], [(20, 33)]], "13 + 13 s are more than one window"
    windows, rest = tr._windows([(i * 20.0, i * 20.0 + 13) for i in range(10)])
    assert sum(b - a for window in windows for a, b in window) == 120 and rest == [(183.0, 193.0)]


def test_left_over_speech_is_neither_transcribed_nor_reported(tmp_path, media, monkeypatch):
    monkeypatch.setattr(tr, "RETRY_LIMIT_S", 5.0)
    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH,
                      second=lambda audio: [segment(*words(0.5, "hoi"))])
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))

    # 4.3 s of the first part, then 0.7 s are left, too short for the second one. Unchecked parts
    # may be text placed too early, so they are not reported.
    assert fake.second_calls == [(4.3, "de")]
    assert [(s.text, s.language) for s in result.segments if s.language] == [("hoi", "de")]
    assert result.missed == [] and result.unchecked == 2, "counted, so the report can say so"


def test_no_second_pass_window_starts_after_the_deadline(tmp_path, media, monkeypatch):
    """The search must end on a slow computer too, so later windows are skipped. Their parts were never
    checked and are not reported."""
    monkeypatch.setattr(tr, "RETRY_WINDOW_S", 5.0)  # one window per part
    clock = iter([0.0, 89.0, 89.0, 89.5, 95.0])  # the first pass is done; first window, its part and its pass at 89 s; second window at 95 s
    monkeypatch.setattr(tr, "_clock", lambda: next(clock))
    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH,
                      second=lambda audio: [segment(*words(0.5, "hoi"))])
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))

    assert fake.second_calls == [(4.3, "de")]
    assert [s.text for s in result.segments if s.language] == ["hoi"]
    assert result.missed == [] and result.unchecked == 2

    clock = iter([0.0, 90.5])  # the voice check alone took longer than 90 s
    monkeypatch.setattr(tr, "_clock", lambda: next(clock))
    fake.second_calls.clear()
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "other"))
    assert fake.second_calls == [] and result.missed == [] and result.unchecked == 3


def test_the_deadline_also_holds_between_languages_of_one_window(tmp_path, media, monkeypatch):
    """Review of #63, round 2: the deadline was only checked before a window, and one window can hold
    parts in several languages, each a Whisper pass of its own (measured: up to 57 s on 4 CPU cores)."""

    def heard(audio):
        return {13.9: ("en", 0.9), 4.3: ("fr", 0.8), 4.1: ("de", 0.8), 4.5: ("fr", 0.7)}[round(len(audio) / SR, 2)]

    clock = iter([0.0, 10.0, 10.0, 10.0, 10.0, 11.0, 95.0])  # first pass done; window and parts at 10 s; French at 11 s; German at 95 s
    monkeypatch.setattr(tr, "_clock", lambda: next(clock))
    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, heard=heard,
                      second=lambda audio: [segment(*words(0.2, "Bonjour"))])
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))

    assert fake.second_calls == [(4.3 + 0.5 + 4.5, "fr")]
    assert [(s.start, s.text, s.language) for s in result.segments if s.language] == [(4.4, "Bonjour", "fr")]
    assert result.missed == [tr.Missed(23.5, 28.0, "fr")]
    assert result.unchecked == 1, "only the German part was not checked"


def test_the_deadline_also_holds_while_languages_are_checked(tmp_path, media, monkeypatch, capsys):
    clock = iter([0.0, 10.0, 10.0, 95.0])  # first pass done; the window and its first part at 10 s; the second at 95 s
    monkeypatch.setattr(tr, "_clock", lambda: next(clock))
    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))
    assert fake.detected == [4.3] and fake.second_calls == []
    assert result.missed == [] and result.unchecked == 3
    assert "no time left for a second pass over 3 possibly missed parts" in capsys.readouterr().err, (
        "the log says why, not that the check broke"
    )


def test_a_check_that_starts_exactly_at_the_deadline_still_runs(tmp_path, media, monkeypatch):
    """"No language check or decode starts later than 90 s": one at 90.0 s is not later."""
    times = iter([0.0])
    monkeypatch.setattr(tr, "_clock", lambda: next(times, 90.0))
    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH,
                      second=lambda audio: [segment(*words(0.5, "hoi"))])
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))
    assert fake.detected == [4.3, 4.1, 4.5] and fake.second_calls == [(13.9, "de")]
    assert result.unchecked == 0


def test_a_failing_later_language_counts_only_its_own_parts_as_unchecked(tmp_path, media, monkeypatch):
    def heard(audio):
        return {13.9: ("en", 0.9), 4.3: ("fr", 0.8), 4.1: ("de", 0.8), 4.5: ("nn", 0.2)}[round(len(audio) / SR, 2)]

    def second(audio):
        if len(audio) == round(4.1 * SR):
            raise RuntimeError("out of memory")
        return [segment(*words(0.2, "Bonjour"))]

    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, heard=heard, second=second)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))

    assert fake.second_calls == [(4.3, "fr"), (4.1, "de")]
    assert [s.text for s in result.segments if s.language] == ["Bonjour"]
    assert result.missed == [tr.Missed(23.5, 28.0, None)], "checked: Whisper can't tell its language"
    assert result.unchecked == 1


def test_long_parts_become_lines_like_whisper_segments(monkeypatch):
    window, offsets = [(100.0, 130.0)], [0.0]
    lines = tr._lines(window, offsets, [segment(*words(0.0, *"abcdefghij", step=3.0))])
    assert [(line[1], line[2], line[3].strip()) for line in lines] == [
        (100.0, 112.0, "a b c d"), (112.0, 124.0, "e f g h"), (124.0, 130.0, "i j"),
    ]
    # Unsure in one Whisper segment makes the whole joined line unsure.
    lines = tr._lines(window, offsets, [segment(*words(0.0, "a")), segment(*words(1.0, "b"), logprob=-0.9)])
    assert [(line[3].strip(), line[4]) for line in lines] == [("a b", True)]
    lines = tr._lines(window, offsets, [segment(*words(0.0, "a"), logprob=-0.9), segment(*words(1.0, "b"))])
    assert [(line[3].strip(), line[4]) for line in lines] == [("a b", True)]
    # Text past the end of the packed audio stays within its part.
    assert tr._place([(4.0, 5.0)], [0.0], 0.5, 9.0) == (0, 4.5, 5.0)
    # A word that starts in the silence before a part but is mostly in it belongs to that part.
    assert tr._place([(10.0, 14.0), (20.0, 24.0)], [0.0, 4.5], 4.3, 5.1)[0] == 1


def test_a_failing_second_pass_keeps_the_first_one(tmp_path, media, monkeypatch):
    Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH, heard=RuntimeError("no memory"))
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))
    assert [s.text for s in result.segments] == ["one two three four", "five six seven eight", "nine ten eleven twelve"]
    assert result.missed == [] and result.unchecked == 3, "not checked, so not listed, only counted"


def test_a_failing_speech_check_keeps_the_transcript(tmp_path, media, monkeypatch):
    fake = Recogniser(monkeypatch, seconds=28.3, speech=[], first=ENGLISH)

    def broken(audio):
        raise RuntimeError("Applying the VAD filter requires the onnxruntime package")

    monkeypatch.setattr(tr, "_speech", broken)
    result = tr.transcribe(media, Settings(cache_dir=tmp_path / "cache"))
    assert len(result.segments) == 3 and result.missed == [] and fake.second_calls == []


@pytest.mark.parametrize("first", [[], ENGLISH], ids=["no text yet", "first pass has text"])
def test_retry_after_failed_speech_check(tmp_path, media, monkeypatch, first):
    settings = Settings(cache_dir=tmp_path / "cache")
    Recogniser(monkeypatch, seconds=28.3, speech=[], first=first,
               second=lambda audio: [segment(*words(0.2, "Hallo"))])
    checks = []

    def speech(audio):
        checks.append(1)
        if len(checks) == 1:
            raise RuntimeError("temporary speech check failure")
        return [(5.0, 8.0)]

    monkeypatch.setattr(tr, "_speech", speech)
    partial = tr.transcribe(media, settings)
    assert len(partial.segments) == len(first)
    inside, after = _report(partial)
    assert "no speech detected" not in inside
    assert "check for missed speech failed" in after and "try again" in after
    assert not tr.cache_path(settings, media, None).exists()

    recovered = tr.transcribe(media, settings)
    assert [s.text for s in recovered.segments if s.language] == ["Hallo"]
    assert "check for missed speech failed" not in _report(recovered)[1]
    assert tr.transcribe(media, settings) == recovered
    assert len(checks) == 2  # only the completed result was cached


def test_second_pass_text_and_missed_parts_survive_the_cache(tmp_path, media, monkeypatch):
    Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH,
               second=lambda audio: [segment(*words(0.2, "Grüezi"), logprob=-0.6)])
    settings = Settings(cache_dir=tmp_path / "cache")
    first = tr.transcribe(media, settings)
    assert [(s.text, s.unsure, s.language) for s in first.segments if s.language] == [("Grüezi", True, "de")]
    assert first.missed == [tr.Missed(14.0, 18.1, "de"), tr.Missed(23.5, 28.0, "de")]

    def no_model(*_args):
        raise AssertionError("a cached transcript must not run Whisper again")

    monkeypatch.setattr(tr, "_run", no_model)
    monkeypatch.setattr(tr, "_run_words", no_model)
    assert tr.transcribe(media, settings) == first
    saved = json.loads(tr.cache_path(settings, media, None).read_text(encoding="utf-8"))
    assert saved["missed"][0] == {"start": 14.0, "end": 18.1, "language": "de"}

    unchecked = tr.Transcript("en", 0.9, "small", [], [], 4)
    path = tmp_path / "unchecked.json"
    path.write_text(json.dumps(dataclasses.asdict(unchecked)), encoding="utf-8")
    assert tr._load_cached(path) == unchecked


def test_transcripts_cached_before_the_check_are_made_anew(tmp_path, media, monkeypatch):
    """A transcript cached by an earlier version may hide missed speech, so its file is not used."""
    settings = Settings(cache_dir=tmp_path / "cache")
    stat = media.stat()
    old_key = hashlib.sha256(f"{media.resolve()}|{stat.st_size}|{stat.st_mtime_ns}|".encode("utf-8"))
    old_key.update(media.read_bytes()[: tr.CACHE_SAMPLE_BYTES])
    old = settings.cache_dir / "transcripts" / f"timeline3-{old_key.hexdigest()[:16]}-small-auto.json"
    old.parent.mkdir(parents=True)
    old.write_text(json.dumps({
        "language": "en", "language_probability": 0.86, "model": "small",
        "segments": [{"start": 0.0, "end": 3.9, "text": "only the English"}],
    }), encoding="utf-8")
    assert tr._load_cached(old) is not None, "the old file itself is readable"
    fake = Recogniser(monkeypatch, seconds=28.3, speech=[(0.1, 28.0)], first=ENGLISH)

    result = tr.transcribe(media, settings)
    assert fake.second_calls, "Whisper ran again instead of reading the old file"
    assert tr.cache_path(settings, media, None) != old
    assert result.missed


def _report(transcript):
    from reel_lens.frames import MediaInfo
    from reel_lens.report import render

    text = render(source="s", media=MediaInfo(30.0, True, True), frames=[], transcript=transcript)
    fence = next(line for line in text.splitlines() if line.startswith("===== video content"))
    inside, after = text.split(fence)[1], text.split(fence)[2]
    return inside, after


def test_report_marks_second_pass_lines_as_approximate():
    transcript = tr.Transcript("en", 0.86, "small", [
        tr.Segment(0.0, 3.9, "The weather today is mild."),
        tr.Segment(4.6, 7.6, "Please send me the report.", unsure=True),
        tr.Segment(8.4, 12.0, "Wir sind am Fluss entlang gelaufen.", unsure=True, language="de"),
        tr.Segment(14.1, 17.9, "Das Wetter ist heute mild.", language="de"),
    ])
    inside, after = _report(transcript)
    assert "\n0:08–0:12 (de?) Wir sind am Fluss entlang gelaufen." in inside
    assert "\n0:14–0:17 (de?) Das Wetter ist heute mild." in inside, "approximate whether or not Whisper was sure"
    assert "\n0:04–0:07 (unsure) Please send me the report." in inside
    assert after.count("(de?)") == 1 and "second pass" in after and "approximate and may be wrong" in after
    assert "no text for speech" not in after


def test_second_pass_lines_do_not_count_as_music():
    """Unsure dialect lines (typical: approximate standard German) are not a sign of music."""
    transcript = tr.Transcript("en", 0.86, "small", [
        tr.Segment(0.0, 3.0, "The weather today is mild."),
        tr.Segment(4.0, 14.0, "Ungefähres Hochdeutsch.", unsure=True, language="de"),
        tr.Segment(15.0, 25.0, "Noch mehr davon.", unsure=True, language="de"),
    ])
    _inside, after = _report(transcript)
    assert "music" not in after and "(unsure)" not in after


def test_report_says_where_speech_has_no_text():
    missed = [tr.Missed(4.2, 8.5, "de"), tr.Missed(14.0, 18.1), tr.Missed(23.5, 28.0, "de")]
    transcript = tr.Transcript("en", 0.86, "small", [tr.Segment(0.0, 3.9, "Hello there.")], missed)
    inside, after = _report(transcript)
    assert "no text for speech at 0:04–0:08 (de), 0:14–0:18, 0:23–0:28 (de):" in after
    assert "don't guess" in after
    assert "no text" not in inside, "our own note stays outside the block of untrusted video content"


def test_report_lists_a_bounded_number_of_missed_parts():
    from reel_lens.report import MISSED_LISTED

    missed = [tr.Missed(10.0 * i, 10.0 * i + 2) for i in range(MISSED_LISTED + 3)]
    _inside, after = _report(tr.Transcript("en", 0.9, "small", [tr.Segment(0.0, 1.0, "Hi.")], missed))
    assert after.count("–") == MISSED_LISTED and "3 more" in after


def test_report_without_any_text_does_not_claim_there_was_no_speech():
    _inside_none, after_none = _report(tr.Transcript("en", 0.5, "small", []))
    inside, after = _report(tr.Transcript("de", 0.5, "small", [], [tr.Missed(1.0, 9.0, "de")]))
    assert "(no text)" in inside and "no speech detected" not in inside
    assert "no text for speech at 0:01–0:09 (de)" in after
    assert "no speech detected" in _inside_none, "unchanged when nothing was heard at all"
    inside, _after = _report(tr.Transcript("de", 0.5, "small", [], [], 2))
    assert "(no text)" in inside


def test_report_says_when_places_were_not_checked():
    """Regression (review of #63): on a 9:50 min clip the first pass outlasted the deadline, 14 places
    with possibly missed speech were left unchecked and the report said nothing about them."""
    _inside, after = _report(tr.Transcript("en", 0.9, "small", [tr.Segment(0.0, 1.0, "Hi.")], [], 14))
    assert "Note: 14 places that may hold speech without text were not checked" in after
    _inside, after = _report(tr.Transcript("en", 0.9, "small", [tr.Segment(0.0, 1.0, "Hi.")], [], 1))
    assert "Note: 1 place that may hold speech without text was not checked" in after
    _inside, after = _report(tr.Transcript("en", 0.9, "small", [tr.Segment(0.0, 1.0, "Hi.")]))
    assert "not checked" not in after


def _tone(seconds, hz=440.0):
    t = np.arange(round(seconds * SR)) / SR
    return (0.2 * np.sin(2 * np.pi * hz * t)).astype(np.float32)


@pytest.mark.parametrize(
    "audio",
    [
        np.zeros(0, dtype=np.float32),
        np.zeros(5 * SR, dtype=np.float32),
        _tone(5),  # the test clips' sound
        np.random.default_rng(1).normal(0, 0.1, 5 * SR).astype(np.float32),
    ],
    ids=["empty", "silence", "tone", "noise"],
)
def test_real_voice_check_hears_no_speech_in_tone_noise_or_silence(audio):
    # Silero VAD ships with faster-whisper and runs offline. The other tests' clips carry a 440 Hz
    # tone: it must not start a second pass that would load a real model.
    assert tr._speech(audio) == []


def _say(tmp_path, name, text):
    wav = tmp_path / f"{name}.wav"
    subprocess.run(["espeak-ng", "-v", "en", "-s", "160", "-w", str(wav), text], check=True)
    import av

    with av.open(str(wav)) as src:
        resampler = av.AudioResampler(format="flt", layout="mono", rate=SR)
        return np.concatenate([r.to_ndarray().reshape(-1) for f in src.decode(audio=0) for r in resampler.resample(f)])


# The sentence the first pass drops, spoken at 160 words a minute like the first one (_say). In the clip's
# own language the second pass drops lines Whisper is unsure of (avg_logprob below UNSURE_LOGPROB), so
# this one must sit well above that line for the tiny model on every CPU. Measured on 72 GitHub runners
# in December 2026: "Please call me tomorrow morning." at 140 words a minute came back at -0.348 where
# the VM exposes AVX-512 and at -0.402 where it does not (AMD EPYC 7763 and some EPYC 9V74 runners,
# where oneDNN runs other int8 kernels), so the test failed on every such runner; across kernels and
# thread counts it ranged from -0.348 to -0.405. This sentence came back word for word at -0.26 to -0.29 with
# oneDNN or MKL, AVX-512, AVX2, SSE4.1 or generic kernels and 1 to 8 threads, and Whisper heard
# English in it at 86 % or more (RETRY_LANGUAGE_SURE is 50 %).
DROPPED = "Please call me tomorrow morning, because I would like to talk about the new project."


@pytest.mark.integration
@pytest.mark.skipif(os.environ.get("REEL_LENS_INTEGRATION") != "1", reason="set REEL_LENS_INTEGRATION=1")
@pytest.mark.skipif(shutil.which("espeak-ng") is None, reason="espeak-ng is not installed")
def test_real_model_finds_and_fills_a_left_out_sentence(tmp_path, monkeypatch):
    """Two spoken sentences with a pause. Left alone, nothing is missed. When the first pass drops the
    second sentence (as Whisper does with a language it did not expect), the real voice check finds it
    and the real second pass puts its words back at the right time."""
    import wave

    from conftest import make_video
    from reel_lens.models import FetchPolicy, ensure_model

    first = _say(tmp_path, "first", "This is a test of the reel lens server.")
    second = _say(tmp_path, "second", DROPPED)
    pause = np.zeros(round(2.5 * SR), dtype=np.float32)
    audio = np.concatenate([pause[: SR // 2], first, pause, second, pause[: SR // 2]])
    second_at = (SR // 2 + len(first) + len(pause)) / SR
    wav = tmp_path / "speech.wav"
    with wave.open(str(wav), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SR)
        out.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    clip = make_video(tmp_path / "speech.mp4", seconds=len(audio) / SR, speech_wav=wav)

    # As in test_integration.py: CI keeps the model in REEL_LENS_TEST_CACHE (actions/cache in the whisper
    # jobs), so Hugging Face is asked only when that cache is empty; elsewhere every run starts empty.
    cache = Path(os.environ.get("REEL_LENS_TEST_CACHE") or tmp_path / "cache")
    settings = Settings(cache_dir=cache, whisper_model="tiny", whisper_device="cpu")
    # CI runners may be rate-limited by Hugging Face, so wait it out here.
    ensure_model(settings.whisper_model, settings.cache_dir / "models", FetchPolicy(max_wait_s=600))

    plain = tr.transcribe(clip, settings, "en")
    assert plain.segments and all(s.language is None for s in plain.segments), plain
    assert plain.missed == [], plain

    real_run = tr._run

    def drops_the_second_sentence(run_settings, samples, language):
        segments, info = real_run(run_settings, samples, language)
        kept = []
        for s in segments:
            spoken = [w for w in s.words if w.start < second_at - 0.5]
            if spoken:
                kept.append(SimpleNamespace(
                    start=spoken[0].start, end=spoken[-1].end, text="".join(w.word for w in spoken),
                    avg_logprob=s.avg_logprob, words=spoken,
                ))
        return kept, info

    # What the second pass heard, for the failure message: the language and its probability, then each
    # segment's avg_logprob (lines below UNSURE_LOGPROB are dropped in the clip's own language).
    heard = []
    real_detect, real_words = tr._detect_language, tr._run_words

    def notes_the_language(run_settings, samples):
        language, probability = real_detect(run_settings, samples)
        heard.append((language, round(probability, 3)))
        return language, probability

    def notes_the_lines(run_settings, samples, language):
        segments = real_words(run_settings, samples, language)
        heard.extend((round(s.avg_logprob, 3), s.text) for s in segments)
        return segments

    monkeypatch.setattr(tr, "_run", drops_the_second_sentence)
    monkeypatch.setattr(tr, "_detect_language", notes_the_language)
    monkeypatch.setattr(tr, "_run_words", notes_the_lines)
    tr.cache_path(settings, clip, "en").unlink()
    fixed = tr.transcribe(clip, settings, "en")
    again = [s for s in fixed.segments if s.language]
    text = " ".join(s.text for s in again).lower()
    assert again and any(word in text for word in ("call", "tomorrow", "morning")), (fixed, heard)
    assert all(second_at - 0.6 <= s.start and s.end <= len(audio) / SR + 0.01 for s in again), (fixed, heard)
    assert fixed.missed == [], (fixed, heard)
