"""Several parts of a long recording are heard at a time: same text, same order, never cut where someone speaks."""

import threading
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from reel_lens import background, doctor, long_audio, streams
from reel_lens import transcribe as tr
from reel_lens.config import Settings

RATE = long_audio.SAMPLE_RATE
HOW_MANY, MODEL = streams.how_many, tr._model  # before anything replaces them


def _recording(seconds, *pauses):
    """Someone speaks all the time except in the pauses (start, end). The value of a sample is the voice check's answer."""
    audio = np.full(round(seconds * RATE), 0.9, dtype=np.float32)
    for start, end, *left in pauses:
        audio[round(start * RATE) : round(end * RATE)] = left[0] if left else 0.0
    return audio


@pytest.fixture(autouse=True)
def voice_check(monkeypatch):
    """Silero's interface on _recording(): runs of samples over the threshold, joined over shorter pauses."""
    import faster_whisper.vad

    seen = []

    def voices(audio, options):
        seen.append(options)
        threshold = getattr(options, "threshold", None) or options.onset  # faster-whisper 1.1.0
        spoken = np.flatnonzero(audio >= threshold)
        if not len(spoken):
            return []
        breaks = np.flatnonzero(np.diff(spoken) > options.min_silence_duration_ms * RATE // 1000)
        starts = [spoken[0], *spoken[breaks + 1]]
        ends = [*spoken[breaks] + 1, spoken[-1] + 1]
        return [{"start": int(a), "end": int(b)} for a, b in zip(starts, ends)]

    monkeypatch.setattr(faster_whisper.vad, "get_speech_timestamps", voices)
    return seen


# --- where to cut ---


def _cuts(audio, begin=0):
    """Where the parts begin, in seconds, without the first."""
    parts = list(long_audio.parts(audio, begin * RATE))
    assert parts[0][0] == begin * RATE and parts[-1][1] == len(audio)
    assert [end for _start, end in parts[:-1]] == [start for start, _end in parts[1:]], "nothing left out, nothing twice"
    return [start / RATE for start, _end in parts[1:]]


@pytest.fixture
def short_parts(monkeypatch):
    """100 s make two parts, and a cut may move by 20 s."""
    monkeypatch.setattr(long_audio, "SHORTEST_PART_S", 40.0)


def test_the_cut_is_in_the_middle_of_the_longest_pause_around_its_place(short_parts):
    assert _cuts(_recording(100, (45, 45.7), (52, 53.2), (60, 60.9))) == [pytest.approx(52.6, abs=0.01)]


def test_a_pause_out_of_reach_is_not_taken(short_parts):
    assert _cuts(_recording(100, (29, 29.9))) == []


def test_without_a_pause_that_is_long_and_silent_enough_nothing_is_cut(short_parts):
    """Someone talks in the background, or loud music covers the voice: the voice check is then not sure of a pause."""
    assert _cuts(_recording(100)) == []
    assert _cuts(_recording(100, (50, 50.4))) == []
    assert _cuts(_recording(100, (49, 52, 0.25))) == [], "Whisper's own filter would call this a pause"
    assert _cuts(_recording(100, (49, 52, 0.15))) == [pytest.approx(50.5, abs=0.01)]


def test_the_first_second_of_the_search_is_no_pause(short_parts):
    """The voice check starts anew there and does not hear at once that somebody is in the middle of a word."""
    assert _cuts(_recording(100, (30, 31.4))) == [], "0.4 s of it are left"
    assert _cuts(_recording(100, (30, 32))) == [pytest.approx(31.5, abs=0.01)]


def test_how_many_parts():
    """Four threads have work with four parts and with two, not with three. Much shorter parts would cost exactness."""
    for seconds, count in ((149, 1), (150, 2), (299, 2), (300, 4), (600, 4)):
        cuts = _cuts(_recording(seconds, *((t, t + 0.8) for t in range(5, seconds, 5))))
        parts = np.diff([0, *cuts, seconds])
        assert len(parts) == count and parts.max() <= 150 + 2 * long_audio.PART_REACH_S


def test_one_place_without_a_pause_makes_a_longer_part_only():
    assert _cuts(_recording(480, (120, 121), (360, 361))) == [pytest.approx(120.5, abs=0.01), pytest.approx(360.5, abs=0.01)]


def test_a_part_gets_no_longer_than_a_piece():
    """Whisper's memory grows with it. Where nobody pauses, the quietest moment has to do, as without parts."""
    audio = _recording(1300)
    assert _cuts(audio) == [end / RATE for _start, end in long_audio.pieces(audio)][:-1]


def test_parts_go_on_behind_what_was_heard():
    audio = _recording(700, *((t, t + 0.8) for t in range(10, 700, 10)))
    cuts = _cuts(audio, begin=333)
    assert len(cuts) == 3 and cuts[0] == pytest.approx(333 + 367 / 4, abs=31)


def test_half_precision_sound_reaches_the_voice_check_as_it_wants_it(monkeypatch):
    import faster_whisper.vad

    types = []
    monkeypatch.setattr(faster_whisper.vad, "get_speech_timestamps", lambda audio, _options: types.append(audio.dtype) or [])
    list(long_audio.parts(_recording(300).astype(np.float16)))
    assert set(types) == {np.dtype(np.float32)}


def test_the_first_words_wait_for_no_voice_check_of_the_whole(voice_check):
    """That of a three hour recording takes half a minute."""
    parts = long_audio.parts(_recording(3600, *((t, t + 0.8) for t in range(10, 3600, 10))))
    next(parts)
    assert len(voice_check) <= 2


# --- how many at a time ---

SMALL = 484 * 2**20
GB = 2**30


@pytest.fixture
def computer(monkeypatch):
    monkeypatch.setattr(streams, "how_many", HOW_MANY)
    monkeypatch.setattr(streams.sys, "platform", "linux")

    def have(cores=4, free=None, total=None):
        monkeypatch.setattr(streams, "cores", lambda: cores)
        monkeypatch.setattr(long_audio, "free_memory", lambda swap: free if not swap else 100 * GB)
        monkeypatch.setattr(doctor, "_memory", lambda: total)

    return have


def test_other_work_takes_a_thread_for_each_core_and_only_the_memory_there_is(computer):
    for cores, free, runs in ((1, 8, 1), (3, 8, 3), (16, 8, 4), (4, 2.6, 2), (4, 2.3, 1), (4, 1, 1)):
        computer(cores, free=round(free * GB))
        assert streams.at_once(300 * 2**20) == runs, (cores, free)


def test_work_that_crashes_without_memory_wants_to_know_that_there_is_some(computer, monkeypatch):
    for free, room in ((3, True), (2.9, False), (0.1, False), (None, False)):
        computer(free=free and int(free * GB), total=64 * GB)
        assert streams.room_for(GB) is room, free
    monkeypatch.setattr(streams.sys, "platform", "win32")
    for has, room in (((8 * GB, 3 * GB), True), ((64 * GB, int(2.9 * GB)), False), (None, False)):
        monkeypatch.setattr(doctor, "windows_memory", lambda has=has: has)
        assert streams.room_for(GB) is room, has
    monkeypatch.setattr(streams.sys, "platform", "darwin")
    for total, room in ((4 * GB, True), (3 * GB, False), (None, False)):
        computer(total=total)
        monkeypatch.setattr(streams.sys, "platform", "darwin")
        assert streams.room_for(GB) is room, "macOS never says what is free: a quarter of all"


def test_as_many_at_a_time_as_cores_up_to_four(computer):
    for cores, runs, threads in ((1, 1, 1), (2, 2, 1), (3, 2, 1), (4, 4, 1), (16, 4, 1)):
        computer(cores, free=8 * GB)
        assert (streams.how_many(SMALL, loaded=False), streams.threads(runs)) == (runs, threads)
    assert streams.threads(2) == 2, "two parts on four cores"


def test_fewer_where_the_memory_is_short(computer):
    """A run that takes too much of it ends the whole server on Linux, without a word."""
    others = 2 * GB + long_audio.SHORT_BYTES
    for models, runs in ((0, 1), (1.9, 1), (2, 2), (3.9, 2), (4, 4)):
        computer(free=others + int(models * SMALL))
        assert streams.how_many(SMALL, loaded=False) == runs
    computer(free=others + SMALL)
    assert streams.how_many(SMALL, loaded=True) == 2, "a model that is loaded needs no more room"
    computer(free=10 * GB)
    assert streams.how_many(3 * GB, loaded=False) == 2, "a large model takes more for each run"
    computer(free=0)
    assert streams.how_many(SMALL, loaded=True) == 1


def test_a_small_computer_with_other_programs_open(computer):
    """8 GB, of which 2 to 3 are free, are no place for several runs. And where there are several, a second server that
    begins at the same moment has room for as many: with the model small, two take up to 1.7 GB and four 2.3."""
    for free, runs in ((2, 1), (3, 1), (3.6, 2), (4.3, 2), (4.5, 4)):
        computer(free=int(free * GB), total=8 * GB)
        assert streams.how_many(SMALL, loaded=False) == runs


def test_windows_tells_what_is_free(computer, monkeypatch):
    computer(free=None, total=32 * GB)
    monkeypatch.setattr(streams.sys, "platform", "win32")
    for free, runs in ((3.6, 2), (8, 4)):
        monkeypatch.setattr(doctor, "windows_memory", lambda free=free: (32 * GB, int(free * GB)))
        assert streams.how_many(SMALL, loaded=False) == runs
    monkeypatch.setattr(doctor, "windows_memory", lambda: None)
    assert streams.how_many(SMALL, loaded=False) == 4, "a quarter of all where it does not"


def test_a_quarter_of_the_memory_where_nobody_tells_what_is_free(computer):
    """macOS."""
    for total, runs in ((16 * GB, 4), (8 * GB, 2), (4 * GB, 1), (None, 1)):
        computer(total=total)
        assert streams.how_many(SMALL, loaded=False) == runs


def test_one_at_a_time_with_a_model_of_unknown_size(computer):
    computer(free=64 * GB)
    assert streams.how_many(0, loaded=True) == 1


def test_only_the_cores_this_process_may_use_count(monkeypatch):
    """A container or `taskset` can leave it two of many."""
    monkeypatch.delenv("OMP_NUM_THREADS", raising=False)
    monkeypatch.setattr(streams.os, "cpu_count", lambda: 64)
    monkeypatch.setattr(streams.os, "sched_getaffinity", lambda _pid: {3, 7}, raising=False)
    assert streams.cores() == 2
    monkeypatch.delattr(streams.os, "sched_getaffinity")  # Windows, macOS
    assert streams.cores() == 64
    monkeypatch.setattr(streams.os, "cpu_count", lambda: None)
    assert streams.cores() == 1


def test_a_limit_of_threads_the_user_set_counts(monkeypatch):
    monkeypatch.delenv("OMP_NUM_THREADS", raising=False)
    usable = streams.cores()
    assert usable >= 1
    monkeypatch.setenv("OMP_NUM_THREADS", "1")
    assert streams.cores() == 1
    for no_limit in ("0", "", "4,2", "many", "9999"):
        monkeypatch.setenv("OMP_NUM_THREADS", no_limit)
        assert streams.cores() == usable


# --- several at a time, in order ---


def _threads():
    return [t for t in threading.enumerate() if t.name.startswith("reel-lens stream")]


def _within(seconds, function):
    """function(), but a test that would wait for ever fails."""
    result = []
    thread = threading.Thread(target=lambda: result.append(function()), daemon=True)
    thread.start()
    thread.join(seconds)
    assert result, f"no end within {seconds} s"
    return result[0]


def test_items_come_in_order_and_as_soon_as_they_can():
    got_first, second_done = threading.Event(), threading.Event()

    def hear(part):
        if part == "a":
            time.sleep(0.05)
        else:
            assert got_first.wait(10)
        yield f"{part}1"
        if part == "a":
            assert got_first.wait(10) and second_done.wait(10), "the second part runs meanwhile"
        yield f"{part}2"
        if part == "b":
            second_done.set()

    items = streams.in_order("abc", hear, 2)
    assert _within(5, lambda: next(items)) == "a1", "it must not wait for the end of its part or for another one"
    got_first.set()
    assert _within(5, lambda: list(items)) == ["a2", "b1", "b2", "c1", "c2"]
    assert not _threads()


def test_one_at_a_time_begins_nothing_before_it_is_asked_for():
    """Regression: a thread of its own went on with the next part while somebody still looked at the last one."""
    begun = []
    items = streams.in_order("abc", lambda part: begun.append(part) or [part, part.upper()], 1)
    assert not begun and next(items) == "a" and not _threads()
    time.sleep(0.05)
    assert begun == ["a"] and list(items) == ["A", "b", "B", "c", "C"]


def test_a_part_without_items_holds_nothing_up():
    said, got = threading.Event(), threading.Event()

    def hear(part):
        if part == 0:
            assert said.wait(10)
            time.sleep(0.05)
        if part == 1:
            yield "b"
            said.set()
        if part >= 2:
            assert got.wait(10)

    items = streams.in_order(range(4), hear, 2)
    assert _within(5, lambda: next(items)) == "b"
    got.set()
    assert _within(5, lambda: list(items)) == []


def test_the_parts_may_take_their_time():
    """Finding the next cut does: one thread at a time looks for it, and the end of the parts comes late too."""

    def parts():
        for number in range(6):
            time.sleep(0.02)
            yield number
        time.sleep(0.1)

    assert _within(5, lambda: list(streams.in_order(parts(), lambda part: [part], 2))) == list(range(6))


@pytest.mark.parametrize("count", [2, 4])
def test_never_more_at_a_time_than_asked_for(count):
    running, most, guard, all_run = 0, 0, threading.Lock(), threading.Barrier(count)

    def hear(part):
        nonlocal running, most
        with guard:
            running += 1
            most = max(most, running)
        if part < count:
            all_run.wait(10)  # as many as asked for, also where a thread takes long to begin
        time.sleep(0.02)
        with guard:
            running -= 1
        yield part

    assert list(streams.in_order(range(7), hear, count)) == list(range(7))
    assert most == count


def test_an_error_in_the_search_for_the_next_part_ends_all():
    def parts():
        yield 0
        raise RuntimeError("voice check")

    with pytest.raises(RuntimeError, match="voice check"):
        list(streams.in_order(parts(), lambda part: [part], 2))
    assert not _threads()


def test_after_an_error_the_parts_before_it_are_heard_to_their_end():
    """They took minutes, and the run that goes on in another way then need not hear them again."""
    started, all_run, failed = [], threading.Barrier(3), threading.Event()

    def hear(part):
        started.append(part)
        all_run.wait(10)
        if part == 1:
            yield "b"
            failed.set()
            raise MemoryError("no room")
        assert failed.wait(10)
        for n in range(3 if part == 0 else 1000):
            time.sleep(0.05)
            yield f"{part}{n}"

    items, got = streams.in_order(range(9), hear, 3), []
    with pytest.raises(MemoryError, match="no room"):
        _raised_within(5, lambda: got.extend(items) or None)
    assert [item for item in got if item != "b"] == ["00", "01", "02"]
    assert not _threads() and sorted(started) == [0, 1, 2], "no other part begins, and those behind it end"


@pytest.mark.parametrize("fails_first", [1, 2])
def test_of_two_errors_the_one_in_the_earlier_part_counts(fails_first):
    """Else the parts before the later one would never be complete, and the call would wait for ever."""
    all_run, failed, both = threading.Barrier(3), threading.Event(), threading.Event()

    def hear(part):
        all_run.wait(10)
        if part == 0:
            assert both.wait(10)
            time.sleep(0.1)
            yield "a"
            return
        if part != fails_first:
            assert failed.wait(10)
            threading.Timer(0.1, both.set).start()
            time.sleep(0.05)
        else:
            threading.Timer(0.05, failed.set).start()
        raise MemoryError(f"no room for part {part}")
        yield

    items, got = streams.in_order(range(9), hear, 3), []
    with pytest.raises(MemoryError, match="no room for part 1"):
        _raised_within(5, lambda: got.extend(items) or None)
    assert got == ["a"] and not _threads()


@pytest.mark.parametrize("error", [True, False])
def test_no_part_begins_after_an_error_or_the_end(error):
    started, second_runs, go_on = [], threading.Event(), threading.Event()

    def hear(part):
        started.append(part)
        if part == 0:
            assert second_runs.wait(10)
            if error:
                threading.Timer(0.2, go_on.set).start()
                raise MemoryError("no room")
            yield "a"
            assert go_on.wait(10)
        else:
            second_runs.set()
            assert go_on.wait(10)

    items = streams.in_order(range(5), hear, 2)
    if error:
        with pytest.raises(MemoryError):
            _raised_within(5, lambda: next(items))
    else:
        assert next(items) == "a"
        threading.Timer(0.2, go_on.set).start()  # not before, else the next part can begin while the item is on its way
        items.close()
    assert not _threads() and sorted(started) == [0, 1]


def _raised_within(seconds, function):
    def run():
        try:
            return function()
        except BaseException as exc:
            return exc

    result = _within(seconds, run)
    if isinstance(result, BaseException):
        raise result


@pytest.mark.parametrize("room", [0, 1, 3])
def test_with_no_room_for_all_threads_the_others_do_the_work(monkeypatch, room):
    """Regression: a thread that could not start ended all of it, and what the others read from was closed under them."""
    begun, start = [], threading.Thread.start

    def there_may_be_no_room(thread):
        if len(begun) == room:
            raise RuntimeError("can't start new thread")
        begun.append(thread)
        start(thread)

    monkeypatch.setattr(threading.Thread, "start", there_may_be_no_room)
    assert list(streams.in_order(range(9), lambda part: (part, -part), 4)) == [n for part in range(9) for n in (part, -part)]
    assert len(begun) == room and not any(thread.is_alive() for thread in begun)


def test_who_stops_early_leaves_no_thread_behind():
    def hear(part):
        for n in range(1000):
            time.sleep(0.01)
            yield n

    items = streams.in_order(range(5), hear, 2)
    next(items)
    began = time.monotonic()
    items.close()
    assert not _threads() and time.monotonic() - began < 5


# --- in the transcription ---


class Whisper:
    """Hears a line in every 10 s of the audio it gets, and does with it what a test wants (`before`)."""

    def __init__(self):
        self.calls, self.before = [], lambda audio, second: None
        self.found = lambda seconds: ("de", seconds)  # the language and the seconds of speech in a part
        self.options = []

    def transcribe(self, audio, language=None, **options):
        self.calls.append((round(len(audio) / RATE, 1), language, options["condition_on_previous_text"]))
        self.options.append(options)

        def lines():
            for second in range(0, round(len(audio) / RATE), 10):
                self.before(audio, second)
                words = [SimpleNamespace(start=second + 0.5, end=second + 3.0, word="w")] if options["word_timestamps"] else None
                yield SimpleNamespace(start=second + 0.5, end=second + 3.0, text="w", words=words, avg_logprob=-0.1)

        found, speech = self.found(len(audio) / RATE)
        return lines(), SimpleNamespace(language=language or found, language_probability=0.9, duration_after_vad=speech)


CPU = Settings(cache_dir=Path("unused"), whisper_device="cpu")
TALK = _recording(700, *((t, t + 1) for t in range(20, 700, 20)))  # two pieces


@pytest.fixture
def parts():
    """TALK's, in seconds. The voice check of the test is asked, so not before the test."""
    parts = [(end - start) / RATE for start, end in long_audio.parts(TALK)]
    assert len(parts) >= 5
    return parts


@pytest.fixture
def whisper(monkeypatch):
    fake = Whisper()
    monkeypatch.setattr(tr, "_model", lambda _settings: fake)
    monkeypatch.setattr(streams, "how_many", lambda *_, **__: 4)
    return fake


def _hear(audio=TALK, settings=CPU, progress=None, language=None):
    token = tr.following.set(progress)
    try:
        return tr._run_in_pieces(settings, audio, language)
    finally:
        tr.following.reset(token)


def _is_whole(lines, seconds=700):
    """In order, with a line about every 10 s."""
    starts = [0.0, *(line.start for line in lines), float(seconds)]
    assert starts == sorted(starts) and np.diff(starts).max() < 13 and all(line.end == line.start + 2.5 for line in lines)


def test_a_long_recording_is_heard_in_parts_with_the_times_of_the_whole(whisper, parts):
    lines, found = _hear()
    _is_whole(lines)
    assert found.language == "de" and [length for length, *_ in whisper.calls] == pytest.approx(parts, abs=0.1)
    assert {language for _, language, _ in whisper.calls[1:]} == {"de"}, "the others take the language of the first"
    assert not any(own_lines for *_, own_lines in whisper.calls)


def test_the_text_so_far_has_no_gap_and_the_pace_counts_all_parts(whisper, parts):
    """The later parts are heard before the first. Their text would look as if nobody had spoken before."""
    first_may_go_on = threading.Event()
    whisper.before = lambda audio, second: second == 10 and audio[0] == 0.5 and first_may_go_on.wait(10)
    talk = TALK.copy()
    talk[0] = 0.5  # marks the first part
    progress = tr.Progress()
    run = threading.Thread(target=lambda: _hear(talk, progress=progress))
    run.start()
    try:
        until = time.monotonic() + 10
        # The later parts can be done before anybody has taken the first line.
        while (not progress.segments or progress.ahead() < 699.9 - parts[0]) and time.monotonic() < until:
            time.sleep(0.01)
        assert [line.start for line in progress.segments] == [0.5]
        assert progress.ahead() == pytest.approx(700 - parts[0]), "every part but the one the text is in"
        assert background._so_far(progress, CPU).ahead == progress.ahead()
    finally:
        first_may_go_on.set()  # else the tests after this one meet its thread
        run.join(10)
    _is_whole(progress.segments)
    assert progress.ahead() == 0 and progress.heard_to == len(TALK)


def test_what_unfinished_parts_have_heard_counts_too(whisper):
    """For the time that is left. A part can take minutes."""
    go_on = threading.Event()
    whisper.before = lambda _audio, second: second < 30 or go_on.wait(10)
    progress = tr.Progress()
    run = threading.Thread(target=lambda: _hear(progress=progress))
    run.start()
    until = time.monotonic() + 10
    while (len(progress.segments) < 3 or progress.ahead() < 69) and time.monotonic() < until:
        time.sleep(0.01)
    assert len(progress.segments) == 3 and progress.ahead() == 3 * 23, "23 s of each of the three later parts"
    go_on.set()
    run.join(10)


def test_a_failure_goes_on_piece_by_piece_behind_what_was_heard(whisper, capsys):
    """Several runs need more memory than one."""
    started = []

    def before(audio, second):
        if len(whisper.calls) <= 5 and second == 50 and len(audio) not in started:
            started.append(len(audio))
            if len(started) == 3:
                raise RuntimeError("mkl_malloc: failed to allocate memory")

    whisper.before = before
    progress = tr.Progress()
    lines, _found = _hear(progress=progress)
    _is_whole(lines)
    assert [line.start for line in progress.segments] == [line.start for line in lines], "nothing twice for who follows"
    assert "piece by piece, because several parts at a time failed" in capsys.readouterr().err
    assert sum(length for length, *_ in whisper.calls[-1:]) < 700, "not from the start"


CLIP = _recording(300, *((t, t + 1) for t in range(20, 300, 20)))


def _hear_clip(progress=None, audio=CLIP):
    token = tr.following.set(progress)
    try:
        return tr._run(CPU, audio, None)
    finally:
        tr.following.reset(token)


def test_a_short_recording_is_heard_in_parts_as_it_is_in_one_go(whisper):
    """With word times for the check for missed speech, and with Whisper's own last lines in view."""
    progress = tr.Progress()
    heard, info = _hear_clip(progress)
    assert len(whisper.calls) == 4 and info.language == "de"
    assert all(options["word_timestamps"] and options["condition_on_previous_text"] for options in whisper.options)
    _is_whole([tr._segment(line) for line in heard], 300)
    assert [(word.start, word.end) for line in heard for word in line.words] == [(line.start, line.end) for line in heard]
    assert [line.start for line in progress.segments] == [round(line.start, 2) for line in heard]


def test_a_short_recording_is_heard_in_one_go_after_a_failure(whisper, capsys):
    progress, waiting = tr.Progress(), []

    def before(audio, second):
        if len(audio) == len(CLIP):
            waiting.append(dict(progress.working_on))
        elif second == 50 and len(whisper.calls) == 4:
            raise RuntimeError("mkl_malloc: failed to allocate memory")

    whisper.before = before
    heard, _info = _hear_clip(progress)
    _is_whole([tr._segment(line) for line in heard], 300)
    _is_whole(progress.segments, 300)
    assert waiting and not any(waiting), "nothing of the parts counts as heard any more"
    assert "in one go, because in parts it failed" in capsys.readouterr().err


def test_a_break_costs_only_the_parts_in_work(whisper):
    calm = tr.Progress()
    calm.wanted = lambda: calm.heard_to < 300 * RATE
    with pytest.raises(tr.Abandoned):
        _hear(progress=calm)
    assert not _threads() and calm.kept
    heard_to, before = calm.heard_to, len(whisper.calls)
    rest = calm.rest()
    assert rest.working_on == {}
    rest.wanted = lambda: True
    lines, _found = _hear(progress=rest)
    _is_whole(lines)
    assert sum(length for length, *_ in whisper.calls[before:]) == pytest.approx(700 - heard_to / RATE, abs=0.5)
    assert {language for _, language, _ in whisper.calls[before:]} == {"de"}


def test_nobody_asking_ends_all_runs_at_once(whisper, capsys):
    all_run, asked = threading.Event(), threading.Event()
    talk = TALK.copy()
    talk[0] = 0.5  # marks the first part

    def before(audio, _second):
        if len(whisper.calls) >= 4:
            all_run.set()
        assert all_run.wait(10)
        if audio[0] != 0.5:  # the others are in the middle of theirs when its first line meets nobody
            assert asked.wait(10)
            time.sleep(0.5)

    def wanted():
        asked.set()
        return False

    whisper.before = before
    began = time.monotonic()
    with pytest.raises(tr.Abandoned):
        _hear(talk, progress=tr.Progress(wanted=wanted))
    assert time.monotonic() - began < 5 and not _threads()
    assert len(whisper.calls) <= 5, "and nothing goes on piece by piece"
    assert "failed" not in capsys.readouterr().err


def test_nobody_asking_ends_a_short_recording_too(whisper, capsys):
    whisper.before = lambda _audio, _second: time.sleep(0.05)
    with pytest.raises(tr.Abandoned):
        _hear_clip(tr.Progress(wanted=lambda: False))
    assert "failed" not in capsys.readouterr().err and not _threads()


def test_a_later_part_does_not_tell_the_language_of_the_text_so_far(whisper):
    """Each part is asked when it begins, so the later ones before the text of the first is there."""
    whisper.found = lambda _seconds: ("en", 10) if len(whisper.calls) == 1 else ("de", 100)
    later_ones_began = threading.Event()

    def before(_audio, _second):
        if len(whisper.calls) >= 4:
            later_ones_began.set()
        assert later_ones_began.wait(10)

    whisper.before = before
    spoken, told = tr._Spoken(None), []
    for part in tr._several_at_a_time(CPU, TALK, spoken):
        spoken.learn(part.info)
        told.append(spoken.language)
    assert told[:2] == ["en", "de"]


def test_piece_by_piece_on_a_graphics_card(whisper, parts, monkeypatch):
    import ctranslate2

    cards = 1
    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: cards)
    for device, card, calls in (("cuda", 1, 2), ("auto", 1, 2), ("auto", 0, len(parts))):
        cards = card
        whisper.calls.clear()
        _hear(settings=replace(CPU, whisper_device=device))
        assert len(whisper.calls) == calls


def test_after_a_graphics_card_failed_several_at_a_time_are_used(whisper, parts, monkeypatch):
    import ctranslate2

    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: 1)
    monkeypatch.setattr(tr, "_gpu_unusable", True)
    _hear(settings=replace(CPU, whisper_device="auto"))
    assert len(whisper.calls) == len(parts)


# --- the model for it ---


@pytest.fixture
def loaded(whisper, monkeypatch, tmp_path):
    """How each model was loaded: (threads for a run, runs at a time)."""
    import faster_whisper

    load = SimpleNamespace(models=[], refused=set(), calls=whisper.calls)

    def model(path, *, device, compute_type, cpu_threads=0, num_workers=1):
        if compute_type in load.refused:
            raise ValueError("Requested int8 compute type, but the target device or backend do not support it.")
        load.models.append((cpu_threads, num_workers))
        return whisper

    monkeypatch.setattr(streams, "cores", lambda: 4)  # whatever this computer has
    monkeypatch.setattr(tr, "_model", MODEL)
    monkeypatch.setattr(faster_whisper, "WhisperModel", model)
    monkeypatch.setattr(tr, "ensure_model", lambda name, root: root / name)
    monkeypatch.setattr(tr, "_models", {})
    monkeypatch.setattr(tr, "_transcriptions", 1)
    return load


SHORT = _recording(30)


def test_a_short_clip_gets_the_model_it_always_had(loaded):
    """One run on four threads is faster for it than one on a single thread."""
    for audio in (SHORT, SHORT, TALK, TALK, SHORT):
        _hear(audio) if audio is TALK else tr._run(CPU, audio, None)
    assert loaded.models == [(0, 1), (1, 4), (0, 1)]
    assert len(tr._models) == 1, "two at once would take twice the memory"


def test_the_heaps_are_shared_before_whisper_begins(loaded, monkeypatch):
    """glibc makes no difference to threads that have a heap already."""
    monkeypatch.setattr(long_audio, "share_heaps", lambda: loaded.models.append("shared"))
    _hear(SHORT)
    assert loaded.models == ["shared", (0, 1)]


def test_two_parts_share_the_four_threads(loaded):
    _hear(_recording(700))
    assert loaded.models == [(2, 2)]


def test_the_second_pass_gets_the_model_for_one_run(loaded, monkeypatch):
    """It works on one window after the other."""
    _hear()
    monkeypatch.setattr(tr, "_speech", lambda _audio: [(1.0, 9.0)])
    monkeypatch.setattr(tr, "_languages", lambda *_: ({}, []))
    tr._second_pass(CPU, SHORT, [], "de", time.monotonic() + 60)
    tr._model(CPU)
    assert loaded.models == [(1, 4), (0, 1)]
    _hear()
    monkeypatch.setattr(tr, "_speech", lambda _audio: [])
    tr._second_pass(CPU, SHORT, [], "de", time.monotonic() + 60)
    tr._model(CPU)
    assert loaded.models == [(1, 4), (0, 1), (1, 4)], "nothing was missed, so the model stays"


def test_a_model_another_transcription_uses_is_not_replaced(loaded, monkeypatch):
    tr._run(CPU, SHORT, None)
    monkeypatch.setattr(tr, "_transcriptions", 2)
    loaded.calls.clear()
    _is_whole(_hear()[0])
    assert loaded.models == [(0, 1)] and len(loaded.calls) == 2, "it can only do one run at a time"
    monkeypatch.setattr(tr, "_transcriptions", 1)
    _hear()
    monkeypatch.setattr(tr, "_transcriptions", 2)
    tr._run(CPU, SHORT, None)
    assert loaded.models == [(0, 1), (1, 4)]


def test_another_transcription_that_has_no_model_yet_changes_nothing(loaded, monkeypatch):
    """It is still reading its sound, for example."""
    monkeypatch.setattr(tr, "_transcriptions", 2)
    _hear()
    assert loaded.models == [(1, 4)]


def test_the_model_is_for_several_runs_where_ctranslate2_knows_no_int8_too(loaded):
    """Its Windows on ARM build has none, and the model is then loaded with another compute type."""
    loaded.refused.add("int8")
    _hear()
    assert loaded.models == [(1, 4)]


def test_the_size_of_the_model_and_whether_it_is_loaded_count(loaded, monkeypatch):
    asked = []
    monkeypatch.setattr(streams, "how_many", lambda size, loaded: asked.append((size, loaded)) or 4)
    _hear()
    _hear()
    assert asked == [(483546902, False), (483546902, True)]


def test_a_silent_recording_loads_no_model(loaded):
    lines, found = _hear(np.zeros(700 * RATE, dtype=np.float16))
    assert (lines, found.language, loaded.models) == ([], None, [])
