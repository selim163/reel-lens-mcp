"""End-to-end with a real Whisper model. Needs internet for the model and espeak-ng for test speech.

Run with:  REEL_LENS_INTEGRATION=1 pytest -m integration
"""

import os
import shutil
import subprocess

import pytest

from conftest import make_video

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("REEL_LENS_INTEGRATION") != "1", reason="set REEL_LENS_INTEGRATION=1"),
]


@pytest.mark.skipif(shutil.which("espeak-ng") is None, reason="espeak-ng is not installed")
def test_real_transcription(tmp_path, monkeypatch):
    # CI keeps the model between runs in REEL_LENS_TEST_CACHE (actions/cache in the whisper jobs),
    # so it asks Hugging Face only when that cache is empty. Elsewhere every run starts empty.
    monkeypatch.setenv("REEL_LENS_CACHE", os.environ.get("REEL_LENS_TEST_CACHE") or str(tmp_path / "cache"))
    monkeypatch.setenv("REEL_LENS_WHISPER_MODEL", "tiny")
    wav = tmp_path / "speech.wav"
    subprocess.run(
        ["espeak-ng", "-v", "en", "-s", "140", "-w", str(wav), "This is a test of the reel lens server."],
        check=True,
    )
    clip = make_video(tmp_path / "speech.mp4", seconds=4.0, speech_wav=wav)

    from reel_lens.config import Settings
    from reel_lens.models import FetchPolicy, ensure_model
    from reel_lens.transcribe import transcribe

    settings = Settings.from_env()
    # CI runners share IP addresses, and two runs of one commit start together, so Hugging Face may
    # rate-limit the download. A tool call gives up after a minute to stay within client time limits;
    # this test has no client and may wait out a whole rate-limit window (300 s) instead.
    ensure_model(settings.whisper_model, settings.cache_dir / "models", FetchPolicy(max_wait_s=600))
    result = transcribe(clip, settings, "en")
    text = " ".join(s.text for s in result.segments).lower()
    assert "test" in text, text
