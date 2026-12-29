"""HDR videos, as many phones record them by default, give frames with ordinary colours."""

import io
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image

from reel_lens import frames, hdr

pytestmark = pytest.mark.skipif(not hasattr(av.VideoFrame, "color_trc"), reason="PyAV before 17 knows no colour tags")

COLOURS = {
    "white": (255, 255, 255),
    "grey": (128, 128, 128),
    "dark": (40, 40, 40),
    "black": (0, 0, 0),
    "red": (200, 30, 30),
    "green": (30, 160, 60),
    "blue": (30, 60, 200),
    "skin": (230, 190, 160),
}
SIDE = 64
TO_BT2020 = np.array([[0.6274, 0.3293, 0.0433], [0.0691, 0.9195, 0.0114], [0.0164, 0.0880, 0.8956]])


def _signal(nits: np.ndarray, curve: int) -> np.ndarray:
    """What a camera stores for this light: the inverse of what hdr.py does, written from the standards."""
    if curve == hdr.PQ:
        y = np.clip(nits / 10_000, 0, 1) ** 0.1593017578125
        return ((0.8359375 + 18.8515625 * y) / (1 + 18.6875 * y)) ** 78.84375
    share = nits / 1000
    brightness = np.maximum(share @ np.array([0.2627, 0.6780, 0.0593]), 1e-9)
    scene = np.clip(share * brightness[..., None] ** (1 / 1.2 - 1), 0, 1)
    return np.where(
        scene <= 1 / 12, np.sqrt(3 * scene), 0.17883277 * np.log(np.maximum(12 * scene - 0.28466892, 1e-9)) + 0.55991073
    )


def _video(path: Path, curve: int, colours, brightness: float = 1.0) -> Path:
    """One square per colour, side by side, as 10-bit HEVC with the tags of an HDR recording."""
    srgb = np.array(colours) / 255
    light = np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4) * brightness
    row = _signal(light @ TO_BT2020.T * hdr.WHITE, curve) if curve in (hdr.PQ, hdr.HLG) else srgb
    picture = (row * 65535).round().astype("<u2").repeat(SIDE, axis=0)[None].repeat(SIDE, axis=0)
    space = 9 if curve in (hdr.PQ, hdr.HLG) else 1
    with av.open(str(path), "w") as out:
        stream = out.add_stream("libx265", rate=10, options={"x265-params": "log-level=none:lossless=1"})
        stream.width, stream.height, stream.pix_fmt = SIDE * len(row), SIDE, "yuv420p10le"
        context = stream.codec_context
        context.color_trc, context.color_primaries, context.colorspace, context.color_range = curve, space, space, 1
        for number in range(3):
            frame = av.VideoFrame.from_ndarray(np.ascontiguousarray(picture), format="rgb48le")
            frame.colorspace = space  # PyAV 17 looks here, and else takes BT.601
            frame = frame.reformat(format="yuv420p10le", dst_colorspace=space, dst_color_range=1)
            frame.pts, frame.time_base = number, Fraction(1, 10)
            out.mux(stream.encode(frame))
        out.mux(stream.encode(None))
    return path


def _seen(path: Path, count: int) -> np.ndarray:
    """The colour in the middle of each square of the frame the tools give."""
    [frame] = frames.extract_frames(path, [0.1], 1024)
    picture = np.asarray(Image.open(io.BytesIO(frame.jpeg)).convert("RGB")).astype(int)
    return np.array([picture[SIDE // 2, SIDE * n + SIDE // 2] for n in range(count)])


@pytest.mark.parametrize("curve", [hdr.PQ, hdr.HLG])
def test_colours_of_hdr_videos_are_right(tmp_path, curve):
    """Regression: white was 147 (PQ) and 190 (HLG), and red (200, 30, 30) was (120, 76, 61)."""
    seen = _seen(_video(tmp_path / "hdr.mp4", curve, list(COLOURS.values())), len(COLOURS))
    off = np.abs(seen - np.array(list(COLOURS.values())))
    assert off.mean() < 6 and off.max() <= 20, dict(zip(COLOURS, seen.tolist(), strict=True))


@pytest.mark.parametrize("curve", [hdr.PQ, hdr.HLG])
def test_what_is_brighter_than_white_keeps_its_steps(tmp_path, curve):
    """A bright sky: twice, three and four times as bright as white paper."""
    greys = [(148, 148, 148), (188, 188, 188), (225, 225, 225), (255, 255, 255)]
    seen = _seen(_video(tmp_path / "sky.mp4", curve, greys, brightness=4), 4).mean(axis=1)
    assert all(b - a >= 1.5 for a, b in zip(seen, seen[1:], strict=False)) and seen[-1] <= 255, seen


def test_the_curve_has_no_corner_and_ends_at_the_brightest():
    top = (hdr.HLG_PEAK / hdr.WHITE - hdr.KNEE) / (1 - hdr.KNEE)
    assert np.log1p(hdr.BEND * top) / hdr.BEND == pytest.approx(1, abs=0.005)


def test_ordinary_videos_stay_as_they_are(tmp_path, monkeypatch):
    monkeypatch.setattr(hdr, "_converted", lambda *_: pytest.fail("changes the colours"))
    seen = _seen(_video(tmp_path / "sdr.mp4", 1, list(COLOURS.values())), len(COLOURS))
    assert np.abs(seen - np.array(list(COLOURS.values()))).max() <= 12


def test_an_older_pyav_without_colour_tags_gives_the_picture_as_it_is():
    picture = Image.new("RGB", (4, 4))
    assert hdr.as_ordinary(picture, object()) is picture
