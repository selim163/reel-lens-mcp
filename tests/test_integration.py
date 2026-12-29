"""End-to-end with a real Whisper model. Needs internet for the model and espeak-ng for test speech.

Run with:  REEL_LENS_INTEGRATION=1 pytest -m integration
"""

import difflib
import os
import re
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


def test_real_sounds(tmp_path):
    """The real recogniser hears a self-made tune where it is, and nothing in the silence around it."""
    from pathlib import Path

    import numpy as np

    from reel_lens import sounds
    from reel_lens.models import FetchPolicy, ensure_model

    models = Path(os.environ.get("REEL_LENS_TEST_CACHE") or tmp_path / "cache") / "models"
    ensure_model(sounds.SOUND_MODEL, models, FetchPolicy(max_wait_s=600))  # as above
    rate = sounds.SAMPLE_RATE
    audio = np.zeros(30 * rate)
    times = np.arange(rate) / rate
    # Half a second per note from 10 to 20 s, each with six overtones that fade like a plucked string.
    for n, hertz in enumerate([262, 330, 392, 523, 392, 330, 262, 294, 349, 440] * 2):
        note = sum(np.sin(2 * np.pi * hertz * k * times) / k**1.5 for k in range(1, 7)) * np.exp(-3 * times)
        audio[10 * rate + n * rate // 2 :][:rate] += note[: len(audio) - 10 * rate - n * rate // 2]
    result = sounds.hear((0.2 * audio / np.abs(audio).max()).astype(np.float32), models)
    heard = result.sounds
    assert not any(result.voice), "a tune without a singer"
    assert [sound.kind for sound in heard] == ["music"], heard
    assert 6 <= heard[0].start <= 12 and 18 <= heard[0].end <= 26, heard


# Sentences that differ: what repeats itself sends Whisper into slow retries, which guess at random.
SPOKEN = """My brother bought a new bicycle in the city last summer. The train to the coast leaves at seven every morning. \
We ate fresh bread with butter and honey for breakfast. An old man was reading the newspaper in the park. \
Yesterday it rained so much that the river flooded the road. She plays the piano better than anybody else in her school. \
The doctor told him to drink more water and to sleep longer. There are three hundred books on the shelf behind the door. \
Please close the window before you leave the house. The children built a castle out of sand and stones. \
His father works in a factory that makes glass bottles. After dinner they watched a film about the history of space travel. \
The black cat is sleeping on the kitchen table again. I lost my keys somewhere between the office and the bus stop. \
In winter the lake is frozen and people walk across it. The teacher wrote a long number on the board. \
Our neighbours are going to sell their car next week. Nobody knew the answer to the last question. \
The market opens early and is full of flowers and fruit. Thank you for listening to this recording until the end."""


@pytest.mark.skipif(shutil.which("espeak-ng") is None, reason="espeak-ng is not installed")
def test_real_transcription_in_parts(tmp_path, monkeypatch, capsys):
    """A recording is heard in four parts at the same time, with nothing lost at the cuts."""
    monkeypatch.setenv("REEL_LENS_CACHE", os.environ.get("REEL_LENS_TEST_CACHE") or str(tmp_path / "cache"))
    monkeypatch.setenv("REEL_LENS_WHISPER_MODEL", "tiny")
    monkeypatch.setenv("REEL_LENS_WHISPER_DEVICE", "cpu")
    said = SPOKEN.split(". ")
    wav = tmp_path / "speech.wav"
    pause = '. <break time="900ms"/> '
    subprocess.run(["espeak-ng", "-m", "-v", "en", "-s", "140", "-w", str(wav), pause.join(said)], check=True)

    from reel_lens import long_audio, streams
    from reel_lens.config import Settings
    from reel_lens.models import FetchPolicy, ensure_model
    from reel_lens.transcribe import transcribe

    monkeypatch.setattr(streams, "how_many", lambda *_: 4)  # some CI computers have fewer cores
    monkeypatch.setattr(long_audio, "SHORTEST_PART_S", 15.0)  # else it takes five minutes of speech
    settings = Settings.from_env()
    ensure_model(settings.whisper_model, settings.cache_dir / "models", FetchPolicy(max_wait_s=600))
    result = transcribe(wav, settings, "en")
    log = capsys.readouterr().err
    assert "4 parts at a time" in log and "failed" not in log
    starts = [s.start for s in result.segments]
    assert starts == sorted(starts) and starts[-1] > 70
    heard = re.findall(r"\w+", " ".join(s.text for s in result.segments).lower())
    expected = re.findall(r"\w+", SPOKEN.lower())
    same = difflib.SequenceMatcher(None, heard, expected, autojunk=False).get_matching_blocks()
    right = [any(block.b <= n < block.b + block.size for block in same) for n in range(len(expected))]
    # The tiny model gets some words wrong, but no part is lost or there twice.
    quarter = len(expected) // 4
    assert min(sum(right[n * quarter :][:quarter]) for n in range(4)) > 0.6 * quarter, heard
    assert len(heard) == pytest.approx(len(expected), rel=0.1), heard


@pytest.mark.skipif(shutil.which("espeak-ng") is None, reason="espeak-ng is not installed")
def test_whisper_says_at_once_whether_anyone_speaks(tmp_path, monkeypatch, capsys):
    """Its first step gives the same as a whole text does (CTranslate2's no_speech_prob)."""
    import numpy as np
    from faster_whisper.audio import pad_or_trim

    monkeypatch.setenv("REEL_LENS_CACHE", os.environ.get("REEL_LENS_TEST_CACHE") or str(tmp_path / "cache"))
    monkeypatch.setenv("REEL_LENS_WHISPER_MODEL", "tiny")
    monkeypatch.setenv("REEL_LENS_WHISPER_DEVICE", "cpu")
    wav = tmp_path / "speech.wav"
    subprocess.run(["espeak-ng", "-v", "en", "-s", "140", "-w", str(wav), SPOKEN], check=True)

    from reel_lens import transcribe as tr
    from reel_lens.config import Settings
    from reel_lens.models import FetchPolicy, ensure_model

    settings = Settings.from_env()
    ensure_model(settings.whisper_model, settings.cache_dir / "models", FetchPolicy(max_wait_s=600))
    model = tr._model(settings)
    hum = 0.1 * np.sin(2 * np.pi * 220 * np.arange(20 * tr.SAMPLE_RATE) / tr.SAMPLE_RATE).astype(np.float32)
    for sound in (tr.load_audio(wav)[: 20 * tr.SAMPLE_RATE], hum):
        encoded = model.encode(pad_or_trim(model.feature_extractor(sound)[:, :-1]))
        lines, _ = model.transcribe(sound, language="en", temperature=0.0, no_speech_threshold=None)
        whole = next(iter(lines)).no_speech_prob
        for limit, silent in ((whole - 0.02, True), (whole + 0.02, False)):
            monkeypatch.setattr(tr, "LANGUAGE_NO_SPEECH", limit)
            assert tr._hears_no_speech(model, encoded) is silent
    assert "without knowing" not in capsys.readouterr().err


@pytest.mark.skipif(shutil.which("espeak-ng") is None, reason="espeak-ng is not installed")
def test_no_half_minute_is_encoded_twice(tmp_path, monkeypatch):
    """faster-whisper forgets what the encoder made of the first half minute once it knows the language, and has it
    encoded again. reel-lens keeps it, so nothing goes through the encoder a second time in a row."""
    import faster_whisper
    import numpy as np

    monkeypatch.setenv("REEL_LENS_CACHE", os.environ.get("REEL_LENS_TEST_CACHE") or str(tmp_path / "cache"))
    monkeypatch.setenv("REEL_LENS_WHISPER_MODEL", "tiny")
    monkeypatch.setenv("REEL_LENS_WHISPER_DEVICE", "cpu")
    wav = tmp_path / "speech.wav"
    subprocess.run(["espeak-ng", "-v", "en", "-s", "140", "-w", str(wav), SPOKEN], check=True)

    from reel_lens import transcribe as tr
    from reel_lens.config import Settings
    from reel_lens.models import FetchPolicy, ensure_model

    encoded, encode = [], faster_whisper.WhisperModel.encode

    def seen(self, features):
        encoded.append(np.array(features))
        return encode(self, features)

    monkeypatch.setattr(faster_whisper.WhisperModel, "encode", seen)
    monkeypatch.setattr(tr, "_models", {})
    settings = Settings.from_env()
    ensure_model(settings.whisper_model, settings.cache_dir / "models", FetchPolicy(max_wait_s=600))
    result = tr.transcribe(wav, settings)
    assert result.language == "en" and result.segments[-1].end > 60
    assert len(encoded) > 2, "each half minute once"
    assert not any(np.array_equal(one, following) for one, following in zip(encoded, encoded[1:], strict=False))

    # A short video too, though faster-whisper finds its language with one frame more than it writes with.
    encoded.clear()
    subprocess.run(["espeak-ng", "-v", "en", "-s", "140", "-w", str(wav), ". ".join(SPOKEN.split(". ")[:4])], check=True)
    result = tr.transcribe(wav, settings)
    assert result.language == "en" and 8 < result.segments[-1].end < 28
    beginnings = [np.array_equal(one[..., :800], encoded[0][..., :800]) for one in encoded]
    assert beginnings.count(True) == 1, "the second pass may listen to other parts"
