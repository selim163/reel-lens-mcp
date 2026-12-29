"""A silent sound track, as screen recordings without a microphone have: nothing to transcribe."""

import numpy as np
import pytest

from reel_lens import server
from reel_lens import transcribe as tr


@pytest.fixture
def no_model(monkeypatch):
    def loads(_settings):
        raise AssertionError("loads a Whisper model")

    monkeypatch.setattr(tr, "_model", loads)


@pytest.mark.parametrize("language", [None, "de"])
def test_a_silent_track_needs_no_model(clip, cache_env, monkeypatch, no_model, language):
    """Regression: a silent screen recording downloaded 486 MB and loaded them to hear nothing."""
    monkeypatch.setattr(tr, "load_audio", lambda *_: np.full(16000 * 20, -0.0004, dtype=np.float32))
    result = server.watch_file(str(clip), language=language)
    assert "Transcript: none, the sound track is silent" in result[0]
    assert "music" not in result[0] and "failed" not in result[0] and "language" not in result[0]
    assert len(result) > 1, "with frames"
    again = server.watch_file(str(clip), language=language, transcript_from=3)
    assert "the sound track is silent" in again[0]


@pytest.mark.parametrize("peak", [0.002, -0.002])
def test_quiet_sound_is_listened_to(clip, cache_env, monkeypatch, no_model, peak):
    audio = np.zeros(16000 * 20, dtype=np.float32)
    audio[5000] = peak
    monkeypatch.setattr(tr, "load_audio", lambda *_: audio)
    assert "loads a Whisper model" in server.watch_file(str(clip))[0]
