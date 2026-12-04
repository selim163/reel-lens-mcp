"""Read stream info and pull still frames with PyAV (no external ffmpeg needed)."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class MediaInfo:
    duration: float
    has_video: bool
    has_audio: bool


@dataclass(frozen=True)
class Frame:
    seconds: float
    jpeg: bytes
    width: int
    height: int


def probe(path: Path) -> MediaInfo:
    import av

    with av.open(str(path)) as container:
        duration = 0.0
        if container.duration:
            duration = container.duration / av.time_base
        else:
            for stream in container.streams:
                if stream.duration and stream.time_base:
                    duration = max(duration, float(stream.duration * stream.time_base))
        return MediaInfo(
            duration=round(duration, 2),
            has_video=bool(container.streams.video),
            has_audio=bool(container.streams.audio),
        )


def auto_frame_count(duration: float) -> int:
    """About one frame every 4 seconds, between 4 and 12."""
    if duration <= 0:
        return 1
    return max(4, min(12, round(duration / 4)))


def sample_times(duration: float, count: int) -> list[float]:
    """Centres of `count` equal slices, so the first and last second are covered too."""
    if count < 1:
        raise ValueError("count must be at least 1")
    if duration <= 0:
        return [0.0]
    return [round(duration * (i + 0.5) / count, 2) for i in range(count)]


def _fit(image, max_side: int):
    from PIL import Image

    image = image.convert("RGB")
    longest = max(image.width, image.height)
    if longest > max_side:
        scale = max_side / longest
        image = image.resize(
            (max(1, round(image.width * scale)), max(1, round(image.height * scale))),
            Image.Resampling.LANCZOS,
        )
    return image


def _frame_at(container, stream, seconds: float):
    start = float(stream.start_time * stream.time_base) if stream.start_time else 0.0
    wanted = start + seconds
    container.seek(max(int(wanted / stream.time_base), 0), stream=stream, backward=True, any_frame=False)
    last = None
    for frame in container.decode(stream):
        last = frame
        if frame.time is not None and frame.time >= wanted:
            break
    return last.to_image() if last is not None else None


def extract_frames(path: Path, seconds: list[float], max_side: int) -> list[Frame]:
    import av

    frames: list[Frame] = []
    with av.open(str(path)) as container:
        if not container.streams.video:
            return frames
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        for t in sorted(set(seconds)):
            image = _frame_at(container, stream, t)
            if image is None:
                continue
            image = _fit(image, max_side)
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=82, optimize=True)
            frames.append(Frame(seconds=t, jpeg=buffer.getvalue(), width=image.width, height=image.height))
    return frames




# --- Scene selection ---------------------------------------------------------------------------
#
# Instead of evenly spaced moments, pick moments that look different from each other: one frame per
# scene, near-identical moments left out. The video is decoded once with PyAV; sampled frames become
# small grey thumbnails (longest side THUMB pixels), normalised for brightness and contrast so that
# fades and auto-exposure do not count as change. A thumbnail pixel "changed" when it moved by more
# than PIXEL_DIFF; the share of changed pixels is the distance between two moments. A cut, a new
# caption or a dialog box changes enough pixels; sensor noise, compression and a mouse pointer do not.

THUMB = 240
PIXEL_DIFF = 24
NEAR_DUPLICATE = 0.001
FLAT_STD = 4.0
NORM_STD = 50.0
MIN_STEP = 0.25
MAX_SAMPLES = 240
FULL_SCAN_PIXELS = 90 * 30 * 1920 * 1080  # about 90 seconds of 1080p at 30 fps


@dataclass(frozen=True)
class SceneSelection:
    times: list[float]
    scenes: int


@dataclass
class _Scene:
    seconds: float
    thumb: object  # numpy int16 array, normalised grey thumbnail
    flat: bool
    weight: float = 0.0


def _thumb(frame, size: tuple[int, int]):
    import numpy as np

    width, height = size
    small = frame.reformat(width=width, height=height, format="gray", interpolation="AREA")
    pixels = small.to_ndarray()[:height, :width].astype(np.float32)
    std = float(pixels.std())
    flat = std < FLAT_STD
    if not flat:
        pixels = (pixels - pixels.mean()) * (NORM_STD / std) + 128
    return np.rint(pixels).astype(np.int16), flat


def _changed(a, others):
    """Share of changed pixels between thumbnail `a` and each thumbnail in `others`."""
    import numpy as np

    return np.count_nonzero(np.abs(others - a) > PIXEL_DIFF, axis=(-2, -1)) / a.size


def _scan(path: Path, duration: float, count: int) -> list[_Scene]:
    """Thumbnails at most every `step` seconds: every frame is decoded, or only keyframes if that is slow."""
    import av

    with av.open(str(path)) as container:
        if not container.streams.video:
            return []
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        width, height = stream.codec_context.width or 1920, stream.codec_context.height or 1080
        scale = THUMB / max(width, height)
        size = (max(8, round(width * scale)), max(8, round(height * scale)))
        offset = float(stream.start_time * stream.time_base) if stream.start_time else 0.0
        keyframes_only = duration * float(stream.average_rate or 30) * width * height > FULL_SCAN_PIXELS
        if keyframes_only:
            # Decoding every frame of a long video takes too long; keyframes are quick to decode.
            stream.codec_context.skip_frame = "NONKEY"
        step = max(MIN_STEP, duration / MAX_SAMPLES)
        samples: list[_Scene] = []
        next_time = 0.0
        for frame in container.decode(stream):
            if frame.time is None:
                continue
            t = max(frame.time - offset, 0.0)
            if t + 1e-6 < next_time:
                continue
            samples.append(_Scene(t, *_thumb(frame, size)))
            next_time = (int(t / step + 1e-6) + 1) * step
    if keyframes_only and len(samples) < 2 * count:
        return []  # too few keyframes to tell scenes apart
    return samples


def _group(samples: list[_Scene], duration: float) -> list[_Scene]:
    """One scene per run of samples that look nearly the same as the first sample of the run.

    The scene is shown by the middle sample of its run; its weight is how long it is on screen.
    """
    runs: list[list[_Scene]] = []
    for sample in samples:
        if runs and _changed(runs[-1][0].thumb, sample.thumb) < NEAR_DUPLICATE:
            runs[-1].append(sample)
        else:
            runs.append([sample])
    scenes = []
    for index, run in enumerate(runs):
        end = runs[index + 1][0].seconds if index + 1 < len(runs) else max(duration, run[0].seconds)
        middle = run[len(run) // 2]
        scenes.append(_Scene(middle.seconds, middle.thumb, middle.flat, max(end - run[0].seconds, 1e-3)))
    return scenes


def _select(scenes: list[_Scene], count: int) -> tuple[list[_Scene], int]:
    """Drop repeats, then the least informative scenes until `count` remain.

    Returns the chosen scenes and the number of distinct scenes before the budget was applied.
    """
    import numpy as np

    scenes = [s for s in scenes if not s.flat] or scenes  # blank frames only if nothing else is there
    n = len(scenes)
    thumbs = np.stack([s.thumb for s in scenes])
    dist = np.full((n, n), np.inf)
    for i in range(n - 1):
        dist[i, i + 1 :] = _changed(thumbs[i], thumbs[i + 1 :])
        dist[i + 1 :, i] = dist[i, i + 1 :]
    weight = np.array([s.weight for s in scenes])
    alive = np.ones(n, dtype=bool)

    def remove(drop: int, into: int) -> None:
        weight[into] += weight[drop]
        alive[drop] = False
        dist[drop, :] = np.inf
        dist[:, drop] = np.inf

    # A scene that looks like an earlier one (a cut back to the same shot) adds nothing new.
    # Of such twins the one on screen longest stays: a fade-in frame should not stand for the shot.
    for i in range(1, n):
        twins = np.flatnonzero(dist[i, :i] < NEAR_DUPLICATE)
        if twins.size:
            twin = int(twins[0])
            remove(*((twin, i) if weight[i] > weight[twin] else (i, twin)))
    distinct = int(alive.sum())

    # Over budget: drop the scene that is short and most like another one, until `count` remain.
    # The opening stays when there is room for more than one frame: it is the hook or the title.
    while alive.sum() > count:
        loss = np.where(alive, weight * dist.min(axis=1), np.inf)
        if count > 1:
            loss[int(np.argmax(alive))] = np.inf
        drop = int(np.lexsort((weight, loss))[0])
        remove(drop, int(np.argmin(dist[drop])))
    return [s for s, keep in zip(scenes, alive) if keep], distinct


def pick_scenes(path: Path, duration: float, count: int) -> SceneSelection | None:
    """Up to `count` moments that look different from each other, sorted by time.

    Returns None when the video cannot be scanned quickly; use sample_times then.
    """
    if count < 1:
        raise ValueError("count must be at least 1")
    if duration <= 0:
        return None
    samples = _scan(path, duration, count)
    if not samples:
        return None
    chosen, distinct = _select(_group(samples, duration), count)
    # Rounded down, so that extract_frames lands on the sampled frame and not on the one after it.
    return SceneSelection(times=sorted(math.floor(s.seconds * 100) / 100 for s in chosen), scenes=distinct)
