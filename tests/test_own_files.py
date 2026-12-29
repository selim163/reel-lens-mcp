"""The user's own files: every ending the file tools take, with a real file of that kind, and what stays outside.

More endings must not mean more ways in: what a file is decides frames.open_media by its content (test_containers.py),
so a list of other files is refused under each of them, and a network path before anything looks at it.
"""

import base64
import io
import re
import subprocess
from fractions import Fraction
from pathlib import Path

import av
import imageio_ffmpeg
import numpy as np
import pytest
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image
from test_containers import UNSUPPORTED, canary_dir, concat_list, dash_manifest, hls_playlist, plain_format  # noqa: F401
from test_long_audio import Whisper
from test_server import HOST, NETWORK_REFUSED, call, file_system_calls, images, network_on_windows, texts  # noqa: F401

from reel_lens import frames, long_audio
from reel_lens import server as srv
from reel_lens import transcribe as tr
from reel_lens.config import Settings
from reel_lens.long_audio import Limit

# Ending: muxer, video codec, sound codec. PyAV has no encoder for AMR, which is written by hand, and for Theora.
SAMPLES = {
    ".mp4": ("mp4", "mpeg4", "aac"),
    ".mov": ("mov", "mpeg4", "aac"),
    ".m4v": ("mp4", "mpeg4", "aac"),
    ".mkv": ("matroska", "mpeg4", "aac"),
    ".webm": ("webm", "libvpx", "libopus"),
    ".avi": ("avi", "mpeg4", "mp2"),
    ".3gp": ("3gp", "mpeg4", "aac"),
    ".3g2": ("3g2", "mpeg4", "aac"),
    ".flv": ("flv", "flv", "aac"),
    ".f4v": ("f4v", "libx264", "aac"),
    ".wmv": ("asf", "wmv2", "wmav2"),
    ".asf": ("asf", "wmv2", "wmav2"),
    ".ts": ("mpegts", "mpeg2video", "mp2"),
    ".mts": ("mpegts", "libx264", "ac3"),
    ".m2ts": ("mpegts", "libx264", "ac3"),
    ".mpg": ("mpeg", "mpeg2video", "mp2"),
    ".mpeg": ("mpeg", "mpeg1video", "mp2"),
    ".vob": ("vob", "mpeg2video", "ac3"),
    ".ogv": ("ogg", "libtheora", "libvorbis"),
    ".mxf": ("mxf", "mpeg2video", "pcm_s16le"),
    ".dv": ("dv", "dvvideo", "pcm_s16le"),
    ".gif": ("gif", "gif", None),
    ".mp3": ("mp3", None, "libmp3lame"),
    ".mp2": ("mp2", None, "mp2"),
    ".m4a": ("ipod", None, "aac"),
    ".m4b": ("ipod", None, "aac"),
    ".aac": ("adts", None, "aac"),
    ".ac3": ("ac3", None, "ac3"),
    ".eac3": ("eac3", None, "eac3"),
    ".wav": ("wav", None, "pcm_s16le"),
    ".w64": ("w64", None, "pcm_s16le"),
    ".flac": ("flac", None, "flac"),
    ".aif": ("aiff", None, "pcm_s16be"),
    ".aiff": ("aiff", None, "pcm_s16be"),
    ".aifc": ("aiff", None, "pcm_mulaw"),
    ".ogg": ("ogg", None, "libopus"),  # a voice message of Telegram or WhatsApp
    ".oga": ("ogg", None, "libopus"),
    ".opus": ("ogg", None, "libopus"),
    ".weba": ("webm", None, "libopus"),
    ".mka": ("matroska", None, "aac"),
    ".wma": ("asf", None, "wmav2"),
    ".caf": ("caf", None, "pcm_s16le"),
    ".amr": None,
}
MORE = sorted(srv.FILE_SUFFIXES - {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".3gp"})  # the seven of 0.5.1
SECONDS = 2


def sample(folder: Path, ending: str) -> Path:
    """Two seconds, with a tone, and a picture that gets brighter."""
    path = folder / f"sample{ending}"
    if SAMPLES[ending] is None:
        path.write_bytes(b"#!AMR\n" + (b"\x3c" + bytes(31)) * 50 * SECONDS)
        return path
    muxer, video, sound = SAMPLES[ending]
    if ending == ".ogv":
        run = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=176x144:r=25:d={SECONDS}"]
        run += ["-f", "lavfi", "-i", f"sine=440:d={SECONDS}", "-af", "volume=4", "-c:v", video, "-c:a", sound, str(path)]
        subprocess.run(run, check=True, stdin=subprocess.DEVNULL)
        return path
    options = {"mpegts_m2ts_mode": "1"} if ending in (".mts", ".m2ts") else {}  # as cameras and Blu-rays write them
    with av.open(str(path), "w", format=muxer, options=options) as out:
        pictures = tones = None
        if video:
            pictures = out.add_stream(video, rate=25)
            pictures.width, pictures.height = (720, 576) if ending == ".dv" else (176, 144)
            pictures.pix_fmt = "rgb8" if video == "gif" else "yuv420p"
        if sound:
            tones = out.add_stream(sound, rate=48000)
            tones.bit_rate = 128_000
            tones.layout = "stereo" if ending == ".dv" else "mono"
        for number in range(25 * SECONDS if pictures else 0):
            shade = np.full((pictures.height, pictures.width), number * 5, np.uint8)
            out.mux(pictures.encode(av.VideoFrame.from_ndarray(shade, format="gray").reformat(format=pictures.pix_fmt)))
            if tones:
                write_tone(out, tones, number, 25)
        for number in range(0 if pictures else 25 * SECONDS):
            write_tone(out, tones, number, 25)
        for stream in filter(None, (pictures, tones)):
            out.mux(stream.encode())
    return path


def write_tone(out, stream, number: int, per_second: int) -> None:
    samples = 48000 // per_second
    wave = np.sin(np.arange(number * samples, (number + 1) * samples) / 48000 * 440 * 2 * np.pi) * 9000
    channels = len(stream.layout.channels)
    frame = av.AudioFrame.from_ndarray(np.repeat(wave.astype(np.int16), channels)[None], format="s16", layout=stream.layout.name)
    frame.sample_rate, frame.pts, frame.time_base = 48000, number * samples, Fraction(1, 48000)
    out.mux(stream.encode(frame))


@pytest.fixture(autouse=True)
def _cache(cache_env):
    """A cache of its own for every test."""


def test_every_ending_has_a_sample():
    assert set(SAMPLES) == srv.FILE_SUFFIXES


@pytest.mark.parametrize("ending", sorted(srv.FILE_SUFFIXES))
def test_a_file_with_each_ending(tmp_path, ending):
    path = sample(tmp_path, ending)
    video = SAMPLES[ending] is not None and SAMPLES[ending][1] is not None
    result = call("watch_file", {"path": str(path), "transcribe": False, "frames": 2, "scenes": False})
    text = texts(result)[0]
    assert re.search(rf"^Local file: .*{re.escape(path.name)}$", text, re.M) and re.search(r"^Duration: 0:0[12]$", text, re.M)  # .vob: 1.96 s
    assert len(images(result)) == (2 if video else 0)
    assert ("the file has no video track" in text) is not video
    if video:
        assert len(images(call("frames_at", {"path": str(path), "seconds": [1.5]}))) == 1
    else:
        with pytest.raises(ToolError, match="no video track, so there are no frames. For what is said in it, call watch_file"):
            call("frames_at", {"path": str(path), "seconds": [1]})


@pytest.mark.parametrize("ending", [ending for ending in SAMPLES if ending != ".gif"])
def test_the_sound_of_each_ending_can_be_heard(tmp_path, ending):
    from reel_lens.transcribe import load_audio

    heard = load_audio(sample(tmp_path, ending))
    assert len(heard) / 16000 == pytest.approx(SECONDS, abs=0.15)
    assert ending == ".amr" or np.abs(heard[4000:-4000]).max() > 0.2


SOUND = [ending for ending, kind in SAMPLES.items() if kind is None or kind[1] is None]


@pytest.fixture
def one_second(monkeypatch):
    """The most reel-lens hears of a file, and Whisper, which hears a line in each second."""
    whisper = Whisper()
    monkeypatch.setattr(Settings, "longest_sound_s", property(lambda self: 1))
    monkeypatch.setattr(long_audio, "seconds_that_fit", lambda _needed: float("inf"))
    monkeypatch.setattr(tr, "_model", lambda _settings: whisper)
    return whisper


@pytest.mark.parametrize("ending", SOUND)
def test_long_sound_of_each_ending_ends_at_the_limit(tmp_path, one_second, ending):
    """An audiobook of 20 hours: memory holds what the limit allows, however long the file is."""
    path = tmp_path / f"loud{ending}"
    path.write_bytes(sample(tmp_path, ending).read_bytes())
    if ending == ".amr":  # by hand, and silent: read, but not given to Whisper
        assert len(tr.load_audio(path, Limit(1))) == 16000
        return
    text = texts(call("watch_file", {"path": str(path)}))[0]
    assert [seconds for seconds, *_ in one_second.heard] == [1.0]
    assert "the transcript covers ONLY the first 0:01 of the sound" in text and "REEL_LENS_MAX_MINUTES" in text


def test_the_limit_counts_what_is_read_not_what_the_file_says(tmp_path, one_second):
    """A FLAC file of 24 hours can say that it lasts half a second."""
    path = sample(tmp_path, ".flac")
    data = bytearray(path.read_bytes())
    facts = int.from_bytes(data[18:26], "big")  # sample rate, channels, bits, and in the last 36 bits the length
    data[18:26] = (facts >> 36 << 36 | 24000).to_bytes(8, "big")
    path.write_bytes(data)
    text = texts(call("watch_file", {"path": str(path)}))[0]
    assert re.search(r"^Duration: 0:0[01]$", text, re.M) and [seconds for seconds, *_ in one_second.heard] == [1.0]
    assert "the transcript covers ONLY the first 0:01 of the sound" in text


def test_the_cover_of_a_song_is_no_video(tmp_path):
    Image.new("RGB", (64, 64), "red").save(tmp_path / "cover.jpg")
    covered = tmp_path / "covered.mp3"
    run = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(sample(tmp_path, ".mp3")), "-i", str(tmp_path / "cover.jpg")]
    run += ["-map", "0", "-map", "1", "-c", "copy", "-disposition:v", "attached_pic", str(covered)]
    subprocess.run(run, check=True, stdin=subprocess.DEVNULL)
    with av.open(str(covered)) as opened:
        assert opened.streams.video, "FFmpeg calls the cover a video track"
    assert "the file has no video track" in texts(call("watch_file", {"path": str(covered), "transcribe": False}))[0]


def test_a_gif_shows_the_picture_of_each_moment(tmp_path):
    """Screen recordings come as GIF too. An early version of reel-lens got the last picture at 0.5 s and left them out."""
    path = tmp_path / "recording.gif"
    shades = [Image.new("L", (64, 64), number * 8) for number in range(30)]
    shades[0].save(path, save_all=True, append_images=shades[1:], duration=[100 if number % 3 else 400 for number in range(30)])
    starts = np.cumsum([0] + [100 if number % 3 else 400 for number in range(29)]) / 1000
    seconds = [5.9, 0.0, 0.5, 1.25, 3.3]
    shown = images(call("frames_at", {"path": str(path), "seconds": seconds}))
    seen = [np.asarray(Image.open(io.BytesIO(base64.b64decode(block.data))).convert("L")).mean() / 8 for block in shown]
    assert [round(shade) for shade in seen] == [int(np.searchsorted(starts, moment, "right")) - 1 for moment in sorted(seconds)]


# --- what stays outside ---


LISTS = {"hls": lambda: hls_playlist("seg.ts"), "concat": lambda: concat_list("seg.mp4"), "dash": lambda: dash_manifest("seg.mp4")}


def answers(path: Path) -> list[str]:
    """What the two file tools say about a file, an error included."""
    said = []
    for tool, arguments in (("watch_file", {}), ("frames_at", {"seconds": [0]})):
        try:
            result = call(tool, {"path": str(path), **arguments})
        except ToolError as exc:
            said.append(str(exc))
        else:
            assert not images(result)
            said.append(texts(result)[0])
    return said


# FFmpeg takes any content for these when the name says so, and then finds no sound in it.
BY_NAME = {".ac3", ".eac3", ".flac"}


@pytest.mark.parametrize("kind", LISTS)
@pytest.mark.parametrize("ending", MORE)
def test_a_list_of_other_files_leads_nowhere_under_each_ending(canary_dir, ending, kind):  # noqa: F811
    path = canary_dir / f"list-{kind}{ending}"
    path.write_text(LISTS[kind](), encoding="utf-8", newline="\n")
    try:
        with frames.open_media(path) as opened:
            assert ending in BY_NAME and f".{opened.format.name}" == ending, "read as sound, not as a list"
    except (frames.UnsupportedFormat, av.FFmpegError):
        pass
    watched, looked = answers(path)
    assert "could not read" in watched.lower() or UNSUPPORTED in watched or "The track yielded no audio samples" in watched
    assert "no video track" in looked or "could not read" in looked.lower() or UNSUPPORTED in looked


def test_plain_ffmpeg_follows_such_a_list(canary_dir):  # noqa: F811
    """The check of the test above: without reel-lens's list of formats, the canary would be read."""
    path = canary_dir / "check.mp3"
    path.write_text(concat_list("seg.mp4"), encoding="utf-8", newline="\n")
    assert plain_format(str(path)) == "concat"


@pytest.mark.parametrize("ending", [".m3u", ".m3u8", ".mpd", ".ffconcat", ".sdp", ".pls", ".txt", ".py", ".env", ".h264", ".srt", ""])
def test_other_endings_stay_outside(tmp_path, ending):
    path = tmp_path / f"file{ending}"
    path.write_bytes(sample(tmp_path, ".mp4").read_bytes())
    for tool, more in (("watch_file", {}), ("frames_at", {"seconds": [0]})):
        with pytest.raises(ToolError, match="Not a supported video file or sound file") as refused:
            call(tool, {"path": str(path), **more})
    assert ".mp3" in str(refused.value) and ".m3u" not in str(refused.value).split("Supported")[1]


@pytest.mark.parametrize("ending", MORE)
def test_text_under_each_ending_is_no_media_and_does_not_show(tmp_path, ending):
    """.ts is TypeScript as well. The answer must not hold anything from such a file."""
    path = tmp_path / f"config{ending}"
    path.write_text("export const password = 'correct horse battery staple';\n" * 200, encoding="utf-8")
    assert "horse" not in " ".join(answers(path))


@pytest.mark.parametrize("tool", ["watch_file", "frames_at"])
@pytest.mark.parametrize("ending", MORE)
def test_network_paths_with_each_ending_are_refused_unseen(tool, ending, file_system_calls):  # noqa: F811
    for path in (rf"\\{HOST}\share\clip{ending}", f"file://{HOST}/share/clip{ending}", rf"\\?\UNC\{HOST}\share\clip{ending}"):
        with pytest.raises(ToolError, match=NETWORK_REFUSED):
            call(tool, {"path": path, **({"seconds": [0]} if tool == "frames_at" else {})})
    assert not [seen for seen in file_system_calls if network_on_windows(seen)]
