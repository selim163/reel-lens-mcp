import io

import pytest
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


def _dominant(jpeg: bytes) -> str:
    r, g, b = Image.open(io.BytesIO(jpeg)).convert("RGB").resize((1, 1)).getpixel((0, 0))
    return "red" if r > b else "blue"


def test_frames_land_on_the_right_moment(clip):
    frames = extract_frames(clip, [1.0, 3.0], max_side=1024)
    assert [f.seconds for f in frames] == [1.0, 3.0]
    assert [_dominant(f.jpeg) for f in frames] == ["red", "blue"]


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


def test_nearby_frames_share_seeks_and_match_individual_requests(clip, monkeypatch):
    from contextlib import contextmanager
    from types import SimpleNamespace

    import av

    # Include a duplicate, both sides of the cut, an exact timestamp and a distant group.
    times = [3.25, 1.99, 2.0, 2.01, 1.99, 2.09, 3.20, 4.0]
    crop = (0, 0, 0.5, 0.5)
    expected = [extract_frames(clip, [t], 128, crop)[0] for t in sorted(set(times))]
    assert [_dominant(f.jpeg) for f in expected[:3]] == ["red", "blue", "blue"]
    seeks = []
    original_open = av.open

    @contextmanager
    def count_seeks(*args, **kwargs):
        with original_open(*args, **kwargs) as video:
            def seek(offset, **options):
                seeks.append(offset)
                return video.seek(offset, **options)

            yield SimpleNamespace(streams=video.streams, seek=seek, decode=video.decode)

    monkeypatch.setattr(av, "open", count_seeks)
    assert extract_frames(clip, times, 128, crop) == expected
    assert len(seeks) == 3


def test_frames_are_jpeg_and_scaled(clip):
    frames = extract_frames(clip, [0.5, 0.5, 2.0], max_side=256)
    assert len(frames) == 2
    for frame in frames:
        assert frame.jpeg[:3] == b"\xff\xd8\xff"
        assert max(frame.width, frame.height) <= 256
        assert frame.height > frame.width


def test_audio_only_file_has_no_frames(tmp_path):
    from conftest import make_video

    audio_only = make_video(tmp_path / "audio.mp4", with_video=False)
    assert extract_frames(audio_only, [1.0], max_side=512) == []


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
