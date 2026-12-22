"""Read stream info and pull still frames with PyAV (no external ffmpeg needed)."""

from __future__ import annotations

import errno
import io
import os
import struct
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

# Part of the picture as fractions of its width and height: (left, top, right, bottom).
Crop = tuple[float, float, float, float]

# The demuxers media are opened with, by FFmpeg's names for them (`ffmpeg -demuxers`): containers and raw
# streams that hold their data themselves. FFmpeg picks a demuxer by the content of a file and its name,
# and some of its demuxers open further files or addresses that the file names (HLS and DASH playlists,
# concat lists, IMF, SDP, VobSub, image sequences, ...), so a file from the web or a path from the model
# could make it read other files on this computer or contact other computers. Of the demuxers here, mov
# opens other files only with the option enable_drefs, which stays off, and avi reads subtitles from
# its own data (FFmpeg 9.0.2's libavformat, checked for every call that opens a file).
CONTAINERS = (
    "mov",  # MP4, MOV, M4A, 3GP, F4V
    "matroska",  # MKV, WebM
    "avi",
    "mpegts",  # TS, M2TS
    "mpeg",  # MPEG program streams: MPG, VOB
    "flv",
    "ogg",  # OGG, OGV, Opus
    "asf",  # WMV, WMA
    "mp3",
    "aac",
    "ac3",
    "eac3",
    "wav",
    "w64",
    "flac",
    "aiff",
    "caf",
    "amr",
    "nut",
    "dv",
    "mxf",
    "rm",
    "gif",
    "h264",
    "hevc",
    "m4v",  # raw MPEG-4 video
    "ivf",  # raw VP8, VP9 and AV1
)
FORMATS_SHOWN = (
    "MP4, MOV, M4A, 3GP, MKV, WebM, AVI, MPEG-TS, MPEG-PS, FLV, Ogg, WMV, MP3, AAC, AC-3, WAV, FLAC, AIFF, CAF, AMR, "
    "NUT, DV, MXF, RealMedia, GIF and raw H.264, HEVC, MPEG-4 or IVF video"
)
OPEN_OPTIONS = {"format_whitelist": ",".join(CONTAINERS), "protocol_whitelist": "file"}

MAX_PIXELS = 8192 * 8192  # of one picture: 8K has 33 million, 12K VR video 66
FREE_PIXELS = 4096 * 2304  # up to 4K FFmpeg chooses the number of threads
THREAD_BYTES = 1 << 30  # for the pictures above that which the decoder's threads work on at the same time


class UnsupportedFormat(ValueError):
    """The file is in none of the formats in CONTAINERS (or one of them refused it as invalid)."""


class TooMuch(ValueError):
    """Reading the file takes more memory or time than reel-lens allows, or FFmpeg can't do it at all."""


class TooSlow(TooMuch):
    """The time for the file is up. `frames` are the stills made so far."""

    def __init__(self, text: str, frames: list[Frame] | None = None):
        super().__init__(text)
        self.frames = frames or []


def open_media(path: Path | str):
    """Open a media file for reading as one of CONTAINERS, from the file system only.

    FFmpeg checks the demuxer it picked against the list before that demuxer reads anything, so a file
    in another format is refused before it can name further files. It answers EINVAL, which reel-lens's
    fixed options give in no other case; a demuxer on the list can give it too for broken data.
    """
    import av

    try:
        return av.open(str(path), container_options=OPEN_OPTIONS)
    except av.FFmpegError as exc:
        if exc.errno != errno.EINVAL:
            raise
        raise UnsupportedFormat(
            f"The file is not in a video or audio format reel-lens opens ({FORMATS_SHOWN}). Files that only "
            "point to further files, such as playlists, are not opened. If the file plays locally, re-export it as MP4."
        ) from exc


def read_through(path: Path | str) -> None:
    """Read a file from its start to its end, as ffmpeg does to merge or repair a download. Raises TooMuch."""
    with open_media(path) as container:
        _check_size(video_stream(container))
        for _ in container.demux():
            pass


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


def _recorded_duration(container) -> float:
    """Estimate the video span of a saved Matroska/WebM stream without decoding pictures."""
    import av

    stream = video_stream(container)
    if stream is None or not stream.time_base:
        return 0.0
    # Use the same origin as frame seeking. Presentation order can differ from packet order.
    start = stream.start_time or 0
    end = start
    deadline = time.monotonic() + 3.0
    try:
        for packet in container.demux(stream):
            if time.monotonic() > deadline:
                return 0.0  # A partial scan would silently clamp requests to the wrong end.
            if packet.pts is not None:
                end = max(end, packet.pts + (packet.duration or 0))
    except (av.FFmpegError, OSError):
        return 0.0
    return float((end - start) * stream.time_base)


def probe(path: Path) -> MediaInfo:
    import av

    with open_media(path) as container:
        _check_size(video_stream(container))
        duration = 0.0
        if container.duration:
            duration = container.duration / av.time_base
            # The container clock rounds to microseconds. Even half a microsecond
            # can move a slice centre across a cut. Use the longest track's finer
            # clock only when the tracks start together and agree with the total.
            if all(s.start_time == 0 and s.duration and s.time_base for s in container.streams):
                span = max((s.duration * s.time_base for s in container.streams), default=0)
                if abs(span * av.time_base - container.duration) <= 0.5:
                    duration = float(span)
        else:
            for stream in container.streams:
                if stream.duration and stream.time_base:
                    duration = max(duration, float(stream.duration * stream.time_base))
            if duration <= 0 and "matroska" in container.format.name.split(","):
                duration = _recorded_duration(container)
        return MediaInfo(
            # frames_at clamps requests to this value. Rounding can hide the final frame.
            duration=duration,
            has_video=video_stream(container) is not None,
            has_audio=bool(container.streams.audio),
        )


def video_stream(container):
    """First video track that belongs to the timeline, ignoring embedded cover art."""
    from av.stream import Disposition

    return next((s for s in container.streams.video if not s.disposition & Disposition.attached_pic), None)


def _check_size(stream) -> None:
    """Raise TooMuch when the pictures of this video track are larger than MAX_PIXELS."""
    codec = stream and stream.codec_context  # None for a codec FFmpeg doesn't know: decoding says so
    if codec and codec.width * codec.height > MAX_PIXELS:
        raise TooMuch(
            f"The picture is too large for reel-lens: {codec.width} x {codec.height} pixels. "
            f"The limit is {MAX_PIXELS / 1e6:.1f} million pixels. Export the video in a smaller size."
        )


def _prepare(stream) -> None:
    """Let the decoder use several threads, above 4K only a few: each works on pictures of its own. Raises TooMuch."""
    _check_size(stream)
    codec = stream.codec_context
    if codec is None:
        return
    stream.thread_type = "AUTO"
    # Pictures can also grow on the way. Decoders count the padding of a picture, too.
    codec.options = {"max_pixels": str(MAX_PIXELS + MAX_PIXELS // 8)}
    pixels = codec.width * codec.height
    if pixels > FREE_PIXELS:
        # Decoders whose pictures stand on their own (CineForm, ProRes) keep more beside each of them.
        pixel_bytes = 8 if getattr(codec.codec, "intra_only", False) else 4
        if codec.format:
            pixel_bytes = max(pixel_bytes, codec.format.padded_bits_per_pixel // 8)
        codec.thread_count = min(max(1, THREAD_BYTES // (pixel_bytes * pixels)), (os.cpu_count() or 1) + 1)


def packets(container, stream):
    """The packets of `stream` from where the container stands, without the empty ones decoders refuse.

    libtheora stores a picture that repeats the one before as an empty packet, and Ogg and NUT keep empty
    packets of any codec. FFmpeg's avcodec_send_packet refuses an empty packet that has a data buffer (EINVAL),
    so a single one stopped all decoding of the file. FFmpeg's own ffmpeg tool skips them, and so does this:
    the picture before stays on screen, which is what the empty packet means. The empty packet without a
    buffer that PyAV's demux sends last makes the decoder hand out the frames it still holds, so it stays.
    """
    for packet in container.demux(stream):
        if packet.size or not packet.buffer_ptr:
            yield packet


def decode_frames(container, stream):
    """The frames of `stream` from where the container stands, like container.decode(stream)."""
    for packet in packets(container, stream):
        yield from packet.decode()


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
    # Rounding before decoding can cross a cut or collapse two samples into one.
    return [duration * (i + 0.5) / count for i in range(count)]


def _fit(image, max_side: int, crop: Crop | None = None, pixel_aspect: float = 1.0):
    from PIL import Image

    image = image.convert("RGB")
    if crop is not None:
        left, top, right, bottom = crop
        # On a tiny picture even a valid 5% strip can round past the last pixel.
        x = min(round(left * image.width), image.width - 1)
        y = min(round(top * image.height), image.height - 1)
        image = image.crop(
            (
                x,
                y,
                max(round(right * image.width), x + 1),
                max(round(bottom * image.height), y + 1),
            )
        )
    # JPEG pixels are square. Correct the shape and apply the size limit in one resize,
    # so even an extreme pixel aspect ratio cannot create an oversized intermediate image.
    width = image.width * max(1.0, pixel_aspect)
    height = image.height / min(1.0, pixel_aspect)
    scale = min(1.0, max_side / max(width, height))
    size = max(1, round(width * scale)), max(1, round(height * scale))
    if size != image.size:
        image = image.resize(size, Image.Resampling.LANCZOS)
    return image


def _advance(decoded, current, following, wanted):
    """Keep the visible frame and at most one frame of look-ahead."""
    while current is not None and (current.time is None or current.time < wanted):
        if following is None:
            following = next(decoded, None)
        if following is None or (following.time is not None and following.time > wanted + 1e-9):
            break
        current, following = following, None
    return current, following


def _new_keyframe(stream, previous_offset, buffered, offset):
    """Seek if the new request can start at a later keyframe."""
    if getattr(stream.codec_context.codec, "intra_only", False):
        return True
    if buffered.pts is not None and buffered.pts >= offset:
        return False
    entries = getattr(stream, "index_entries", None)
    if entries and hasattr(entries, "search_timestamp"):
        index = entries.search_timestamp(offset, backward=True, any_frame=False)
        # Index timestamps can be decode times. Compare in the seek time domain.
        return index < 0 or entries[index].timestamp > previous_offset

    # Older PyAV versions lack the index API. Probe the seek position without
    # decoding or disturbing the active iterator. Unknown positions need a seek.
    with open_media(stream.container.name) as probe:
        video = video_stream(probe)
        if video is None:
            return True
        probe.seek(offset, stream=video, backward=True, any_frame=False)
        packet = next(probe.demux(video), None)
        return packet is None or packet.pts is None or buffered.pts is None or packet.pts > buffered.pts


def _frames_at(container, stream, times: list[float]):
    """Reuse nearby frames only while forward decoding can cover the request."""
    import av

    start = float(stream.start_time * stream.time_base) if stream.start_time else 0.0
    previous = None
    previous_offset = 0
    current = following = decoded = None
    first_error = None
    returned = False
    for seconds in times:
        wanted = start + seconds
        offset = max(int(wanted / stream.time_base), 0)
        reuse = False
        if previous is not None and seconds - previous <= 0.5:
            try:
                if not _new_keyframe(stream, previous_offset, following or current, offset):
                    current, following = _advance(decoded, current, following, wanted)
                    # EOF cannot confirm which frame a separate seek would find.
                    reuse = following is not None or (current.time is not None and current.time >= wanted)
            except av.FFmpegError:
                pass  # A fresh seek may skip the damaged packet.

        if not reuse:
            previous = None
            decoded = current = following = None
            try:
                container.seek(offset, stream=stream, backward=True, any_frame=False)
                decoded = decode_frames(container, stream)
                current, following = _advance(decoded, next(decoded, None), None, wanted)
            except av.FFmpegError as exc:
                # Keep readable requests and preserve the normal error if all fail.
                first_error = first_error or exc
                continue
            if current is None:
                continue
        previous, previous_offset = seconds, offset
        returned = True
        yield seconds, current
    if not returned and first_error is not None:
        raise first_error


def _display_image(frame):
    image = frame.to_image()
    # Phone recordings often store landscape pixels with a display rotation.
    # Apply quarter turns before interpreting crop coordinates in the displayed picture.
    rotation = frame.rotation % 360
    matrix = frame.side_data.get("DISPLAYMATRIX")
    if matrix is not None and matrix.buffer_size >= 36 and rotation % 90 == 0:
        # A negative determinant means the two axes have opposite handedness.
        # PyAV's angle already accounts for the direction of the first axis.
        a, b, _, c, d = struct.unpack_from("=5i", matrix)
        if a * d < b * c:
            from PIL import Image

            return image.transpose({
                0: Image.Transpose.FLIP_TOP_BOTTOM,
                90: Image.Transpose.TRANSVERSE,
                180: Image.Transpose.FLIP_LEFT_RIGHT,
                270: Image.Transpose.TRANSPOSE,
            }[rotation])
    if rotation in (90, 180, 270):
        image = image.rotate(rotation, expand=True)
    return image


def extract_frames(path: Path, seconds: list[float], max_side: int, crop: Crop | None = None) -> list[Frame]:
    """JPEG stills at the given seconds; `crop` keeps only that part of the picture, at full detail."""
    return list(stills(path, seconds, max_side, crop))


def stills(path: Path | str, seconds: list[float], max_side: int, crop: Crop | None = None) -> Iterator[Frame]:
    """The stills of extract_frames, one after the other as they are made."""
    with open_media(path) as container:
        stream = video_stream(container)
        if stream is None:
            return
        _prepare(stream)
        aspect = float(stream.sample_aspect_ratio or 1)
        if aspect <= 0:
            aspect = 1.0
        for t, frame in _frames_at(container, stream, sorted(set(seconds))):
            pixel_aspect = 1 / aspect if frame.rotation % 360 in (90, 270) else aspect
            image = _fit(_display_image(frame), max_side, crop, pixel_aspect)
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=82, optimize=True)
            yield Frame(seconds=t, jpeg=buffer.getvalue(), width=image.width, height=image.height)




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
MAX_KEYFRAMES = 120
FULL_SCAN_PIXELS = 20 * 30 * 1920 * 1080  # about 20 seconds of 1080p at 30 fps
SCAN_SECONDS = 3.0  # safety net: past this the scan gives up and evenly spaced frames are used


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


def _keyframes(container, stream, offset: float, step: float):
    """Decode only keyframe packets, at most one per `step` seconds.

    Keyframes decode on their own, so the other packets are skipped before decoding. Setting
    skip_frame is not enough: FFmpeg's VP9 decoder ignores it and decodes every frame.
    """
    codec = stream.codec_context
    next_time = 0.0
    for packet in container.demux(stream):
        if not packet.is_keyframe or not packet.size or packet.pts is None:
            continue
        t = float(packet.pts * stream.time_base) - offset
        if t + 1e-6 < next_time:
            continue
        next_time = (int(max(t, 0.0) / step + 1e-6) + 1) * step
        yield from codec.decode(packet)
    yield from codec.decode(None)


def _seconds(frame, stream, offset: float) -> float | None:
    """Frame time from its pts and the stream's time base.

    Frames from codec_context.decode carry no time base in older PyAV versions (frame.time is NaN).
    """
    if frame.pts is None or not stream.time_base:
        return None
    return max(float(frame.pts * stream.time_base) - offset, 0.0)


def _scan(path: Path, duration: float, count: int) -> list[_Scene]:
    """Thumbnails at most every `step` seconds: every frame is decoded, or only keyframes if that is slow.

    Raises TimeoutError when the scan takes longer than SCAN_SECONDS.
    """
    import av

    deadline = time.monotonic() + SCAN_SECONDS
    with open_media(path) as container:
        stream = video_stream(container)
        if stream is None:
            return []
        _prepare(stream)
        width, height = stream.codec_context.width or 1920, stream.codec_context.height or 1080
        scale = THUMB / max(width, height)
        size = (max(8, round(width * scale)), max(8, round(height * scale)))
        offset = float(stream.start_time * stream.time_base) if stream.start_time else 0.0
        # Decoding every frame of a long video takes too long; keyframes are quick to decode.
        keyframes_only = duration * float(stream.average_rate or 30) * width * height > FULL_SCAN_PIXELS
        step = max(MIN_STEP, duration / (MAX_KEYFRAMES if keyframes_only else MAX_SAMPLES))
        frames = _keyframes(container, stream, offset, step) if keyframes_only else decode_frames(container, stream)
        samples: list[_Scene] = []
        next_time = 0.0
        for frame in frames:
            if time.monotonic() > deadline:
                raise TimeoutError(f"the scene scan took longer than {SCAN_SECONDS:g} s")
            t = _seconds(frame, stream, offset)
            if t is None or t + 1e-6 < next_time:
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


def _select(scenes: list[_Scene], count: int, duration: float) -> tuple[list[_Scene], int]:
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
    seconds = np.array([s.seconds for s in scenes])
    end = max(duration, seconds[-1])
    max_gap = 2 * end / count
    far = np.abs(seconds[:, None] - seconds[None, :]) > max_gap

    def gaps(order):
        """Gap between the live neighbours of each scene if it were removed."""
        edges = np.concatenate(([0.0], seconds[order], [end]))
        gap = np.full(n, np.inf)
        gap[order] = edges[2:] - edges[:-2]
        return gap

    def choose(protect_gaps: bool):
        weight = np.array([s.weight for s in scenes])
        alive = np.ones(n, dtype=bool)
        swapped = False

        def remove(drop: int, into: int) -> None:
            weight[into] += weight[drop]
            alive[drop] = False

        # Prefer the longer appearance, unless dropping the shorter one opens a gap
        # of more than two slots and dropping the longer one leaves a smaller gap.
        for i in range(1, n):
            twins = np.flatnonzero(alive[:i] & (dist[i, :i] < NEAR_DUPLICATE))
            if twins.size:
                twin = int(twins[0])
                drop, keep = (twin, i) if weight[i] > weight[twin] else (i, twin)
                if protect_gaps:
                    gap = gaps(np.flatnonzero(alive))
                    if gap[drop] > max_gap and gap[keep] < gap[drop]:
                        drop, keep = keep, drop
                        swapped = True
                remove(drop, keep)
        distinct = int(alive.sum())

        # Drop the shortest, least distinctive scenes first. A scene can stand in for
        # its neighbours or for a scene within two slots. Keep the opening when possible.
        while alive.sum() > count:
            near = np.where(far | ~alive, np.inf, dist)
            order = np.flatnonzero(alive)
            before, after = order[:-1], order[1:]
            near[after, before] = dist[after, before]
            near[before, after] = dist[before, after]
            loss = np.full(n, np.inf)
            loss[order] = weight[order] * near[order].min(axis=1)
            if count > 1:
                loss[order[0]] = np.inf
            keeps_cover = gaps(order) <= max_gap
            if np.isfinite(loss[keeps_cover]).any():
                loss[~keeps_cover] = np.inf
            drop = int(np.lexsort((weight, loss))[0])
            remove(drop, int(np.argmin(near[drop])))
        return alive, distinct, swapped

    # Later removals can undo a local improvement. Compare the final timelines,
    # sharing the thumbnail distances. On ties retain the original selection.
    chosen, distinct, swapped = choose(True)
    if swapped:
        def longest_gap(mask):
            return np.diff(np.concatenate(([0.0], seconds[mask], [end]))).max()

        original, original_count, _ = choose(False)
        if longest_gap(original) <= longest_gap(chosen):
            chosen, distinct = original, original_count
    return [s for s, keep in zip(scenes, chosen) if keep], distinct


def pick_scenes(path: Path, duration: float, count: int) -> SceneSelection | None:
    """Up to `count` moments that look different from each other, sorted by time.

    Returns None when the video has no video track, no known duration or too few keyframes, and
    raises TimeoutError when the scan is too slow; use sample_times then.
    """
    if count < 1:
        raise ValueError("count must be at least 1")
    if duration <= 0:
        return None
    samples = _scan(path, duration, count)
    if not samples:
        return None
    chosen, distinct = _select(_group(samples, duration), count, duration)
    # Rounding down can move a sample just before a cut and select the previous scene.
    return SceneSelection(times=sorted(s.seconds for s in chosen), scenes=distinct)
