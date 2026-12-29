"""Someone who speaks far more quietly than another, as in an interview with one microphone."""

import numpy as np
import pytest

from reel_lens import transcribe as tr
from reel_lens.config import Settings

SR = tr.SAMPLE_RATE
VOWELS = [(730, 1090, 2440), (270, 2290, 3010), (300, 870, 2240), (530, 1840, 2480), (570, 840, 2410)]


def _voice(seconds: float, seed: int) -> np.ndarray:
    """Vowels the real voice check takes for speech: a buzz whose pitch rises and falls, through three resonances
    that change with each syllable."""
    count, syllable = int(seconds * SR), int(SR * 0.22)
    t = np.arange(count) / SR
    pitch = 120 + 15 * np.sin(2 * np.pi * 0.7 * t) + 5 * np.sin(2 * np.pi * 2.3 * t)
    phase = 2 * np.pi * np.cumsum(pitch) / SR
    chosen = np.random.default_rng(seed).integers(len(VOWELS), size=count // syllable + 1)
    steps = np.array(VOWELS, dtype=float)[chosen].repeat(syllable, axis=0)[:count]
    smooth = np.ones(800) / 800
    peaks = np.stack([np.convolve(np.pad(p, 400, mode="edge"), smooth, "same")[400:-400] for p in steps.T])
    sound = np.zeros(count)
    for harmonic in range(1, 30):
        hz = harmonic * pitch
        parts = [g / (1 + ((hz - p) / w) ** 2) for p, g, w in zip(peaks, (1, 0.6, 0.3), (90, 110, 160), strict=True)]
        sound += sum(parts) * np.sin(harmonic * phase) * (hz < 7000) / harmonic**0.3
    sound *= np.sqrt(np.sin(np.pi * (np.arange(count) % syllable) / syllable))
    return sound / np.sqrt(np.square(sound).mean()) * 0.1


def _interview(quieter_db: float) -> np.ndarray:
    """6 s of a voice, 5 s of a quiet one from 6.75 s on, 4 s of the first again, in a room with faint noise."""
    pause = np.zeros(SR * 3 // 4)
    quiet = _voice(5, 2) * 10 ** (-quieter_db / 20)
    sound = np.concatenate([_voice(6, 0), pause, quiet, pause, _voice(4, 2)])
    return (sound + np.random.default_rng(0).normal(size=len(sound)) * 0.001).astype(np.float32)


def _in_the_middle(parts) -> float:
    return sum(max(0.0, min(end, 11.75) - max(start, 6.75)) for start, end in parts)


@pytest.mark.parametrize("quieter_db", [34, 38])
def test_the_check_for_missed_speech_hears_a_far_quieter_voice(monkeypatch, tmp_path, quieter_db):
    """Regression: it was missing from the transcript, and nothing in the report said so."""
    sound = _interview(quieter_db)
    assert _in_the_middle(tr._speech(sound)) == 0, "the sound shows the fault"
    asked = []
    monkeypatch.setattr(tr, "_detect_language", lambda _settings, audio: asked.append(audio) or ("en", 0.2))
    _, missed, _ = tr._second_pass(Settings(cache_dir=tmp_path), sound, [], "en", tr._clock() + 60)
    assert _in_the_middle((m.start, m.end) for m in missed) > 3
    assert max(np.sqrt(np.square(audio).mean()) for audio in asked) > 0.02, "Whisper gets it louder as well"


def test_only_quiet_parts_become_louder():
    loud = np.full(4 * SR, 0.2, dtype=np.float32)
    quiet = np.full(4 * SR, 0.002, dtype=np.float32)
    nothing = np.full(4 * SR, 0.0002, dtype=np.float32)
    levelled = tr._levelled(np.concatenate([loud, quiet, nothing]))
    assert levelled.dtype == np.float32 and len(levelled) == 12 * SR
    assert levelled[: 4 * SR] == pytest.approx(0.2)
    assert levelled[5 * SR : 7 * SR] == pytest.approx(0.1, rel=0.01)
    assert levelled[9 * SR :] == pytest.approx(0.0002, rel=0.01)


def test_a_pause_next_to_a_voice_stays_a_pause():
    sound = np.full(3 * SR, 0.1, dtype=np.float32)
    sound[SR : SR * 3 // 2] = 0.001
    assert tr._levelled(sound)[SR : SR * 3 // 2].max() < 0.0011


def test_no_part_gets_louder_than_the_limit():
    assert tr._levelled(np.full(2 * SR, 0.0005, dtype=np.float32)).max() == pytest.approx(0.05, rel=0.01)


@pytest.mark.parametrize("samples", [0, 1, tr.LEVEL_BLOCK - 1, tr.LEVEL_BLOCK, tr.LEVEL_BLOCK + 1, 3 * SR + 7])
def test_any_length_works(samples):
    sound = np.full(samples, 0.01, dtype=np.float32)
    assert len(tr._levelled(sound)) == samples
