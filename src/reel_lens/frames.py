"""Read stream info and pull still frames with PyAV (no external ffmpeg needed)."""

from __future__ import annotations

import errno
import io
import itertools
import math
import os
import struct
import threading
import time
from bisect import bisect_left
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path

from . import streams
from .hdr import as_ordinary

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
# MPEG-TS and MPEG-PS have no index. FFmpeg finds a place in them by its time only and lands on any picture,
# not on a keyframe (its index then marks every picture as one: "FIXME keyframe?" in libavformat/mpegts.c).
TIME_SEEK = ("mpegts", "mpeg")
# In these a packet is one whole picture with the time it is shown at. Elsewhere it can be half of an interlaced one, or have
# no time of its own.
WHOLE_PICTURES = ("mov,mp4,m4a,3gp,3g2,mj2", "matroska,webm", "flv")
# These may state when the last picture ends on the file's own clock instead of how long the recording is.
END_AS_DURATION = ("matroska", "nut", "asf")
# Up to this many seconds the sound of ordinary files starts ahead of the picture, or a recording after zero.
LATE_START = 0.5
NEARBY = 0.5  # seconds between two stills up to which decoding may go on from one to the next
# A picture older than this many seconds gets a note with its own time. At one picture a second none does, also not at
# the very end, where the sound often goes on for some hundredths of a second.
OLD_PICTURE = 1.1
OPEN_OPTIONS = {"format_whitelist": ",".join(CONTAINERS), "protocol_whitelist": "file"}

# FFmpeg's decoder of MPEG-1 and MPEG-2 can read the slices of a picture in threads. FFmpeg 8.1.4, 9.0.3 and 9.1 handle
# them more safely. PyAV before 19.1 brings older ones, and for Python 3.11 there is no newer PyAV, so they stay off.
NO_SLICE_THREADS = ("mpeg1video", "mpeg2video")

MAX_PIXELS = 8192 * 8192  # of one picture: 8K has 33 million, 12K VR video 66
FREE_PIXELS = 4096 * 2304  # up to 4K FFmpeg chooses the number of threads
THREAD_BYTES = 1 << 30  # for the pictures above that which the decoder's threads work on at the same time
DECODERS = 4  # of one video at a time, each at another place of it ...
DECODERS_PIXELS = 4096 * 2304  # ... as many as have together no more pixels in a picture, for each holds several of them
DECODERS_BYTES = 1 << 30  # for all of them: 10-bit AV1 in 1080p took that on 16 cores, most videos take a third of it
OPENING_PACKETS = 40  # after which a decoder that began at a keyframe has given a picture: it may hold back 16, and one for
# each of its threads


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
    first: bool = False  # the first picture of the video, asked for at a moment before it
    since: float | None = None  # when the picture came, if that is over OLD_PICTURE before `seconds`


def file_start(stream) -> Fraction:
    """When the file of `stream` begins on its own clock, in seconds: every time reel-lens takes or gives counts
    from here.

    That is where the first of its tracks starts, as for `ffmpeg -ss`, not the first picture: the sound can start
    first, by a few hundredths of a second in most TS files and by minutes in a call whose camera comes on late.
    `stream` is the picture (video_stream) or the sound (the first audio track) reel-lens uses.
    """
    import av

    container = stream.container
    start = Fraction(container.start_time or 0, av.time_base)
    if container.format.name == "mpegts" and container.duration:
        start = _program_start(stream, start, Fraction(container.duration, av.time_base))
    if stream.start_time is not None and stream.time_base:
        # FFmpeg rounds the start of the file to microseconds, and half of one can move a moment across a cut.
        own = stream.start_time * stream.time_base
        if abs(own - start) * av.time_base <= 1:
            return own
    return start


def _program_start(stream, start: Fraction, length: Fraction) -> Fraction:
    """`start`, or in a transport stream with several TV programs the start of the program of `stream`.

    Each program has a clock of its own. FFmpeg gives the earliest start of all of them, but the length of the
    longest one. So a track that ends later than that length after the start runs on another clock. Then count
    from the first of picture and sound, or from `stream` alone if these two don't share a clock either.
    """
    container = stream.container
    spans = {}
    for track in (stream, video_stream(container), *container.streams.audio[:1]):
        if track is not None and track.start_time is not None and track.time_base:
            begin = track.start_time * track.time_base
            spans[track.index] = begin, begin + (track.duration or 0) * track.time_base
    if stream.index not in spans:
        return start
    end = max(end for _, end in spans.values())
    for candidate in (start, min(begin for begin, _ in spans.values())):
        if end - candidate <= length + Fraction(1, 1000):  # The length is rounded to microseconds.
            return candidate
    return spans[stream.index][0]


def _recorded_duration(container) -> float:
    """When the pictures of a recording without a duration end, as a saved stream often is, from packet times."""
    import av

    stream = video_stream(container)
    if stream is None or not stream.time_base:
        return 0.0
    # Presentation order can differ from packet order.
    start = end = stream.start_time or 0
    deadline = time.monotonic() + 3.0
    try:
        for packet in container.demux(stream):
            if time.monotonic() > deadline:
                return 0.0  # A partial scan would silently clamp requests to the wrong end.
            if packet.pts is not None:
                end = max(end, packet.pts + (packet.duration or 0))
            elif end == start:
                return 0.0  # Raw video has no times at all.
    except (av.FFmpegError, OSError):
        return 0.0
    return float(end * stream.time_base - file_start(stream))


def _without_late_start(container, duration: float) -> float:
    """`duration` without the time before a late start, if it includes that time.

    A recording can start at 7 s on its own clock. FFmpeg then writes the time of the end where the length
    belongs, and nothing in the file says which of the two it is. So look near the stated time: a file that
    goes on after it states its length. In all others nothing comes after it that the shorter duration hides.
    """
    import av

    start = (container.start_time or 0) / av.time_base
    if start <= LATE_START or duration <= start or container.format.name.split(",")[0] not in END_AS_DURATION:
        return duration
    deadline = time.monotonic() + 3.0
    try:
        container.seek(container.duration)
        for packet in container.demux():
            if time.monotonic() > deadline or (packet.pts is not None and packet.pts * packet.time_base >= duration):
                return duration
    except (av.FFmpegError, OSError):
        return duration
    return duration - start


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
            duration = _without_late_start(container, duration)
        else:
            for stream in container.streams:
                if stream.duration and stream.time_base:
                    duration = max(duration, float(stream.duration * stream.time_base))
            if duration <= 0:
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


def _prepare(stream, threads: int = 0) -> None:
    """Let the decoder use several threads, above 4K only a few: each works on pictures of its own. Raises TooMuch.

    `threads`: as many as _decoders() says, 0 for as many as FFmpeg likes."""
    _check_size(stream)
    codec = stream.codec_context
    if codec is None:
        return
    # Set in both cases: threads for slices are what PyAV starts with.
    codec.thread_type = "FRAME" if codec.name in NO_SLICE_THREADS else "AUTO"
    # Pictures can also grow on the way. Decoders count the padding of a picture, too.
    codec.options = {"max_pixels": str(MAX_PIXELS + MAX_PIXELS // 8)}
    pixels = codec.width * codec.height
    if threads:
        codec.thread_count = threads
    elif pixels > FREE_PIXELS:
        # Decoders whose pictures stand on their own (CineForm, ProRes) keep more beside each of them.
        pixel_bytes = 8 if getattr(codec.codec, "intra_only", False) else 4
        if codec.format:
            pixel_bytes = max(pixel_bytes, codec.format.padded_bits_per_pixel // 8)
        codec.thread_count = min(max(1, THREAD_BYTES // (pixel_bytes * pixels)), (os.cpu_count() or 1) + 1)


def _decoders(stream, places: int) -> tuple[int, int]:
    """How many decoders work on a video at a time, each at one of `places`, and the threads each of them gets.

    The threads FFmpeg gives one decoder wait for each other: they keep about two of four cores busy. Decoders at different
    places wait for nobody, and each decodes only what is needed there. Up to 1080p that takes about 100 MB more memory.
    In 4K it would be up to 500 MB, for a sixth of the time."""
    codec, cores = stream.codec_context, streams.cores()
    pixels = codec.width * codec.height if codec else 0
    count = min(DECODERS, cores, places, DECODERS_PIXELS // pixels if pixels else 1)
    if count < 2:
        return 1, 0
    return count, 1 if count == cores else cores // count + 1  # FFmpeg itself takes one more than there are cores, too


class _Opened:
    """A file, opened once more for each thread that decodes it."""

    def __init__(self, path: Path | str, threads: int, skip: str = "DEFAULT"):
        self._path, self._threads, self._skip = path, threads, skip
        self._all, self._free = ExitStack(), []
        self._lock = threading.Lock()

    @contextmanager
    def one(self, new: bool = False):
        """A container, and its stream ready to decode. `new`: at the start of the file, not where another part ended."""
        with self._lock:
            free = self._free.pop() if self._free and not new else None
        if free:
            container, stream = free
        else:
            container = self._all.enter_context(open_media(self._path))
            stream = video_stream(container)
            _prepare(stream, self._threads)
            stream.codec_context.skip_frame = self._skip
        yield container, stream
        self._free.append((container, stream))

    def close(self) -> None:
        self._all.close()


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


def decode_frames(container, stream, patience: int | None = None, asked: list[float] | None = None):
    """The frames of `stream` from where the container stands, like container.decode(stream), each with a time. None at all
    if `patience` packets did not bring the first. `asked`: the only moments anyone wants to see, in the clock of `stream`
    and in order. Then frames that none of them shows may be missing.

    MPEG-PS has one time per block of 2 kB. Of several small H.264 pictures in a block only the first gets it,
    and the others would be taken for pictures of any moment up to the next time. Count them on from the first.
    """
    pts = None
    context = stream.codec_context  # None for a codec FFmpeg does not know
    needless = _needless(asked) if asked and context and container.format.name in WHOLE_PICTURES else None
    shown = False
    for number, packet in enumerate(packets(container, stream), 1):
        if needless:
            # Without those no other frame needs, which is half of them in the videos of most encoders. But not before the
            # first is there: where a video has no keyframes but builds its picture up gradually, FFmpeg counts how many
            # it has decoded until it gives one.
            leave_out = needless(packet)
            context.skip_frame = "NONREF" if leave_out and shown else "DEFAULT"
        for frame in packet.decode():
            if frame.pts is None and pts is not None and stream.average_rate:
                frame.pts = pts + round(1 / (stream.average_rate * stream.time_base))
            pts = frame.pts
            patience, shown = None, True
            yield frame
        if number == patience:
            return


def _needless(asked: list[float]) -> Callable[..., bool]:
    """Tells for each packet, in the order they are decoded, whether another picture stands at the next moment of `asked`.

    One that comes before that moment but is shown after this one has already been decoded: encoders send the picture a
    frame looks ahead to before the frame itself. Where none has, this may be the last one before the moment."""
    before: deque[int] = deque(maxlen=32)  # more than any decoder keeps for later

    def needless(packet) -> bool:
        pts = packet.pts
        if pts is None or packet.is_discard:  # an edit list leaves it out
            return False
        moment = next(iter(asked[bisect_left(asked, pts) :]), None)
        known = moment is not None and any(pts < other <= moment for other in before)
        before.append(pts)
        return known

    return needless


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


def _seek(container, stream, offset: int) -> None:
    """To the last keyframe up to `offset`, or to the first of the video where all of them come later. FFmpeg's reader of FLV
    files refuses to go there: it answers -1, which stands for "not permitted"."""
    try:
        container.seek(offset, stream=stream, backward=True, any_frame=False)
    except PermissionError:
        container.seek(offset, stream=stream, backward=False, any_frame=False)


def _last_keyframe(container, stream, offset, lowest):
    """The decode time of the last keyframe up to `offset`, or `lowest`, the beginning of the file, without one.

    Reads packets without decoding them: from half a second before `offset` up to it, then from twice as far
    back each time until a keyframe turns up.
    """
    back = 0.5
    while True:
        begin = max(offset - int(back / stream.time_base), lowest)
        _seek(container, stream, begin)
        found = None
        for packet in container.demux(stream):
            if packet.dts is not None:
                if packet.dts > offset:
                    break
                if packet.is_keyframe:
                    found = packet.dts
        if found is not None or begin == lowest:
            return lowest if found is None else found
        back *= 2


def _decode_up_to(container, stream, offset, wanted, lowest, asked: list[float] | None = None):
    """Seek, and start decoding at a keyframe early enough to show `wanted`: the decoder and its first frame. `asked` as
    for decode_frames.

    A decoder shows nothing before the first keyframe it meets, so a seek that lands behind the right one gives
    a later picture than `wanted`, or none. In the formats of TIME_SEEK nearly every seek does. Elsewhere it is
    rare: a keyframe whose neighbours are shown before it (open GOP), or a picture built up over several frames
    (gradual refresh). Only then go back; None stays None there, as a cut file has no picture for that time.
    """
    search = stream.container.format.name in TIME_SEEK
    step = 1
    while True:
        if search:
            offset = _last_keyframe(container, stream, offset, lowest)
        _seek(container, stream, offset)
        decoded = decode_frames(container, stream, asked=asked)
        frame = next(decoded, None)
        if offset <= lowest or (not search if frame is None else frame.time is None or frame.time <= wanted):
            return decoded, frame
        # Search below the keyframe just tried, further each time: a crafted file must not cost a try per picture.
        offset, step, search = offset - step, step * 2, True


def _new_keyframe(stream, previous_offset, buffered, offset):
    """Seek if the new request can start at a later keyframe."""
    if getattr(stream.codec_context.codec, "intra_only", False):
        return True
    if stream.container.format.name in TIME_SEEK:
        return False  # Its index marks every picture as a keyframe, and finding the real one costs a search.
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
    """The picture on screen at each moment, in seconds from the start of the file, with that moment.

    Before the first picture there is none. The first of such moments gets the first picture, with None for the
    moment, unless it comes within LATE_START. Nearby frames are reused only while forward decoding can cover
    the request.
    """
    import av

    start = float(file_start(stream))
    # MPEG-TS and MPEG-PS start at any time, below zero when their 33-bit clock wraps around during the recording.
    # Decode times run a little ahead of the first picture.
    lowest = int((start - 10) / stream.time_base) if stream.container.format.name in TIME_SEEK else 0
    previous = None
    previous_offset = 0
    current = following = decoded = None
    first_error = None
    returned = False
    opening = None
    asked = [(start + seconds + 2e-9) / float(stream.time_base) for seconds in times]
    for seconds in times:
        wanted = start + seconds
        if opening is not None and wanted <= opening:
            continue
        offset = max(int(wanted / stream.time_base), lowest)
        reuse = False
        if previous is not None and seconds - previous <= NEARBY:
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
                decoded, current = _decode_up_to(container, stream, offset, wanted + 1e-9, lowest, asked)
                current, following = _advance(decoded, current, None, wanted)
            except av.FFmpegError as exc:
                # Keep readable requests and preserve the normal error if all fail.
                first_error = first_error or exc
                continue
            if current is None:
                continue
        previous, previous_offset = seconds, offset
        returned = True
        if current.time is not None and current.time > wanted + LATE_START:
            opening = current.time + 1e-6  # the moment it is given as is rounded to microseconds
            yield None, current
        else:
            yield seconds, current
    if not returned and first_error is not None:
        raise first_error


def _display_image(frame, image=None):
    """The picture of a frame upright. `image`: the same picture as the decoder gives it, in another size."""
    image = image or frame.to_image()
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
    """JPEG stills at the given seconds from the start of the file; `crop` keeps only that part, at full detail.

    For moments before the first picture comes one still of it, at its own time and marked `first`. Where no picture
    came for a while, because the screen stood still, pictures are missing or the last one was before, the still says
    since when it stands (`since`).
    """
    return list(stills(path, seconds, max_side, crop))


def stills(path: Path | str, seconds: list[float], max_side: int, crop: Crop | None = None) -> Iterator[Frame]:
    """The stills of extract_frames, one after the other as they are made."""
    times = sorted(set(seconds))
    apart = [n for n, (a, b) in enumerate(itertools.pairwise(times), 1) if b - a > NEARBY]
    groups = [times[a:b] for a, b in itertools.pairwise([0, *apart, len(times)])]
    with open_media(path) as container:
        stream = video_stream(container)
        if stream is None:
            return
        count, threads = _decoders(stream, len(groups))
        if count == 1:
            _prepare(stream)
            yield from _stills(container, stream, times, max_side, crop)
            return
    with closing(_Opened(path, threads)) as opened, closing(_Opened(path, 0)) as patient:
        yield from _together(opened, patient, groups, max_side, crop, count)


def _together(
    opened: _Opened, patient: _Opened, groups: list[list[float]], max_side: int, crop: Crop | None, count: int
) -> Iterator[Frame]:
    """The same stills as in one go, from `count` groups of moments at a time.

    Where a file is damaged or cut off, a decoder with a thread or two gives up. With as many as FFmpeg likes it mostly goes
    on, as it does in one go: `patient` has those."""
    import av

    def make(times: list[float]) -> Iterator[Frame | av.FFmpegError]:
        error = None
        for source in (opened, patient):
            try:
                with source.one() as (container, stream):
                    try:
                        for still in _stills(container, stream, times, max_side, crop):
                            times = [t for t in times if t > still.seconds]
                            yield still
                    except av.FFmpegError as exc:
                        # Not out of here: one() gives a decoder that failed to nobody else. Each has threads and pictures,
                        # and with one for each damaged moment there was no memory left for the rest of the file.
                        error = error or exc
            except av.FFmpegError as exc:  # it could not be opened
                error = error or exc
            if not times:
                return
        if error:
            yield error

    first_error = opening = None
    returned = False
    with closing(streams.in_order(groups, make, count)) as made:
        for still in made:
            if isinstance(still, av.FFmpegError):
                first_error = first_error or still
            elif opening is None or still.seconds > opening:  # else once more the first picture, see _frames_at
                opening = still.seconds + 1e-6 if still.first else opening
                returned = True
                yield still
    if not returned and first_error is not None:
        raise first_error


def _stills(container, stream, times: list[float], max_side: int, crop: Crop | None) -> Iterator[Frame]:
    aspect = float(stream.sample_aspect_ratio or 1)
    if aspect <= 0:
        aspect = 1.0
    start = float(file_start(stream))
    for t, frame in _frames_at(container, stream, times):
        pixel_aspect = 1 / aspect if frame.rotation % 360 in (90, 270) else aspect
        image = as_ordinary(_fit(_display_image(frame), max_side, crop, pixel_aspect), frame)
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=82, optimize=True)
        came = t if frame.time is None else round(frame.time - start, 6)
        moment = came if t is None else t
        since = came if moment - came > OLD_PICTURE else None
        yield Frame(moment, buffer.getvalue(), image.width, image.height, first=t is None, since=since)




# --- Scene selection ---------------------------------------------------------------------------
#
# Instead of evenly spaced moments, pick moments that look different from each other: one frame per
# scene, near-identical moments left out. The video is decoded once with PyAV; sampled frames become
# small grey thumbnails (longest side THUMB pixels), normalised for brightness and contrast so that
# fades and auto-exposure do not count as change. A thumbnail pixel "changed" when it moved by more
# than PIXEL_DIFF; the share of changed pixels is the distance between two moments. A cut, a new
# caption or a dialog box changes enough pixels; sensor noise, compression and a mouse pointer do not.
#
# Decoding is what takes time, so it gets a time budget (SCAN_SECONDS). What is left of the video after
# that is looked at by its keyframes only, and the selection says so (CoarseRest): a moment between two
# keyframes leaves no trace there, and the reader must not take its absence for a fact.

THUMB = 240
PIXEL_DIFF = 24
NEAR_DUPLICATE = 0.001
FLAT_STD = 4.0
FAINT_TEXT = 0.00018  # share of a thumbnail's pixels: a short word in 16 px text on a 1080p page covers 6 of 32,400
NORM_STD = 50.0
MIN_STEP = 0.25
MAX_STEP = 0.5  # what stays on screen for a second is seen at least once ...
MAX_SAMPLES = 960  # ... in videos up to 8 minutes; longer ones get wider steps (a thumbnail takes 65 KB)
MAX_KEYFRAMES = 120
LONG_ENOUGH = 1.0  # seconds past which more time on screen makes a scene only a little more worth showing
MAX_SCENES = 240  # comparing every scene with every other takes 1 s for this many, 5 s for twice as many
FULL_SCAN_PIXELS = 20 * 30 * 1920 * 1080  # about 20 seconds of 1080p at 30 fps: every frame is decoded
SKIP_MIN_RATE = 20  # frames per second from which frames no other frame needs may be skipped
SCAN_SECONDS = 3.0  # time for the pictures of the video, in order; past it only keyframes are decoded
KEYFRAME_SECONDS = 3.0  # time for those; past it the rest gets evenly spaced frames


@dataclass(frozen=True)
class CoarseRest:
    """The part of a video, up to its end, in which short moments can have gone unnoticed."""

    start: float
    gap: float | None  # longest time between two pictures looked at; None: none was, frames are evenly spaced
    before: float | None = None  # with None there: the time between two pictures up to `start`, if over a second


@dataclass(frozen=True)
class SceneSelection:
    times: list[float]
    scenes: int
    coarse: CoarseRest | None = None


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
    """Share of changed pixels between thumbnail `a` and each thumbnail in `others`.

    Up to four at a time in the same small memory, which stays in the processor's cache: four times as fast as with new
    memory for all of them. From -PIXEL_DIFF to PIXEL_DIFF a pixel did not change. With PIXEL_DIFF added that is from 0
    to twice as much, and as a number without a sign everything below 0 is larger: one comparison instead of two."""
    import numpy as np

    count = np.empty(len(others), int)
    moved = np.empty((min(4, len(others)), *a.shape), np.int16)
    changed = np.empty(moved.shape, bool)
    for at in range(0, len(others), 4):
        some = others[at : at + 4]
        n = len(some)
        np.subtract(some, a - PIXEL_DIFF, out=moved[:n])
        np.greater(moved[:n].view(np.uint16), 2 * PIXEL_DIFF, out=changed[:n])
        count[at : at + n] = [np.count_nonzero(one) for one in changed[:n]]
    return count / a.size


def _is_page(before, thumb) -> bool:
    """Whether a frame with too little contrast for a scene is an empty page with a line of text on it.

    A few pixels stand out from the background, more than noise does (at most 4 grey levels, measured),
    and the sample before looks the same: a title that fades in is as faint for a moment, but never still.
    """
    import numpy as np

    stands_out = np.abs(thumb - np.median(thumb)) > PIXEL_DIFF / 3
    moving = np.abs(thumb - before) > PIXEL_DIFF / 4
    return bool(stands_out.mean() >= FAINT_TEXT > moving.mean())


def _keyframes(container, stream, offset: float, step: float, after: float = -1.0):
    """Decode only keyframe packets after that moment, at most one per `step` seconds.

    Keyframes decode on their own, so the other packets are skipped before decoding. Setting
    skip_frame is not enough: FFmpeg's VP9 decoder ignores it and decodes every frame.
    A decoder that was in use may still hold other frames; those are left out.
    """
    import av

    codec = stream.codec_context
    next_time = 0.0
    sent = set()

    def only_keyframes(frames):
        return (frame for frame in frames if frame.key_frame or frame.pts in sent)

    for packet in container.demux(stream):
        if not packet.is_keyframe or not packet.size or packet.pts is None:
            continue
        t = float(packet.pts * stream.time_base) - offset
        if t + 1e-6 < next_time or t - 1e-6 <= after:
            continue
        next_time = (int(max(t, 0.0) / step + 1e-6) + 1) * step
        sent.add(packet.pts)
        yield from only_keyframes(codec.decode(packet))
    try:
        last = codec.decode(None)
    except av.EOFError:
        return  # the caller had read to the end of the file already
    yield from only_keyframes(last)


def _seconds(frame, stream, offset: float) -> float | None:
    """Frame time from its pts and the stream's time base.

    Frames from codec_context.decode carry no time base in older PyAV versions (frame.time is NaN).
    """
    if frame.pts is None or not stream.time_base:
        return None
    return max(float(frame.pts * stream.time_base) - offset, 0.0)


@dataclass
class _Samples:
    fine: list[_Scene]  # from the start of the video, `step` seconds apart
    step: float
    fine_until: float  # the end of the video, or where the time ran out
    rest: list[_Scene]  # keyframes after that
    ahead: list[_Scene] = field(default_factory=list)  # further on, as close as in `fine`, where the time left holes before
    timed_out: bool = False  # even the keyframes took too long; `rest` is empty then


@dataclass(frozen=True)
class _Look:
    """What every decoder of a scan needs to know."""

    duration: float
    step: float
    size: tuple[int, int]  # of the thumbnails
    offset: float  # the time of the file's start on its own clock
    deadline: float


class _InOneGo(Exception):
    """The video has to be decoded from its start to its end."""


def _look(frames, stream, look: _Look, begin: float = 0.0, end: float = math.inf) -> Iterator[tuple[_Scene, bool]]:
    """Thumbnails of the frames between two multiples of `step`, one for each `step`, and whether there was time for it.
    The first without is the last."""
    next_time = begin
    # Screen recorders write a frame only when something changes, so one that came too soon after a sample
    # may be all there is of the seconds after it.
    held = None
    for frame in frames:
        t = _seconds(frame, stream, look.offset)
        if t is None or t + 1e-6 < begin:
            continue
        if held and t - held[0] >= look.step:
            yield _Scene(held[0], *_thumb(held[1], look.size)), True
        if t + 1e-6 >= end:
            return
        if time.monotonic() > look.deadline:
            yield _Scene(t, *_thumb(frame, look.size)), False
            return
        held = (t, frame) if t + 1e-6 < next_time else None
        if held:
            continue
        yield _Scene(t, *_thumb(frame, look.size)), True
        next_time = (int(t / look.step + 1e-6) + 1) * look.step
    if held and look.duration - held[0] >= look.step:
        yield _Scene(held[0], *_thumb(held[1], look.size)), True


@dataclass(frozen=True)
class _Piece:
    """A part of the video that can be decoded on its own."""

    seek: int | None  # None: from the start of the file
    begin: float
    end: float


def _pieces(container, stream, look: _Look) -> Iterator[_Piece]:
    """The video in pieces of up to 7.5 seconds, or as long as its keyframes are apart. In short videos these are twice as
    many as there are decoders, because some parts of a video take several times as long as others.

    Each begins at the first multiple of `step` after a keyframe, so that the thumbnails are the same as in one go."""
    import av

    # Finding a keyframe costs a search in the first two. In Ogg the first picture after a seek can have a wrong time.
    if stream.container.format.name in (*TIME_SEEK, "ogg"):
        return
    count = 2 * DECODERS * math.ceil(look.duration / 60)
    seek, begin, last = None, 0.0, 0
    for number in range(1, count):
        # Minutes without a keyframe: some files say that they are much longer than they are.
        if time.monotonic() > look.deadline or number - last > 64:
            break
        there = int((look.offset + look.duration * number / count) / stream.time_base)
        try:
            _seek(container, stream, there)
            packet = next(packets(container, stream), None)
        except av.FFmpegError:
            continue
        t = _seconds(packet, stream, look.offset) if packet and packet.is_keyframe else None
        if t is None:
            continue
        end = math.ceil(t / look.step - 1e-6) * look.step
        if end > begin:
            yield _Piece(seek, begin, end)
            # Not `there`: a container that has read on knows further keyframes, and might take one between the two.
            seek, begin, last = min(there, packet.pts), end, number
    yield _Piece(seek, begin, math.inf)


def _look_together(opened: _Opened, pieces: Iterator[_Piece], look: _Look, count: int) -> Iterator[tuple[_Scene, bool]]:
    """What _look() gives for the whole video, from `count` pieces at a time. Raises _InOneGo."""
    import av

    late: list[_Piece] = []

    def one(piece: _Piece) -> Iterator[tuple[_Scene, bool]]:
        try:
            yield from seen_in(piece)
        except av.error.InvalidDataError as exc:  # a decoder with more threads may go on, see _together
            late.append(piece)
            raise _InOneGo from exc

    def seen_in(piece: _Piece) -> Iterator[tuple[_Scene, bool]]:
        with opened.one(new=piece.seek is None) as (container, stream):
            if piece.seek is None:
                frames = decode_frames(container, stream)
            else:
                _seek(container, stream, piece.seek)
                frames = decode_frames(container, stream, OPENING_PACKETS)
                # After some keyframes a decoder gives no picture for a while, or none at all: see _decode_up_to.
                first = next(frames, None)
                t = first and _seconds(first, stream, look.offset)
                if t is None or t > piece.begin + 1e-6:
                    late.append(piece)
                    raise _InOneGo
                frames = itertools.chain([first], frames)
            for sample in _look(frames, stream, look, piece.begin, piece.end):
                if late:
                    return  # what the pieces before give is of no use any more
                yield sample

    with closing(streams.in_order(pieces, one, count)) as seen:
        yield from seen


def _scan(path: Path, duration: float, slowed: float = 1.0) -> _Samples:
    """Thumbnails of the video in order, and of its keyframes from where SCAN_SECONDS ran out."""
    try:
        return _scan_with(path, duration, slowed, together=True)
    except _InOneGo:
        return _scan_with(path, duration, slowed, together=False)


def _scan_with(path: Path, duration: float, slowed: float, together: bool) -> _Samples:
    deadline = time.monotonic() + SCAN_SECONDS * slowed
    # Up to a minute a quarter of a second, then growing with the length to MAX_STEP.
    step = max(MIN_STEP, min(MAX_STEP, duration / 240), duration / MAX_SAMPLES)
    found = _Samples([], step, duration, [])
    with open_media(path) as container:
        stream = video_stream(container)
        if stream is None:
            return found
        _prepare(stream)
        codec = stream.codec_context
        width, height = codec.width or 1920, codec.height or 1080
        scale = THUMB / max(width, height)
        size = (max(8, round(width * scale)), max(8, round(height * scale)))
        rate = float(stream.average_rate or 30)
        # Half of the usual encoders' frames are referenced by no other frame. Without them the scan is
        # up to twice as fast and samples lie a few frames later. FFmpeg's VP9 decoder ignores this.
        skip = duration * rate * width * height > FULL_SCAN_PIXELS and rate >= SKIP_MIN_RATE
        codec.skip_frame = "NONREF" if skip else "DEFAULT"
        offset = float(file_start(stream))
        look = _Look(duration, step, size, offset, deadline)
        opened = None
        if together and _decoders(stream, DECODERS)[0] > 1:
            pieces = _pieces(container, stream, look)
            begun = list(itertools.islice(pieces, DECODERS))
            count, threads = _decoders(stream, len(begun))
            if count > 1:
                opened = _Opened(path, threads, codec.skip_frame)
            elif begun:
                raise _InOneGo  # `container` is not at its start any more
        if opened:
            with closing(opened), closing(_look_together(opened, itertools.chain(begun, pieces), look, count)) as seen:
                in_time = _collect(seen, found)
        else:
            in_time = _collect(_look(decode_frames(container, stream), stream, look), found)
        if in_time:
            return found

        if opened:
            _seek(container, stream, int((offset + found.fine_until) / stream.time_base))
        # Else reading goes on where it stopped.
        deadline = time.monotonic() + KEYFRAME_SECONDS * slowed
        keyframes = _keyframes(container, stream, offset, max(MIN_STEP, duration / MAX_KEYFRAMES), found.fine_until)
        for frame in keyframes:
            if time.monotonic() > deadline:
                found.rest.clear()
                found.timed_out = True
                break
            t = _seconds(frame, stream, offset)
            if t is not None:
                found.rest.append(_Scene(t, *_thumb(frame, size)))
    return found


def _collect(seen: Iterator[tuple[_Scene, bool]], found: _Samples) -> bool:
    """Whether the time was enough for all of them."""
    enough = True
    for scene, in_time in seen:
        if enough and not in_time:
            enough = False
            found.fine_until = min(scene.seconds, found.fine_until)
            found.rest.append(scene)
        else:
            (found.fine if enough else found.ahead).append(scene)
    return enough


def _group(samples: list[_Scene], duration: float) -> list[_Scene]:
    """One scene per run of samples that look nearly the same as the first sample of the run.

    The scene is shown by the middle sample of its run; its weight is how long it is on screen.
    """
    runs: list[list[_Scene]] = []
    for sample in samples:
        if runs and _changed(runs[-1][0].thumb, [sample.thumb])[0] < NEAR_DUPLICATE:
            runs[-1].append(sample)
        else:
            runs.append([sample])
    scenes = []
    for index, run in enumerate(runs):
        end = runs[index + 1][0].seconds if index + 1 < len(runs) else max(duration, run[0].seconds)
        middle, before = run[len(run) // 2], run[len(run) // 2 - 1]
        flat = middle.flat and (len(run) == 1 or not _is_page(before.thumb, middle.thumb))
        scenes.append(_Scene(middle.seconds, middle.thumb, flat, max(end - run[0].seconds, 1e-3)))
    return scenes


def _thin(scenes: list[_Scene], limit: int) -> list[_Scene]:
    """At most `limit` scenes: the shortest that look most like a neighbour in time are folded into it."""
    scenes = [replace(s) for s in scenes]
    change = [_changed(a.thumb, [b.thumb])[0] for a, b in zip(scenes, scenes[1:])]  # between scene i and i + 1
    while len(scenes) > limit:
        # The opening stays, as in _select.
        loss = [scenes[i].weight * min(change[i - 1 : i + 1]) for i in range(1, len(scenes))]
        drop = loss.index(min(loss)) + 1
        into = drop + 1 if drop < len(change) and change[drop] < change[drop - 1] else drop - 1
        scenes[into].weight += scenes[drop].weight
        del scenes[drop]
        del change[drop - 1 : drop + 1]
        if drop < len(scenes):
            change.insert(drop - 1, _changed(scenes[drop - 1].thumb, [scenes[drop].thumb])[0])
    return scenes


def _select(scenes: list[_Scene], count: int, duration: float) -> tuple[list[_Scene], int]:
    """Drop repeats, then the least informative scenes until `count` remain.

    Returns the chosen scenes and the number of distinct scenes before the budget was applied.
    """
    import numpy as np

    scenes = [s for s in scenes if not s.flat] or scenes  # blank frames only if nothing else is there
    n = len(scenes)
    thumbs = np.stack([s.thumb for s in scenes])
    seconds = np.array([s.seconds for s in scenes])
    end = max(duration, seconds[-1])
    max_gap = 2 * end / count
    far = np.abs(seconds[:, None] - seconds[None, :]) > max_gap
    # Of two that are far apart it matters only whether they look the same, and mostly a few rows tell that they don't. Then
    # they stay at infinity here.
    dist = np.full((n, n), np.inf)
    rows = max(1, thumbs.shape[1] // 16)
    share = len(range(0, thumbs.shape[1], rows)) / thumbs.shape[1]
    for i in range(n - 1):
        near_by = i + 1 + np.count_nonzero(~far[i, i + 1 :])
        dist[i, i + 1 : near_by] = _changed(thumbs[i], thumbs[i + 1 : near_by])
        at_least = _changed(thumbs[i, ::rows], thumbs[near_by:, ::rows]) * share
        for j in near_by + np.flatnonzero(at_least < NEAR_DUPLICATE):
            dist[i, j] = _changed(thumbs[i], thumbs[j : j + 1])[0]
    dist = np.minimum(dist, dist.T)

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
        # Three times count: the scene's own time on screen and the time it stands for, each up to
        # LONG_ENOUGH, and past that the second one a little. In a video that moves all the time every
        # sample is a scene; the few that took in the others outweighed a message shown for a second.
        itself = np.minimum(weight, LONG_ENOUGH)
        while alive.sum() > count:
            near = np.where(far | ~alive, np.inf, dist)
            order = np.flatnonzero(alive)
            loss = np.full(n, np.inf)
            stands_for = weight[order]
            shown = (itself[order] + np.minimum(stands_for, LONG_ENOUGH)) * stands_for**0.25
            loss[order] = shown * near[order].min(axis=1)
            if count > 1:
                loss[order[0]] = np.inf
            # Of more than `count` scenes one always does, and the scenes next to it are no more than two slots away.
            keeps_cover = gaps(order) <= max_gap
            if np.isfinite(loss[keeps_cover]).any():
                loss[~keeps_cover] = np.inf
            drop = int(order[np.lexsort((weight[order], loss[order]))[0]])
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


def pick_scenes(path: Path, duration: float, count: int, slowed: float = 1.0) -> SceneSelection | None:
    """Up to `count` moments that look different from each other, sorted by time.

    `slowed` times as much time is allowed for it, where the computer does something else besides.
    `coarse` names the part in which the scan did not see every second. Returns None when the video has
    no video track, no known duration or, on a slow computer, too few keyframes, and raises TimeoutError
    when nothing could be scanned in time; use sample_times then.
    """
    if count < 1:
        raise ValueError("count must be at least 1")
    if duration <= 0:
        return None
    found = _scan(path, duration, slowed)
    samples, end = found.fine + found.rest, duration
    coarse, spaced = None, []
    rest = duration - found.fine_until
    if rest > 0:
        share = count * rest / duration
        if len(found.rest) >= 2 * share:
            behind = sorted(found.rest + found.ahead, key=lambda s: s.seconds)
            samples = found.fine + behind
            looked = [found.fine_until, *(s.seconds for s in behind), duration]
            gap = max(found.step, *(b - a for a, b in zip(looked, looked[1:])))
        else:
            # Too few keyframes to tell scenes apart: this part gets its share of evenly spaced frames.
            samples, end, gap = found.fine, found.fine_until, None
            if samples and count > 1:
                spaced = [end + t for t in sample_times(rest, min(count - 1, max(1, round(share))))]
        # In a very long video the part before was not seen every second either.
        wide = found.step if found.step > 1 else None
        coarse = CoarseRest(found.fine_until, None, wide) if gap is None else CoarseRest(0.0 if wide else found.fine_until, gap)
    elif found.step > 1:
        coarse = CoarseRest(0.0, found.step)
    if coarse and coarse.gap is not None and coarse.gap <= 1:
        coarse = None  # as close as in the part before
    if not samples:
        if found.timed_out:
            raise TimeoutError(f"the scene scan took longer than {(SCAN_SECONDS + KEYFRAME_SECONDS) * slowed:g} s")
        return None
    chosen, distinct = _select(_thin(_group(samples, end), MAX_SCENES), count - len(spaced), end)
    # Rounding down can move a sample just before a cut and select the previous scene.
    return SceneSelection(sorted([s.seconds for s in chosen] + spaced), distinct + len(spaced), coarse)
