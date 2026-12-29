"""Whether the subtitles a site has for a video say what is spoken in it, so that Whisper need not write it down.

Whisper takes minutes for a long video on a CPU, and many videos have a text already. That text can be better
than Whisper's, but it can also be a translation, notes on a video without speech, the text of another cut, or
out of step with the sound, and a site doesn't say which. So Whisper listens to a few short places, and the
subtitles are taken only if they say the same words at the same time there and leave no speech out. In every
other case Whisper transcribes the video as if there were none.
"""

from __future__ import annotations

import math
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

# A place Whisper listens to, in seconds. Whisper works in windows of 30 s, so shorter ones save little.
PLACE_S = 20.0
# One place per this many seconds of video, but at least and at most so many.
PLACE_EVERY_S = 600.0
PLACES = (3, 12)
# Fewer words than this in a place say nothing about the subtitles.
ENOUGH_WORDS = 8
# Share of the words Whisper heard that the subtitles have too, on average and in the worst place. Of 114 videos not
# used to choose these, 32 had subtitles that fit, with 8.1 % word errors against 7.3 % in the text of Whisper small.
AGREE, AGREE_WORST = 0.85, 0.75
# How far the subtitles may be ahead of the sound or behind it.
OFFSET_S = 1.5
# Share of the speech with text on it, each line taken a second longer at both ends.
COVERED = 0.95
COVER_SLACK_S = 1.0
# A line stands for speech only as long as its words may take: a title of five words left standing for half a minute
# hid 120 words nobody wrote down (a real file, in which about an eighth of the speech had no text).
LINE_S, WORD_S = 2.0, 0.6
# Share of the subtitles' own words per second of speech that every PLACE_S with at least THIN_SPEECH_S of speech must
# have. Less means that somebody speaks there whose words nobody wrote down.
THIN, THIN_SPEECH_S, THIN_STEP_S = 0.5, 8.0, 5.0
# Share of the words that may stand where nobody speaks, up to SILENT_SLACK_S away. In 19 real files that fit it was
# 1.5 % at most. Text there is never compared with anything, so it could be whatever somebody wants a reader to believe.
SILENT, SILENT_SLACK_S = 0.05, 2.0
# More lines or words than this per second nobody speaks (Japanese is written with about 8 characters a second). A
# file made to keep the comparison busy ends here.
MOST_PER_S = 20
# Subtitles this far from a place are compared with it.
MARGIN_S = 8.0

# Descriptions of sounds, speakers' marks: [Music], >>. A whole sentence in square brackets counts like any other, and so
# does everything in round ones: in real files they hold what somebody says in passing, "(that's Return On Investment)".
_NOT_SPOKEN = re.compile(r"\[[^\[\]]{0,30}\]|♪|♫|>>")
# Symbols and invisible characters that belong to a text: 20 °C, and the two that shape Persian and Indian words.
_KEPT = "°\u200c\u200d"
# Marks for another look of the character before them, such as a coloured heart.
_VARIANT = re.compile("[\ufe00-\ufe0f\U000e0100-\U000e01ef]")
# Scripts that write no spaces between words: every character counts as a word.
_NO_SPACES = re.compile("[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")
# A word, or this much of a text without spaces: in small pieces it takes little memory.
_PIECE = re.compile(r"\S{1,1000}")


class Line(Protocol):
    start: float
    end: float
    text: str


class Subtitles(Protocol):
    language: str | None
    lines: Sequence[Line]


@dataclass(frozen=True)
class Heard:
    """What Whisper heard in one place: words with the time of their middle, and the language."""

    words: list[tuple[float, str]]
    language: str | None = None


def spoken(text: str) -> str:
    """What the transcript takes from a subtitle: the text without descriptions of sounds, symbols and invisible
    characters. words() leaves them out of the comparison with the sound, even where Whisper listens, so a sentence cut
    into short brackets or written in flag letters would be read as said in the video."""
    return " ".join("".join(map(_shown, _NOT_SPOKEN.sub(" ", text))).split())


def _shown(char: str) -> str:
    kind = unicodedata.category(char)
    if char.isspace() or char in _KEPT:
        return char
    if kind == "So":  # some stand for letters, which words() compares: № is No
        letters = any(unicodedata.category(part)[0] in "LN" for part in unicodedata.normalize("NFKC", char))
        return char if letters else " "
    return "" if kind[0] == "C" or _VARIANT.match(char) else char


def words(text: str, most: float = math.inf) -> list[str]:
    """The spoken words of a text, without case, punctuation and descriptions of sounds. Ends soon after `most`."""
    found: list[str] = []
    for piece in _PIECE.finditer(spoken(text)):
        kept = []
        for char in unicodedata.normalize("NFKC", piece[0]).casefold():
            if unicodedata.category(char)[0] in "LNM" or char.isspace():
                kept.append(char)
            elif char not in "'’":  # don't is one word
                kept.append(" ")
        for word in "".join(kept).split():
            found += list(word) if _NO_SPACES.search(word) else [word]
        if len(found) > most:
            break
    return found


def places(speech: Sequence[tuple[float, float]], duration: float, lines: Sequence[Line]) -> list[float]:
    """Where to listen: first where the subtitles have the least text for the speech, because that is where they
    would leave something out, then the place with the most speech in each of a few equal parts of the video."""
    count = min(max(math.ceil(duration / PLACE_EVERY_S), PLACES[0]), PLACES[1])
    chosen = []
    for n in range(count):
        low, high = duration * n / count, duration * (n + 1) / count
        # A place that begins with speech has the most, or ends the part.
        starts = [min(max(start, low), high - PLACE_S) for start, end in speech if end > low and start < high]
        most, at = max(((_overlap(speech, s, s + PLACE_S), -s) for s in starts if s >= low), default=(0.0, 0.0))
        if most > 0:
            chosen.append(-at)
    thin = thinnest(lines, speech)
    if thin is None:
        return chosen
    return [thin[1], *(start for start in chosen if abs(start - thin[1]) >= PLACE_S)]


def thinnest(lines: Sequence[Line], speech: Sequence[tuple[float, float]]) -> tuple[float, float] | None:
    """Where the subtitles have the least text for the speech: the share of their own pace there, and its start."""
    said = [at for at, _ in _timed(lines)]

    def count(low: float, high: float) -> int:
        return bisect_right(said, high + COVER_SLACK_S) - bisect_left(said, low - COVER_SLACK_S)

    if not said or not speech:
        return None
    pace = len(said) / sum(end - start for start, end in speech)
    starts = [n * THIN_STEP_S for n in range(int(max(0.0, speech[-1][1] - PLACE_S) / THIN_STEP_S) + 1)]
    spoken = [(start, _overlap(speech, start, start + PLACE_S)) for start in starts]
    return min(((count(at, at + PLACE_S) / (pace * s), at) for at, s in spoken if s >= THIN_SPEECH_S), default=None)


def _overlap(spans: Sequence[tuple[float, float]], low: float, high: float) -> float:
    return sum(max(0.0, min(end, high) - max(start, low)) for start, end in spans)


def misfit(lines: Sequence[Line], heard: Iterable[Heard], speech: Sequence[tuple[float, float]]) -> str | None:
    """Why the subtitles can't stand in for a transcription, or None if they can. Takes no more of `heard` than it
    needs, because each place costs seconds of listening."""
    if not speech:
        return "nobody speaks in the video"
    most = MOST_PER_S * (speech[-1][1] + MARGIN_S)
    if len(lines) > most:
        return "they have more lines than anyone can speak"
    said = _said(lines, most)
    total = sum(len(text) for _, _, text in said)
    if total > most:
        return "they have more words than anyone can speak"
    if any(len(text) > MOST_PER_S * (end - start + 1) for start, end, text in said):
        return "a line has more words than anyone can speak"
    silent, ends = 0, [end + SILENT_SLACK_S for _, end in speech]
    for start, end, text in said:
        n = bisect_right(ends, start)  # the first speech that is not over yet
        if n == len(speech) or speech[n][0] - SILENT_SLACK_S >= end:
            silent += len(text)
    if silent > SILENT * total:
        return "they have text where nobody speaks"
    written = texts(lines)
    covered = sum(_overlap(written, start, end) for start, end in speech) / sum(end - start for start, end in speech)
    if covered < COVERED:
        return f"they leave out speech ({covered:.0%} covered)"
    share, at = thinnest(lines, speech) or (1.0, 0.0)
    if share < THIN:
        return f"they leave out speech ({share:.0%} of their usual words at {at:.0f} s)"
    timed = _timed(lines)
    agreed = []
    for place in heard:
        if len(place.words) < ENOUGH_WORDS:
            continue
        low, high = place.words[0][0] - MARGIN_S, place.words[-1][0] + MARGIN_S
        share, offset = _compare(place.words, [word for word in timed if low <= word[0] <= high])
        at = f"at {place.words[0][0]:.0f} s"
        if share < AGREE_WORST:
            return f"{share:.0%} of the words fit {at}"
        if abs(offset) > OFFSET_S:
            return f"they are {offset:+.1f} s off {at}"
        agreed.append(share)
    if len(agreed) < 2:
        return "there is too little speech to compare"
    if sum(agreed) / len(agreed) < AGREE:
        return f"{sum(agreed) / len(agreed):.0%} of the words fit"
    return None


def _said(lines: Sequence[Line], most: float = math.inf) -> list[tuple[float, float, list[str]]]:
    """Start, end and words of each line that has any, in order. It ends when its words can have been said.
    With more than `most` words together, the rest is left out."""
    said = []
    for line in lines:
        said.append((line.start, line.end, words(line.text, most)))
        most -= len(said[-1][2])
        if most < 0:
            break
    return sorted((start, min(end, start + LINE_S + WORD_S * len(text)), text) for start, end, text in said if text)


def _timed(lines: Sequence[Line]) -> list[tuple[float, str]]:
    """The words, each at its time in its line."""
    said = _said(lines)
    return sorted((s + (e - s) * (n + 0.5) / len(text), word) for s, e, text in said for n, word in enumerate(text))


def texts(lines: Sequence[Line]) -> list[tuple[float, float]]:
    """Where the subtitles have text for speech."""
    spans: list[tuple[float, float]] = []
    for start, end, _ in _said(lines):
        start, end = start - COVER_SLACK_S, end + COVER_SLACK_S
        if spans and start <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(spans[-1][1], end))
        else:
            spans.append((start, end))
    return spans


def _compare(heard: Sequence[tuple[float, str]], said: Sequence[tuple[float, str]]) -> tuple[float, float]:
    """The share of the heard words that the subtitles have, in order, and the median time they are later.

    The edit distance, with subtitles before and after the place for free: added, missing and other words count.
    """
    rows = [[0] * (len(said) + 1)]
    for n, (_, word) in enumerate(heard, start=1):
        above, row = rows[-1], [n]
        for m, (_, other) in enumerate(said, start=1):
            row.append(min(above[m] + 1, row[-1] + 1, above[m - 1] + (word != other)))
        rows.append(row)
    m = min(range(len(said) + 1), key=rows[-1].__getitem__)
    wrong, n, later = rows[-1][m], len(heard), []
    while n and m:
        other = heard[n - 1][1] != said[m - 1][1]
        if rows[n][m] == rows[n - 1][m - 1] + other:
            if not other:
                later.append(said[m - 1][0] - heard[n - 1][0])
            n, m = n - 1, m - 1
        elif rows[n][m] == rows[n - 1][m] + 1:
            n -= 1
        else:
            m -= 1
    later.sort()
    return max(0.0, 1 - wrong / len(heard)), later[len(later) // 2] if later else 0.0
