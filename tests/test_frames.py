import io

import pytest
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


@pytest.fixture
def untimed_recording(tmp_path):
    """Three seconds of video starting at 2 s, muxed without a duration like a live recording."""
    from fractions import Fraction

    import av

    path = tmp_path / "recording.mkv"
    with av.open(str(path), "w", options={"live": "1"}) as out:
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


def test_missing_duration_keeps_later_mcp_requests(untimed_recording, cache_env):
    import base64

    import anyio

    from reel_lens.server import server

    args = {"path": str(untimed_recording), "seconds": [0.2, 2.4]}
    result = anyio.run(server.call_tool, "frames_at", args)
    pictures = [base64.b64decode(block.data) for block in result.content if block.type == "image"]
    assert [_dominant(image) for image in pictures] == ["red", "blue"]
    assert probe(untimed_recording).duration == pytest.approx(3.0)


@pytest.mark.parametrize("with_video", [False, True])
def test_missing_duration_ignores_cover_art(untimed_recording, monkeypatch, with_video):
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


def test_missing_duration_uses_the_latest_presentation_time(tmp_path):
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


def test_missing_duration_never_reports_a_partial_scan(untimed_recording, monkeypatch):
    from types import SimpleNamespace

    # Expire after the first packet. Reporting its end as the file length would clamp later requests.
    assert probe(untimed_recording).duration == pytest.approx(3.0)
    clock = iter([0.0, 0.0])
    monkeypatch.setattr(frames_module, "time", SimpleNamespace(monotonic=lambda: next(clock, 60.0)))
    assert probe(untimed_recording).duration == 0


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
    container = SimpleNamespace(duration=total_us, streams=_Streams([track]))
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

    def count_decodes(container, stream):
        nonlocal decode_calls
        decode_calls += 1
        return original_decode(container, stream)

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

    def interrupt_first_decode(container, stream):
        starts.append(True)
        for frame in original_decode(container, stream):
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

    def count_frames(container, stream):
        for frame in original_decode(container, stream):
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


def test_theora_keeps_the_pictures_it_repeats(tmp_path):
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


def test_empty_packets_of_any_codec_show_the_frame_before(tmp_path, clip):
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


def _write(path, pictures, fps: int = 10):
    """Encode a list of PIL images as an MP4 at `fps`, with a keyframe every 12 frames."""
    import av

    with av.open(str(path), mode="w") as out:
        stream = out.add_stream("mpeg4", rate=fps)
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


def _scenes(path, count: int = 12):
    return pick_scenes(path, probe(path).duration, count)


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


def test_scenes_keep_the_budget_and_the_opening(tmp_path):
    plan = [(1.0, n) for n in range(6)]
    path = _write(tmp_path / "six.mp4", _shots([(1.0, _look(10 + n)) for n in range(6)]))
    selection = _scenes(path, count=3)
    assert selection.scenes == 6
    assert len(selection.times) == 3
    assert selection.times == sorted(set(selection.times))
    labels = _seconds_of(selection.times, plan)
    assert labels[0] == 0 and len(set(labels)) == 3


def test_scenes_of_a_long_video_use_keyframes(clip, monkeypatch):
    """Over the full-scan budget only keyframes are decoded; with too few of them, give up."""
    monkeypatch.setattr(frames_module, "FULL_SCAN_PIXELS", 0)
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


def test_long_videos_take_the_keyframe_path(tmp_path, monkeypatch):
    """Over the full-scan budget only keyframes are decoded; a short clip decodes every frame."""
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
    monkeypatch.setattr(frames_module, "FULL_SCAN_PIXELS", 0)
    selection = _scenes(path, count=3)
    assert 6 <= len(decoded) < 60 and all(frame.key_frame for frame in decoded)
    assert len(selection.times) == 3 and selection.times == sorted(set(selection.times))


def test_slow_scan_gives_up(clip, monkeypatch):
    monkeypatch.setattr(frames_module, "SCAN_SECONDS", -1.0)  # deadline already passed, whatever the clock resolution
    with pytest.raises(TimeoutError, match="longer than"):
        _scenes(clip)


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
