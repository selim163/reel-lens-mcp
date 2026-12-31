import io
import math
import random
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest
from conftest import quick
from hypothesis import example, given, settings, strategies as st
from PIL import Image, ImageDraw

from reel_lens import frames as frames_module
from reel_lens.frames import auto_frame_count, extract_frames, pick_scenes, probe, sample_times


def test_sample_times_are_slice_centres():
    assert sample_times(8, 4) == [1.0, 3.0, 5.0, 7.0]
    assert sample_times(0, 5) == [0.0]
    with pytest.raises(ValueError):
        sample_times(10, 0)


@pytest.mark.parametrize(("duration", "expected"), [(0, 1), (3, 4), (16, 4), (30, 8), (45, 11), (600, 12)])
def test_auto_frame_count(duration, expected):
    assert auto_frame_count(duration) == expected


def test_probe(clip, silent_clip):
    info = probe(clip)
    assert 3.8 <= info.duration <= 4.3
    assert info.has_video and info.has_audio
    assert probe(silent_clip).has_audio is False


class _Pipe(io.RawIOBase):
    """A file that can't be rewound, so the writer never adds the duration to the beginning."""

    def __init__(self, path):
        self.file = path.open("wb")

    def writable(self):
        return True

    def write(self, data):
        return self.file.write(data)

    def close(self):
        self.file.close()
        super().close()


@pytest.fixture(params=["matroska", "asf"])
def untimed_recording(request, tmp_path):
    """Three seconds of video starting at 2 s, muxed without a duration like a live recording."""
    from fractions import Fraction

    import av

    path = tmp_path / "recording.mkv"  # the name only has to be one the tools allow, FFmpeg goes by the content
    with _Pipe(path) as pipe, av.open(pipe, "w", format=request.param) as out:
        stream = out.add_stream("mpeg4", rate=10)
        stream.width = stream.height = 64
        stream.pix_fmt = "yuv420p"
        for i in range(30):
            image = Image.new("RGB", (64, 64), "red" if i < 15 else "blue")
            frame = av.VideoFrame.from_image(image)
            frame.pts, frame.time_base = 20 + i, Fraction(1, 10)
            out.mux(stream.encode(frame))
        out.mux(stream.encode())
    with av.open(str(path)) as video:
        track = video.streams.video[0]
        assert not video.duration and not track.duration
        assert track.start_time * track.time_base == 2
    return path


def test_missing_duration_keeps_later_mcp_requests(untimed_recording, cache_env, computers_time):
    import base64

    import anyio

    from reel_lens.server import server

    args = {"path": str(untimed_recording), "seconds": [0.2, 2.4]}
    result = anyio.run(server.call_tool, "frames_at", args)
    pictures = [base64.b64decode(block.data) for block in result.content if block.type == "image"]
    assert [_dominant(image) for image in pictures] == ["red", "blue"]
    assert probe(untimed_recording).duration == pytest.approx(3.0)


@pytest.mark.parametrize("with_video", [False, True])
def test_missing_duration_ignores_cover_art(untimed_recording, monkeypatch, with_video, computers_time):
    from contextlib import contextmanager
    from types import SimpleNamespace

    import av
    from av.stream import Disposition

    original_open = av.open

    @contextmanager
    def cover_first(path, *args, **kwargs):
        with original_open(path, *args, **kwargs) as media:
            track = media.streams.video[0]
            cover = SimpleNamespace(
                disposition=Disposition.attached_pic, duration=None, time_base=track.time_base, start_time=0,
            )

            class Streams(list):
                audio = ()
                video = [cover, track] if with_video else [cover]

            def packets(stream):
                assert stream is track, "cover art has no timeline"
                return media.demux(stream)

            streams = Streams(Streams.video)
            yield SimpleNamespace(duration=None, format=media.format, streams=streams, demux=packets)

    monkeypatch.setattr(av, "open", cover_first)
    info = probe(untimed_recording)
    assert info.has_video is with_video
    assert info.duration == pytest.approx(3.0 if with_video else 0.0)


def test_missing_duration_uses_the_latest_presentation_time(tmp_path, computers_time):
    from fractions import Fraction

    import av

    path = tmp_path / "reordered.mkv"
    with av.open(str(path), "w", options={"live": "1"}) as out:
        track = out.add_stream("libx264", rate=25)
        track.width = track.height = 64
        track.pix_fmt = "yuv420p"
        track.codec_context.max_b_frames = 2
        track.options = {"x264-params": "b-adapt=0:b-pyramid=none:scenecut=0"}
        for i in range(100):
            frame = av.VideoFrame.from_image(Image.new("RGB", (64, 64), (i, 0, 0)))
            frame.pts, frame.time_base = i, Fraction(1, 25)
            out.mux(track.encode(frame))
        out.mux(track.encode())

    with frames_module.open_media(path) as media:
        track = frames_module.video_stream(media)
        assert not media.duration and not track.duration
        ends = [packet.pts + packet.duration for packet in media.demux(track) if packet.pts is not None]
        assert ends[-1] < max(ends)  # The last packet is a B-frame, not the end of the timeline.
    assert probe(path).duration == pytest.approx(4.0)


def test_missing_duration_of_raw_video_is_not_searched_for(tmp_path, monkeypatch):
    """Raw H.264 has no times, so reading a long file to its end would find nothing."""
    import av

    path = tmp_path / "raw.h264"
    with av.open(str(path), "w", format="h264") as out:
        stream = out.add_stream("libx264", rate=10)
        stream.width, stream.height, stream.pix_fmt = 64, 64, "yuv420p"
        for _ in range(20):
            out.mux(stream.encode(av.VideoFrame(64, 64, "yuv420p")))
        out.mux(stream.encode())
    with frames_module.open_media(path) as container:
        assert frames_module._recorded_duration(container) == 0
        assert len(list(container.demux())) > 10, "the search ended at the first packet"


def test_missing_duration_discards_packets_before_a_read_error(untimed_recording, monkeypatch):
    from contextlib import contextmanager
    from types import SimpleNamespace

    import av

    original = frames_module.open_media

    @contextmanager
    def damaged(*args, **kwargs):
        with original(*args, **kwargs) as media:
            def packets(stream):
                yield next(media.demux(stream))
                raise av.InvalidDataError(1, "damaged packet")

            yield SimpleNamespace(duration=media.duration, streams=media.streams, format=media.format, demux=packets)

    monkeypatch.setattr(frames_module, "open_media", damaged)
    assert probe(untimed_recording).duration == 0


def test_missing_duration_never_reports_a_partial_scan(untimed_recording, monkeypatch, computers_time):
    from types import SimpleNamespace

    # Expire after the first packet. Reporting its end as the file length would clamp later requests.
    assert probe(untimed_recording).duration == pytest.approx(3.0)
    clock = iter([0.0, 0.0])
    monkeypatch.setattr(frames_module, "time", SimpleNamespace(monotonic=lambda: next(clock, 60.0)))
    assert probe(untimed_recording).duration == 0


def _starts_late(path, starts_at):
    """Four seconds of pictures from `starts_at` seconds on the file's own clock."""
    from fractions import Fraction

    import av

    with av.open(str(path), "w") as out:
        stream = out.add_stream("mpeg4", rate=10, options={"g": "10"})
        stream.width = stream.height = 64
        stream.pix_fmt = "yuv420p"
        for i in range(40):
            frame = av.VideoFrame.from_image(Image.new("RGB", (64, 64), "red"))
            frame.pts, frame.time_base = round(starts_at * 10) + i, Fraction(1, 10)
            out.mux(stream.encode(frame))
        out.mux(stream.encode())
    return path


@pytest.mark.parametrize("starts_at", [1, 7])
@pytest.mark.parametrize("name", ["late.mkv", "late.nut", "late.wmv"])
def test_duration_leaves_out_the_time_before_a_late_start(tmp_path, name, starts_at, computers_time):
    """FFmpeg writes when the recording ends on its own clock, 5 or 11 s, where its length belongs."""
    import av

    path = _starts_late(tmp_path / name, starts_at)
    with av.open(str(path)) as video:
        assert video.start_time == starts_at * 1_000_000 and video.duration >= (starts_at + 3.9) * 1_000_000
    assert probe(path).duration == pytest.approx(4, abs=0.11)


@pytest.mark.parametrize("starts_at", [2, 7])
def test_duration_that_is_the_length_stays(tmp_path, starts_at):
    """A file whose field really holds the length: its pictures go on after 4 s on its own clock."""
    import struct

    path = _starts_late(tmp_path / "late.mkv", starts_at)
    data = path.read_bytes()
    field = b"\x44\x89\x88"  # Duration, 8 bytes, in milliseconds
    assert data.count(field) == 1
    at = data.index(field) + 3
    assert struct.unpack(">d", data[at:at + 8])[0] == pytest.approx((starts_at + 4) * 1000, abs=110)
    path.write_bytes(data[:at] + struct.pack(">d", 4000) + data[at + 8:])
    assert probe(path).duration == 4


def test_look_at_the_end_of_a_late_start_has_a_time_limit(tmp_path, monkeypatch):
    from types import SimpleNamespace

    path = _starts_late(tmp_path / "late.mkv", 7)
    clock = iter([0.0])
    monkeypatch.setattr(frames_module, "time", SimpleNamespace(monotonic=lambda: next(clock, 60.0)))
    assert probe(path).duration == pytest.approx(11, abs=0.11)


def test_a_start_within_half_a_second_is_not_looked_into(tmp_path):
    """Many files start a few pictures late. Reading their end each time would cost more than it gives."""
    assert probe(_starts_late(tmp_path / "ordinary.mkv", 0.5)).duration == pytest.approx(4.5, abs=0.11)


def _dominant(jpeg: bytes) -> str:
    r, g, b = Image.open(io.BytesIO(jpeg)).convert("RGB").resize((1, 1)).getpixel((0, 0))
    return "red" if r > b else "blue"


def test_frames_land_on_the_right_moment(clip):
    frames = extract_frames(clip, [1.0, 3.0], max_side=1024)
    assert [f.seconds for f in frames] == [1.0, 3.0]
    assert [_dominant(f.jpeg) for f in frames] == ["red", "blue"]


def test_uniform_samples_show_the_cut_at_the_last_slice_centre(tmp_path):
    # At 30 fps the last of three slice centres is exactly the cut at frame 25.
    red, blue = (Image.new("RGB", SIZE, colour) for colour in ("red", "blue"))
    path = _write(tmp_path / "cut.mp4", [red] * 25 + [blue] * 5, fps=30)
    times = sample_times(probe(path).duration, 3)
    frames = extract_frames(path, times, max_side=256)
    assert [_dominant(frame.jpeg) for frame in frames] == ["red", "red", "blue"]


@pytest.mark.parametrize("with_audio", [False, True])
def test_uniform_samples_keep_the_cut_at_fractional_frame_rates(tmp_path, with_audio):
    import subprocess
    from fractions import Fraction

    import imageio_ffmpeg

    # The last of four slice centres falls exactly on frame 49. The MP4 duration
    # in whole microseconds would place the sample just before the cut.
    red, blue = (Image.new("RGB", SIZE, colour) for colour in ("red", "blue"))
    path = _write(tmp_path / "cut.mp4", [red] * 49 + [blue] * 7, fps=Fraction(30000, 1001))
    if with_audio:
        # A shorter audio track must not change the selected video frames.
        combined = tmp_path / "with-audio.mp4"
        subprocess.run(
            [
                imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-i", str(path),
                "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono:d=1.8", "-c:v", "copy", "-c:a", "aac", str(combined),
            ],
            check=True,
        )
        path = combined
    times = sample_times(probe(path).duration, 4)
    frames = extract_frames(path, times, max_side=256)
    assert [_dominant(frame.jpeg) for frame in frames] == ["red", "red", "red", "blue"]


class _Streams(list):
    """Tracks as a list, with the video and audio views of PyAV's StreamContainer."""

    @property
    def video(self):
        return [s for s in self if s.type == "video"]

    @property
    def audio(self):
        return [s for s in self if s.type == "audio"]


@pytest.mark.parametrize(
    ("total_us", "start", "length", "time_base", "expected"),
    [
        # The track ends exactly half a microsecond after the rounded total: its clock counts.
        (1_000_000, 0, 2_000_001, (1, 2_000_000), 1.0000005),
        # One microsecond apart: the container's total stays.
        (2_000_001, 0, 180_000, (1, 90_000), 2.000001),
        # Within half a microsecond, but the track starts later, as in MPEG-TS: the container's total stays.
        (1_868_533, 3003, 56_056, (1, 30_000), 1.868533),
    ],
)
def test_probe_takes_the_track_clock_only_when_it_matches_the_total(
    tmp_path, monkeypatch, total_us, start, length, time_base, expected
):
    from contextlib import nullcontext
    from fractions import Fraction
    from types import SimpleNamespace

    import av
    from av.stream import Disposition

    track = SimpleNamespace(
        type="video", start_time=start, duration=length, time_base=Fraction(*time_base), disposition=Disposition(0),
        codec_context=None,
    )
    container = SimpleNamespace(start_time=0, duration=total_us, streams=_Streams([track]))
    monkeypatch.setattr(av, "open", lambda path, **options: nullcontext(container))
    assert probe(tmp_path / "clip.mp4").duration == expected


def test_uniform_samples_keep_each_frame_of_a_short_burst(tmp_path):
    colours = ["red", "blue", "red", "blue"]
    path = _write(tmp_path / "burst.mp4", [Image.new("RGB", SIZE, c) for c in colours], fps=100)
    times = sample_times(probe(path).duration, 4)
    frames = extract_frames(path, times, max_side=256)
    assert [_dominant(frame.jpeg) for frame in frames] == colours


def test_frame_between_updates_shows_what_is_still_on_screen(tmp_path):
    # A slide is visible until the next one starts, even just before the cut.
    pictures = [Image.new("RGB", SIZE, colour) for colour in ("red", "blue")]
    path = _write(tmp_path / "slides.mp4", pictures, fps=1)

    frames = extract_frames(path, [0.01, 0.99, 1.0, 1.75], max_side=256)

    assert [_dominant(frame.jpeg) for frame in frames] == ["red", "red", "blue", "blue"]


def test_exact_non_keyframe_boundary_with_uneven_timestamps(tmp_path):
    from fractions import Fraction

    import av

    # A small status indicator changes between keyframes in a variable-rate recording.
    path = tmp_path / "indicator.mp4"
    with av.open(str(path), "w") as out:
        stream = out.add_stream("mpeg4", rate=100)
        stream.width, stream.height = 320, 180
        stream.pix_fmt = "yuv420p"
        stream.codec_context.time_base = Fraction(1, 100)
        stream.codec_context.max_b_frames = 0
        for tick in (0, 7, 23, 41):
            picture = Image.new("RGB", (320, 180), "gray")
            picture.paste("red" if tick < 23 else "blue", (0, 0, 32, 32))
            frame = av.VideoFrame.from_image(picture)
            frame.pts = tick
            frame.time_base = Fraction(1, 100)
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)

    # Check the encoded fixture. A keyframe at the cut would bypass the look-ahead.
    with av.open(str(path)) as video:
        decoded = list(video.decode(video=0))
        assert [frame.time for frame in decoded] == pytest.approx([0, 0.07, 0.23, 0.41])
        assert not decoded[2].key_frame

    frames = extract_frames(path, [0.229, 0.230, 0.231], max_side=320, crop=(0, 0, 0.1, 0.15))
    assert [_dominant(frame.jpeg) for frame in frames] == ["red", "blue", "blue"]


def test_scene_selection_preserves_fractional_cut_time(tmp_path):
    pictures = [Image.new("RGB", SIZE, colour) for colour in ("red", "blue")]
    path = _write(tmp_path / "cut.mp4", pictures, fps=3)
    selection = _scenes(path)

    assert selection.times == pytest.approx([0, 1 / 3])
    frames = extract_frames(path, selection.times, max_side=256)
    assert [_dominant(frame.jpeg) for frame in frames] == ["red", "blue"]


def test_nearby_frames_share_decoder_and_match_individual_requests(clip, monkeypatch):
    # Include a duplicate, both sides of the cut, an exact timestamp and a distant group.
    times = [3.25, 1.99, 2.0, 2.01, 1.99, 2.09, 3.20, 4.0]
    crop = (0, 0, 0.5, 0.5)
    expected = [extract_frames(clip, [t], 128, crop)[0] for t in sorted(set(times))]
    assert [_dominant(f.jpeg) for f in expected[:3]] == ["red", "blue", "blue"]
    decode_calls = 0
    original_decode = frames_module.decode_frames

    def count_decodes(*args, **kwargs):
        nonlocal decode_calls
        decode_calls += 1
        return original_decode(*args, **kwargs)

    monkeypatch.setattr(frames_module, "decode_frames", count_decodes)
    assert extract_frames(clip, times, 128, crop) == expected
    assert decode_calls == 3


def _moving_clip(path, codec="libx264"):
    import av

    options = {"movflags": "+faststart"} if path.suffix == ".mp4" else {}
    with av.open(str(path), "w", options=options) as out:
        stream = out.add_stream(codec, rate=30)
        stream.width, stream.height = 320, 240
        stream.pix_fmt = "yuvj420p" if codec == "mjpeg" else "yuv420p"
        if codec == "libx264":
            stream.options = {"g": "6", "bf": "0", "keyint_min": "6", "sc_threshold": "0"}
        for i in range(90):
            image = Image.new("RGB", (320, 240), "navy")
            ImageDraw.Draw(image).rectangle((3 * i, 40, 3 * i + 40, 180), fill="yellow")
            out.mux(stream.encode(av.VideoFrame.from_image(image)))
        out.mux(stream.encode())
    return path


def test_nearby_requests_without_index_seek_only_across_keyframes(tmp_path):
    from types import SimpleNamespace

    import av

    path = _moving_clip(tmp_path / "short-gops.mp4")
    with av.open(str(path)) as video:
        stream = video.streams.video[0]
        # Expose only the stream attributes available before PyAV 17.
        unindexed = SimpleNamespace(codec_context=stream.codec_context, container=video)
        decoded = video.decode(stream)
        frames = [next(decoded) for _ in range(8)]
        assert [i for i, frame in enumerate(frames) if frame.key_frame] == [0, 6]

        # Frame 1 is buffered after requesting frame 0. Frame 3 can reuse that
        # decoder, while seeking for frame 7 can start from keyframe 6.
        assert not frames_module._new_keyframe(unindexed, frames[0].pts, frames[1], frames[3].pts)
        assert frames_module._new_keyframe(unindexed, frames[0].pts, frames[1], frames[7].pts)


def test_nearby_damaged_packet_matches_single_requests(tmp_path):
    import av

    path = _moving_clip(tmp_path / "damaged.mp4")
    with av.open(str(path)) as video:
        packet = next(p for p in video.demux(video=0) if p.pts * p.time_base * 30 == 10)
        assert not packet.is_keyframe and packet.size > 4
        offset = packet.pos
    with path.open("r+b") as file:
        file.seek(offset)
        file.write(b"\xff" * 4)

    times = [0.25, 0.45]
    expected = [extract_frames(path, [t], 256)[0] for t in times]
    assert expected[0].jpeg != expected[1].jpeg
    assert extract_frames(path, times, 256) == expected
    # A request that fails even after seeking must not discard its readable neighbours.
    with pytest.raises(av.InvalidDataError):
        extract_frames(path, [0.33], 256)
    assert extract_frames(path, [0.25, 0.33, 0.45], 256) == expected


def test_nearby_truncated_file_omits_unreadable_times(tmp_path):
    import av

    path = _moving_clip(tmp_path / "short.mp4")
    with av.open(str(path)) as video:
        # End at a packet boundary so decoding stops cleanly, without a corrupt packet.
        packet = next(p for p in video.demux(video=0) if p.pos >= path.stat().st_size // 2 and p.is_keyframe)
        end = float(packet.pts * packet.time_base)
        offset = packet.pos
    with path.open("r+b") as file:
        file.truncate(offset)
    times = [end - 0.1, end + 0.05, end + 0.25]
    expected = [f for t in times for f in extract_frames(path, [t], 256)]
    assert [f.seconds for f in expected] == times[:1]
    assert extract_frames(path, times, 256) == expected


@pytest.mark.parametrize("failure", ["error", "eof"])
def test_nearby_interrupted_decoder_retries_within_one_gop(clip, monkeypatch, failure):
    import av

    times = [0.1, 0.4, 0.5]
    expected = [extract_frames(clip, [t], 256)[0] for t in times]
    original_decode = frames_module.decode_frames
    starts = []

    def interrupt_first_decode(*args, **kwargs):
        starts.append(True)
        for frame in original_decode(*args, **kwargs):
            if len(starts) == 1 and frame.time >= 0.3:
                if failure == "error":
                    raise av.InvalidDataError(1, "interrupted decode")
                return
            yield frame

    monkeypatch.setattr(frames_module, "decode_frames", interrupt_first_decode)
    assert extract_frames(clip, times, 256) == expected
    assert len(starts) == 2


@pytest.mark.parametrize(("codec", "suffix"), [("mjpeg", ".avi"), ("libx264", ".mp4")])
def test_nearby_keyframes_decode_no_more_than_single_requests(tmp_path, monkeypatch, codec, suffix):
    path = _moving_clip(tmp_path / ("pictures" + suffix), codec)
    original_decode = frames_module.decode_frames
    decoded = []

    def count_frames(*args, **kwargs):
        for frame in original_decode(*args, **kwargs):
            if codec == "mjpeg":
                assert frame.key_frame
            decoded.append(frame.pts)
            yield frame

    monkeypatch.setattr(frames_module, "decode_frames", count_frames)
    times = [0.1, 0.55, 1.0, 1.45]
    expected = [extract_frames(path, [t], 256)[0] for t in times]
    separate = len(decoded)
    decoded.clear()
    assert extract_frames(path, times, 256) == expected
    assert len(decoded) <= separate


# A fixed quality (qp): else the encoder gives a slightly different file now and then. In MPEG-PS, where only a few pictures
# say when they are shown, FFmpeg then takes one of 60 for a picture three later (ffprobe, too), and so does reel-lens.
GOP = {"g": "30", "keyint_min": "30", "sc_threshold": "0", "bf": "3", "qp": "23"}
ONE_KEYFRAME = {**GOP, "g": "250"}
OPEN_GOP = {**GOP, "x264-params": "open-gop=1"}
GRADUAL_REFRESH = {**GOP, "bf": "0", "x264-params": "intra-refresh=1"}
# A constant bit rate as on DVD and TV. In an MPEG-PS file only pictures of over 2 kB each have a time of their own.
MPEG2 = {"g": "15", "bf": "2", "b": "3000000", "minrate": "3000000", "maxrate": "3000000", "bufsize": "1000000"}


def _numbered_clip(path, options=GOP, starts_at=0.0, count=120):
    """Pictures at 30 a second that carry their number as eleven black or white stripes, one for each bit."""
    import av

    muxer = {".ts": "mpegts", ".mpg": "vob"}.get(path.suffix)
    with av.open(str(path), "w", format=muxer, options={"output_ts_offset": str(starts_at)}) as out:
        stream = out.add_stream("mpeg2video" if options is MPEG2 else "libx264", rate=30, options=options)
        stream.width, stream.height, stream.pix_fmt = 176, 144, "yuv420p"
        for number in range(count):
            out.mux(stream.encode(_picture(number)))
        out.mux(stream.encode())
    return path


def _picture(number):
    import av
    import numpy as np

    stripes = np.array([number >> bit & 1 for bit in range(11)], dtype=np.uint8) * 255
    return av.VideoFrame.from_ndarray(np.broadcast_to(stripes.repeat(16), (144, 176)).copy(), format="gray")


def _camera_on_late(path, lead, options=None, sorenson=False):
    """Sound from the start, 120 numbered pictures from `lead` seconds on, and a tone while picture 60 is shown
    and the 14 after it. `sorenson`: in the codec of the first Flash videos."""
    import av
    import numpy as np

    codec, rate = {".flv": ("pcm_s16le", 44100), ".mkv": ("pcm_s16le", 16000), ".nut": ("pcm_s16le", 16000)}.get(
        path.suffix, ("mp2", 48000)
    )
    muxer = {".ts": "mpegts", ".mpg": "vob"}.get(path.suffix)
    with av.open(str(path), "w", format=muxer, options=options or {}) as out:
        mpeg2 = path.suffix == ".mpg"
        name, kind = ("mpeg2video", MPEG2) if mpeg2 else ("flv", {"g": "30"}) if sorenson else ("libx264", GOP)
        video = out.add_stream(name, rate=30, options=kind)
        video.width, video.height, video.pix_fmt = 176, 144, "yuv420p"
        audio = out.add_stream(codec, rate=rate)
        audio.layout = "mono"
        for number in range(120):
            picture = _picture(number)
            picture.pts, picture.time_base = round(lead * 30) + number, Fraction(1, 30)
            out.mux(video.encode(picture))
        out.mux(video.encode())
        step = rate // 10
        for tick in range(round((lead + 4) * 10)):
            seconds = tick / 10 + np.arange(step) / rate
            tone = np.sin(2 * np.pi * 1000 * seconds) * ((seconds >= lead + 2) & (seconds < lead + 2.5))
            sound = av.AudioFrame.from_ndarray((tone * 20000).astype(np.int16)[None], format="s16", layout="mono")
            sound.sample_rate, sound.pts, sound.time_base = rate, tick * step, Fraction(1, rate)
            out.mux(audio.encode(sound))
        out.mux(audio.encode())
    return path


@pytest.mark.parametrize("lead", [0.1, 1.6])
def test_a_moment_before_the_first_picture_of_an_old_flash_video(tmp_path, lead):
    """Regression: FFmpeg's reader of FLV files refuses to go to a moment before the first keyframe (EPERM), so a call for
    the start of such a video ended with "Operation not permitted", or left the moment out."""
    path = _camera_on_late(tmp_path / "old.flv", lead, sorenson=True)
    alone = extract_frames(path, [0.0], 320)
    assert [(_number(f), f.first) for f in alone] == [(0, lead > 1)]
    assert alone[0].seconds == pytest.approx(lead if lead > 1 else 0, abs=0.04)
    assert [_number(f) for f in extract_frames(path, [0.05], 320)] == [0]  # not the very beginning: another way there
    times = [0.0, 0.05, lead + 1.01, lead + 3.01]
    assert [_number(f) for f in extract_frames(path, times, 320)] == ([0, 30, 90] if lead > 1 else [0, 0, 30, 90])


def _number(frame) -> int:
    return _number_in(Image.open(io.BytesIO(frame.jpeg)))


def _number_in(picture) -> int:
    row = picture.convert("L").crop((0, 72, 176, 73)).tobytes()
    return sum((row[16 * bit + 8] > 127) << bit for bit in range(11))


def _numbers_shown(path, times):
    """The number of the picture at each time, or None without one: asked one by one, then all in one call."""
    alone = [next((_number(f) for f in extract_frames(path, [t], 320)), None) for t in times]
    together = {f.seconds: _number(f) for f in extract_frames(path, times, 320)}
    return alone, [together.get(t) for t in times]


NUMBERS = [0, 7, 14, 15, 29, 30, 31, 44, 59, 61, 75, 89, 90, 100, 113, 119]
IN_THE_MIDDLE = [(n + 0.5) / 30 for n in NUMBERS]  # of each picture's time on screen


@pytest.mark.parametrize(
    ("name", "options", "starts_at"),
    [
        pytest.param("a.ts", GOP, 0, id="ts"),
        pytest.param("a.ts", ONE_KEYFRAME, 0, id="ts-one-keyframe"),
        pytest.param("a.ts", OPEN_GOP, 0, id="ts-open-gop"),
        pytest.param("a.ts", GRADUAL_REFRESH, 0, id="ts-gradual-refresh"),
        pytest.param("a.ts", GOP, 3600, id="ts-starts-after-an-hour"),
        pytest.param("a.ts", GOP, 2**33 / 90000 - 2, id="ts-clock-wraps-around"),
        pytest.param("a.ts", MPEG2, 0, id="ts-mpeg2"),
        pytest.param("a.mpg", MPEG2, 0, id="ps-mpeg2"),
        pytest.param("a.mpg", GOP, 0, id="ps-h264-with-few-times"),
        pytest.param("a.mkv", GRADUAL_REFRESH, 0, id="mkv-gradual-refresh"),
        pytest.param("a.mp4", GRADUAL_REFRESH, 0, id="mp4-gradual-refresh"),
    ],
)
def test_every_moment_shows_its_own_picture(tmp_path, name, options, starts_at):
    """FFmpeg finds a place in MPEG-TS and MPEG-PS by its time only and lands between two keyframes. The
    decoder then shows nothing before the next one: a picture up to a whole keyframe distance too late,
    without a word, or none at all. A gradual refresh does the same after a seek in any format."""
    path = _numbered_clip(tmp_path / name, options, starts_at)
    alone, together = _numbers_shown(path, IN_THE_MIDDLE)
    assert alone == NUMBERS
    assert together == NUMBERS


@pytest.mark.parametrize(
    ("name", "options"),
    [
        pytest.param("long.ts", {**GOP, "g": "250"}, id="ts-keyframe-every-8-seconds"),
        pytest.param("long.ts", {**GOP, "g": "60"}, id="ts-keyframe-every-2-seconds"),
        pytest.param("long.mpg", MPEG2, id="ps-mpeg2"),
    ],
)
def test_forty_seconds_of_a_recording(tmp_path, name, options):
    """Here every one of 48 moments gave a wrong picture or none in a keyframe-poor transport stream."""
    path = _numbered_clip(tmp_path / name, options, count=1200)
    numbers = [25 * i + 7 for i in range(48)]
    alone, together = _numbers_shown(path, [(n + 0.5) / 30 for n in numbers])
    assert alone == together == numbers
    assert probe(path).duration == pytest.approx(40, abs=0.1)


def test_transport_stream_cut_between_keyframes(tmp_path):
    """A recording cut out of a running stream begins and ends anywhere, not at a keyframe."""
    import av

    def first_picture(path):
        with av.open(str(path)) as video:
            stream = video.streams.video[0]
            return stream.start_time * stream.time_base * 30

    whole = _numbered_clip(tmp_path / "whole.ts")
    data, packets = whole.read_bytes(), whole.stat().st_size // 188
    end = tmp_path / "end-missing.ts"
    end.write_bytes(data[:packets * 7 // 8 * 188])
    alone, together = _numbers_shown(end, IN_THE_MIDDLE)
    last = max(n for n in alone if n is not None)
    assert 90 < last < 119, "the cut is behind the last keyframe"
    assert alone == together == [min(n, last) for n in NUMBERS]

    begin = tmp_path / "begin-missing.ts"
    begin.write_bytes(data[packets // 8 * 188:])
    skipped = round(first_picture(begin) - first_picture(whole))
    assert 0 < skipped < 30, "the cut is before the second keyframe"
    # Nothing can be decoded before the first whole keyframe, picture 30. It stands at its own time then.
    numbers = [n for n in NUMBERS if n + skipped >= 30]
    alone, together = _numbers_shown(begin, [(n + 0.5) / 30 for n in numbers])
    assert alone == together == [min(n + skipped, 119) for n in numbers]
    [early] = extract_frames(begin, [0.0], 320)
    assert early.first and _number(early) == 30 and early.seconds == pytest.approx((30 - skipped) / 30, abs=1e-3)


@pytest.mark.parametrize("bframes", ["1", "3", "8"])
@pytest.mark.parametrize("name", ["a.mp4", "a.mov", "a.mkv", "a.flv", "a.ts", "a.mpg"])
def test_pictures_on_the_way_that_nobody_sees_are_left_out(tmp_path, monkeypatch, name, bframes):
    """No other picture needs them, and that is half of the work. Only where one packet is one picture with its time."""
    path = _numbered_clip(tmp_path / name, {**GOP, "g": "60", "bf": bframes, "b_strategy": "0"})
    decode, decoded, moments = frames_module.decode_frames, [], [58.5 / 30, 59.5 / 30, 109.5 / 30]

    def count(container, stream, **asked):
        for frame in decode(container, stream, **asked):
            decoded.append(frame.pts)
            yield frame

    monkeypatch.setattr(frames_module, "decode_frames", count)
    assert [_number(f) for f in extract_frames(path, moments, 320)] == [58, 59, 109]
    found = len(decoded)
    monkeypatch.setattr(frames_module, "decode_frames", lambda container, stream, asked: count(container, stream))
    decoded.clear()
    extract_frames(path, moments, 320)
    assert found < 0.8 * len(decoded) if name.partition(".")[2] in ("mp4", "mov", "mkv", "flv") else found == len(decoded)


@pytest.mark.parametrize("bframes", ["2", "3"])
def test_a_video_that_builds_its_picture_up_shows_every_moment(tmp_path, bframes):
    """Without keyframes FFmpeg gives the first picture after it has decoded a number of them, so none may be left out
    before: those moments had no picture at all, up to the end of the video."""
    path = _numbered_clip(tmp_path / "a.mp4", {**GRADUAL_REFRESH, "bf": bframes})
    numbers = range(88, 116)
    assert _numbers_shown(path, [(n + 0.5) / 30 for n in numbers])[0] == list(numbers)


@pytest.mark.parametrize("name", ["a.mp4", "a.mkv", "a.flv"])
@pytest.mark.parametrize("extra", ["bframes=3", "bframes=8:b-adapt=0:b-pyramid=strict", "open-gop=1:bframes=4"])
def test_an_uneven_frame_rate_shows_every_picture_at_its_time(tmp_path, name, extra):
    """As phones record, and with pictures that wait for the next."""
    import av

    times, at = [], 0
    for number in range(90):
        times.append(at)
        at += (33, 17, 50, 33, 400)[number * 7 % 5]
    path = tmp_path / name
    with av.open(str(path), "w") as out:
        stream = out.add_stream("libx264", rate=30, options={"g": "40", "x264-params": extra})
        stream.width, stream.height, stream.pix_fmt = 176, 144, "yuv420p"
        stream.time_base = stream.codec_context.time_base = Fraction(1, 1000)
        for number, at in enumerate(times):
            picture = _picture(number)
            picture.pts, picture.time_base = at, Fraction(1, 1000)
            out.mux(stream.encode(picture))
        out.mux(stream.encode())
    numbers = range(80)  # near the end of an FLV file FFmpeg gives none
    alone, together = _numbers_shown(path, [(times[n] + times[n + 1]) / 2000 for n in numbers])
    assert alone == together == list(numbers)
    some = list(numbers)[3::9]
    assert _numbers_shown(path, [times[n] / 1000 + 0.001 for n in some]) == (some, some)


def _cut_at(path, seconds):
    """A phone cuts the end off a video by a word in its MP4 file, and leaves the pictures in."""

    def inside(begin, end, name):
        while data[begin + 4 : begin + 8] != name:
            begin += int.from_bytes(data[begin : begin + 4], "big")
            assert begin < end
        return begin + 8, begin + int.from_bytes(data[begin : begin + 4], "big")

    data = bytearray(path.read_bytes())
    place = 0, len(data)
    for name in (b"moov", b"trak", b"edts", b"elst"):
        place = inside(*place, name)
    lasts = place[0] + 8  # behind version, flags and the number of entries
    data[lasts : lasts + 4] = round(seconds * 1000).to_bytes(4, "big")
    path.write_bytes(data)


@pytest.mark.parametrize("last", range(34, 42))
def test_the_last_picture_of_a_video_cut_short_on_a_phone(tmp_path, last):
    """The pictures behind the cut are still read, and nobody sees them. One of them stands at the end."""
    path = _numbered_clip(tmp_path / "cut.mp4", {**GOP, "g": "60"})
    _cut_at(path, (last + 0.9) / 30)
    with frames_module.open_media(path) as media:
        shown = [_number_in(frame.to_image()) for frame in media.decode(video=0)]
    assert last - 1 <= shown[-1] <= last + 1 and shown == list(range(len(shown)))
    alone, together = _numbers_shown(path, [t / 30 for t in (last - 5, last + 1.5)])
    assert alone == together == [last - 5, shown[-1]]


@pytest.mark.parametrize("name", ["a.mp4", "a.mov", "a.mkv", "a.nut", "a.flv", "a.ts", "a.mpg"])
def test_sound_before_the_first_picture_counts_for_every_time(tmp_path, name, time_enough):
    """The sound starts 1.7 s before the picture. Players and the duration count from the sound, but frames and
    scenes counted from the first picture, so frames_at gave the picture 1.7 s after the moment asked for."""
    from reel_lens.transcribe import SAMPLE_RATE, load_audio

    path = _camera_on_late(tmp_path / name, 1.7)
    numbers = NUMBERS[:-1] if name == "a.flv" else NUMBERS  # FFmpeg does not give the last picture of an FLV file.
    alone, together = _numbers_shown(path, [1.7 + (n + 0.5) / 30 for n in numbers])
    assert alone == together == numbers
    [early] = extract_frames(path, [0.0], 320)
    assert early.first and _number(early) == 0 and early.seconds == pytest.approx(1.7, abs=0.03)
    assert early.seconds == round(early.seconds, 6)  # The model sees this time and asks with it again.
    duration = probe(path).duration
    assert duration == pytest.approx(5.7, abs=0.1)

    scenes = pick_scenes(path, duration, 6).times
    assert 1.69 <= scenes[0] < 2.5 and 4.5 < scenes[-1] < 5.75
    shown = extract_frames(path, scenes, 320)
    assert [f.seconds for f in shown] == scenes
    assert [_number(f) for f in shown] == [pytest.approx((t - 1.7) * 30, abs=0.8) for t in scenes]

    # The tone begins with picture 60, on the same clock.
    begin = next(i for i, sample in enumerate(load_audio(path)) if abs(sample) > 0.2) / SAMPLE_RATE
    assert begin == pytest.approx(3.7, abs=0.03)
    assert [_number(f) for f in extract_frames(path, [begin + 0.03], 320)][0] in (60, 61)


def test_moments_before_the_first_picture_get_it_once_at_its_own_time(tmp_path):
    path = _camera_on_late(tmp_path / "late.mp4", 1.7)
    frames = extract_frames(path, [0.0, 0.4, 1.0, 1.5, 1.7, 1.75], 320)
    assert [(f.seconds, f.first, _number(f)) for f in frames] == [(1.7, True, 0), (1.75, False, 1)]
    # Within half a second it is as good as there already: most files have a little sound before the picture.
    assert [(f.seconds, f.first, _number(f)) for f in extract_frames(path, [1.21, 1.6], 320)] == [
        (1.21, False, 0), (1.6, False, 0),
    ]
    assert [(f.seconds, f.first) for f in extract_frames(path, [1.19], 320)] == [(1.7, True)]


def test_missing_duration_counts_from_the_sound_that_comes_first(tmp_path, computers_time):
    path = _camera_on_late(tmp_path / "untimed.mkv", 1.7, {"live": "1"})
    with frames_module.open_media(path) as media:
        assert not media.duration
    assert probe(path).duration == pytest.approx(5.7, abs=0.05)


def _two_programs(path, clock, other, with_sound=True):
    """Two TV programs in one transport stream, as a receiver saves a whole channel group. The clock of the first,
    whose picture reel-lens shows, starts at `clock` seconds, that of the second at `other`, and packets of the
    second come first. Sound starts half a second before the picture in both."""
    import struct

    def packets(number, start):
        one = path.with_name(f"program{number}.ts")
        pids = {"mpegts_pmt_start_pid": str(0x1000 + number), "mpegts_start_pid": str(0x100 * number)}
        data = _camera_on_late(one, 0.5, {"output_ts_offset": str(start), **pids}).read_bytes()
        return [data[at:at + 188] for at in range(0, len(data), 188)]

    def pid(packet):
        return (packet[1] & 0x1F) << 8 | packet[2]

    # The list of programs (PAT) that names both, instead of the one in each stream.
    section = struct.pack(">BHHBBB4H", 0, 0xB011, 1, 0xC1, 0, 0, 1, 0xF001, 2, 0xF002)
    crc = 0xFFFFFFFF
    for byte in section:
        crc ^= byte << 24
        for _ in range(8):
            crc = (crc << 1 ^ (0x04C11DB7 if crc >> 31 else 0)) & 0xFFFFFFFF
    programs = (b"\x47\x40\x00\x10\x00" + section + struct.pack(">I", crc)).ljust(188, b"\xff")

    leave_out = (0x00, 0x11) if with_sound else (0x00, 0x11, 0x101)
    tracks, *first = [packet for packet in packets(1, clock) if pid(packet) not in leave_out]
    second = [packet for packet in packets(2, other) if pid(packet) not in (0x00, 0x11)]
    assert pid(tracks) == 0x1001
    # FFmpeg takes the clock it meets first for the reference and moves one that starts over a minute earlier by 26 h.
    mixed, second = [programs, tracks, *second[:20]], second[20:]
    for i, packet in enumerate(first):
        mixed += [*second[i * len(second) // len(first):(i + 1) * len(second) // len(first)], packet]
    path.write_bytes(b"".join(mixed))
    return path


@pytest.mark.parametrize(("clock", "other"), [(3500, 0), (2, 0), (0.4, 0), (0, 3500)])
def test_the_clock_of_another_tv_program_does_not_count(tmp_path, clock, other, time_enough):
    """FFmpeg takes the earliest start of all programs for the start of the file. Counted from there, a program
    whose clock is ahead gave one frame, at 58:20 in a video of a few seconds, and no transcript."""
    from reel_lens.transcribe import SAMPLE_RATE, load_audio

    path = _two_programs(tmp_path / "two.ts", clock, other)
    with frames_module.open_media(path) as media:
        picture, sound = media.streams.video[0], media.streams.audio[0]
        assert float(picture.start_time * picture.time_base) == pytest.approx(clock + 0.5, abs=0.02)
        assert float(sound.start_time * sound.time_base) == pytest.approx(clock, abs=0.02)
        assert media.start_time / 1_000_000 == pytest.approx(min(clock, other), abs=0.02)
    alone, together = _numbers_shown(path, [0.5 + t for t in IN_THE_MIDDLE])
    assert alone == together == NUMBERS
    duration = probe(path).duration
    assert duration == pytest.approx(4.5, abs=0.05)
    scenes = pick_scenes(path, duration, 6).times
    assert [_number(f) for f in extract_frames(path, scenes, 320)] == [
        pytest.approx((t - 0.5) * 30, abs=0.8) for t in scenes
    ]
    samples = load_audio(path)
    assert len(samples) / SAMPLE_RATE == pytest.approx(4.5, abs=0.05)
    begin = next(i for i, sample in enumerate(samples) if abs(sample) > 0.2) / SAMPLE_RATE
    assert begin == pytest.approx(2.5, abs=0.03)


@pytest.mark.parametrize(
    ("start", "length", "picture", "sound", "expected"),
    [
        pytest.param(0, 10_000_000, (90_000, 810_000), (45_000, 855_000), (0, 0), id="another-track-starts-first"),
        # 1/3 s and 10.0000111 s, both rounded down.
        pytest.param(
            333_333, 10_000_011, (120_000, 810_001), (120_000, 90_000), (333_333, 333_333), id="rounded-to-microseconds"
        ),
        pytest.param(
            0, 10_500_000, (360_000, 900_000), (315_000, 450_000), (3_500_000, 3_500_000), id="sound-breaks-off"
        ),
        pytest.param(0, 10_000_000, (360_000, 900_000), (None, None), (4_000_000, 0), id="no-time-for-the-sound"),
        pytest.param(0, None, (360_000, 900_000), (360_000, 900_000), (0, 0), id="length-unknown"),
    ],
)
def test_start_of_a_transport_stream(start, length, picture, sound, expected):
    """Times of the file in microseconds; start and length of its picture and sound in 1/90000 s."""
    from types import SimpleNamespace

    from av.stream import Disposition

    video, audio = (
        SimpleNamespace(
            index=index, start_time=begin, duration=ticks, time_base=Fraction(1, 90_000), disposition=Disposition(0)
        )
        for index, (begin, ticks) in enumerate((picture, sound))
    )
    video.container = audio.container = SimpleNamespace(
        format=SimpleNamespace(name="mpegts"), start_time=start, duration=length,
        streams=SimpleNamespace(video=[video], audio=[audio]),
    )
    assert tuple(frames_module.file_start(track) * 1_000_000 for track in (video, audio)) == expected


def test_a_tv_program_without_sound_counts_from_its_picture(tmp_path):
    """The first audio track then has the clock of another program."""
    path = _two_programs(tmp_path / "two.ts", 3500, 0, with_sound=False)
    alone, together = _numbers_shown(path, IN_THE_MIDDLE)
    assert alone == together == NUMBERS


@pytest.mark.parametrize("ticks", [1, 5, 8])
def test_a_start_between_two_microseconds_does_not_move_a_picture(tmp_path, ticks):
    """FFmpeg gives the start of a file in microseconds, but a transport stream counts in 1/90000 s."""
    import av

    path = _numbered_clip(tmp_path / "a.ts", GOP, 1 + ticks / 90000)
    with av.open(str(path)) as video:
        start = video.streams.video[0].start_time * video.streams.video[0].time_base
        assert start != Fraction(video.start_time, 1_000_000)
    assert [_number(f) for f in extract_frames(path, [n / 30 for n in NUMBERS], 320)] == NUMBERS


def test_transport_stream_without_a_keyframe_still_gives_an_error(tmp_path):
    """The search for a keyframe ends at the beginning of the file."""
    import av

    whole = _numbered_clip(tmp_path / "whole.ts", options=ONE_KEYFRAME)
    path = tmp_path / "no-keyframe.ts"
    path.write_bytes(whole.read_bytes()[whole.stat().st_size // 188 // 4 * 188:])
    with pytest.raises(av.InvalidDataError):
        extract_frames(path, [0.5, 2.0], 320)


def test_search_does_not_try_every_picture_of_a_crafted_file(tmp_path, monkeypatch):
    """120 keyframes, and none of them shows a picture in time."""
    path = _numbered_clip(tmp_path / "dense.ts", options={**GOP, "g": "1", "bf": "0"})
    original_decode = frames_module.decode_frames
    starts = []

    def only_the_last_picture(*args, **kwargs):
        starts.append(True)
        yield from list(original_decode(*args, **kwargs))[-1:]

    monkeypatch.setattr(frames_module, "decode_frames", only_the_last_picture)
    assert [_number(f) for f in extract_frames(path, [3.9], 320)] == [119]
    assert len(starts) < 30


@pytest.mark.parametrize(
    ("name", "options", "numbers", "decoded_from", "most_starts"),
    [
        pytest.param("a.ts", GOP, [104], 90, 1, id="one"),
        pytest.param("a.ts", {**GOP, "g": "3", "bf": "0"}, [104], 102, 1, id="close-keyframes"),
        pytest.param("a.mpg", MPEG2, [52, 53, 55, 58, 61, 64], 45, 1, id="nearby-ones-share-a-decoder"),
        # The first try lands on picture 30, whose refresh is only complete some pictures later.
        pytest.param("a.mp4", GRADUAL_REFRESH, [32], 0, 3, id="gradual-refresh"),
    ],
)
def test_decoding_starts_at_the_nearest_keyframe_that_helps(
    tmp_path, monkeypatch, name, options, numbers, decoded_from, most_starts
):
    """The right picture would also come from decoding the whole file, only slowly."""
    path = _numbered_clip(tmp_path / name, options=options)
    original_decode = frames_module.decode_frames
    starts = []

    def note_first_pictures(container, stream, **kwargs):
        starts.append(None)
        for frame in original_decode(container, stream, **kwargs):
            if starts[-1] is None:
                starts[-1] = round((frame.pts - stream.start_time) * frame.time_base * 30)
            yield frame

    monkeypatch.setattr(frames_module, "decode_frames", note_first_pictures)
    assert [_number(f) for f in extract_frames(path, [(n + 0.5) / 30 for n in numbers], 320)] == numbers
    assert starts[-1] == decoded_from and len(starts) <= most_starts, starts


def test_refresh_that_never_completes_shows_the_picture_from_the_keyframe_before(tmp_path):
    """The last keyframe, picture 90, is too close to the end to give a whole picture."""
    path = _numbered_clip(tmp_path / "end.ts", options=GRADUAL_REFRESH, count=95)
    assert [_number(f) for f in extract_frames(path, [94.5 / 30], 320)] == [94]


@pytest.mark.parametrize("name", ["a.mp4", "a.mkv"])
def test_files_with_an_index_are_never_searched(tmp_path, monkeypatch, name):
    """MP4 and MKV know their keyframes: reading packets to look for one would only cost time."""
    monkeypatch.delattr(frames_module, "_last_keyframe")
    alone, together = _numbers_shown(_numbered_clip(tmp_path / name), IN_THE_MIDDLE)
    assert alone == together == NUMBERS


def test_frames_are_jpeg_and_scaled(clip):
    frames = extract_frames(clip, [0.5, 0.5, 2.0], max_side=256)
    assert len(frames) == 2
    for frame in frames:
        assert frame.jpeg[:3] == b"\xff\xd8\xff"
        assert max(frame.width, frame.height) <= 256
        assert frame.height > frame.width


@pytest.mark.parametrize(
    "crop, size",
    [((0.95, 0, 1, 1), (1, 10)), ((0, 0.95, 1, 1), (10, 1)), ((0.95, 0.95, 1, 1), (1, 1))],
)
def test_tiny_edge_crop_keeps_the_last_pixel(tmp_path, crop, size):
    from conftest import make_video

    path = make_video(tmp_path / "tiny.mp4", size=(10, 10), seconds=0.2, with_audio=False)
    [frame] = extract_frames(path, [0], max_side=256, crop=crop)
    with Image.open(io.BytesIO(frame.jpeg)) as image:
        assert image.size == size
        red, green, blue = image.getpixel((0, 0))
        assert red > 180 and green < 60 and blue < 60


def test_audio_only_file_has_no_frames(tmp_path):
    from conftest import make_video

    audio_only = make_video(tmp_path / "audio.mp4", with_video=False)
    assert extract_frames(audio_only, [1.0], max_side=512) == []


def test_theora_keeps_the_pictures_it_repeats(tmp_path, computers_time):
    """Regression: libtheora stores a repeated picture as an empty packet, and FFmpeg's decoder refused the
    first one (EINVAL), so a Theora video gave no frame and no scenes at all."""
    import subprocess

    import av
    import imageio_ffmpeg
    from conftest import empty_packets

    path = tmp_path / "colours.ogv"
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error",
            "-f", "lavfi", "-i", "color=red:size=64x48:rate=10:duration=1.5",
            "-f", "lavfi", "-i", "color=blue:size=64x48:rate=10:duration=1.5",
            "-filter_complex", "concat=n=2", "-c:v", "libtheora", str(path),
        ],
        check=True,
    )
    # The Ogg demuxer of FFmpeg 8 and newer (PyAV 16 and newer) hands these packets on; FFmpeg 7's left them out.
    if av.library_versions["libavformat"] >= (62,):
        assert empty_packets(path, "video") > 20
    duration = probe(path).duration
    frames = extract_frames(path, sample_times(duration, 6), max_side=64)
    assert [_dominant(f.jpeg) for f in frames] == ["red"] * 3 + ["blue"] * 3
    selection = pick_scenes(path, duration, 4)
    assert selection is not None and selection.scenes == 2
    assert [_dominant(f.jpeg) for f in extract_frames(path, selection.times, 64)] == ["red", "blue"]


def test_empty_packets_of_any_codec_show_the_frame_before(tmp_path, clip, time_enough):
    """NUT keeps empty packets of any codec. Skipping one gives the frames a file without that packet gives."""
    from conftest import empty_packets, with_empty_packets

    empty = with_empty_packets(clip, tmp_path / "empty.nut")
    dropped = with_empty_packets(clip, tmp_path / "dropped.nut", keep_empty=False)
    assert empty_packets(empty, "video") > 5
    assert empty_packets(dropped, "video") == 0
    times = sample_times(probe(empty).duration, 12)
    frames = extract_frames(empty, times, max_side=128)
    assert [f.seconds for f in frames] == times
    assert frames == extract_frames(dropped, times, max_side=128)
    assert pick_scenes(empty, 4, 4) == pick_scenes(dropped, 4, 4)


# --- Scene selection --------------------------------------------------------------------------

SIZE = (640, 360)


def _look(seed: int) -> Image.Image:
    """A smooth random picture, different for every seed, like a real scene after compression."""
    import numpy as np

    grid = np.random.default_rng(seed).integers(0, 255, (10, 17, 3), dtype=np.uint8)
    return Image.fromarray(grid).resize(SIZE, Image.Resampling.BICUBIC)


def _write(path, pictures, fps: int = 10, gop: int = 12):
    """Encode a list of PIL images as an MP4 at `fps`, with a keyframe every `gop` frames."""
    import av

    with av.open(str(path), mode="w") as out:
        stream = out.add_stream("mpeg4", rate=fps, options={"g": str(gop)})
        stream.width, stream.height = SIZE
        stream.pix_fmt = "yuv420p"
        stream.bit_rate = 4_000_000
        for picture in pictures:
            for packet in stream.encode(av.VideoFrame.from_image(picture)):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    return path


@pytest.mark.parametrize(
    "flip, angle, corner",
    [("hflip", 0, "green"), ("vflip", 0, "blue"), ("hflip", 90, "yellow"), ("vflip", 90, "red")],
)
def test_mirrored_display_before_crop(tmp_path, flip, angle, corner):
    import subprocess

    import imageio_ffmpeg

    # Four distinct corners distinguish a reflection from a half turn.
    width, height = SIZE
    picture = Image.new("RGB", SIZE, "red")
    picture.paste("lime", (width // 2, 0, width, height // 2))
    picture.paste("blue", (0, height // 2, width // 2, height))
    picture.paste("yellow", (width // 2, height // 2, width, height))
    source = _write(tmp_path / "source.mp4", [picture])
    mirrored = tmp_path / "mirrored.mp4"
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error",
            "-display_rotation", str(angle), f"-display_{flip}", "-i", str(source), "-c", "copy", str(mirrored),
        ],
        check=True,
    )

    [frame] = extract_frames(mirrored, [0], max_side=320, crop=(0, 0, 0.5, 0.5))
    with Image.open(io.BytesIO(frame.jpeg)) as image:
        assert image.size == ((180, 320) if angle else (320, 180))
        rgb = image.resize((1, 1)).getpixel((0, 0))
        expected = {"red": (1, 0, 0), "green": (0, 1, 0), "blue": (0, 0, 1), "yellow": (1, 1, 0)}
        assert tuple(int(channel > 128) for channel in rgb) == expected[corner]


@pytest.mark.parametrize(
    ("angle", "size", "top_left"),
    [(90, (180, 320), "blue"), (-90, (180, 320), "red"), (180, (320, 180), "blue")],
)
def test_phone_rotation_before_crop(tmp_path, angle, size, top_left):
    import subprocess

    import imageio_ffmpeg

    # Store red on the left and blue on the right. Only the display matrix turns the picture.
    picture = Image.new("RGB", SIZE, "red")
    picture.paste("blue", (SIZE[0] // 2, 0, *SIZE))
    source = _write(tmp_path / "source.mp4", [picture])
    rotated = tmp_path / "phone.mp4"
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error",
            "-display_rotation", str(angle), "-i", str(source), "-c", "copy", str(rotated),
        ],
        check=True,
    )

    (full,) = extract_frames(rotated, [0], max_side=320)
    (corner,) = extract_frames(rotated, [0], max_side=1024, crop=(0, 0, 0.5, 0.5))
    assert (full.width, full.height) == size
    assert (corner.width, corner.height) == size
    assert _dominant(corner.jpeg) == top_left


@pytest.mark.parametrize(("rotation", "size"), [(0, (320, 180)), (90, (180, 320))])
def test_non_square_pixels_keep_display_shape_after_rotation_and_crop(tmp_path, rotation, size):
    import subprocess
    from fractions import Fraction

    import av
    import imageio_ffmpeg

    # Stored as 4:3, displayed as 16:9. The right half becomes the top half after rotation.
    source = tmp_path / "wide.mp4"
    picture = Image.new("RGB", (480, 360), "red")
    picture.paste("blue", (240, 0, 480, 360))
    with av.open(str(source), "w") as out:
        stream = out.add_stream("mpeg4", rate=10)
        stream.width, stream.height = picture.size
        stream.pix_fmt = "yuv420p"
        stream.codec_context.sample_aspect_ratio = Fraction(4, 3)
        out.mux(stream.encode(av.VideoFrame.from_image(picture)))
        out.mux(stream.encode())

    path = tmp_path / "display.mp4"
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-display_rotation", str(rotation),
            "-i", str(source), "-c", "copy", str(path),
        ],
        check=True,
    )
    with av.open(str(path)) as video:
        assert video.streams.video[0].sample_aspect_ratio == Fraction(4, 3)
    (full,) = extract_frames(path, [0], max_side=320)
    (corner,) = extract_frames(path, [0], max_side=1024, crop=(0, 0, 0.5, 0.5))
    assert Image.open(io.BytesIO(full.jpeg)).size == size
    assert Image.open(io.BytesIO(corner.jpeg)).size == size
    assert _dominant(corner.jpeg) == ("blue" if rotation else "red")


TIME_ENOUGH = 20.0  # times as much as the search has, for the many tests that are not about its time: a computer can be slow


def _scenes(path, count: int = 12, slowed: float = TIME_ENOUGH):
    return pick_scenes(path, probe(path).duration, count, slowed)


def _seconds_of(times, plan, fps: int = 10):
    """Which entry of `plan` (list of (seconds, label)) each time falls into."""
    labels = []
    for t in times:
        elapsed = 0.0
        for seconds, label in plan:
            elapsed += seconds
            if t < elapsed - 0.5 / fps:
                labels.append(label)
                break
    return labels


def _shots(plan, fps: int = 10):
    pictures = []
    for seconds, picture in plan:
        pictures += [picture] * int(seconds * fps)
    return pictures


def test_scenes_one_frame_per_colour(clip):
    selection = _scenes(clip)
    assert selection.scenes == 2
    frames = extract_frames(clip, selection.times, max_side=256)
    assert [_dominant(f.jpeg) for f in frames] == ["red", "blue"]


def test_scenes_static_video_needs_one_frame(tmp_path):
    path = _write(tmp_path / "static.mp4", [_look(1)] * 40)
    selection = _scenes(path)
    assert len(selection.times) == 1 and selection.scenes == 1
    assert 0 <= selection.times[0] <= 4


def test_scenes_cut_back_to_the_same_shot_is_shown_once(tmp_path):
    a, b = _look(1), _look(2)
    plan = [(1.0, "a"), (2.0, "b"), (1.5, "a")]
    path = _write(tmp_path / "aba.mp4", _shots([(1.0, a), (2.0, b), (1.5, a)]))
    selection = _scenes(path)
    assert selection.scenes == 2
    assert sorted(_seconds_of(selection.times, plan)) == ["a", "b"]


def _repeat_scenes(labels, lengths):
    import numpy as np

    scenes = []
    start = 0.0
    for label, length in zip(labels, lengths):
        thumb = np.full((2, 2), 32 * label, dtype=np.int16)
        scenes.append(frames_module._Scene(start + length / 2, thumb, False, float(length)))
        start += length
    return scenes


@pytest.mark.parametrize(
    "labels, lengths, budget, expected",
    [
        ("ABAB", [7, 1, 3, 3], 7, [0, 1]),  # Both drops leave a gap. Do not blindly swap.
        ("ABAB", [5, 2, 3, 5], 4, [0, 1]),  # Keep the longer appearance if the gap fits.
        ("ABAB", [6, 1, 5, 4], 5, [1, 2]),  # The first dropped scene no longer covers its neighbour.
        ("ABABA", [4, 1, 1, 1, 7], 6, [1, 4]),  # Local choices lose to the original rule.
        ("ABCAB", [4.8, 1.97, 4.03, 4, 4.93], 6, [1, 2, 3]),
    ],
    ids=["smaller-gap", "prefer-longer", "live-neighbours", "fallback", "two-pairs"],
)
def test_repeat_choices(labels, lengths, budget, expected):
    scenes = _repeat_scenes([ord(label) - ord("A") for label in labels], lengths)
    chosen, distinct = frames_module._select(scenes, budget, sum(lengths))
    assert distinct == len(set(labels))
    assert [s.seconds for s in chosen] == [scenes[i].seconds for i in expected]


def test_select_can_drop_a_scene_when_the_gap_is_exactly_two_slots():
    scenes = _repeat_scenes(range(6), [2, 14, 2, 14, 4, 4])
    chosen, _ = frames_module._select(scenes, count=5, duration=40)
    # Dropping the scene at 17 seconds leaves a gap from 9 to 25 seconds, exactly two 8-second slots.
    assert [s.seconds for s in chosen] == [1, 9, 25, 34, 38]


def _longest_gap(times, duration):
    edges = [0, *times, duration]
    return max(b - a for a, b in zip(edges, edges[1:]))


def _original_gap(labels, scenes, budget, duration):
    """Independent reference for the old rule on equally distant, non-flat motifs."""
    weights = [s.weight for s in scenes]
    times = [s.seconds for s in scenes]
    winners = {}
    for i, label in enumerate(labels):
        if label in winners:
            previous = winners[label]
            keep = i if weights[i] > weights[previous] else previous
            weights[keep] = weights[i] + weights[previous]
            winners[label] = keep
        else:
            winners[label] = i
    live = sorted(winners.values())
    while len(live) > budget:
        # Distinct thumbnails differ at every pixel. Loss is just the accumulated weight,
        # and a removed scene gives its weight to the first eligible neighbour.
        candidates = live[1:] if budget > 1 else live
        edges = [0, *(times[i] for i in live), duration]
        limit = 2 * duration / budget
        safe = [i for i in candidates if edges[live.index(i) + 2] - edges[live.index(i)] <= limit]
        drop = min(safe or candidates, key=weights.__getitem__)
        neighbour = live[live.index(drop) - 1] if drop != live[0] else live[1]
        live.remove(drop)
        into = next(i for i in live if i == neighbour or abs(times[i] - times[drop]) <= limit)
        weights[into] += weights[drop]
    return _longest_gap([times[i] for i in live], duration)


@given(st.lists(st.tuples(st.integers(0, 7), st.integers(3, 60)), min_size=1, max_size=16), st.integers(1, 12))
@example([(0, 12), (1, 3), (0, 3), (1, 3), (0, 21)], 6)
@settings(max_examples=200, deadline=None)
def test_repeat_coverage_never_regresses(plan, budget):
    labels, lengths = zip(*plan)
    scenes = _repeat_scenes(labels, lengths)
    duration = sum(lengths)
    chosen, distinct = frames_module._select(scenes, budget, duration)
    motifs = [int(s.thumb[0, 0]) // 32 for s in chosen]
    assert distinct == len(set(labels))
    assert len(set(motifs)) == len(motifs) == min(distinct, budget)
    if distinct <= budget:
        assert set(motifs) == set(labels)
    assert _longest_gap([s.seconds for s in chosen], duration) <= _original_gap(labels, scenes, budget, duration)


@given(
    st.lists(st.tuples(st.integers(0, 3), st.integers(0, 9), st.integers(1, 30)), min_size=2, max_size=14),
    st.integers(1, 9),
    st.permutations(range(64)),
)
@example([(0, 5, 10), (1, 5, 10), (2, 5, 10), (3, 5, 10), (0, 4, 10)], 4, [*range(1, 64), 0])
@settings(max_examples=300, deadline=None)
def test_it_does_not_matter_in_which_rows_scenes_differ(plan, budget, rows):
    """Of scenes far apart a few rows are compared first. Whatever those show, the choice is the one all rows give."""
    import numpy as np

    scenes, start = [], 0.0
    for place, pixels, length in plan:  # 4.1 pixels are the limit for looking the same
        thumb = np.zeros((64, 64), dtype=np.int16)
        thumb[place * 4, :pixels] = 100
        scenes.append(frames_module._Scene(start + length / 2, thumb, False, float(length)))
        start += length
    moved = [replace(scene, thumb=scene.thumb[rows]) for scene in scenes]
    chosen, distinct = frames_module._select(scenes, budget, start)
    again, as_many = frames_module._select(moved, budget, start)
    assert ([s.seconds for s in chosen], distinct) == ([s.seconds for s in again], as_many)


@pytest.mark.parametrize("reverse", [False, True])
def test_repeated_shot_covers_the_quiet_end_without_an_extra_frame(tmp_path, reverse):
    # Keeping the longer appearance of B leaves over four seconds uncovered at one end.
    # The shorter appearance covers that end while still showing every distinct shot.
    plan = [(1, "a"), (2.5, "b"), (0.5, "c"), (0.5, "d"), (0.5, "e"), (5, "f"), (2, "b")]
    if reverse:
        plan.reverse()
    pictures = _shots([(seconds, _look(ord(label))) for seconds, label in plan])
    path = _write(tmp_path / "repeat.mp4", pictures)
    selection = _scenes(path, count=6)
    assert selection.scenes == 6
    assert sorted(_seconds_of(selection.times, plan)) == list("abcdef")
    edges = [0.0, *selection.times, 12.0]
    assert max(b - a for a, b in zip(edges, edges[1:])) <= 4.0


def test_scenes_notice_a_dialog_box_and_its_text(tmp_path):
    """A screen recording: an error dialog appears, then the first line of its message gets shorter."""
    screen = _look(3)

    def dialog(first_line_end: int) -> Image.Image:
        picture = screen.copy()
        draw = ImageDraw.Draw(picture)
        draw.rectangle((220, 140, 420, 220), fill="white", outline="red", width=3)
        for row, end in enumerate([first_line_end, 365, 325]):
            draw.rectangle((235, 155 + 18 * row, end, 163 + 18 * row), fill="black")
        return picture

    plan = [(2.0, "screen"), (2.0, "dialog"), (2.0, "new text")]
    path = _write(tmp_path / "dialog.mp4", _shots([(2.0, screen), (2.0, dialog(405)), (2.0, dialog(330))]))
    selection = _scenes(path)
    assert _seconds_of(selection.times, plan) == ["screen", "dialog", "new text"]


def test_scenes_ignore_a_moving_mouse_pointer(tmp_path):
    screen = _look(4)
    pictures = []
    for i in range(40):
        picture = screen.copy()
        x, y = 100 + 10 * i, 100 + 3 * i
        ImageDraw.Draw(picture).polygon([(x, y), (x + 7, y + 11), (x + 2, y + 10)], fill="black")
        pictures.append(picture)
    selection = _scenes(_write(tmp_path / "pointer.mp4", pictures))
    assert len(selection.times) == 1


def test_scenes_skip_fades_and_black_frames(tmp_path):
    """Fade in from black: one frame of the scene itself, not a dark one."""
    scene = _look(5)
    black = Image.new("RGB", SIZE)
    pictures = [black] * 3 + [Image.blend(black, scene, k / 8) for k in range(1, 9)] + [scene] * 30
    path = _write(tmp_path / "fade.mp4", pictures)
    selection = _scenes(path)
    assert len(selection.times) == 1
    (frame,) = extract_frames(path, selection.times, max_side=256)
    shown = Image.open(io.BytesIO(frame.jpeg)).convert("L").resize((1, 1)).getpixel((0, 0))
    assert abs(shown - scene.convert("L").resize((1, 1)).getpixel((0, 0))) < 10


def _page(background, ink, text: str) -> Image.Image:
    """An empty page with one short line of text."""
    page = Image.new("RGB", SIZE, background)
    ImageDraw.Draw(page).text((250, 170), text, fill=ink)
    return page


def test_a_nearly_empty_page_is_a_scene(tmp_path):
    """Regression: a page with one line on it, such as an error page, counted as a blank frame and was left
    out. A page with nothing on it still is."""
    screen, blank = _look(6), Image.new("RGB", SIZE, "white")
    error = _page("white", (135, 135, 135), "404 page not found")
    path = _write(tmp_path / "page.mp4", _shots([(3, screen), (1, error), (3, screen), (1, blank), (3, screen)]))
    selection = _scenes(path)
    assert selection.scenes == len(selection.times) == 2
    assert any(3 <= t < 4 for t in selection.times)


@pytest.mark.parametrize("background, ink", [("white", "black"), ("#f9fafb", "#9ca3af"), ("#1f2937", "#4b5563")])
def test_small_text_on_an_empty_page_is_a_scene(tmp_path, background, ink):
    """Regression: a page was found only with large text on it. Twelve letters in 16 px text on a 1080p page
    are a few pale dots in a thumbnail, but more than noise: a blank frame with film grain is still left out."""
    import av

    screen = _look(6).resize((1920, 1080))
    page = Image.new("RGB", (1920, 1080), background)
    for letter in range(12):
        ImageDraw.Draw(page).rectangle((300 + 9 * letter, 500, 303 + 9 * letter, 511), fill=ink)
    grain = Image.effect_noise((1920, 1080), 6).convert("RGB")
    blank = Image.blend(Image.new("RGB", (1920, 1080), background), grain, 0.3)
    path = tmp_path / "small.mp4"
    with av.open(str(path), mode="w") as out:
        stream = out.add_stream("mpeg4", rate=10)
        stream.width, stream.height, stream.pix_fmt, stream.bit_rate = 1920, 1080, "yuv420p", 12_000_000
        for picture, frames in ((screen, 10), (page, 10), (screen, 10), (blank, 10), (screen, 10)):
            frame = av.VideoFrame.from_image(picture)
            for _ in range(frames):
                frame.pts = None
                out.mux(stream.encode(frame))
        out.mux(stream.encode(None))
    selection = _scenes(path)
    assert len(selection.times) == 2 and any(1 <= t < 2 for t in selection.times)


def test_a_title_that_fades_in_from_black_is_one_scene(tmp_path):
    """The half-visible title is the same scene as the full one, not a second frame."""
    black, title = Image.new("RGB", SIZE), _page("black", "white", "Chapter one: the beginning")
    fade = [Image.blend(black, title, k / 20) for k in range(1, 21)]
    selection = _scenes(_write(tmp_path / "title.mp4", [black] * 5 + fade + [title] * 20))
    assert len(selection.times) == 1 and selection.times[0] > 1


def test_scenes_keep_the_budget_and_the_opening(tmp_path):
    plan = [(1.0, n) for n in range(6)]
    path = _write(tmp_path / "six.mp4", _shots([(1.0, _look(10 + n)) for n in range(6)]))
    selection = _scenes(path, count=3)
    assert selection.scenes == 6
    assert len(selection.times) == 3
    assert selection.times == sorted(set(selection.times))
    labels = _seconds_of(selection.times, plan)
    assert labels[0] == 0 and len(set(labels)) == 3


def test_scenes_past_the_time_budget_use_keyframes(clip, monkeypatch):
    """When the time for every picture is up only keyframes are decoded; with too few of them, give up."""
    monkeypatch.setattr(frames_module, "SCAN_SECONDS", -1.0)  # deadline already passed, whatever the clock resolution
    selection = _scenes(clip, count=2)
    frames = extract_frames(clip, selection.times, max_side=256)
    assert [_dominant(f.jpeg) for f in frames] == ["red", "blue"]
    assert _scenes(clip, count=12) is None


def test_scenes_without_video_or_duration(tmp_path, clip):
    from conftest import make_video

    audio_only = make_video(tmp_path / "audio.mp4", with_video=False)
    assert pick_scenes(audio_only, 4.0, 4) is None
    assert pick_scenes(clip, 0.0, 4) is None
    with pytest.raises(ValueError):
        pick_scenes(clip, 4.0, 0)


def test_scenes_cover_a_long_video_from_start_to_end(tmp_path):
    """A long, calm stretch followed by a busy ending: the calm part still gets frames, no big gaps."""
    calm = _look(30)
    pictures = []
    for i in range(500):  # 50 s: a small shape drifts slowly, like a person talking
        picture = calm.copy()
        x = 100 + i // 2
        ImageDraw.Draw(picture).ellipse((x, 120, x + 60, 220), fill=(225, 180, 150))
        pictures.append(picture)
    for n in range(10):  # 10 s outro: a new picture every second
        pictures += [_look(40 + n)] * 10
    path = _write(tmp_path / "talk.mp4", pictures)
    selection = _scenes(path, count=6)
    assert len(selection.times) == 6
    edges = [0.0, *selection.times, 60.0]
    assert max(b - a for a, b in zip(edges, edges[1:])) <= 2 * 60 / 6


def _write_vp9(path, seconds: int = 6, fps: int = 10):
    import av

    if "libvpx-vp9" not in av.codecs_available:
        pytest.skip("this PyAV build has no VP9 encoder")
    pictures = _shots([(1.0, _look(50 + n)) for n in range(seconds)], fps)
    with av.open(str(path), mode="w") as out:
        stream = out.add_stream("libvpx-vp9", rate=fps, options={"g": str(fps), "deadline": "realtime"})
        stream.width, stream.height = SIZE
        stream.pix_fmt = "yuv420p"
        for picture in pictures:
            for packet in stream.encode(av.VideoFrame.from_image(picture)):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    return path


def test_keyframe_path_decodes_only_keyframes_of_vp9(tmp_path):
    """Regression: FFmpeg's VP9 decoder ignores skip_frame, so a 9:38 min video decoded every frame (25 s)."""
    import av

    path = _write_vp9(tmp_path / "clip.webm")
    with av.open(str(path)) as container:
        keyframe_packets = sum(1 for p in container.demux(video=0) if p.is_keyframe and p.size)
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        decoded = list(frames_module._keyframes(container, stream, offset=0.0, step=0.25))
    assert 2 <= len(decoded) == keyframe_packets < 60
    assert all(frame.key_frame for frame in decoded)


def test_only_past_the_time_budget_keyframes_are_decoded_alone(tmp_path, monkeypatch):
    """When the time for every picture is up only keyframes are decoded; before that every frame is."""
    path = _write_vp9(tmp_path / "clip.webm")
    decoded = []
    real = frames_module._keyframes

    def counting(*args):
        for frame in real(*args):
            decoded.append(frame)
            yield frame

    monkeypatch.setattr(frames_module, "_keyframes", counting)
    selection = _scenes(path, count=3)
    assert decoded == [] and len(selection.times) == 3
    monkeypatch.setattr(frames_module, "FULL_SCAN_PIXELS", 0)  # a large video gets the same treatment
    assert _scenes(path, count=3) == selection and decoded == []
    monkeypatch.setattr(frames_module, "SCAN_SECONDS", -1.0)
    selection = _scenes(path, count=3)
    # One a second; the first came out of the decoder before the time was checked.
    assert 5 <= len(decoded) < 60 and all(frame.key_frame for frame in decoded)
    assert len(selection.times) == 3 and selection.times == sorted(set(selection.times))


def test_an_ordinary_search_needs_far_less_than_its_limit(clip, machine):
    """It has 3 seconds. The other tests give it a minute, so they pass however slow it gets."""
    assert len(quick(machine, lambda: _scenes(clip), 1.5).times) == 2


def test_slow_scan_gives_up(clip, monkeypatch):
    monkeypatch.setattr(frames_module, "SCAN_SECONDS", -1.0)  # deadline already passed, whatever the clock resolution
    monkeypatch.setattr(frames_module, "KEYFRAME_SECONDS", -1.0)
    with pytest.raises(TimeoutError, match="longer than"):
        _scenes(clip)


def _recording(path, seconds: int, message: tuple[float, float], fps: int = 10, gop: int = 500, changes=()):
    """A quiet screen recording: a message box during `message`, another screen from each second in `changes`."""
    pictures = []
    for i in range(seconds * fps):
        t = i / fps
        picture = _look(3 + sum(t >= change for change in changes)).copy()
        if message[0] <= t < message[1]:
            ImageDraw.Draw(picture).rectangle((220, 140, 420, 220), fill="white", outline="red", width=3)
        pictures.append(picture)
    return _write(path, pictures, fps=fps, gop=gop)


class _Clock:
    """A clock for frames.py that moves on by `tick` each time it is read, so a time budget ends at the same frame."""

    def __init__(self, tick: float):
        self.now, self.tick = 0.0, tick

    def monotonic(self) -> float:
        self.now += self.tick
        return self.now


@pytest.fixture
def one_decoder(monkeypatch):
    """The video is decoded from its start to its end, so that _Clock runs out at the same frame. Several decoders: see
    test_decoders.py."""
    monkeypatch.setattr(frames_module.streams, "cores", lambda: 1)


@pytest.mark.parametrize("gop", [20, 500])  # keyframes every 2 s, or only the first
def test_a_large_video_shows_a_message_between_keyframes(tmp_path, monkeypatch, gop):
    """Regression: over 20 s of 1080p only keyframes were looked at, so an error message shown for one second
    between two of them was missed (18 of 39 self-made recordings of 30 to 120 s)."""
    monkeypatch.setattr(frames_module, "FULL_SCAN_PIXELS", 0)  # any video counts as large
    path = _recording(tmp_path / "message.mp4", 12, (6.4, 7.4), gop=gop)
    selection = _scenes(path)
    assert selection.scenes == len(selection.times) == 2
    assert any(6.4 <= t < 7.4 for t in selection.times)
    assert selection.coarse is None


def test_a_long_video_is_looked_at_twice_a_second(tmp_path):
    """Regression: samples were duration / 240 apart, 1.25 s in this clip, so a one second message fell between two."""
    path = _recording(tmp_path / "long.mp4", 300, (200.5, 201.5), fps=2)
    selection = _scenes(path)
    assert any(200.5 <= t < 201.5 for t in selection.times) and len(selection.times) == 2
    assert selection.coarse is None


def test_videos_over_the_sample_limit_say_how_far_apart_the_samples_are(tmp_path, monkeypatch):
    monkeypatch.setattr(frames_module, "MAX_SAMPLES", 10)
    selection = _scenes(_recording(tmp_path / "long.mp4", 20, (0, 0)))
    assert selection.coarse == frames_module.CoarseRest(0.0, 2.0)


def test_wide_steps_before_the_time_ran_out_are_named_too(monkeypatch):
    """Regression: in a video over 16 minutes the first part was looked at more than a second apart as well,
    but the report named only the part after the time ran out."""
    samples = [frames_module._Scene(t, *_fake_thumb(t // 100)) for t in range(0, 200, 4)]
    monkeypatch.setattr(frames_module, "_scan", lambda *_: frames_module._Samples(samples[:25], 4.0, 100.0, samples[25:]))
    assert pick_scenes(Path("unused.mp4"), 200.0, 4).coarse == frames_module.CoarseRest(0.0, 4.0)


def test_time_budget_leaves_keyframes_for_the_rest_and_says_so(tmp_path, monkeypatch, one_decoder):
    """The first part is looked at closely; after that a message between keyframes is missed, and `coarse` covers it."""
    limits = (frames_module.SCAN_SECONDS, frames_module.KEYFRAME_SECONDS)
    assert limits == (3.0, 3.0), "the tests of what is found give them more, so only this one sees the numbers"
    path = _recording(tmp_path / "budget.mp4", 40, (32.5, 33.5), gop=20, changes=(5, 25))
    monkeypatch.setattr(frames_module, "time", _Clock(frames_module.SCAN_SECONDS / 100))  # about 10 s of the video
    selection = _scenes(path, count=6, slowed=1.0)
    assert 8 < selection.coarse.start < 12
    assert selection.coarse.gap == pytest.approx(2.0, abs=0.11)
    assert not any(32.5 <= t < 33.5 for t in selection.times)
    assert [sum(a <= t < b for t in selection.times) for a, b in ((0, 5), (5, 25), (25, 40))] == [1, 1, 1]


def test_beside_whisper_the_same_part_is_looked_at_closely(tmp_path, monkeypatch, one_decoder):
    """There everything takes longer, and so may the search: here every step takes twice as long."""
    path = _recording(tmp_path / "budget.mp4", 40, (32.5, 33.5), gop=20, changes=(5, 25))
    monkeypatch.setattr(frames_module, "KEYFRAME_SECONDS", 0.6)  # the keyframes that are left take 0.5
    found = []
    for slowed, slower in ((1.0, 1), (2.0, 2), (1.0, 2)):
        monkeypatch.setattr(frames_module, "time", _Clock(slower * frames_module.SCAN_SECONDS / 100))
        found.append(pick_scenes(path, 40.0, 6, slowed))
    assert found[0] == found[1] and found[0].coarse.gap is not None
    assert found[2].coarse.start < found[0].coarse.start - 3 and found[2].coarse.gap is None


@pytest.mark.parametrize("ends", [False, True], ids=["in between", "at the end"])
def test_a_message_that_is_one_long_frame_is_seen(tmp_path, ends):
    """Regression: a recorder that writes a frame only when the screen changes stores a message as one frame.
    It came 0.1 s after a sample, the next frame when the message was gone, or none at all."""
    import av

    screen, message = _look(3), _look(3).copy()
    ImageDraw.Draw(message).rectangle((220, 140, 420, 220), fill="white", outline="red", width=3)
    path = tmp_path / "variable.mkv"
    with av.open(str(path), mode="w") as out:
        stream = out.add_stream("mpeg4", rate=10)
        stream.width, stream.height, stream.pix_fmt = *SIZE, "yuv420p"
        encoded = []
        for tenth in [*range(32), *([] if ends else range(50, 80))]:
            frame = av.VideoFrame.from_image(message if tenth == 31 else screen)
            frame.pts = tenth
            encoded += stream.encode(frame)
        encoded += stream.encode(None)
        if ends:
            encoded[-1].duration = 19
        for packet in encoded:
            out.mux(packet)
    assert probe(path).duration == pytest.approx(5.0 if ends else 8.0, abs=0.11)
    assert any(3.05 < t < 5 for t in _scenes(path).times)


@pytest.mark.parametrize("left", [1, 2, 3])
def test_time_that_runs_out_among_the_last_frames_keeps_the_selection(tmp_path, monkeypatch, left):
    """Regression: with threads the last frames come out of the decoder after the end of the file. Time that
    ran out there ended in an EOFError, and with it everything found before."""
    path = _recording(tmp_path / "end.mp4", 12, (6.4, 7.4))

    class Clock:
        reads, last = 0, float("inf")

        def monotonic(self):
            self.reads += 1
            return 0.0 if self.reads <= self.last else frames_module.SCAN_SECONDS + 1

    monkeypatch.setattr(frames_module, "time", clock := Clock())
    whole = _scenes(path, slowed=1.0)
    clock.last, clock.reads = clock.reads - left, 0
    selection = _scenes(path, slowed=1.0)
    assert selection.times == whole.times and len(whole.times) == 2
    assert selection.coarse is None


@pytest.mark.parametrize("slow", [False, True], ids=["one keyframe", "slow keyframes"])
def test_the_rest_without_usable_keyframes_gets_evenly_spaced_frames(tmp_path, monkeypatch, one_decoder, slow):
    path = _recording(tmp_path / "rest.mp4", 40, (32.5, 33.5), gop=20 if slow else 500, changes=(5,))
    if slow:
        monkeypatch.setattr(frames_module, "KEYFRAME_SECONDS", -1.0)
    monkeypatch.setattr(frames_module, "time", _Clock(frames_module.SCAN_SECONDS / 100))
    selection = _scenes(path, count=8, slowed=1.0)
    start = selection.coarse.start
    assert 8 < start < 12 and selection.coarse.gap is None
    # Two scenes in the part that was looked at, and its share of the budget (6 of 8) for the 30 s after it.
    closely = [t for t in selection.times if t < start]
    evenly = [t for t in selection.times if t >= start]
    assert len(closely) == 2 and closely[0] < 5 <= closely[1]
    assert len(evenly) == 6 == selection.scenes - 2
    assert {round(b - a, 3) for a, b in zip(evenly, evenly[1:])} == {round((40 - start) / 6, 3)}


@pytest.mark.parametrize(
    "looked_at, gap",
    [
        (range(10, 20), None),  # a second apart to the end: as good as the first part
        (range(10, 15), 6.0),  # nothing between the last keyframe, at 14 s, and the end
        (range(14, 20), 4.0),  # nothing between the first part and 14 s
    ],
)
def test_the_longest_time_without_a_look_counts_the_ends_too(monkeypatch, looked_at, gap):
    def scan(_path, duration, _slowed):
        samples = [frames_module._Scene(t, *_fake_thumb(t // 10)) for t in [*range(10), *looked_at]]
        return frames_module._Samples(samples[:10], 0.5, 10.0, samples[10:])

    monkeypatch.setattr(frames_module, "_scan", scan)
    selection = pick_scenes(Path("unused.mp4"), 20.0, 4)
    assert selection.scenes == 2
    assert selection.coarse == (gap and frames_module.CoarseRest(10.0, gap))


def test_what_was_compared_of_a_very_long_video_is_not_forgotten(monkeypatch):
    """Regression: 40 minutes with one keyframe. The first 20 were compared, and the report called all frames evenly spaced."""
    samples = [frames_module._Scene(2.5 * n, *_fake_thumb(n // 48)) for n in range(480)]
    monkeypatch.setattr(frames_module, "_scan", lambda *_: frames_module._Samples(samples, 2.5, 1200.0, []))
    selection = pick_scenes(Path("unused.mp4"), 2400.0, 12)
    assert sum(t < 1200 for t in selection.times) == 6
    assert selection.coarse == frames_module.CoarseRest(1200.0, None, 2.5)


def test_evenly_spaced_frames_for_the_rest_stay_within_the_budget(monkeypatch):
    """Ten scenes in the first half and no keyframes in the second: five frames each, not ten and five."""
    samples = [frames_module._Scene(t, *_fake_thumb(t)) for t in range(10)]
    monkeypatch.setattr(frames_module, "_scan", lambda *_: frames_module._Samples(samples, 0.5, 10.0, []))
    selection = pick_scenes(Path("unused.mp4"), 20.0, 10)
    assert [t < 10 for t in selection.times] == [True] * 5 + [False] * 5
    assert selection.scenes == 15  # so the report offers more frames


def test_a_video_with_very_many_scenes_is_thinned_before_they_are_compared(monkeypatch):
    samples = [frames_module._Scene(t, *_fake_thumb(t % 100)) for t in range(300)]
    monkeypatch.setattr(frames_module, "_scan", lambda *_: frames_module._Samples(samples, 0.5, 300.0, []))
    compared, select = [], frames_module._select
    monkeypatch.setattr(frames_module, "_select", lambda scenes, *rest: compared.append(scenes) or select(scenes, *rest))
    assert len(pick_scenes(Path("unused.mp4"), 300.0, 12).times) == 12
    assert [len(scenes) for scenes in compared] == [frames_module.MAX_SCENES]


@pytest.mark.parametrize("fps, pixels, skipped", [(20, 0, "NONREF"), (19, 0, "DEFAULT"), (20, 10**9, "DEFAULT")])
def test_only_large_videos_at_a_high_frame_rate_skip_frames(tmp_path, monkeypatch, fps, pixels, skipped):
    path = _write(tmp_path / "clip.mp4", [_look(1)] * fps, fps=fps)
    seen, decode = [], frames_module.decode_frames

    def spy(container, stream, *args, **kwargs):
        seen.append(str(stream.codec_context.skip_frame).rpartition(".")[2].upper())
        return decode(container, stream, *args, **kwargs)

    monkeypatch.setattr(frames_module, "decode_frames", spy)
    monkeypatch.setattr(frames_module, "FULL_SCAN_PIXELS", pixels)
    _scenes(path)
    assert set(seen) == {skipped}


def _fake_thumb(value: int):
    import numpy as np

    return np.full((10, 10), 100 * value, dtype=np.int16), False


def test_a_single_frame_comes_from_the_part_that_was_looked_at(tmp_path, monkeypatch):
    path = _recording(tmp_path / "one.mp4", 40, (32.5, 33.5))
    monkeypatch.setattr(frames_module, "time", _Clock(frames_module.SCAN_SECONDS / 100))
    selection = _scenes(path, count=1, slowed=1.0)
    assert len(selection.times) == 1 and selection.times[0] < selection.coarse.start


def test_thinning_folds_the_least_telling_scenes_into_a_neighbour():
    """The opening and the scenes that differ most stay, and no screen time gets lost."""
    import numpy as np

    def scene(seconds, value, weight):
        thumb = np.zeros((10, 10), dtype=np.int16)
        thumb.flat[:value] = 200  # `value` percent of the picture
        return frames_module._Scene(seconds, thumb, False, weight)

    scenes = [scene(0, 0, 1), scene(1, 50, 1), scene(2, 51, 0.8), scene(3, 90, 1), scene(4, 91, 0.5), scene(5, 0, 1)]
    kept = frames_module._thin(scenes, 4)
    assert [s.seconds for s in kept] == [0, 1, 3, 5]
    assert [s.weight for s in kept] == [1, 1.8, 1.5, 1]
    assert [s.weight for s in scenes] == [1, 1, 0.8, 1, 0.5, 1]  # the caller's scenes stay as they are
    assert [s.seconds for s in frames_module._thin(scenes, 6)] == [0, 1, 2, 3, 4, 5]


def test_budget_drops_short_near_copies_first(tmp_path):
    """Four long, different shots, each followed by a short, slightly changed copy: the long shots stay."""
    plan, shots = [], []
    for n in range(4):
        shot = _look(60 + n)
        copy = shot.copy()
        ImageDraw.Draw(copy).rectangle((40, 40, 140, 100), fill="white")
        plan += [(2.0, f"shot {n}"), (0.5, f"copy {n}")]
        shots += [(2.0, shot), (0.5, copy)]
    path = _write(tmp_path / "copies.mp4", _shots(shots))
    selection = _scenes(path, count=4)
    assert selection.scenes == 8
    assert _seconds_of(selection.times, plan) == ["shot 0", "shot 1", "shot 2", "shot 3"]


def _moving_shot(seed):
    """A picture for a camera that never stops: camera(t) is the grey thumbnail at t."""
    import numpy as np

    rng = random.Random(seed)
    wide = Image.new("L", (320, 215), rng.randrange(40, 200))
    for _ in range(70):
        x, y, r = rng.randrange(320), rng.randrange(215), rng.randrange(3, 30)
        ImageDraw.Draw(wide).ellipse((x - r, y - r, x + r, y + r), fill=rng.randrange(256))
    pixels = np.asarray(wide, dtype=np.float32)

    def camera(t):
        x, y = int(40 + 38 * math.sin(t * 0.6)), int(40 + 38 * math.cos(t * 0.42))
        return pixels[y : y + 135, x : x + 240]

    return camera


@pytest.mark.parametrize("cut_every", [4, 60], ids=["cuts", "one shot"])
def test_a_page_of_text_among_moving_pictures_is_shown(cut_every):
    """Regression: in a video that moves all the time every sample is a scene of its own. The dozen that had
    taken in the others outweighed a page that stood still for 1.25 s, so it was missing 10 of 12 times."""
    import numpy as np

    shots = [_moving_shot(10 + n) for n in range(5)]
    page = np.full((135, 240), 20, dtype=np.float32)
    page[60:70, 40:200:3] = 235
    missing = []
    for start in (6.1, 15.8, 25.5, 35.2, 44.9, 54.6):
        samples = []
        for t in np.arange(0, 60, 0.25):
            shown = page if start <= t < start + 1.25 else shots[int(t // cut_every) % 5](t)
            thumb = (shown - shown.mean()) * (frames_module.NORM_STD / shown.std()) + 128
            samples.append(frames_module._Scene(float(t), np.rint(thumb).astype(np.int16), False))
        chosen, _ = frames_module._select(frames_module._group(samples, 60.0), 12, 60.0)
        if not any(start <= scene.seconds < start + 1.25 for scene in chosen):
            missing.append(start)
    assert missing == []


def test_a_long_scene_outlasts_a_short_one_that_differs_a_little_more():
    import numpy as np

    scenes, start = [], 0.0
    for name, seconds, differs in (("opening", 10, 0), ("long", 10, 20), ("short", 1, 22), ("other", 10, 25)):
        thumb = np.zeros(400, dtype=np.int16)
        thumb[100 * len(scenes) : 100 * len(scenes) + 4 * differs] = 255  # percent of the picture, in a part of its own
        scenes.append(frames_module._Scene(start + seconds / 2, thumb.reshape(20, 20), False, float(seconds)))
        start += seconds
    chosen, _ = frames_module._select(scenes, 3, start)
    assert [scene.seconds for scene in chosen] == [5, 15, 26]


def test_scenes_cover_a_continuous_pan(tmp_path):
    """Every sample differs from the last one; the frames must still spread over the whole video."""
    import numpy as np

    strip = np.random.default_rng(7).integers(0, 255, (12, 120, 3), dtype=np.uint8)
    wide = Image.fromarray(strip).resize((4000, SIZE[1]), Image.Resampling.BICUBIC)
    pictures = [wide.crop((10 * i, 0, 10 * i + SIZE[0], SIZE[1])) for i in range(300)]
    path = _write(tmp_path / "pan.mp4", pictures)
    selection = _scenes(path, count=8)
    edges = [0.0, *selection.times, 30.0]
    assert len(selection.times) == 8
    assert max(b - a for a, b in zip(edges, edges[1:])) <= 2 * 30 / 8


def test_scenes_follow_a_slow_fade_in(tmp_path):
    """A dialog fades in over 4 s: each step is small, but the end result must be shown."""
    screen = _look(70)
    dialog = screen.copy()
    ImageDraw.Draw(dialog).rectangle((200, 100, 440, 260), fill="white", outline="black", width=3)
    fade = [Image.blend(screen, dialog, k / 40) for k in range(40)]
    path = _write(tmp_path / "fade_in.mp4", [screen] * 20 + fade + [dialog] * 20)
    selection = _scenes(path)
    assert selection.times[-1] >= 6.0


def test_scene_times_land_on_the_sampled_frames(tmp_path):
    """Times are rounded down, so extract_frames picks the sampled frame and not the one after it."""
    path = _write(tmp_path / "six.mp4", _shots([(1.0, _look(80 + n)) for n in range(6)]))
    for t in _scenes(path).times:
        assert round(t, 1) - 0.011 < t <= round(t, 1) + 1e-9


def test_scenes_of_a_clip_that_does_not_start_at_zero(tmp_path):
    """Some files start at a later timestamp; scene times count from the first frame like sample_times."""
    import av

    colours = [(220, 30, 30), (30, 200, 30), (30, 30, 220)]
    path = tmp_path / "late.mp4"
    with av.open(str(path), mode="w") as out:
        stream = out.add_stream("mpeg4", rate=10)
        stream.width, stream.height = SIZE
        stream.pix_fmt = "yuv420p"
        for i in range(30):
            frame = av.VideoFrame.from_image(Image.new("RGB", SIZE, colours[i // 10]))
            frame.pts = 30 + i
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        assert float(stream.start_time * stream.time_base) >= 2.9
    selection = _scenes(path)
    assert all(0 <= t <= 3.0 for t in selection.times)
    shown = []
    for frame in extract_frames(path, selection.times, max_side=64):
        r, g, b = Image.open(io.BytesIO(frame.jpeg)).convert("RGB").resize((1, 1)).getpixel((0, 0))
        shown.append(["red", "green", "blue"][max(range(3), key=[r, g, b].__getitem__)])
    assert shown == ["red", "green", "blue"]


def test_select_keeps_the_original_scenes_when_the_longest_gaps_tie():
    scenes = _repeat_scenes([0, 1, 2, 0], [4, 4, 10, 2])
    chosen, _ = frames_module._select(scenes, count=6, duration=20)
    # Gap protection would keep the scenes at 6, 13 and 19 seconds, also leaving a longest gap of 7 seconds.
    assert [s.seconds for s in chosen] == [2, 6, 13]
