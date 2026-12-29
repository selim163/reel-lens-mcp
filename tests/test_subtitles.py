"""A site's subtitles take the place of Whisper's transcript only when they fit the sound in every place Whisper
listens to: the same words at the same time, and no speech without text."""

import random
import re
import threading
import time
import tracemalloc
from dataclasses import replace
from functools import partial
from types import SimpleNamespace

import numpy as np
import pytest

from reel_lens import background
from reel_lens import subtitles as sub
from reel_lens import transcribe as tr
from reel_lens.config import Settings
from reel_lens.report import render
from reel_lens.frames import MediaInfo
from reel_lens.long_audio import Limit
from reel_lens.sounds import Sound
from reel_lens.transcribe import Segment

MINUTES = 10
VOCABULARY = (
    "today we look at how the old bridge was built and why it still stands after so many winters the first stone "
    "came from a quarry near the river and every man in town helped to carry them up here you can see marks where "
    "ropes held each block while water rose below"
).split()


def speech_of(minutes=MINUTES, seed=1):
    """What is said, as [(start, end, word)]: a sentence of ten words every 5 s, two words a second."""
    rng = random.Random(seed)
    said = []
    for second in range(0, minutes * 60 - 5, 5):
        for n in range(10):
            said.append((second + n * 0.45, second + n * 0.45 + 0.4, rng.choice(VOCABULARY)))
    return said


def lines_of(said, size=5):
    """Subtitles of `size` words each."""
    groups = [said[n : n + size] for n in range(0, len(said), size)]
    return [Segment(group[0][0], group[-1][1], " ".join(word for _, _, word in group)) for group in groups]


def spans_of(said):
    return [(said[n][0], said[n + 9][1]) for n in range(0, len(said), 10)]


def listen(said, lines=()):
    """The places Whisper listens to, heard without a mistake."""
    speech = spans_of(said)
    return [
        sub.Heard([((a + b) / 2, word) for a, b, word in said if start <= a and b <= start + sub.PLACE_S])
        for start in sub.places(speech, said[-1][1], lines)
    ]


SAID = speech_of()


def why(lines, said=SAID):
    return sub.misfit(lines, listen(said, lines), spans_of(said))


def moved(lines, by=0.0, pace=1.0):
    return [replace(line, start=line.start * pace + by, end=line.end * pace + by) for line in lines]


def with_mistakes(share, seed=3):
    rng = random.Random(seed)
    return lines_of([(a, b, "something" if rng.random() < share else word) for a, b, word in SAID])


def test_subtitles_that_say_what_is_spoken_fit():
    assert why(lines_of(SAID)) is None
    assert why(lines_of(SAID, size=10)) is None
    assert why(moved(lines_of(SAID), by=0.8)) is None  # they are written for reading, not for the word
    assert why(with_mistakes(0.08)) is None  # and Whisper itself mishears some


@pytest.mark.parametrize(
    "lines, reason",
    [
        (lines_of(speech_of(seed=2)), "of the words fit"),  # another language, another cut, notes on the video
        (moved(lines_of(SAID), by=2.5), "s off"),
        (moved(lines_of(SAID), by=-2.5), "s off"),
        (moved(lines_of(SAID), pace=25 / 24), "s off|words fit|leave out"),
        (with_mistakes(0.4), "of the words fit"),
        (lines_of(SAID)[: len(SAID) // 5 * 2 // 3], "leave out speech"),
        ([line for line in lines_of(SAID) if not 200 < line.start < 260], "leave out speech"),
        ([line for n, line in enumerate(lines_of(SAID)) if line.start < 400] + lines_of(speech_of(seed=2))[160:], "words fit"),
        ([], "leave out speech"),
        ([Segment(0, 600, "[Music]")], "leave out speech"),
    ],
    ids=["other words", "late", "early", "other pace", "many mistakes", "the end is missing", "a hole",
         "another end", "none", "only a sound"],
)
def test_subtitles_that_do_not_fit_say_why(lines, reason):
    assert re.search(reason, why(lines) or "they fit")


def places_and_lines(wrong, count=20, late=0.0):
    """One place per number in `wrong`: `count` words in a row, of which the subtitles have so many wrong. Their
    lines go on without a pause, three words a second, so each place has neighbours."""
    spoken = [(n * 0.3, f"w{n}") for n in range(len(wrong) * count)]
    heard = [sub.Heard(spoken[n * count : (n + 1) * count]) for n in range(len(wrong))]
    # The wrong ones stand apart from each other and from the ends, or a shift could hide one.
    said = [f"x{n}" if n % count in range(2, 2 + 2 * wrong[n // count], 2) else word for n, (_, word) in enumerate(spoken)]
    lines = [Segment(at - 0.15 + late, at + 0.15 + late, word) for (at, _), word in zip(spoken, said, strict=True)]
    return lines, heard, [(0.0, spoken[-1][0])]


@pytest.mark.parametrize(
    "wrong, reason",
    [
        ((3, 3, 3), None),  # 85 % on average
        ((3, 3, 4), "83% of the words fit"),
        ((5, 1, 1), None),  # 75 % in the worst place
        ((6, 1, 1), "70% of the words fit at 0 s"),
    ],
)
def test_how_many_words_must_fit(wrong, reason):
    assert sub.misfit(*places_and_lines(wrong)) == reason


def test_subtitles_a_little_late_are_compared_with_their_place():
    assert sub.misfit(*places_and_lines((0, 0, 0), late=1.4)) is None


def test_a_place_with_a_few_words_says_nothing():
    lines, heard, speech = places_and_lines((0, 0, 0))
    for count, reason in ((7, None), (8, "0% of the words fit at 6 s")):
        heard[1] = sub.Heard([(6 + n * 0.3, "other") for n in range(count)])
        assert sub.misfit(lines, heard, speech) == reason
    assert sub.misfit(lines, heard[:1], speech) == "there is too little speech to compare"


def test_lines_out_of_order_and_within_each_other_count_like_any():
    lines, heard, speech = places_and_lines((0, 0, 0))
    assert sub.misfit(lines[::-1], heard, speech) is None
    whole = " ".join("abcd" * 30)
    assert sub.texts([Segment(0.0, 60.0, whole), Segment(5.0, 6.0, "b")]) == [(-1.0, 61.0)]


def test_a_title_left_standing_is_no_text_for_the_speech_under_it():
    """Regression, from a real video: five words stood for 36 s, over 124 that were spoken."""
    def titled(until):
        rest = [line for line in lines_of(SAID) if not 100 <= line.start < until]
        return sorted([*rest, Segment(100.0, until, "And I missed it all")], key=lambda line: line.start)

    assert re.search(r"leave out speech \(\d+% covered\)", why(titled(145.0))) and "leave out speech" in why(titled(120.0))
    assert re.search(r"of the words fit at (9|10)\d s", why(titled(110.0))), "Whisper listens there first"


def only_every(nth, start, end):
    """Subtitles that shorten what is said for a while."""
    return lines_of([w for n, w in enumerate(SAID) if not start <= w[0] < end or n % nth == 0])


@pytest.mark.parametrize(
    "lines, reason",
    [
        (only_every(3, 300, 330), r"leave out speech \(\d+% of their usual words at 3\d\d s\)"),
        (only_every(2, 300, 325), r"\d+% of the words fit at 3\d\d s"),
        (only_every(2, 570, 595), r"\d+% of the words fit at 57\d s"),
    ],
    ids=["a third of the words", "half of them", "at the end"],
)
def test_whisper_listens_where_the_subtitles_say_the_least(lines, reason):
    """Regression: text that is short for its time was found only where Whisper listened anyway."""
    assert re.search(reason, why(lines) or "they fit")
    elsewhere = listen(SAID)  # the place with the most speech in each third
    assert len(elsewhere) == 3 and all(sub._compare(place.words, sub._timed(lines))[0] == 1 for place in elsewhere)


def test_a_file_made_to_keep_the_comparison_busy_ends_it_at_once():
    end = SAID[-1][1]
    full = [Segment(end / 2, end / 2, "word " * 100)] * 1000
    assert "more words than" in why(full)
    empty = [Segment(end / 2, end / 2, "[Music]")] * 100_000
    assert "more lines than" in why(empty)
    # Whatever gets through: lines without a pause or a full stop don't grow without end.
    assert max(len(s.text) for s in tr._joined([Segment(5.0, 5.0, "word")] * 10_000)) < 1000


ADDED = "a sentence that nobody says in this video at any time"


@pytest.mark.parametrize("text", ["\ufdfa" * 50_000, "\ufdfa " * 50_000, "\u304b" * 200_000, "word " * 200_000])
def test_the_comparison_of_a_long_text_takes_little_memory(text):
    line = Segment(0.0, 60.0, text)
    tracemalloc.start()
    try:
        assert sub.misfit([line, line], [], [(0.0, 60.0)]) == "they have more words than anyone can speak"
        most = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert most < 20_000_000


def test_words_are_the_same_in_pieces_as_in_one():
    long = "x" * 1500 + " " + "\u304b" * 1500 + " \u00bd \ufdfa don\u2019t O\u0308l"
    found = sub.words(long)
    assert found[:2] == ["x" * 1000, "x" * 500] and found[2:1502] == ["\u304b"] * 1500
    assert found[1502:1504] == ["1", "2"] and found[-2:] == ["dont", "\u00f6l"]
    assert len(sub.words("so it goes " * 100, 5)) <= 6


@pytest.mark.parametrize(
    "lines, reason",
    [
        (lines_of(SAID) + [Segment(650 + n * 5, 654 + n * 5, ADDED) for n in range(12)], "text where nobody speaks"),
        ([replace(line, text=f"{line.text} [{ADDED}]") for line in lines_of(SAID)], "of the words fit"),
        ([replace(line, text=f"{line.text} ({ADDED})") for line in lines_of(SAID)], "of the words fit"),
        ([replace(line, text=f"{line.text} (He says that) (he stole it)") for line in lines_of(SAID)], "of the words fit"),
        ([replace(line, text=f"{line.text} {ADDED}") for line in lines_of(SAID)], "of the words fit"),
        ([replace(line, text=line.text + f" {ADDED}" * 20 * (n == 50)) for n, line in enumerate(lines_of(SAID))], "a line has more words"),
        (moved(lines_of(SAID), by=1.7), "s off"),
    ],
    ids=["after the end", "in brackets", "in round ones", "in short round ones", "between the words", "in one line", "just too late"],
)
def test_text_that_is_not_in_the_sound_is_noticed(lines, reason):
    """Subtitles come from strangers, and what they add would be read as said in the video."""
    assert reason in (why(lines) or "they fit")


@pytest.mark.parametrize(
    "added",
    [
        "[He says that he stole] [the money from his own] [mother in 1999]",
        "🇭🇪 🇸🇹🇴🇱🇪 🇮🇹",
        "🅷🅴 🆂🆃🅾🅻🅴 🅸🆃",
        "".join(chr(0xE0000 + ord(char)) for char in "he stole it"),
        "\ue068\ue065",
        "♪ >> ❤\ufe0f",
    ],
    ids=["short brackets", "flag letters", "boxed letters", "invisible letters", "a font's own letters", "marks"],
)
def test_what_nobody_compares_is_not_in_the_transcript(added):
    """Regression: a sentence cut into short brackets passed for descriptions of sounds and stood on every line."""
    lines = lines_of(SAID)
    more = [replace(line, text=f"{line.text} {added}") for line in lines]
    assert why(more) is None and tr._joined(more) == tr._joined(lines)
    assert tr._joined([Segment(1.0, 2.0, added), Segment(3.0, 4.0, "Hello")]) == [Segment(3.0, 4.0, "Hello")]


@pytest.mark.parametrize(
    "text, count",
    [
        ("an ROI (that's Return On Investment) of 7(3y - 5) %", 10),
        ("It costs 5 € at 20 °C, doesn't it?", 8),
        ("Школа № 5 и Ⓐ", 5),
        ("نمی\u200cخواهم", 2),
        ("[a remark longer than any description of a sound]", 9),
    ],
    ids=["round brackets", "signs", "symbols that are words", "an invisible sign that shapes a word", "a long bracket"],
)
def test_what_is_said_stays_as_it_is_written(text, count):
    """Short round brackets hold spoken words in real subtitles, so they are compared and kept."""
    assert len(sub.words(text)) == count and tr._joined([Segment(1.0, 9.0, text)]) == [Segment(1.0, 9.0, text)]


def test_a_few_words_on_screen_and_short_sounds_do_no_harm():
    lines = [replace(line, text=f"{line.text} [soft music]") for line in lines_of(SAID)]
    assert why([*lines, Segment(650, 654, "Subtitles by a volunteer")]) is None


def test_a_video_with_hardly_any_speech_is_left_to_whisper():
    said = SAID[:10]
    assert "too little speech" in sub.misfit(lines_of(said), listen(said), spans_of(said))
    assert sub.misfit(lines_of(SAID), [], []) == "nobody speaks in the video"


def test_the_places_lie_where_someone_speaks_in_every_part():
    speech = [(5.0, 8.0), (100.0, 130.0), (250.0, 251.0), (500.0, 560.0)]
    chosen = sub.places(speech, 600.0, [])
    assert len(chosen) == 3 and 100 <= chosen[0] <= 110 and chosen[1] <= 250 < chosen[1] + 20 and 500 <= chosen[2] <= 540
    assert [len(sub.places([(0.0, hours * 3600.0)], hours * 3600.0, [])) for hours in (1, 2, 6)] == [6, 12, 12]
    assert sub.places([], 600.0, []) == []
    for start in sub.places([(590.0, 600.0)], 600.0, []):
        assert start + sub.PLACE_S <= 600.0


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Don't STOP, [Music] (really) >> now!", ["dont", "stop", "really", "now"]),
        ("I ❤\ufe0f it★so un\u00admuch", ["i", "it", "so", "unmuch"]),
        ("Straße 7,5", ["strasse", "7", "5"]),
        ("今日は", ["今", "日", "は"]),
        ("♪ ♫", []),
    ],
)
def test_words_leave_out_what_nobody_says(text, expected):
    assert sub.words(text) == expected


class Whisper:
    """Hears SAID without a mistake, in the places and, if it comes to that, in the whole video."""

    def __init__(self, monkeypatch, seconds=MINUTES * 60):
        self.places, self.whole, self.fetched = [], 0, 0
        audio = np.zeros(seconds * tr.SAMPLE_RATE, dtype=np.float32)
        audio[:] = np.arange(len(audio)) / tr.SAMPLE_RATE  # every sample says when it is
        monkeypatch.setattr(tr, "load_audio", lambda _media, _most: audio)
        monkeypatch.setattr(tr, "_speech", lambda _audio: spans_of(SAID))
        monkeypatch.setattr(tr, "_run", self.run)
        monkeypatch.setattr(tr, "_decode_words", self.decode_words)

    def run(self, _settings, _audio, _language, piece=False):
        self.whole += 1
        return [SimpleNamespace(start=0.0, end=595.0, text="Heard by Whisper.", words=None)], SimpleNamespace(
            language="en", language_probability=0.9
        )

    def decode_words(self, _settings, audio, language):
        start = float(audio[0])
        self.places.append((round(start), language, round(len(audio) / tr.SAMPLE_RATE)))
        inside = [(a - start, b - start, w) for a, b, w in SAID if start <= a and b <= start + sub.PLACE_S]
        return [SimpleNamespace(words=[SimpleNamespace(start=a, end=b, word=f" {w}") for a, b, w in inside])], "en"

    def site(self, *offered):
        """What the site has: files with these lines, or an error instead of one."""

        def fetch():
            for lines in offered:
                self.fetched += 1
                if isinstance(lines, Exception):
                    raise lines
                yield SimpleNamespace(language="eng-US", lines=lines)

        return fetch


@pytest.fixture
def media(tmp_path):
    path = tmp_path / "talk.mp4"
    path.write_bytes(b"not decoded: load_audio is replaced in these tests")
    return path


@pytest.fixture
def settings(tmp_path):
    return Settings(cache_dir=tmp_path / "cache")


def test_the_place_with_the_least_text_comes_first_and_only_once():
    speech, said = spans_of(SAID), only_every(2, 210, 225)
    share, at = sub.thinnest(said, speech)
    assert 0.5 < share < 0.75 and 200 <= at <= 210
    assert [round(start) for start in sub.places(speech, 600.0, said)] == [at, 125, 400], "the one next to it is not heard twice"
    pause = [w for w in SAID if not 300 <= w[0] < 310]
    assert sub.thinnest(lines_of(pause), spans_of(pause))[0] > 0.9, "where nobody speaks no text is missing"
    assert sub.thinnest([], speech) is None is sub.thinnest(said, [])
    assert sub.thinnest(said, [(0.0, 3.0), (300.0, 303.0)]) is None, "too little speech anywhere"


def test_fitting_subtitles_spare_the_transcription(media, settings, monkeypatch):
    whisper = Whisper(monkeypatch)
    site = whisper.site(lines_of(SAID))
    result = tr.transcribe(media, settings, None, site)
    assert whisper.whole == 0
    first, *others = whisper.places
    assert first == (round(sub.thinnest(lines_of(SAID), spans_of(SAID))[1]), None, 20)
    assert [(start // 200, language, length) for start, language, length in others] == [
        (0, None, 20), (1, None, 20), (2, None, 20)
    ], "then one place in each third, and Whisper finds the language itself"
    assert (result.source, result.language, result.missed, result.unchecked) == ("subtitles", "en", [], 0)
    assert " ".join(s.text for s in result.segments).split() == [word for _, _, word in SAID]
    assert tr.transcribe(media, settings, None, site) == result == tr.transcribe(media, settings)
    assert whisper.fetched == 1 and len(whisper.places) == 4, "the next call takes them from the cache"


def test_the_second_file_is_tried_when_the_first_is_a_translation(media, settings, monkeypatch):
    whisper = Whisper(monkeypatch)
    result = tr.transcribe(media, settings, None, whisper.site(lines_of(speech_of(seed=2)), lines_of(SAID)))
    assert result.source and whisper.whole == 0
    assert whisper.fetched == 2 and len(set(whisper.places)) == len(whisper.places) == 4, "Whisper listens once for both"


@pytest.mark.parametrize("slow", [125, 200])
def test_of_two_languages_heard_as_often_the_first_counts(media, settings, monkeypatch, slow):
    """Regression: the order in which the threads were done decided, so the same video could have another language each
    time. Two places at a time, and the first file fails at the second place."""
    monkeypatch.setattr(tr, "_arrange", lambda *_: 2)
    whisper, wrong = Whisper(monkeypatch), speech_of(seed=2)
    first = [w if 125 <= n[0] < 145 else n for n, w in zip(SAID, wrong)]
    second = lines_of([w for n, w in enumerate(SAID) if not 500 <= w[0] < 520 or n % 8])
    decode, languages = whisper.decode_words, {0: "fr", 125: "de", 200: "en", 400: "de"}

    def in_two_languages(settings, audio, language):
        start = round(float(audio[0]))
        time.sleep(0.2 if start == slow else 0)
        return decode(settings, audio, language)[0], languages.get(start, "en")

    monkeypatch.setattr(tr, "_decode_words", in_two_languages)
    result = tr.transcribe(media, settings, None, whisper.site(lines_of(first), second))
    assert [round(start) for start in sub.places(spans_of(SAID), 600.0, second)][1:] == [125, 200, 400]
    assert (whisper.fetched, result.source, result.language) == (2, "subtitles", "en")


def test_what_was_heard_for_the_first_file_counts_for_the_second(media, settings, monkeypatch):
    """The first file fails at the first place. The second is right everywhere but there."""
    whisper, wrong = Whisper(monkeypatch), speech_of(seed=2)
    at = sub.thinnest(lines_of(SAID), spans_of(SAID))[1]
    second = [w if at <= n[0] < at + 20 else n for n, w in zip(SAID, wrong)]
    result = tr.transcribe(media, settings, None, whisper.site(lines_of(wrong), lines_of(second)))
    assert (whisper.fetched, whisper.whole, result.source) == (2, 1, None)


@pytest.mark.parametrize(
    "offered, tries, model_for",
    [([lines_of(SAID)], 0, 1), ([lines_of(speech_of(seed=2))], 1, 1), ([], 1, 4)],
    ids=["fit", "other words", "none"],
)
def test_several_parts_are_heard_only_without_fitting_subtitles(media, settings, monkeypatch, offered, tries, model_for):
    """The comparison hears one place after the other here, so with a model for one run on all threads. The video before
    it may have left one for four runs, which has a thread for each: that one stays where nothing is compared."""
    whisper = Whisper(monkeypatch)
    key, tried = tr._key(settings), []
    monkeypatch.setitem(tr._loaded_for, key, 4)
    monkeypatch.setattr(tr, "_checked", lambda _audio: False)
    monkeypatch.setattr(tr, "_several_at_a_time", lambda *_: tried.append(tr._loaded_for[key]) or ())
    tr.transcribe(media, settings, None, whisper.site(*offered))
    assert tr._loaded_for[key] == model_for and tried == [model_for] * tries


@pytest.mark.parametrize("possible, processor, runs", [(4, True, 2), (2, True, 2), (1, True, 1), (4, False, 1)])
def test_two_places_are_heard_at_a_time_where_the_computer_can(media, settings, monkeypatch, possible, processor, runs):
    whisper = Whisper(monkeypatch)
    alone = tr.transcribe(media, settings, None, whisper.site(lines_of(SAID)))
    places, whisper.places = whisper.places, []
    monkeypatch.setattr(tr.streams, "how_many", lambda *_, **__: possible)
    monkeypatch.setattr(tr, "_on_the_processor", lambda _settings: processor)
    monkeypatch.setattr(tr, "_loaded_for", {})
    now, most, lock = [], [], threading.Lock()

    def decode_words(*given):
        with lock:
            now.append(1)
            most.append(len(now))
        time.sleep(0.05)
        with lock:
            now.pop()
        return whisper.decode_words(*given)

    monkeypatch.setattr(tr, "_decode_words", decode_words)
    media.write_bytes(b"another video")
    assert tr.transcribe(media, settings, None, whisper.site(lines_of(SAID))) == alone
    assert sorted(whisper.places) == sorted(places) and max(most) == runs == tr._loaded_for.get(tr._key(settings), 1)


def test_where_the_first_place_does_not_fit_no_other_begins(media, settings, monkeypatch):
    """Regression: the transcription had to wait for a place that was heard meanwhile, up to ten seconds."""
    whisper = Whisper(monkeypatch)
    monkeypatch.setattr(tr, "_checked", lambda _audio: False)
    monkeypatch.setattr(tr, "_most_runs", lambda _settings: 2)
    monkeypatch.setattr(tr, "_several_at_a_time", lambda *_: ())
    judged = sub.misfit

    def slowly(lines, heard, speech):
        return judged(lines, (time.sleep(0.05) or place for place in heard), speech)

    monkeypatch.setattr(tr, "misfit", slowly)
    result = tr.transcribe(media, settings, None, whisper.site(lines_of(speech_of(seed=2))))
    assert result.source is None and whisper.whole == 1 and len(whisper.places) == 1


def test_a_graphics_card_without_its_libraries_costs_one_more_try(media, settings, monkeypatch):
    whisper = Whisper(monkeypatch)
    monkeypatch.setattr(tr, "_gpu_unusable", False)
    devices = []

    def decode_words(settings, audio, language):
        devices.append(settings.whisper_device)
        if settings.whisper_device == "auto":
            raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
        return whisper.decode_words(settings, audio, language)

    monkeypatch.setattr(tr, "_decode_words", decode_words)
    assert tr.transcribe(media, settings, None, whisper.site(lines_of(SAID))).source
    assert devices == ["auto"] + ["cpu"] * 4 and tr._gpu_unusable
    media.write_bytes(b"another video")
    tr.transcribe(media, settings, None, whisper.site(lines_of(SAID)))
    assert devices[5:] == ["cpu"] * 4, "the next one doesn't try the card again"


@pytest.mark.parametrize(
    "offered, listened",
    [([], 0), ([lines_of(speech_of(seed=2))], 1), ([lines_of(SAID)[:80]], 0), ([OSError("no network")], 0)],
    ids=["none", "other words", "half of them", "an error"],
)
def test_otherwise_whisper_transcribes(media, settings, monkeypatch, offered, listened):
    """And listens to no more places than it takes to know."""
    whisper = Whisper(monkeypatch)
    monkeypatch.setattr(tr, "_checked", lambda _audio: False)
    result = tr.transcribe(media, settings, None, whisper.site(*offered))
    assert (whisper.whole, whisper.fetched, len(whisper.places)) == (1, len(offered), listened)
    assert result.source is None and [s.text for s in result.segments] == ["Heard by Whisper."]


@pytest.mark.parametrize("seconds, language, source", [(600, "en", None), (599, None, None), (600, None, "subtitles")])
def test_a_named_language_and_a_short_video_are_left_to_whisper(media, settings, monkeypatch, seconds, language, source):
    """Below 10 minutes the comparison saves little time, and Whisper's text is slightly better."""
    whisper = Whisper(monkeypatch, seconds)
    monkeypatch.setattr(tr, "_checked", lambda _audio: False)
    assert tr.transcribe(media, settings, language, whisper.site(lines_of(SAID))).source == source
    assert (whisper.fetched, whisper.whole) == ((1, 0) if source else (0, 1))


@pytest.mark.parametrize("instead", [[], [Segment(100, 105, "[Music]")]], ids=["nothing", "only a sound"])
def test_speech_without_subtitles_is_named(media, settings, monkeypatch, instead):
    whisper = Whisper(monkeypatch)
    lines = [line for line in lines_of(SAID) if not 100 <= line.start < 105] + instead
    result = tr.transcribe(media, settings, None, whisper.site(lines))
    assert result.source and [(round(m.start), round(m.end)) for m in result.missed] == [(101, 104)]
    longer = [line for line in lines_of(SAID) if not 100 <= line.start < 110]
    assert why(longer), "ten seconds are too many to leave out"


def test_lines_of_a_few_words_are_joined_to_the_length_of_whispers():
    lines = [Segment(0, 2, "We look at"), Segment(2, 4, "the old bridge."), Segment(4, 6, "It still"), Segment(6.5, 9, "stands"),
             Segment(12, 13, "here"), Segment(13, 26, "after many winters")]
    joined = [(s.start, s.end, s.text) for s in tr._joined(lines)]
    assert joined == [(0, 4, "We look at the old bridge."), (4, 9, "It still stands"), (12, 13, "here"), (13, 26, "after many winters")]


def test_the_report_names_the_source():
    transcript = tr.Transcript("en", None, "small", lines_of(SAID)[:3], source="subtitles")
    text = render(source="a link", media=MediaInfo(600.0, True, True), frames=[], transcript=transcript)
    assert "Transcript (the site's subtitles, language en):" in text and "Whisper" not in text
    note = text.split("=====")[-1]  # our own words stand outside the untrusted block
    assert "the transcript is the site's subtitles, not reel-lens's own" in note and 'language="en"' in note
    transcript = replace(transcript, missed=[tr.Missed(100.0, 105.0)])
    text = render(source="a link", media=MediaInfo(600.0, True, True), frames=[], transcript=transcript)
    note = text.split("=====")[-1]
    assert "the transcript is the site's subtitles" in note and "1:40" in note, "speech without text is named too"


class Follows(Whisper):
    """Someone follows the transcription, and listening for sounds takes until `listened` is set."""

    def __init__(self, monkeypatch, tmp_path):
        super().__init__(monkeypatch)
        self.listened, self.settings = threading.Event(), Settings(cache_dir=tmp_path / "cache")
        monkeypatch.setattr(background, "MIN_WAIT_S", 0.05)
        monkeypatch.setattr(background, "_jobs", {})
        monkeypatch.setattr(tr, "hear", self.hear)

    def hear(self, *_args):
        assert self.listened.wait(20)
        return SimpleNamespace(sounds=[Sound("music", 3.0, 9.0)], voice_between=lambda *_: 1.0)

    def ask(self, media, language=None, wait=0.05):
        run = partial(tr.transcribe, subtitles=self.site(lines_of(SAID)))
        return background.follow(run, media, self.settings, language, time.monotonic() + wait)

    def ask_until(self, media, there):
        end = time.monotonic() + 20
        while not there(found := self.ask(media)) and time.monotonic() < end:
            pass
        return found


def test_while_subtitles_are_compared_nobody_is_told_how_long_whisper_takes(media, monkeypatch, tmp_path):
    """Half a minute later the text is there, and the user was told to wait up to 20 minutes."""
    whisper, go_on = Follows(monkeypatch, tmp_path), threading.Event()
    whisper.listened.set()
    fitting = tr._fitting
    monkeypatch.setattr(tr, "_fitting", lambda *args: go_on.wait(20) and fitting(*args))
    found = whisper.ask_until(media, lambda found: found.comparing)
    text = render(source="a link", media=MediaInfo(3600.0, True, True), frames=[], unfinished=found)
    assert "NO transcript yet: reel-lens compares the site's subtitles" in text and "transcript_from=0" in text
    assert "without a graphics card" not in text
    go_on.set()
    assert whisper.ask(media, wait=20).source == "subtitles"


def test_long_sound_that_is_still_loading_counts_as_being_compared(media, monkeypatch, tmp_path):
    """Three hours of it load for half a minute, longer than the first answer waits. Once the subtitles don't fit, the
    answer names Whisper's time."""
    whisper, loads, listens = Follows(monkeypatch, tmp_path), threading.Event(), threading.Event()
    load, run = tr.load_audio, tr._run
    monkeypatch.setattr(tr, "load_audio", lambda *args: loads.wait(20) and load(*args))
    monkeypatch.setattr(tr, "_run", lambda *args, **how: listens.wait(20) and run(*args, **how))
    monkeypatch.setattr(whisper, "site", lambda _lines: Whisper.site(whisper, moved(lines_of(SAID), by=30.0)))

    def told(found):
        return render(source="a link", media=MediaInfo(10800.0, True, True), frames=[], unfinished=found)

    whisper.listened.set()
    assert "compares the site's subtitles with the sound" in told(whisper.ask_until(media, lambda found: found.comparing))
    loads.set()
    assert "it takes about 15 to 45 min" in told(whisper.ask_until(media, lambda found: not found.comparing))
    listens.set()
    assert whisper.ask(media, wait=20).source is None


def test_the_subtitles_are_told_before_the_sounds_are_known(media, monkeypatch, tmp_path):
    """Listening to four hours for sounds takes 153 s, and the text doesn't wait for it."""
    whisper = Follows(monkeypatch, tmp_path)
    found = whisper.ask_until(media, lambda found: found.text)
    text = render(source="a link", media=MediaInfo(3600.0, True, True), frames=[], unfinished=found)
    assert "Transcript (the site's subtitles, language en):" in text and "the transcript is the site's subtitles" in text
    assert "The text of the transcript is done. reel-lens still listens for other sounds" in text
    assert f"transcript_from={found.text.segments[-1].end})" in text, "the next call brings the sounds, not the text again"
    # The report says that naming the language gets Whisper's own text, also at this moment.
    assert background.language_asked(media, whisper.settings, "en") == "en"
    assert background.language_asked(media, whisper.settings, None) is None
    whisper.listened.set()
    whole = whisper.ask(media, wait=20)
    assert whole.sounds == [Sound("music", 3.0, 9.0)] and replace(whole, sounds=None) == found.text
    assert whisper.fetched == 1 and whisper.whole == 0 and tr.transcribe(media, whisper.settings) == whole, "also from the cache"


@pytest.mark.parametrize("why", ["too little memory", "Whisper has begun"])
def test_subtitles_are_not_fetched_for_a_part_of_the_sound(media, settings, monkeypatch, why):
    """Nobody can compare the rest with the sound, and a run that goes on has compared them already."""
    whisper = Whisper(monkeypatch)
    progress = tr.Progress()
    if why == "too little memory":
        monkeypatch.setattr(tr, "_most_seconds", lambda _settings: Limit(600.0, "memory"))
    else:
        progress.heard_to = 300 * tr.SAMPLE_RATE
    monkeypatch.setattr(tr, "_checked", lambda _audio: False)
    token = tr.following.set(progress)
    try:
        result = tr.transcribe(media, settings, None, whisper.site(lines_of(SAID)))
    finally:
        tr.following.reset(token)
    assert (whisper.fetched, whisper.whole, result.source) == (0, 1, None)


@pytest.mark.parametrize("runs", [1, 3])
def test_long_sound_is_searched_for_speech_in_pieces(monkeypatch, runs):
    """It waits as half-precision numbers, which neither the voice check nor Whisper takes, and a sentence over the end of
    a piece stays one. The pieces are searched at the same time, as many as there is memory for."""
    given, together, room = [], threading.Barrier(runs), []

    def voices(audio, _options):
        together.wait(20)
        given.append((audio.dtype, len(audio)))
        number = int(audio[0])
        time.sleep(0.02 * (2 - number))  # the last one is done first
        return [[(1.0, 4.0), (5.0, 10.0)], [(0.1, 2.0), (4.0, 10.0)], [(1.0, 3.0)]][number]

    def in_samples(audio, options):
        return [{"start": round(a * tr.SAMPLE_RATE), "end": round(b * tr.SAMPLE_RATE)} for a, b in voices(audio, options)]

    monkeypatch.setattr("faster_whisper.vad.get_speech_timestamps", in_samples)
    monkeypatch.setattr(tr.long_audio, "LONGEST_S", 10.0)
    monkeypatch.setattr(tr.streams, "at_once", lambda each: room.append(each) or runs)
    sound = np.repeat([0, 1, 2], [160_000, 160_000, 80_000]).astype(np.float16)
    assert tr._speech(sound) == [(1.0, 4.0), (5.0, 12.0), (14.0, 20.0), (21.0, 23.0)]
    assert sorted(length for _, length in given) == [80_000, 160_000, 160_000] and {kind for kind, _ in given} == {np.dtype(np.float32)}
    assert room == [tr.SPEECH_CHECK_BYTES]


def test_whisper_gets_the_places_of_long_sound_in_full_precision(monkeypatch, settings):
    given = []
    monkeypatch.setattr(tr, "_decode_words", lambda _settings, audio, _language: given.append(audio.dtype) or ([], "en"))
    sound = np.zeros(600 * tr.SAMPLE_RATE, dtype=np.float16)
    assert len(list(tr._listen(settings, sound, spans_of(SAID), lines_of(SAID), {}))) == len(given) == 4
    assert set(given) == {np.dtype(np.float32)}
