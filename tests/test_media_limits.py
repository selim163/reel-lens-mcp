"""Limits for very large media: the size of the pictures and the length of the sound.

Every file here is made here. The pictures are just above the limits, so a missing limit costs these tests some
hundred megabytes and not the computer's memory. The process that reads the files has its own tests in test_reader.py.
"""

from __future__ import annotations

import struct
import zlib
from fractions import Fraction
from types import SimpleNamespace

import anyio
import av
import numpy as np
import pytest
from conftest import make_video, sound_of
from mcp.server.mcpserver.exceptions import ToolError

from reel_lens import download as dl
from reel_lens import frames, helper, reader
from reel_lens import server as srv
from reel_lens import transcribe as tr
from reel_lens.config import LENGTH_SLACK_S, Settings
from reel_lens.frames import TooMuch, extract_frames, open_media, pick_scenes, probe
from reel_lens.long_audio import Limit


def gif(path, width, height, pictures=3):
    """A GIF of the given size; each picture changes one pixel of it."""
    data = b"GIF89a" + struct.pack("<HHBBB", width, height, 0xF0, 0, 0) + bytes([0, 0, 0, 255, 255, 255])
    data += (b"!\xf9\x04\x04\x0a\0\0\0" + b"," + struct.pack("<HHHHB", 0, 0, 1, 1, 0) + b"\x02\x02\x44\x01\0") * pictures
    path.write_bytes(data + b";")
    return path


def encode(path, sizes, *, codec="mpeg4", pix_fmt="yuv420p", muxer=None, pictures=5):
    """A file with one video track for each size in `sizes`."""
    if codec not in av.codecs_available:
        pytest.skip(f"this PyAV build cannot write {codec}")
    with av.open(str(path), "w", format=muxer) as out:
        streams = []
        for width, height in sizes:
            stream = out.add_stream(codec, rate=25)
            stream.width, stream.height, stream.pix_fmt = width, height, pix_fmt
            streams.append(stream)
        for i in range(pictures):
            for stream in streams:
                grey = np.full((stream.height, stream.width, 3), 40 * i, np.uint8)
                picture = av.VideoFrame.from_ndarray(grey, format="rgb24").reformat(format=pix_fmt)
                picture.pts, picture.time_base = i, Fraction(1, 25)
                out.mux(stream.encode(picture))
        for stream in streams:
            out.mux(stream.encode(None))
    return path


def call(name, arguments):
    return anyio.run(srv.server.call_tool, name, arguments)


def no_decoding(*args, **kwargs):
    raise AssertionError("the file was opened with its decoders")


@pytest.fixture
def in_the_server(monkeypatch):
    """The tools read files in this process, so that what a test changes holds for them too."""

    def none(*_, **__):
        raise helper.Ended(helper.NEVER_BEGAN, "switched off by a test")

    monkeypatch.setattr(reader, "Helper", none)


# --- pictures ---


@pytest.mark.parametrize("apart", [True, False])
def test_a_picture_above_the_limit_is_refused(tmp_path, cache_env, monkeypatch, request, apart):
    path = gif(tmp_path / "large.mp4", 9000, 8000)
    opened, original = [], av.open
    monkeypatch.setattr(av, "open", lambda *args, **kwargs: opened.append(args) or original(*args, **kwargs))
    if not apart:
        request.getfixturevalue("in_the_server")
    for tool, arguments in (("watch_file", {"transcribe": False}), ("frames_at", {"seconds": [0.0]})):
        with pytest.raises(ToolError, match=r"tool \w+: The picture is too large for reel-lens: 9000 x 8000 pixels\. The limit is 67\.1 million"):
            call(tool, {"path": str(path), **arguments})
    assert bool(opened) != apart
    for read in (lambda: extract_frames(path, [0.0], 64), lambda: pick_scenes(path, 1.0, 2)):
        with pytest.raises(TooMuch, match="9000 x 8000"):
            read()


@pytest.mark.parametrize(("width", "height", "fits"), [(8192, 8192, True), (7680, 4320, True), (8193, 8192, False)])
def test_8k_and_12k_vr_pictures_are_within_the_limit(tmp_path, width, height, fits):
    path = gif(tmp_path / "large.gif", width, height)
    if fits:
        assert probe(path).has_video
    else:
        with pytest.raises(TooMuch, match="8193 x 8192"):
            probe(path)


def test_a_picture_that_grows_on_the_way_meets_the_limit(tmp_path, monkeypatch):
    """The file states the size of its first pictures; the later ones are larger."""
    small = encode(tmp_path / "small.ts", [(64, 64)], codec="mpeg2video", muxer="mpegts")
    large = encode(tmp_path / "large.ts", [(640, 480)], codec="mpeg2video", muxer="mpegts")
    path = tmp_path / "grows.ts"
    path.write_bytes(small.read_bytes() + large.read_bytes())

    def widths():
        with open_media(path) as container:
            stream = frames.video_stream(container)
            frames._prepare(stream)
            seen = set()
            try:
                seen.update(frame.width for frame in frames.decode_frames(container, stream))
            except av.FFmpegError:
                pass
            return seen

    assert 640 in widths()
    monkeypatch.setattr(frames, "MAX_PIXELS", 320 * 240)
    assert 640 not in widths()


@pytest.mark.parametrize(
    ("width", "height", "bits", "intra", "cores", "threads"),
    [
        (3840, 2160, None, False, 24, 0),
        (4096, 2304, 64, True, 24, 0),
        (7680, 4320, None, False, 24, 8),
        (7680, 4320, None, False, 4, 5),
        (8192, 8192, None, False, 24, 4),
        (8192, 8192, None, False, 2, 3),
        (7680, 4320, 12, False, 24, 8),
        (7680, 4320, 48, False, 24, 5),
        (7680, 4320, 32, True, 24, 4),
        (8192, 8192, None, True, 24, 2),
        (8192, 8192, 128, True, 24, 1),
    ],
)
def test_large_pictures_get_fewer_threads(monkeypatch, width, height, bits, intra, cores, threads):
    """Every thread works on a picture of its own. 0: FFmpeg chooses, as it does up to 4K."""
    monkeypatch.setattr(frames.os, "cpu_count", lambda: cores)
    codec = SimpleNamespace(
        name="made up",
        width=width,
        height=height,
        format=SimpleNamespace(padded_bits_per_pixel=bits, name="made up") if bits else None,
        codec=SimpleNamespace(intra_only=intra),
        thread_count=0,
        thread_type="SLICE",
        options={},
    )
    frames._prepare(SimpleNamespace(codec_context=codec))
    assert codec.thread_type == "AUTO" and codec.thread_count == threads
    assert 8192 * 8192 < int(codec.options["max_pixels"]) < 8192 * 8192 * 1.2


@pytest.mark.parametrize(
    ("codec", "threads"), [("mpeg1video", "FRAME"), ("mpeg2video", "FRAME"), ("mpeg4", "AUTO")]
)
def test_mpeg_1_and_2_are_read_without_threads_for_slices(tmp_path, monkeypatch, codec, threads):
    """See NO_SLICE_THREADS."""
    path = encode(tmp_path / "clip.mkv", [(320, 240)], codec=codec, pictures=6)
    packets, seen = frames.packets, []

    def noted(container, stream):
        seen.append(stream.codec_context.thread_type.name)
        return packets(container, stream)

    monkeypatch.setattr(frames, "packets", noted)
    assert extract_frames(path, [0.0, 0.2], 320)
    stills = len(seen)
    pick_scenes(path, probe(path).duration, 4, 20.0)  # with time enough
    assert stills and len(seen) > stills and set(seen) == {threads}


def test_a_download_above_the_limit_is_not_handed_to_ffmpeg(tmp_path, monkeypatch):
    """The limits hold for the programs yt-dlp runs on a finished file too."""
    monkeypatch.setattr(dl, "check_part", no_decoding)
    from yt_dlp.utils import DownloadCancelled

    check = dl.PartCheck([("ffmpeg", "never started")])
    with pytest.raises(DownloadCancelled, match="too large for reel-lens: 9000 x 8000"):
        check.progress({"status": "finished", "filename": str(gif(tmp_path / "large.mp4", 9000, 8000))})
    assert "9000 x 8000" in (check.refused or "")


def test_a_download_that_cannot_be_read_goes_on_to_the_usual_checks(tmp_path, clip):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"no video")
    assert dl.too_large(broken) is None
    assert dl.too_large(tmp_path / "missing.mp4") is None
    assert dl.too_large(clip) is None


def test_a_large_cover_does_not_stop_music(tmp_path, cache_env):
    def block(kind, data, last=False):
        return bytes([kind | 0x80 * last]) + len(data).to_bytes(3, "big") + data

    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    width, height = 9000, 8000
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 1, 0, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes((1 + width // 8) * height))) + chunk(b"IEND", b"")
    plain, path = tmp_path / "plain.flac", tmp_path / "music.mp4"  # FFmpeg goes by the content
    with av.open(str(plain), "w") as out:
        stream = out.add_stream("flac", rate=16000)
        stream.codec_context.layout = "mono"
        frame = av.AudioFrame.from_ndarray(np.zeros((1, 16000), np.int16), format="s16", layout="mono")
        frame.sample_rate = 16000
        out.mux(stream.encode(frame))
        out.mux(stream.encode(None))
    data = plain.read_bytes()
    cover = struct.pack(">II", 3, 9) + b"image/png" + struct.pack(">IIIIII", 0, width, height, 1, 0, len(png)) + png
    path.write_bytes(data[:4] + block(0, data[8:42]) + block(6, cover) + (data[42:] if not data[4] & 0x80 else b""))
    info = probe(path)
    assert (info.has_video, info.has_audio) == (False, True)
    call("watch_file", {"path": str(path), "transcribe": False})


# --- sound ---


def wav(path, rate, samples):
    """16-bit mono silence."""
    data = bytes(2 * samples)
    header = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(data), b"WAVE", b"fmt ", 16, 1, 1, rate, rate * 2, 2, 16,
                         b"data", len(data))
    path.write_bytes(header + data)
    return path


def test_a_length_that_is_stated_too_long_does_not_matter(tmp_path):
    """Where a file states no length FFmpeg estimates it from the bit rate of its start, here silence before a tone."""
    path = tmp_path / "quiet-start.aac"
    with path.open("wb") as joined:
        for name, volume, seconds in (("silence", 0.0, 6), ("noise", 0.8, 14)):
            samples = np.random.default_rng(1).uniform(-volume, volume, 16000 * seconds).astype(np.float32)
            with av.open(str(tmp_path / name), "w", format="adts") as out:
                stream = out.add_stream("aac", rate=16000)
                stream.codec_context.layout = "mono"
                for start in range(0, len(samples) - 1023, 1024):
                    frame = av.AudioFrame.from_ndarray(samples[None, start : start + 1024], format="fltp", layout="mono")
                    frame.sample_rate, frame.pts = 16000, start
                    out.mux(stream.encode(frame))
                out.mux(stream.encode(None))
            joined.write((tmp_path / name).read_bytes())
    with av.open(str(path)) as media:
        track = media.streams.audio[0]
        assert track.duration * track.time_base > 40
    assert len(sound_of(path, 20)) / 16000 == pytest.approx(20, abs=0.5)


def test_sound_beyond_the_limit_is_not_even_converted(tmp_path, monkeypatch):
    """Not every file states its length; Matroska files often don't. One sample stands for a second here."""
    source, path = wav(tmp_path / "long.wav", 1, 4000), tmp_path / "long.mkv"
    with av.open(str(source)) as inp, av.open(str(path), "w") as out:
        stream = out.add_stream_from_template(inp.streams.audio[0])
        for packet in inp.demux(audio=0):
            if packet.dts is not None:
                packet.stream = stream
                out.mux(packet)
    with av.open(str(path)) as media:
        assert media.streams.audio[0].duration is None
    converted, original = [], av.AudioResampler

    class Resampler:
        def __init__(self, **options):
            self.real = original(**options)

        def resample(self, frame):
            converted.append(frame.samples if frame else 0)
            return self.real.resample(frame)

    monkeypatch.setattr(av, "AudioResampler", Resampler)
    assert len(sound_of(path, 600)) == 600 * 16000
    assert sum(converted) < 700  # the converter holds a few back, so they are counted late


def test_long_sound_comes_a_minute_at_a_time(tmp_path):
    """So the process that reads the file never holds all of it."""
    path = wav(tmp_path / "long.wav", 1000, 150_000)
    noise = np.random.default_rng(1).integers(-9999, 9999, 150_000, np.int16)
    path.write_bytes(path.read_bytes()[:-300_000] + noise.tobytes())
    seconds = [len(data) / 4 / 16000 for _, data in reader._ask(path, "load_audio", 60, 8 * 3600)]
    assert max(seconds) < 62 and sum(seconds) == pytest.approx(150, abs=0.1)
    np.testing.assert_array_equal(reader.load_audio(path), sound_of(path))


@pytest.mark.parametrize("name", ["sound.mp4", "sound.mkv"])
def test_sound_up_to_the_limit_is_unchanged(tmp_path, name):
    path = make_video(tmp_path / name, seconds=2.0, with_video=False)
    whole = reader.load_audio(path)
    np.testing.assert_array_equal(reader.load_audio(path, Limit(len(whole) / 16000)), whole)
    np.testing.assert_array_equal(reader.load_audio(path, Limit(1)), whole[:16000])


def test_own_files_may_be_longer_than_links(clip, tmp_path, cache_env, monkeypatch):
    limits = []

    def transcribe(media, settings, language=None, **_):
        limits.append(settings.longest_sound_s)
        return tr.Transcript("en", 1.0, "small", [])

    monkeypatch.setattr(srv, "transcribe", transcribe)
    monkeypatch.setenv("REEL_LENS_MAX_MINUTES", "30")
    call("watch_file", {"path": str(clip), "frames": 1})
    downloaded = tmp_path / "downloaded.mp4"
    downloaded.write_bytes(clip.read_bytes())
    meta = dl.VideoMeta(path=downloaded, source="https://example.invalid/v")
    monkeypatch.setattr(srv, "download", lambda *_: meta)
    call("watch_video", {"url": meta.source, "frames": 1})
    kept = cache_env / "videos" / "kept.mp4"  # a download, opened by its path
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_bytes(clip.read_bytes())
    call("watch_file", {"path": str(kept), "frames": 1})
    assert limits == [720 * 60, 30 * 60 + LENGTH_SLACK_S, 30 * 60 + LENGTH_SLACK_S]


def test_a_link_to_a_download_is_a_download(tmp_path, cache_env):
    kept = cache_env / "videos" / "kept.mp4"
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_bytes(b"")
    settings = Settings(cache_dir=cache_env)
    assert dl.is_from_link(kept, settings) and not dl.is_from_link(tmp_path / "own.mp4", settings)
    try:
        (tmp_path / "own.mp4").symlink_to(kept)
    except OSError:
        pytest.skip("this account may not create symbolic links")
    assert dl.is_from_link(tmp_path / "own.mp4", settings)
