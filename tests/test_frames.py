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
