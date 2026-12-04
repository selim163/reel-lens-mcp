import io

import pytest
from PIL import Image

from reel_lens.frames import auto_frame_count, extract_frames, probe, sample_times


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
