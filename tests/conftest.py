from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

RED = (220, 30, 30)
BLUE = (30, 30, 220)


def make_video(
    path: Path,
    *,
    seconds: float = 4.0,
    fps: int = 10,
    size: tuple[int, int] = (180, 320),
    with_video: bool = True,
    with_audio: bool = True,
    speech_wav: Path | None = None,
) -> Path:
    """Vertical test clip: red for the first half, blue for the second, with a 440 Hz tone or a WAV."""
    import av
    import numpy as np
    from PIL import Image

    with av.open(str(path), mode="w") as out:
        if with_video:
            vstream = out.add_stream("mpeg4", rate=fps)
            vstream.width, vstream.height = size
            vstream.pix_fmt = "yuv420p"
        if with_audio:
            astream = out.add_stream("aac", rate=16000)
            astream.layout = "mono"

        if with_video:
            for i in range(int(seconds * fps)):
                color = RED if i < seconds * fps / 2 else BLUE
                frame = av.VideoFrame.from_image(Image.new("RGB", size, color))
                for packet in vstream.encode(frame):
                    out.mux(packet)
            for packet in vstream.encode():
                out.mux(packet)

        if with_audio:
            if speech_wav is not None:
                with av.open(str(speech_wav)) as src:
                    resampler = av.AudioResampler(format="fltp", layout="mono", rate=16000)
                    samples = np.concatenate(
                        [r.to_ndarray()[0] for f in src.decode(audio=0) for r in resampler.resample(f)]
                    )
            else:
                t = np.arange(int(seconds * 16000)) / 16000
                samples = (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
            pts = 0
            for start in range(0, len(samples), 1024):
                chunk = samples[start : start + 1024].astype(np.float32).reshape(1, -1)
                frame = av.AudioFrame.from_ndarray(chunk, format="fltp", layout="mono")
                frame.sample_rate = 16000
                frame.pts = pts
                frame.time_base = Fraction(1, 16000)
                pts += chunk.shape[1]
                for packet in astream.encode(frame):
                    out.mux(packet)
            for packet in astream.encode():
                out.mux(packet)
    return path


@pytest.fixture
def cache_env(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    monkeypatch.setenv("REEL_LENS_CACHE", str(cache))
    for name in ("REEL_LENS_COOKIES_FROM_BROWSER", "REEL_LENS_COOKIES_FILE", "REEL_LENS_WHISPER_MODEL"):
        monkeypatch.delenv(name, raising=False)
    return cache


@pytest.fixture(scope="session")
def clip(tmp_path_factory) -> Path:
    return make_video(tmp_path_factory.mktemp("media") / "clip.mp4")


@pytest.fixture(scope="session")
def silent_clip(tmp_path_factory) -> Path:
    return make_video(tmp_path_factory.mktemp("media") / "silent.mp4", with_audio=False)
