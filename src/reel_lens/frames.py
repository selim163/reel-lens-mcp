"""Read stream info and pull still frames with PyAV (no external ffmpeg needed)."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path


# Part of the picture as fractions of its width and height: (left, top, right, bottom).
Crop = tuple[float, float, float, float]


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


def _fit(image, max_side: int, crop: Crop | None = None):
    from PIL import Image

    image = image.convert("RGB")
    if crop is not None:
        left, top, right, bottom = crop
        image = image.crop(
            (
                round(left * image.width),
                round(top * image.height),
                max(round(right * image.width), round(left * image.width) + 1),
                max(round(bottom * image.height), round(top * image.height) + 1),
            )
        )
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


def extract_frames(path: Path, seconds: list[float], max_side: int, crop: Crop | None = None) -> list[Frame]:
    """JPEG stills at the given seconds; `crop` keeps only that part of the picture, at full detail."""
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
            image = _fit(image, max_side, crop)
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=82, optimize=True)
            frames.append(Frame(seconds=t, jpeg=buffer.getvalue(), width=image.width, height=image.height))
    return frames
