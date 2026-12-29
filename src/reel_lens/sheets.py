"""A whole long video, or a stretch of one, as many small pictures on a few sheets, the time above each.

Twelve single frames of a video of two hours show a picture every ten minutes, and nobody knows what lies between
them. In December 2026, on five real videos of 89 to 140 minutes that were not used for building this, they came
within a second of 4 of 61 moments people had asked about, and 256 small pictures on four sheets of 35, for 8,000
tokens in Claude instead of 9,300. Of the moments of up to 10 seconds they still had only 8 of 31. A model recognises
places, people, slides and large text in them and then looks at the moment it needs as a single frame, or at a stretch
with the next, closer sheet.

Which pictures are chosen hardly matters in films and reports, their number does. So the stretch is divided into equal
slots, and a keyframe of each slot is taken where there is one, because it decodes on its own: 256 of them in half a
second for two hours of 720p. Only where a slot has none, as in a short stretch, everything since the keyframe before
it is decoded. Of twice as many pictures as fit, those go first that look like the one before and stand for little time.

In a calm video, such as a talk with slides or a screen recording, an error message that stands for a second lies between
two of these looks, and there is room for it on the sheet. So there the search for scenes (frames.pick_scenes) looks too.
"""

from __future__ import annotations

import heapq
import io
import math
import os
import threading
import time
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from .frames import (
    FULL_SCAN_PIXELS,
    NEAR_DUPLICATE,
    PIXEL_DIFF,
    SKIP_MIN_RATE,
    TIME_SEEK,
    Crop,
    SceneSelection,
    _changed,
    _decode_up_to,
    _display_image,
    _fit,
    _prepare,
    _frames_at,
    file_start,
    open_media,
    packets,
    pick_scenes,
    video_stream,
)
from .hdr import as_ordinary
from .log import log

PER_SHEET = 64
FEW = 16  # with no more than this many on each sheet, the pictures are large enough to read a slide
LOOKS = 2  # so many pictures are looked at for each that fits
TICK = 0.1  # times are whole tenths, so that a label, asked for as a single frame, gives the same picture
# Claude counts a token per started 28x28 pixels. Models before Claude 4.7 make a picture smaller that is over 1568 px
# or 1568 tokens, newer ones only from 2576 px on (platform.claude.com/docs/en/build-with-claude/vision, 2026-12-23).
EDGE = 1568
TILE = 28
MAX_TILES = 2016
USUAL_SIDE = 1024  # REEL_LENS_FRAME_MAX_SIDE as it comes; a smaller one makes the sheets smaller too
LARGEST = 384  # the longest side of a picture on a sheet
SHARPER = 1.35
LABEL = 14  # height of the line with the time
GAP = 3
QUALITY = 80
SECONDS = 4.0  # for looking at the pictures; what is missing then lies between two others
THREADS = 4  # each with the file open for itself and a decoder of one thread: 3 times as fast as one with four
THREADS_PIXELS = 2 * 7680 * 4320  # no more in a picture of all of them: four took 3.3 GB in 8K, and two were as fast
KEYFRAMES_FROM = 1.0  # seconds: in shorter slots nobody searches for a keyframe
CALM = 48  # with no more different pictures than this, short moments are searched for
RUN = 32  # slots decoded in one go at most, so that the others get their turn


@dataclass(frozen=True)
class Sheet:
    jpeg: bytes
    width: int
    height: int
    seconds: list[float]  # of its pictures


@dataclass(frozen=True)
class Overview:
    sheets: list[Sheet]
    gap: float  # the longest part of the stretch nobody looked at, `hole` left aside
    hole: tuple[float, float] | None = None  # one that is much longer than it should be
    complete: bool = False  # whether every picture looked at that differs from the one before it is there
    once: tuple[float, ...] = ()  # then, in a calm video: when each came for the first time

    @property
    def longest_gap(self) -> float:
        return max(self.gap, self.hole[1] - self.hole[0] if self.hole else 0.0)


@dataclass
class _Look:
    """One picture: when it came, small enough for a sheet, and as grey pixels for comparing."""

    seconds: float
    until: float  # up to here nothing newer came, as far as it was looked at
    image: object
    grey: object
    scene: bool = False  # from the search for scenes, which compares larger pictures and gives each scene once


def picture_count(sheets: list[Sheet]) -> int:
    return sum(len(sheet.seconds) for sheet in sheets)


def overview(
    path: Path | str,
    start: float,
    end: float,
    sheets: int,
    max_side: int,
    crop: Crop | None = None,
    short: bool = False,
    slowed: float = 1.0,
) -> Overview:
    """The stretch from `start` to `end` seconds as up to `sheets` sheets of up to PER_SHEET pictures. `short`, for a
    whole video: where it is calm, also what stands for a moment only. `slowed` times as much time is allowed for it,
    where the computer does something else besides.

    Raises av.FFmpegError when the file can't be read. No sheet: nothing was decoded in that time.
    """
    most = sheets * PER_SHEET
    size = min(1.0, max(max_side / USUAL_SIDE, 0.5))
    count = max(1, min(most * LOOKS, math.floor((end - start) / TICK)))
    gathering = _Gathering(path, start, end, count, LARGEST * size, crop, slowed)
    looks = gathering.looks()
    if not looks:
        return Overview([], end - start)
    ends, begins = [start, *(look.until for look in looks)], [*(look.seconds for look in looks), end]
    gaps = sorted(zip(ends, begins), key=lambda pair: pair[1] - pair[0])
    second, longest = (after - before for before, after in gaps[-2:])
    # Where the time was too short for all of it, or keyframes are rare, many are long, and none stands out.
    hole = gaps.pop() if longest > max(3 * (end - start) / count, 0.5, 2 * second) else None
    before, after = gaps[-1]
    gap = after - before
    different, found_all = _without_repeats(looks), True
    if calm := short and len(different) <= min(CALM, most - 1):
        looks, scenes = gathering.with_short_moments(min(CALM, most - len(different)))
        different = _without_repeats(looks)
        if scenes and not scenes.coarse:  # it saw every second
            gap, hole = min(gap, 1.0), None
        found_all = not scenes or scenes.scenes == len(scenes.times)
    chosen = _fewer(different, most, start, end)
    pages = min(sheets, math.ceil(len(chosen) / FEW))
    each = math.ceil(len(chosen) / pages)
    parts = [chosen[i : i + each] for i in range(0, len(chosen), each)]
    layout = _layout(each, chosen[0].image.width, chosen[0].image.height, size)
    return Overview(
        [_sheet(part, layout) for part in parts],
        gap,
        hole,
        len(different) <= most and found_all,
        tuple(look.seconds for look in _without_returns(different)) if calm and found_all else (),
    )


# --- Looking --------------------------------------------------------------------------------------


@dataclass
class _Gathering:
    """The pictures of `count` equal slots of a stretch, gathered by a few threads until SECONDS are over."""

    path: Path | str
    start: float
    end: float
    count: int
    side: float
    crop: Crop | None
    slowed: float = 1.0
    found: dict[int, _Look] = field(default_factory=dict)  # by slot
    error: Exception | None = None

    def looks(self) -> list[_Look]:
        self.step = (self.end - self.start) / self.count
        self.deadline = time.monotonic() + SECONDS * self.slowed
        if self.step >= KEYFRAMES_FROM:
            self._work([[slot] for slot in _spread(self.count)], self._keyframe)
        missing = [slot for slot in range(self.count) if slot not in self.found]
        if len(missing) > self.count / 4 or self.step < KEYFRAMES_FROM:
            runs = _runs(missing)
            self._work([runs[i] for i in _spread(len(runs))], self._decoded)
        if not self.found and self.error is not None:
            raise self.error
        return self._in_order()

    def with_short_moments(self, most: int) -> tuple[list[_Look], SceneSelection | None]:
        """The looks with up to `most` moments of the search for scenes, and what it found."""
        import av

        scenes = None
        try:
            if scenes := pick_scenes(self.path, self.end, most, self.slowed):
                rest = scenes.coarse  # with no gap its pictures are evenly spaced, no better than those here
                times = [t for t in scenes.times if not (rest and rest.gap is None and t >= rest.start)]
                with open_media(self.path) as container:
                    stream = video_stream(container)
                    _prepare(stream)
                    deadline = time.monotonic() + SECONDS * self.slowed
                    for slot, (_, frame) in enumerate(_frames_at(container, stream, times), self.count):
                        self._keep(stream, slot, frame, scene=True)
                        if time.monotonic() > deadline:  # keyframes are rare, so each takes long
                            raise TimeoutError("getting its pictures took too long")
        except (av.FFmpegError, OSError, ValueError) as exc:  # TimeoutError is an OSError
            log(f"no search for short moments: {exc!r}")
            scenes = None
        return self._in_order(), scenes

    def _in_order(self) -> list[_Look]:
        looks: list[_Look] = []
        for look in sorted(self.found.values(), key=lambda look: look.seconds):
            if looks and look.seconds == looks[-1].seconds:  # the same picture stands in two slots
                looks[-1].until = max(looks[-1].until, look.until)
                looks[-1].scene |= look.scene
            else:
                looks.append(look)
        return looks

    def _work(self, jobs: list[list[int]], do) -> None:
        waiting = deque(jobs)

        def run(number: int = 0) -> None:
            import av

            try:
                with open_media(self.path) as container:
                    stream = video_stream(container)
                    if stream is None:
                        return
                    _prepare(stream)
                    codec = stream.codec_context
                    if number and (number + 1) * codec.width * codec.height > THREADS_PIXELS:
                        return  # the others do its part
                    codec.thread_count = 1
                    while waiting and time.monotonic() < self.deadline:
                        try:
                            do(container, stream, waiting.popleft())
                        except IndexError:  # another thread took the last one
                            return
                        except av.FFmpegError as exc:  # damaged there: the next slot may be fine
                            self.error = self.error or exc
            except Exception as exc:
                self.error = self.error or exc

        count = min(THREADS, os.cpu_count() or 1, len(jobs))
        threads: list[threading.Thread] = []
        try:
            for number in range(count if count > 1 else 0):
                thread = threading.Thread(target=run, args=(number,), daemon=True)
                thread.start()
                threads.append(thread)
        except RuntimeError:  # no memory for it, or no more allowed
            pass
        if not threads:
            run()
        for thread in threads:
            thread.join()

    def _keyframe(self, container, stream, slots: list[int]) -> None:
        """The last keyframe of a slot, decoded alone. In the formats of TIME_SEEK the first one, as a seek there lands
        anywhere."""
        begin = float(file_start(stream)) + self.start + slots[0] * self.step
        after = begin + self.step
        by_time = container.format.name in TIME_SEEK
        place = begin if by_time else after - 1e-3
        container.seek(int(place / stream.time_base), stream=stream, backward=True, any_frame=False)
        for packet in packets(container, stream):
            if packet.pts is None or not packet.size:
                continue
            seconds = float(packet.pts * stream.time_base)
            if not by_time and seconds < begin or by_time and seconds >= after:
                return
            if packet.is_keyframe and seconds >= begin:
                frames = stream.codec_context.decode(packet) or stream.codec_context.decode(None)
                if frames:
                    frames[0].time_base = stream.time_base  # PyAV 17.1 gives a frame from decode(None) no clock
                    self._keep(stream, slots[0], frames[0])
                return

    def _decoded(self, container, stream, slots: list[int]) -> None:
        """The picture on screen in the middle of each slot, decoded in one go."""
        codec = stream.codec_context
        rate = float(stream.average_rate or 30)
        load = (self.end - self.start) * rate * (codec.width or 1920) * (codec.height or 1080)
        if self.step >= 0.5 and load > FULL_SCAN_PIXELS and rate >= SKIP_MIN_RATE:
            codec.skip_frame = "NONREF"  # see frames._scan: up to twice as fast, a few frames less exact
        zero = float(file_start(stream))
        lowest = int((zero - 10) / stream.time_base) if container.format.name in TIME_SEEK else 0
        middles = deque((zero + self.start + (slot + 0.5) * self.step, slot) for slot in slots)
        offset = max(int(middles[0][0] / stream.time_base), lowest)
        decoded, shown = _decode_up_to(container, stream, offset, middles[0][0] + 1e-9, lowest)
        while shown is not None and middles:
            following = next(decoded, None)
            while middles and (following is None or following.time is not None and following.time > middles[0][0]):
                moment, slot = middles.popleft()
                if shown.time is None or shown.time <= moment:
                    self._keep(stream, slot, shown, moment)
            shown = following
            if time.monotonic() > self.deadline:
                return

    def _keep(self, stream, slot: int, frame, until: float = 0.0, scene: bool = False) -> None:
        """Put the picture into its slot. `until`: the moment, on the decoder's clock, up to which it surely stands."""
        if frame.time is None:
            return
        zero = float(file_start(stream))
        came = frame.time - zero
        # A picture that began before the stretch is shown for its start. Up, not down, to a whole tenth: just before
        # its time stands the picture before it, mostly another scene, because encoders put keyframes at cuts.
        seconds = max(math.ceil(round(came / TICK, 3)) * TICK, self.start)
        image = _small(stream, frame, self.side, self.crop)
        seconds = round(seconds, 1)
        self.found[slot] = _Look(seconds, max(seconds, until - zero), image, _grey(image), scene)


def _spread(count: int) -> list[int]:
    """0 to count - 1, so that every beginning of the list is spread evenly over all of them."""
    order, step = [0] if count else [], 1
    while step < count:
        step *= 2
    while step > 1:
        order += range(step // 2, count, step)
        step //= 2
    return order


def _runs(slots: list[int]) -> list[list[int]]:
    """Neighbouring slots together, at most RUN of them."""
    runs: list[list[int]] = []
    for slot in slots:
        if runs and slot == runs[-1][-1] + 1 and len(runs[-1]) < RUN:
            runs[-1].append(slot)
        else:
            runs.append([slot])
    return runs


def _small(stream, frame, side: float, crop: Crop | None):
    """The frame, or the part of it that `crop` keeps, upright and with square pixels, `side` pixels long."""
    aspect = float(stream.sample_aspect_ratio or 1)
    aspect = aspect if aspect > 0 else 1.0
    width, height = frame.width, frame.height
    if turned := frame.rotation % 360 in (90, 270):
        width, height = height, width
    pixel_aspect = 1 / aspect if turned else aspect
    left, top, right, bottom = crop or (0, 0, 1, 1)
    longest = max(width * (right - left), height * (bottom - top))
    # FFmpeg makes it smaller fast, but not as sharp as Pillow, which does the last bit.
    scale = min(1.0, SHARPER * side / longest)
    smaller = frame.reformat(
        threads=1,
        width=max(2, round(frame.width * scale)),
        height=max(2, round(frame.height * scale)),
        format="rgb24",
        interpolation="AREA",
    ).to_image()
    return as_ordinary(_fit(_display_image(frame, smaller), round(side), crop, pixel_aspect), frame)


def _grey(image):
    """Grey pixels of an image, 96 on the longer side: a line of text that changes still changes some of them."""
    import numpy as np

    small = image.convert("L").reduce(max(1, max(image.size) // 96))
    return np.asarray(small, dtype=np.int16)


# --- Choosing -------------------------------------------------------------------------------------


def _difference(a: _Look, b: _Look) -> float:
    if a.grey.shape != b.grey.shape:  # the video changes its shape on the way
        return 1.0
    return float(_changed(a.grey, [b.grey])[0])


def _without_repeats(looks: list[_Look]) -> list[_Look]:
    """Without the pictures that look like the last one kept: a slide that stands for minutes comes once. A line of small
    text on it, or another one in the same window, is often gone in the small grey pictures. The search for scenes saw it
    in larger ones, so scenes that look alike here all stay."""
    scenes = [look for look in looks if look.scene]
    kept = looks[:1]
    for look in looks[1:]:
        if _difference(kept[-1], look) >= NEAR_DUPLICATE or look.scene and any(
            other is not look and _difference(other, look) < NEAR_DUPLICATE for other in scenes
        ):
            kept.append(look)
    return kept


def _without_returns(looks: list[_Look]) -> list[_Look]:
    """Each picture once: a page is there again after a message, or when somebody goes back to it."""
    once: list[_Look] = []
    for look in looks:
        if look.scene or all(_difference(other, look) >= NEAR_DUPLICATE for other in once):
            once.append(look)
    return once


def _fewer(looks: list[_Look], most: int, start: float, end: float) -> list[_Look]:
    """At most `most` of them. One by one goes the picture that is most like the one before or after it and stands for
    the least time, but not where that opens a gap of more than two shares of the stretch."""
    times = [look.seconds for look in looks]
    before, after = list(range(-1, len(looks) - 1)), list(range(1, len(looks) + 1))
    widest = 2 * (end - start) / most

    def loss(i: int) -> float:
        a, b = before[i], after[i]
        gap = (times[b] if b < len(looks) else end) - (times[a] if a >= 0 else start)
        like = min(_difference(looks[i], looks[j]) for j in (a, b) if 0 <= j < len(looks))
        return max(like, 1e-4) * gap + (1e6 if gap > widest else 0)

    left, version = set(range(len(looks))), [0] * len(looks)
    queue = [(loss(i), i, 0) for i in range(1, len(looks))] if len(looks) > most else []  # the opening stays
    heapq.heapify(queue)
    while len(left) > most and queue:
        _, i, asked = heapq.heappop(queue)
        if i not in left or asked != version[i]:
            continue
        left.remove(i)
        a, b = before[i], after[i]
        after[a] = b
        if b < len(looks):
            before[b] = a
        for j in (a, b):
            if 0 < j < len(looks):
                version[j] += 1
                heapq.heappush(queue, (loss(j), j, version[j]))
    return [looks[i] for i in sorted(left)]


# --- The sheet ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Layout:
    columns: int
    width: int
    height: int


def _layout(count: int, width: int, height: int, size: float) -> _Layout:
    """The arrangement with the largest pictures for `count` of them on one sheet, the cheapest of these."""
    edge, tiles = EDGE * size, MAX_TILES * size**2
    best = None
    for columns in range(1, count + 1):
        rows = math.ceil(count / columns)
        # From the largest a column and a row allow down to what the tokens allow.
        scale = min(1.0, ((edge + GAP) / columns - GAP) / width, ((edge + GAP) / rows - GAP - LABEL) / height)
        while scale > 0.02:
            w, h = max(1, int(width * scale)), max(1, int(height * scale))
            across, down = columns * (w + GAP) - GAP, rows * (h + LABEL + GAP) - GAP
            cost = math.ceil(across / TILE) * math.ceil(down / TILE)
            if cost <= tiles:
                if best is None or (scale, -cost) > best[0]:
                    best = (scale, -cost), _Layout(columns, w, h)
                break
            scale *= 0.99
    return best[1] if best else _Layout(count, width, height)


def clock(seconds: float) -> str:
    """A time as a clock shows it, with a tenth where it has one: 1:02:03 or 0:07.5."""
    tenths = round(seconds * 10)
    minutes, rest = divmod(tenths, 600)
    text = f"{minutes // 60}:{minutes % 60:02d}" if minutes >= 60 else str(minutes)
    return f"{text}:{rest // 10:02d}" + (f".{rest % 10}" if rest % 10 else "")


def _label(seconds: float):
    from PIL import Image, ImageDraw, ImageFont

    try:
        font = ImageFont.load_default(size=LABEL - 2)
    except (TypeError, ImportError, OSError):  # Pillow without FreeType: a bitmap font of nearly this size
        font = ImageFont.load_default()
    text = clock(seconds)
    image = Image.new("L", (math.ceil(font.getlength(text)) + 2, LABEL), 255)
    ImageDraw.Draw(image).text((1, -1), text, fill=0, font=font)
    return image


def _tiles(looks: list[_Look], layout: _Layout) -> Iterator[tuple[int, int, _Look]]:
    for index, look in enumerate(looks):
        row, column = divmod(index, layout.columns)
        yield column * (layout.width + GAP), row * (layout.height + LABEL + GAP), look


def _sheet(looks: list[_Look], layout: _Layout) -> Sheet:
    from PIL import Image

    columns, rows = min(layout.columns, len(looks)), math.ceil(len(looks) / layout.columns)
    page = Image.new(
        "RGB", (columns * (layout.width + GAP) - GAP, rows * (layout.height + LABEL + GAP) - GAP), "white"
    )
    for x, y, look in _tiles(looks, layout):
        image = look.image
        image.thumbnail((layout.width, layout.height), Image.Resampling.LANCZOS)
        page.paste(_label(look.seconds), (x, y))
        page.paste(image, (x, y + LABEL))
    buffer = io.BytesIO()
    page.save(buffer, format="JPEG", quality=QUALITY, optimize=True)
    return Sheet(buffer.getvalue(), page.width, page.height, [look.seconds for look in looks])
