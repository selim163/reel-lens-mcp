"""Long sound is heard in pieces (long_audio.py): the same lines at the same times, little memory at any length, and a
run that ends early loses only the piece it was in."""

import math
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from reel_lens import background, config, doctor, helper, long_audio, streams
from reel_lens import transcribe as tr
from reel_lens.config import Settings
from reel_lens.long_audio import Limit
from reel_lens.report import _spoken_from
from reel_lens.transcribe import Segment, Stopped

SR = 16000
MB = 2**20


@pytest.fixture
def small_pieces(monkeypatch):
    """Pieces of at most 6 s, so that the tests need no hours of sound."""
    monkeypatch.setattr(long_audio, "LONGEST_S", 6.0)
    monkeypatch.setattr(long_audio, "REACH_S", 1.0)
    monkeypatch.setattr(tr, "CHECK_MAX_S", 6.0)


def _noise(seconds: float, *pauses: tuple[float, float], loud: float = 0.2):
    sound = np.random.default_rng(1).uniform(-loud, loud, round(seconds * SR)).astype(np.float32)
    for start, end in pauses:
        sound[round(start * SR) : round(end * SR)] *= 0.01
    return sound


# Where a recording is cut


@pytest.mark.parametrize("seconds", [0.5, 6.0, 6.01, 11.9, 12.0, 12.1, 47.3])
def test_the_pieces_are_the_whole_sound(small_pieces, monkeypatch, seconds):
    monkeypatch.setattr(long_audio, "_pause", lambda audio: len(audio) // 2)
    sound = _noise(seconds)
    pieces = list(long_audio.pieces(sound))
    assert pieces[0][0] == 0 and pieces[-1][1] == len(sound)
    assert all(end == start for (_, end), (start, _) in zip(pieces, pieces[1:]))
    lengths = [(end - begin) / SR for begin, end in pieces]
    assert max(lengths) <= 6.0 and (len(pieces) == 1 or min(lengths) >= 2), "no scrap at the end"
    assert len(pieces) <= math.ceil(seconds / 6.0) + 1 + seconds // 24


@pytest.mark.parametrize("place", ["start", "end"])
def test_a_cut_at_either_end_of_its_reach_keeps_the_pieces_short_enough(small_pieces, monkeypatch, place):
    monkeypatch.setattr(long_audio, "_pause", lambda audio: 0 if place == "start" else len(audio))
    pieces = list(long_audio.pieces(_noise(31)))
    assert all(0 < end - begin <= 6 * SR for begin, end in pieces) and pieces[-1][1] == 31 * SR


def test_a_later_run_makes_the_same_pieces(small_pieces):
    sound = _noise(30, (4.5, 5.2), (14.9, 15.3))
    pieces = list(long_audio.pieces(sound))
    assert list(long_audio.pieces(sound, pieces[1][1])) == pieces[2:]
    assert list(long_audio.pieces(sound, len(sound))) == []


def test_a_recording_is_cut_in_the_longest_pause(monkeypatch):
    """As the voice check hears it: a pause may be full of noise."""
    from faster_whisper import vad

    asked = []

    def voices(audio, options):
        asked.append((audio.dtype, *options[:2]) if isinstance(options, tuple) else (audio.dtype, *vars(options).values())[:3])
        return [{"start": 0, "end": 3 * SR}, {"start": 4 * SR, "end": 5 * SR}, {"start": 7 * SR, "end": 9 * SR}]

    monkeypatch.setattr(vad, "get_speech_timestamps", voices)
    assert long_audio._pause(_noise(10).astype(np.float16)) == 6 * SR
    assert asked == [(np.float32, 0.2, 0.2)], "onset and offset, or threshold and neg_threshold"


@pytest.mark.parametrize("why", ["nobody pauses", "the voice check fails"])
def test_without_a_pause_it_is_cut_at_the_quietest_moment(monkeypatch, capsys, why):
    from faster_whisper import vad

    def voices(audio, options):
        if why == "the voice check fails":
            raise RuntimeError("no voice check here")
        return [{"start": 0, "end": len(audio)}]

    monkeypatch.setattr(vad, "get_speech_timestamps", voices)
    assert 6.0 * SR <= long_audio._pause(_noise(10, (6.0, 6.4))) <= 6.4 * SR
    assert ("no voice check here" in capsys.readouterr().err) == (why == "the voice check fails")


def test_the_start_of_what_the_voice_check_hears_is_no_pause(monkeypatch):
    """It needs a moment to notice that somebody is in the middle of a word."""
    from faster_whisper import vad

    speech = [{"start": round(1.4 * SR), "end": 6 * SR}, {"start": round(6.6 * SR), "end": 10 * SR}]
    monkeypatch.setattr(vad, "get_speech_timestamps", lambda *_: speech)
    assert long_audio._pause(_noise(10)) == round(6.3 * SR)


def test_the_voice_check_of_this_faster_whisper_takes_the_options():
    """Its options have changed their names between 1.1.0 and 1.1.1."""
    from faster_whisper.vad import get_speech_timestamps  # noqa: F401

    sound = np.zeros(4 * SR, dtype=np.float32)
    assert 2 * SR < long_audio._pause(sound) < 3 * SR, "nobody speaks from the first second to the end"


# What the pieces give


class Whisper:
    """Hears a line in every second of what it gets, and names it by the loudness there."""

    def __init__(self, languages=(), speech_s=60.0, fails_at=None):
        self.heard: list[tuple[float, str | None, bool]] = []
        self.languages, self.speech_s, self.fails_at = list(languages), speech_s, fails_at
        self.sees_its_last_lines: list[bool] = []

    def transcribe(self, audio, language=None, word_timestamps=False, condition_on_previous_text=True, **_):
        assert audio.dtype == np.float32
        self.sees_its_last_lines.append(condition_on_previous_text)
        number = len(self.heard)
        self.heard.append((round(len(audio) / SR, 2), language, word_timestamps))
        known = language or (self.languages[number] if number < len(self.languages) else "en")

        def listen():
            for second in range(len(audio) // SR):
                loud = float(np.abs(audio[second * SR : (second + 1) * SR]).max())
                if self.fails_at == round(loud * 100) - 1:  # that second of _steps(), however it is cut
                    raise RuntimeError("out of tune")
                yield SimpleNamespace(start=second, end=second + 0.9, text=f" {loud:.3f}", avg_logprob=-0.1)

        speech = self.speech_s[number] if isinstance(self.speech_s, list) else self.speech_s
        return listen(), SimpleNamespace(language=known, language_probability=0.8 if language is None else 1.0,
                                         duration_after_vad=speech)


@pytest.fixture(params=[1, 4], ids=["one at a time", "four at a time"])
def listen(small_pieces, monkeypatch, tmp_path, request):
    """transcribe() with a stand-in for Whisper over a sound of its own, cut every 6 s."""
    monkeypatch.setattr(streams, "how_many", lambda *_, **__: request.param)
    monkeypatch.setattr(long_audio, "_pause", lambda audio: SR)
    monkeypatch.setattr(long_audio, "free_memory", lambda: None)
    media = tmp_path / "talk.m4a"
    media.write_bytes(b"a talk")
    settings = Settings(cache_dir=tmp_path / "cache")

    def run(whisper, sound, language=None, progress=None):
        monkeypatch.setattr(tr, "_model", lambda _settings: whisper)
        monkeypatch.setattr(tr, "load_audio", lambda *_: sound)
        token = tr.following.set(progress)
        try:
            return tr._transcribe(media, settings, language, tmp_path / "cache" / "transcripts" / "talk.json")
        finally:
            tr.following.reset(token)

    return run


def _steps(seconds: int):
    """A sound whose every second has a loudness of its own."""
    return np.repeat((np.arange(1, seconds + 1) / 100).astype(np.float16), SR)


def test_whisper_does_not_get_stuck_in_a_style_over_a_long_recording(listen):
    """A real talk had 17 % wrong words in ten minutes where Whisper saw its own last lines, and 9 % where it did not."""
    long, short = Whisper(), Whisper()
    listen(long, _steps(12))
    listen(short, _steps(5).astype(np.float32))
    assert long.sees_its_last_lines == [False, False]
    assert short.sees_its_last_lines == [True], "short sound is heard as always"


def test_the_lines_of_all_pieces_stand_at_their_times(listen):
    whisper = Whisper()
    result = listen(whisper, _steps(24))
    assert [length for length, *_ in whisper.heard] == [6, 6, 6, 6]
    assert [s.start for s in result.segments] == list(range(24)) and result.segments[7].end == 7.9
    assert [float(s.text) for s in result.segments] == pytest.approx([n / 100 for n in range(1, 25)], abs=2e-3)
    assert result.unchecked == 0 and result.stopped is None
    assert not any(words for *_, words in whisper.heard), "word times only for the check of short sound"


def test_the_last_line_of_a_piece_ends_with_the_piece(listen, monkeypatch):
    """Whisper gave a line 3.3 s too much there. The next answer then began behind it, without a short line of the next
    piece."""
    whisper, progress = Whisper(), tr.Progress()
    own = whisper.transcribe

    def too_long(audio, **how):
        lines, info = own(audio, **how)
        lines = list(lines)
        lines[-1].end += 3.3
        return iter(lines), info

    monkeypatch.setattr(whisper, "transcribe", too_long)
    kept = []
    monkeypatch.setattr(tr.Progress, "keep", lambda self, segments, end: kept.append((self.segments[-1].end, end / SR)))
    result = listen(whisper, _steps(24), progress=progress)
    assert [s.end for s in result.segments][5::6] == [6.0, 12.0, 18.0, 24.0]
    assert kept[0] == (6.0, 6.0), "the text so far says the same"
    told = _spoken_from(result, result.segments[5].end).segments
    assert [s.start for s in told] == list(range(6, 24))


def test_a_line_that_begins_behind_its_piece_does_not_cost_the_cache(listen, monkeypatch, tmp_path):
    """Whisper can end one line behind the sound and begin another there. Cut off at one end only, that line ended before it
    began, and the transcript of hours was not kept."""
    whisper = Whisper()
    own = whisper.transcribe

    def goes_on(audio, **how):
        lines, info = own(audio, **how)
        behind = len(audio) / SR + 0.4
        return iter([*lines, SimpleNamespace(start=behind, end=behind + 2, text=" more", avg_logprob=-0.1)]), info

    monkeypatch.setattr(whisper, "transcribe", goes_on)
    result = listen(whisper, _steps(24))
    assert [(s.start, s.end) for s in result.segments if s.text == "more"] == [(t, t) for t in (6.0, 12.0, 18.0, 24.0)]
    assert tr._load_cached(tmp_path / "cache" / "transcripts" / "talk.json") == result


@pytest.mark.parametrize("fits", [7, 4])  # 4 s are short enough to be heard in one go
def test_what_was_heard_counts_when_less_memory_is_left(listen, monkeypatch, fits):
    """The run before a break heard 12 s, and now less fits. The report said that the text ends where the memory does."""
    progress, whisper = tr.Progress(), Whisper(fails_at=15)
    with pytest.raises(RuntimeError):
        listen(whisper, _steps(24), progress=progress)
    monkeypatch.setattr(tr, "_most_seconds", lambda _settings: Limit(float(fits), "memory"))
    whisper = Whisper()
    result = listen(whisper, _steps(24)[: fits * SR], progress=progress.rest())
    assert result.stopped == Stopped(12.0, "memory") and whisper.heard == []
    assert [s.start for s in result.segments] == list(range(12)) and result.language == "en"


def test_the_first_piece_with_enough_speech_tells_the_language(listen):
    """Ten minutes of music with a call in between must not decide for the hours after it."""
    whisper = Whisper(languages=["nn", "de", "fr", "it"], speech_s=[4.0, 45.0, 60.0, 60.0])
    result = listen(whisper, _steps(24))
    assert [language for _, language, _ in whisper.heard] == [None, None, "de", "de"]
    assert (result.language, result.language_probability) == ("de", 0.8)
    whisper = Whisper(speech_s=[45.0, 4.0, 60.0, 60.0])
    listen(whisper, _steps(24))
    assert [language for _, language, _ in whisper.heard] == [None, "en", "en", "en"], "nor does a quiet piece after it"


def test_little_speech_everywhere_gives_the_language_of_the_most(listen):
    whisper = Whisper(languages=["nn", "de", "fr", "it"], speech_s=[4.0, 9.0, 8.0, 0.0])
    assert listen(whisper, _steps(24)).language == "de"
    assert {language for _, language, _ in whisper.heard} == {None}


def test_a_language_the_call_names_holds_for_every_piece(listen):
    whisper = Whisper()
    assert listen(whisper, _steps(24), language="tr").language == "tr"
    assert {language for _, language, _ in whisper.heard} == {"tr"}


def test_silent_pieces_cost_nothing_and_tell_no_language(listen):
    sound = _steps(24)
    sound[: 12 * SR] = 0
    whisper = Whisper(languages=["de"])
    result = listen(whisper, sound, progress=tr.Progress())
    assert result.language == "de" and [s.start for s in result.segments] == list(range(12, 24))
    assert len(whisper.heard) == 2
    silent = listen(whisper := Whisper(), np.zeros(24 * SR, dtype=np.float16))
    assert silent.language is None and not silent.segments and not whisper.heard


class LeavesOut(Whisper):
    """Writes nothing for these seconds of _steps()."""

    def __init__(self, *seconds):
        super().__init__()
        self.left_out = {f" {second / 100 + 0.01:.2f}" for second in seconds}

    def transcribe(self, audio, **how):
        segments, info = super().transcribe(audio, **how)
        return (s for s in segments if f" {float(s.text):.2f}" not in self.left_out), info


@pytest.fixture
def voices(monkeypatch):
    """The voice check of a computer: a voice is what is louder than 0.05, in whole tenths of a second."""

    def speech(audio):
        assert audio.dtype == np.float32 and len(audio) <= 6 * SR, "in pieces, for the memory"
        loud = np.abs(audio[: len(audio) // 1600 * 1600]).reshape(-1, 1600).max(axis=1) > 0.05
        edges = np.flatnonzero(np.diff(np.concatenate([[False], loud, [False]])))
        return [(start / 10, end / 10) for start, end in edges.reshape(-1, 2).tolist()]

    monkeypatch.setattr(tr, "_speech", speech)


@pytest.mark.parametrize(
    ("left_out", "named"),
    [
        (range(8, 17), [(7.9, 17)]),  # over the end of a piece
        (range(19, 24), [(18.9, 24)]),
        (range(5), [(0, 5)]),
        (range(24), [(0, 24)]),
        ([*range(2, 8), *range(12, 20)], [(1.9, 8), (11.9, 20)]),
        ([4, 5, 6, 7, 13, 15, 17], []),  # a line that begins too late or ends too soon
    ],
)
def test_a_long_transcript_names_where_speech_has_no_line(listen, voices, left_out, named):
    """Regression: over ten minutes nobody looked. A talk in a language Whisper can't write was "no speech detected"."""
    result = listen(LeavesOut(*left_out), _steps(24))
    assert [(m.start, m.end) for m in result.missed] == named and result.unchecked == 0
    assert len(result.segments) == 24 - len(left_out)


def test_an_answer_before_the_sounds_names_it_too(listen, voices, monkeypatch, tmp_path):
    """Its text is called done, so nobody may ask again."""
    progress, answers = tr.Progress(), []
    settings = Settings(cache_dir=tmp_path)
    monkeypatch.setattr(tr, "hear", lambda *_: answers.append(background._so_far(progress, settings)))
    whole = listen(LeavesOut(*range(8, 17)), _steps(24), progress=progress)
    (answer,) = answers
    assert answer.checking and answer.text.missed == whole.missed == [tr.Missed(7.9, 17)]
    assert background._so_far(progress.rest(), settings).text.missed == [], "the next run looks for itself"


def test_only_speech_is_named_and_pauses_may_be_in_it(listen, voices):
    sound = _steps(48)
    sound[: 10 * SR] = 0
    sound[13 * SR : int(14.5 * SR)] = sound[20 * SR : 23 * SR] = 0  # pauses
    sound[27 * SR : 43 * SR] = 0  # the end of what was said
    sound[47 * SR :] = 0
    result = listen(LeavesOut(-1, *range(48)), sound)  # -1: where nothing is to be heard
    assert [(m.start, m.end) for m in result.missed] == [(10, 27)]


@pytest.mark.parametrize(("sentences", "named"), [(3, [(2, 13)]), (2, [])])
def test_sentences_with_pauses_between_them_count_together(listen, voices, sentences, named):
    """Regression: only 5 s without a pause of 2 s counted. Of 41 s in which someone reads out sentences in Breton the report
    named 6, and of others who left pauses nothing."""
    sound = np.zeros(24 * SR, dtype=np.float32)
    for n in range(sentences):
        sound[(2 + n * 9 // 2) * SR :][: 2 * SR] = 0.2
    result = listen(LeavesOut(-1, 19), sound)
    assert [(m.start, m.end) for m in result.missed] == named and not result.segments


@pytest.mark.parametrize(("silence", "named"), [(14, [(5, 36)]), (15, [(5, 12), (27, 37)])])
def test_places_close_to_each_other_are_named_as_one(listen, voices, silence, named):
    """Eleven minutes in a language Whisper can't write had 32 of them, and the report lists eight."""
    sound = _steps(48)
    sound[: 5 * SR] = sound[12 * SR : (12 + silence) * SR] = sound[(18 + silence) * SR :] = 0
    sound[(20 + silence) * SR : (22 + silence) * SR] = 0.2  # and a word
    result = listen(LeavesOut(-1, 19, *range(48)), sound)
    assert [(m.start, m.end) for m in result.missed] == named


def test_a_remark_long_before_more_speech_is_not_named(listen, voices):
    sound = np.zeros(40 * SR, dtype=np.float32)
    sound[2 * SR : 4 * SR] = sound[24 * SR : 31 * SR] = 0.2
    result = listen(LeavesOut(-1, 19), sound)
    assert [(m.start, m.end) for m in result.missed] == [(24, 31)]


def test_a_quiet_voice_without_a_line_is_named_too(listen, voices):
    sound = _steps(24)
    sound[6 * SR : 18 * SR] = 0.004
    result = listen(LeavesOut(*range(5, 19), -0.6), sound)
    assert [(m.start, m.end) for m in result.missed] == [(4.9, 19)]


def test_nobody_is_looked_for_in_silence(small_pieces, monkeypatch):
    """Three hours of it took 22 s."""
    monkeypatch.setattr(tr, "_speech", lambda _audio: pytest.fail("no voice check"))
    monkeypatch.setattr(tr, "log", pytest.fail)  # what goes wrong there is only logged
    assert tr._left_without_text(np.zeros(24 * SR, dtype=np.float16), []) == []


def test_a_line_within_another_does_not_open_a_gap(small_pieces, voices):
    lines = [Segment(0, 20, "long"), Segment(2, 3, "short"), Segment(20, 24, "last")]
    assert tr._left_without_text(_steps(24), lines) == []


def test_the_look_for_speech_without_a_line_never_costs_the_transcript(listen, monkeypatch, capsys):
    def broken(_audio):
        raise RuntimeError("no voice check")

    monkeypatch.setattr(tr, "_speech", broken)
    result = listen(LeavesOut(*range(8, 17)), _steps(24))
    assert len(result.segments) == 15 and result.missed == []
    assert "no look for speech without text: RuntimeError('no voice check')" in capsys.readouterr().err


def test_a_graphics_card_that_fails_is_left_for_the_rest(listen, monkeypatch):
    monkeypatch.setattr(streams, "how_many", lambda *_, **__: 1)
    monkeypatch.setattr(tr, "_gpu_unusable", False)
    used, own = [], tr._run

    def run(settings, *args, **how):
        used.append(settings.whisper_device)
        if settings.whisper_device == "auto":
            raise RuntimeError("Library cublas64_12.dll is not found")
        return own(settings, *args, **how)

    monkeypatch.setattr(tr, "_run", run)
    assert len(listen(Whisper(), _steps(24)).segments) == 24
    assert used[:2] == ["auto", "cpu"] and set(used[1:]) == {"cpu"}


# A run that ends early


def test_the_next_run_goes_on_behind_the_finished_pieces(listen):
    first = Whisper(languages=["de"], fails_at=13)
    progress = tr.Progress()
    with pytest.raises(RuntimeError, match="out of tune"):
        listen(first, _steps(24), progress=progress)
    heard = sum(length for length, *_ in first.heard[:2])
    assert progress.heard_to == heard * SR and len(progress.segments) == heard + 1

    rest = progress.rest()
    assert len(rest.segments) == heard and rest.language == "de"
    second = Whisper()
    result = listen(second, _steps(24), progress=rest)
    assert [s.start for s in result.segments] == list(range(24))
    assert sum(length for length, *_ in second.heard) == 24 - heard
    assert {language for _, language, _ in second.heard} == {"de"} and result.language_probability == 0.8


def test_a_rest_without_a_finished_piece_is_a_new_start(listen):
    progress = tr.Progress()
    with pytest.raises(RuntimeError):
        listen(Whisper(fails_at=3), _steps(24), progress=progress)
    assert len(progress.segments) == 3 and progress.rest() == tr.Progress()


def test_the_next_run_finds_out_for_itself_where_it_stops():
    """There may be more free memory now."""
    progress = tr.Progress(began=0.0, stopped=Stopped(300.0, "memory"))
    progress.keep([], 5 * SR)
    assert progress.rest().stopped is None and progress.rest().heard_to == 5 * SR


@pytest.mark.skipif(sys.platform != "linux", reason="other systems take freed memory back by themselves")
def test_freed_memory_goes_back_to_the_system():
    """Regression: 4 h of film with a limit of 2 GB was ended by the system in the second piece."""
    code = """
import ctypes
from reel_lens import long_audio
def used(): return int(open("/proc/self/statm").read().split()[1]) * 4096
blocks = [bytearray(100_000) for _ in range(2000)]
keep, before = blocks[::50], used()
del blocks
long_audio.give_back()
print(before - used())
"""
    freed = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    if "gnu" in (sys.implementation._multiarch or ""):
        assert int(freed) > 150e6


def test_threads_share_four_heaps_unless_the_user_set_a_number(monkeypatch):
    calls = []
    library = SimpleNamespace(mallopt=lambda *arguments: calls.append(arguments))
    monkeypatch.setattr(long_audio.ctypes, "CDLL", lambda _name: library)
    monkeypatch.delenv("MALLOC_ARENA_MAX", raising=False)
    for system, expected in (("win32", []), ("darwin", []), ("linux", [(-8, 4)])):
        monkeypatch.setattr(long_audio.sys, "platform", system)
        long_audio.share_heaps()
        assert calls == expected
    monkeypatch.setenv("MALLOC_ARENA_MAX", "1")
    long_audio.share_heaps()
    assert len(calls) == 1
    monkeypatch.delenv("MALLOC_ARENA_MAX")
    del library.mallopt  # musl
    long_audio.share_heaps()


def test_memory_is_given_back_after_the_sound_and_every_piece(listen, monkeypatch):
    told = []
    monkeypatch.setattr(long_audio, "give_back", lambda: told.append(1))
    listen(Whisper(), _steps(24))
    assert len(told) == 5


def test_the_pace_counts_the_work_before_the_break(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(tr, "time", SimpleNamespace(monotonic=lambda: now[0]))
    progress = tr.Progress(began=900.0, segments=[Segment(0, 1, "One.")])
    progress.keep(progress.segments, 5 * SR)
    now[0] = 5000.0
    assert progress.listened_s == 100
    assert progress.rest().began == 4900, "the break itself doesn't count"


def test_nobody_asking_ends_the_run_between_silent_pieces_too(listen):
    progress = tr.Progress(wanted=lambda: False)
    with pytest.raises(tr.Abandoned):
        listen(Whisper(), np.zeros(24 * SR, dtype=np.float16), progress=progress)


# The memory


def test_a_long_sound_waits_in_half_the_memory(monkeypatch):
    monkeypatch.setattr(long_audio, "LONGEST_S", 2.0)
    sound, given = long_audio.Sound(Limit(100)), _noise(9.3)
    for start in range(0, len(given), 1024):
        sound.add(given[start : start + 1024])
    whole = sound.whole()
    assert whole.dtype == np.float16 and whole.nbytes == len(given) * 2 and whole.base is None
    np.testing.assert_allclose(whole, given, rtol=6e-4, atol=1e-7)


@pytest.mark.parametrize("seconds,room", [(2.5, 3), (3.0, 3), (3.1, 10), (9.7, 10), (11.0, 10)])
def test_the_memory_for_a_sound_grows_with_it(monkeypatch, seconds, room):
    """Windows counts memory when it is asked for: a sound of 11 minutes would take 1.4 GB, for the 12 hours it may have."""
    monkeypatch.setattr(long_audio, "LONGEST_S", 2.0)
    monkeypatch.setattr(long_audio, "UNWATCHED_S", 3.0)
    sound, given = long_audio.Sound(Limit(10)), _noise(seconds)
    for start in range(0, len(given), 1024):
        sound.add(given[start : start + 1024])
    assert len(sound._block) == room * SR
    np.testing.assert_array_equal(sound.whole(), given[: 10 * SR].astype(np.float16))


@pytest.mark.parametrize("seconds", [1.5, 2.0])
def test_a_sound_for_one_go_stays_exactly_as_it_is(monkeypatch, seconds):
    monkeypatch.setattr(long_audio, "LONGEST_S", 2.0)
    sound, given = long_audio.Sound(Limit(100)), _noise(seconds)
    for start in range(0, len(given), 1024):
        sound.add(given[start : start + 1024])
    whole = sound.whole()
    assert whole.dtype == np.float32
    np.testing.assert_array_equal(whole, given)


@pytest.mark.parametrize("most", [1.5, 5.0])
def test_a_sound_ends_at_its_limit(monkeypatch, most):
    monkeypatch.setattr(long_audio, "LONGEST_S", 2.0)
    sound = long_audio.Sound(Limit(most))
    for _ in range(9):
        sound.add(np.ones(SR, dtype=np.float32))
    assert sound.full and len(sound.whole()) == most * SR


def _computer(tmp_path, monkeypatch, *, available, swap=0, groups="", **files):
    """A /proc and a /sys/fs/cgroup with these numbers in MB."""
    monkeypatch.setattr(long_audio, "PROC", tmp_path / "proc")
    monkeypatch.setattr(long_audio, "GROUPS", tmp_path / "groups")
    (tmp_path / "proc/self").mkdir(parents=True)
    (tmp_path / "proc/meminfo").write_text(
        f"MemTotal: 99999999 kB\nMemAvailable:   {available * 1024} kB\nSwapFree: {swap * 1024} kB\nHugePages_Total: 0\n"
    )
    (tmp_path / "proc/self/cgroup").write_text(groups)
    for name, content in files.items():
        path = tmp_path / "groups" / name.replace("__", "/").replace("_dot_", ".")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)


def test_free_memory_is_what_the_computer_has_left(tmp_path, monkeypatch):
    _computer(tmp_path, monkeypatch, available=3000, swap=500, groups="0::/user.slice\n")
    assert long_audio.free_memory() == 3500 * MB
    assert long_audio.free_memory(swap=False) == 3000 * MB


@pytest.mark.parametrize("own", ["/", "/app/worker", "/not/seen/from/here"])
def test_the_limit_of_a_container_holds(tmp_path, monkeypatch, own):
    _computer(
        tmp_path, monkeypatch, available=30000, groups=f"0::{own}\n",
        memory_dot_max=f"{1000 * MB}\n", memory_dot_current=f"{700 * MB}\n",
        memory_dot_stat=f"anon {500 * MB}\nactive_file {50 * MB}\ninactive_file {150 * MB}\nshmem 1\n",
        app__worker__memory_dot_max="max\n", app__worker__memory_dot_current="5\n", app__worker__memory_dot_stat="anon 5\n",
    )
    assert long_audio.free_memory() == 500 * MB


def test_the_limit_of_an_older_container_holds(tmp_path, monkeypatch):
    _computer(
        tmp_path, monkeypatch, available=30000, groups="5:devices:/x\n4:cpu,memory:/docker/abc\n0::/\n",
        **{f"memory__docker__abc__memory_dot_{name}": text for name, text in {
            "limit_in_bytes": f"{800 * MB}\n", "usage_in_bytes": f"{300 * MB}\n",
            "stat": f"cache 9\nactive_file 9\ntotal_active_file {100 * MB}\ntotal_inactive_file 0\n"}.items()},
    )
    assert long_audio.free_memory() == 600 * MB


FOUR_HOURS = 4 * 3600 + 60


@pytest.mark.parametrize(
    "system,told,hours",
    [
        ("win32", 1024 + 8000, 61.4),
        ("win32", 1024 + 1250 + 1320, 12),  # what twelve hours need, with the piece and the model, next to another server
        ("win32", 1024 + 1250 + 700, 6.5),
        ("win32", 300, None),  # not less than before there was a check
        ("win32", None, None),
        ("darwin", 16 * 1024, 25.9),
        ("darwin", 8 * 1024, 7.4),
        ("darwin", 4 * 1024, None),
        ("darwin", None, None),
        ("linux", None, None),
    ],
)
def test_beyond_four_hours_the_memory_has_to_be_enough_on_every_system(tmp_path, monkeypatch, system, told, hours):
    """Only Linux says how much is free to those who ask as free_memory() does. Elsewhere twelve hours of sound would
    fill the memory of a small computer without a word."""
    monkeypatch.setattr(long_audio, "PROC", tmp_path)
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(doctor, "windows_memory", lambda: told and (10**12, told * MB))
    monkeypatch.setattr(doctor, "_memory", lambda: told and told * MB)
    assert long_audio.free_memory() is None
    fits = long_audio.seconds_that_fit(500 * MB)
    assert fits == FOUR_HOURS if hours is None else fits / 3600 == pytest.approx(hours, rel=0.02)


@pytest.mark.parametrize("left_mb,hours", [(0, 4 + 1 / 60), (1024 + 400, 4 + 1 / 60), (1024 + 700, 6.5), (1024 + 1320, 12)])
def test_beyond_four_hours_the_other_server_gets_its_share(monkeypatch, left_mb, hours):
    """Claude Desktop runs two servers, and neither knows what the other one is about to fill."""
    monkeypatch.setattr(long_audio, "free_memory", lambda: max(1250 + left_mb, 1250 + 500) * MB)
    assert long_audio.seconds_that_fit(500 * MB) / 3600 == pytest.approx(hours, rel=0.02)


@pytest.fixture
def small_blocks(monkeypatch):
    """A second is long: a sound gets the memory for three first, and Whisper needs none."""
    for name, value in {"LONGEST_S": 1.0, "UNWATCHED_S": 3.0, "OTHER_SERVER_BYTES": 0, "PIECE_BYTES": 0, "SHORT_BYTES": 0}.items():
        monkeypatch.setattr(long_audio, name, value)


def _fill(sound, seconds):
    for _ in range(round(seconds * 4)):
        sound.add(np.ones(SR // 4, dtype=np.float32))


@pytest.mark.parametrize("system", ["linux", "win32", "darwin"])
@pytest.mark.parametrize("one_by_one", [False, True])
def test_several_long_recordings_at_once_share_the_memory(monkeypatch, small_blocks, system, one_by_one):
    """Each looked only at the beginning how much is free: three of twelve hours were all allowed, and took 4 GB."""
    room, sounds = 18 * 2 * SR, [long_audio.Sound(Limit(10)) for _ in range(3)]
    written = lambda: 2 * sum(sound.length for sound in sounds)
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(long_audio, "free_memory", lambda: room - written() if system == "linux" else None)
    monkeypatch.setattr(doctor, "windows_memory", lambda: (10**12, room - written()))
    monkeypatch.setattr(doctor, "_memory", lambda: 4 * room)
    waiting = []
    if one_by_one:
        for sound in sounds:
            _fill(sound, 12)
            waiting.append(sound.whole())
    else:
        for _ in range(12):
            for sound in sounds:
                _fill(sound, 1)
    lengths = [sound.length / SR for sound in sounds]
    # Nobody looks at the memory for the first three seconds of each, and a piece of LONGEST_S counts as Whisper's work.
    # On macOS their share is always the same, elsewhere it is what is left next to the sounds that are there by then.
    assert lengths == ([10, 9, 3] if one_by_one or system == "darwin" else [10, 6, 3])
    for sound, length in zip(sounds, lengths, strict=True):
        assert sound.full and sound.limit == Limit(length, "length" if length == 10 else "memory")


def test_a_recording_nobody_holds_any_more_takes_no_share(monkeypatch, small_blocks):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(long_audio, "free_memory", lambda: None)
    monkeypatch.setattr(doctor, "_memory", lambda: 4 * 10 * 2 * SR)
    sound = long_audio.Sound(Limit(10))
    _fill(sound, 5)
    waits = sound.whole()
    assert waits.base is None and len(waits) == 5 * SR and long_audio.seconds_that_fit(0) == 1 + 5
    del sound, waits
    assert long_audio.seconds_that_fit(0) == 1 + 10


def test_a_recording_let_go_of_during_the_look_at_all_of_them(monkeypatch, small_blocks):
    """Up to Python 3.13, another thread that let go of its recording at that moment broke the look off, and with it the
    transcript of the one that looked."""

    class Begun(set):  # as if that thread had asked just before the look began whether it has to wait for its end
        __bool__ = lambda _self: False

    class LetsGo:
        left = property(lambda _self: sounds.clear() or 0)

    monkeypatch.setattr(long_audio._long_ones, "_iterating", Begun(), raising=False)
    monkeypatch.setattr(long_audio, "free_memory", lambda: 10**12)
    block, sounds = np.zeros(1), [long_audio.Sound(Limit(10)) for _ in range(3)]
    for sound in sounds:
        _fill(sound, 5)
    del sound
    long_audio._long_ones[LetsGo()] = block
    assert long_audio.seconds_that_fit(0) > 10 and not sounds


def test_a_model_that_is_still_to_come_counts_when_a_recording_gets_long(monkeypatch, small_blocks):
    sound = long_audio.Sound(Limit(10, model_bytes=2 * 2 * SR))
    monkeypatch.setattr(long_audio, "free_memory", lambda: 8 * 2 * SR - 2 * sound.length)
    _fill(sound, 12)
    assert sound.limit == Limit(1 + 8 - 2, "memory", 2 * 2 * SR)


def test_memory_the_system_refuses_costs_only_the_rest(monkeypatch, small_blocks):
    """Windows counts memory when it is asked for. The four hours that were there already were lost with it."""
    empty = np.empty
    monkeypatch.setattr(long_audio, "free_memory", lambda: 10**12)

    def refuses(count, **how):
        if count > 3 * SR:
            raise MemoryError
        return empty(count, **how)

    monkeypatch.setattr(np, "empty", refuses)
    sound = long_audio.Sound(Limit(10))
    _fill(sound, 12)
    whole = sound.whole()
    assert sound.limit == Limit(3, "memory") and len(whole) == 3 * SR and whole.min() == whole.max() == 1


def test_a_video_of_four_hours_from_a_link_needs_no_look_at_the_memory():
    settings = Settings(Path("cache"), from_link=True)
    assert settings.longest_sound_s <= long_audio.UNWATCHED_S


@pytest.mark.parametrize(
    "free_mb,seconds", [(400, 0), (999, 0), (1000, 300), (1249, 300), (1250, 600), (1250 + 110, 600 + 110 * MB / 32000)]
)
def test_more_memory_is_enough_for_more_sound(monkeypatch, free_mb, seconds):
    monkeypatch.setattr(long_audio, "free_memory", lambda: free_mb * MB)
    assert long_audio.seconds_that_fit(500 * MB) == pytest.approx(seconds)


def test_the_model_counts_until_it_is_loaded(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(long_audio, "seconds_that_fit", lambda needed: asked.append(needed) or math.inf)
    settings = Settings(cache_dir=tmp_path)
    monkeypatch.setattr(tr, "_models", {})
    assert tr._most_seconds(settings) == Limit(12 * 3600, "length", 483546902)
    monkeypatch.setattr(tr, "_models", {("small", "auto", None): object()})
    monkeypatch.setattr(tr, "_gpu_unusable", False)
    tr._most_seconds(settings)
    assert asked == [483546902, 0], "the size of the small model, as pinned"
    folder = tmp_path / "models" / "me--mine"
    folder.mkdir(parents=True)
    (folder / "model.bin").write_bytes(b"12345")
    tr._most_seconds(Settings(cache_dir=tmp_path, whisper_model="me/mine"))
    tr._most_seconds(Settings(cache_dir=tmp_path, whisper_model="me/unknown"))
    assert asked[2:] == [5, 0]


# Where it stops


def _limited(monkeypatch, tmp_path, *, fits, limit_s, whisper=None):
    """transcribe() on a real file of 9 s."""
    from conftest import make_video

    media = make_video(tmp_path / "tone.mp4", seconds=9, with_video=False)
    monkeypatch.setattr(long_audio, "seconds_that_fit", lambda _needed: fits)
    whisper = whisper or Whisper()
    monkeypatch.setattr(tr, "_model", lambda _settings: whisper)
    monkeypatch.setattr(config, "LONGEST_SOUND_S", 0)
    settings = Settings(cache_dir=tmp_path / "cache", max_duration_s=limit_s)
    return media, settings, whisper


def test_sound_beyond_the_limit_is_left_out_and_said(small_pieces, monkeypatch, tmp_path):
    media, settings, whisper = _limited(monkeypatch, tmp_path, fits=math.inf, limit_s=7)
    result = tr.transcribe(media, settings)
    assert result.stopped == Stopped(7.0, "length") and result.segments[-1].start <= 6
    count = len(whisper.heard)
    assert tr.transcribe(media, settings) == result and len(whisper.heard) == count, "from the cache"
    more = tr.transcribe(media, Settings(cache_dir=settings.cache_dir, max_duration_s=60))
    assert more.stopped is None and len(more.segments) > len(result.segments), "made anew when the setting allows more"


def test_a_shorter_limit_for_links_does_not_cut_own_files_short():
    assert Settings(Path("cache"), max_duration_s=20 * 60).longest_sound_s == 12 * 3600
    assert Settings(Path("cache"), max_duration_s=24 * 3600).longest_sound_s == 24 * 3600
    assert Settings(Path("cache"), max_duration_s=20 * 60, from_link=True).longest_sound_s == 20 * 60 + 10


def test_what_the_memory_cut_short_is_not_kept(small_pieces, monkeypatch, tmp_path):
    media, settings, _ = _limited(monkeypatch, tmp_path, fits=7, limit_s=60)
    assert tr.transcribe(media, settings).stopped == Stopped(7.0, "memory")
    monkeypatch.setattr(long_audio, "seconds_that_fit", lambda _needed: 100)
    result = tr.transcribe(media, settings)
    assert result.stopped is None and result.segments[-1].start >= 8
    monkeypatch.setattr(tr, "_model", lambda _settings: pytest.fail("not from the cache"))
    assert tr.transcribe(media, settings) == result


def test_a_recording_that_turns_out_too_long_for_the_memory_says_where_it_stops(small_pieces, monkeypatch, tmp_path):
    media, settings, _ = _limited(monkeypatch, tmp_path, fits=100, limit_s=60)
    monkeypatch.setattr(long_audio, "UNWATCHED_S", 7.0)
    fits = [100, 8]
    monkeypatch.setattr(long_audio, "seconds_that_fit", lambda _needed, held=0: fits[bool(held)])
    seconds, do = [], helper.Helper.do

    def told(self, job, *rest):  # a second at a time
        for result, data in do(self, job, *rest):
            for begin in range(0, len(data), 4 * SR):
                seconds.append(begin)
                yield result, data[begin : begin + 4 * SR]

    monkeypatch.setattr(helper.Helper, "do", told)
    result = tr.transcribe(media, settings)
    assert result.stopped == Stopped(8.0, "memory") and result.segments[-1].start < 8
    assert len(seconds) == 8, "reading on to the end of twelve hours takes a minute"
    fits[1] = 100
    result = tr.transcribe(media, settings)
    assert result.stopped is None and result.segments[-1].start >= 8


def test_a_model_that_does_not_fit_is_not_loaded(monkeypatch, tmp_path):
    """Linux ends a process that takes too much, without a word: 4 h with a limit of 2 GB brought no answer at all."""
    media, settings, _ = _limited(monkeypatch, tmp_path, fits=0, limit_s=60)
    monkeypatch.setattr(tr, "_model", lambda _settings: pytest.fail("loads the model"))
    monkeypatch.setattr(tr, "load_audio", lambda *_: pytest.fail("reads the sound"))
    with pytest.raises(MemoryError, match="'small' does not fit"):
        tr.transcribe(media, settings)


def test_starting_the_server_does_not_load_faster_whisper():
    """It takes seconds to import, and a client waits for the server to answer."""
    code = "import sys, reel_lens.server, reel_lens.long_audio; sys.exit('faster_whisper' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
