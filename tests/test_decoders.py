"""One video decoded at several places at a time (frames.DECODERS): the same samples and stills as in one go."""

import itertools
import threading
import time
from contextlib import closing, nullcontext
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image
from test_frames import SIZE, _look, _recording, _scenes, _shots, _write

from reel_lens import frames, streams
from reel_lens.frames import extract_frames, probe

SEVERAL = 4


@pytest.fixture(autouse=True)
def four_cores(monkeypatch):
    monkeypatch.setattr(streams, "cores", lambda: 4)


@pytest.fixture
def opened(monkeypatch):
    """Every container frames.py opens."""
    containers, open_media = [], frames.open_media
    monkeypatch.setattr(frames, "open_media", lambda path: containers.append(open_media(path)) or containers[-1])
    return containers


def _encode(path, codec: str, options: dict, seconds: int = 12, fps: int = 10, start: int = 0) -> Path:
    """A new picture every 0.7 s, and something that moves all the time."""
    import av

    if codec not in av.codecs_available:
        pytest.skip(f"this PyAV build has no {codec}")
    with av.open(str(path), mode="w") as out:
        stream = out.add_stream(codec, rate=fps, options=options)
        stream.width, stream.height, stream.pix_fmt = *SIZE, "yuvj420p" if codec == "mjpeg" else "yuv420p"
        for number in range(seconds * fps):
            picture = _look(number // 7).copy()
            picture.paste("white", (number * 5 % 600, 200, number * 5 % 600 + 40, 260))
            frame = av.VideoFrame.from_image(picture)
            frame.pts = start + number
            out.mux(stream.encode(frame))
        out.mux(stream.encode())
    return path


KINDS = {
    "h264.mp4": ("libx264", {"g": "20"}),
    "open.mp4": ("libx264", {"x264-params": "open-gop=1:keyint=20:bframes=3:scenecut=0"}),
    "h264.mkv": ("libx264", {"g": "20"}),
    "h264.ts": ("libx264", {"g": "20"}),
    "mpeg4.avi": ("mpeg4", {"g": "20", "bf": "2"}),
    "mpeg2.mkv": ("mpeg2video", {"g": "15", "bf": "2"}),
    "vp9.webm": ("libvpx-vp9", {"g": "20", "deadline": "realtime", "cpu-used": "8"}),
    "single.mp4": ("mjpeg", {}),
}


def _seen(samples):
    return [(s.seconds, s.thumb.tobytes(), s.flat) for s in samples]


@pytest.mark.parametrize("large", [False, True], ids=["all frames", "frames left out"])
@pytest.mark.parametrize("name", KINDS)
def test_the_samples_are_the_same_as_in_one_go(tmp_path, monkeypatch, name, large, time_enough):
    path = _encode(tmp_path / name, *KINDS[name])
    if large:
        monkeypatch.setattr(frames, "FULL_SCAN_PIXELS", 0)
        monkeypatch.setattr(frames, "SKIP_MIN_RATE", 0)
    begun, look = [], frames._look
    monkeypatch.setattr(frames, "_look", lambda *a: begun.append(a[3:]) or look(*a))
    duration = probe(path).duration
    together = frames._scan(path, duration)
    places = len(begun)
    monkeypatch.setattr(streams, "cores", lambda: 1)
    one = frames._scan(path, duration)
    assert _seen(together.fine) == _seen(one.fine) and len(one.fine) > 40
    assert together.fine_until == duration and not together.rest
    assert places == 1 if name == "h264.ts" else 6 <= places <= 8
    assert len(begun) == places + 1


@pytest.mark.parametrize("name", KINDS)
def test_the_stills_are_the_same_as_in_one_go(tmp_path, monkeypatch, name):
    path = _encode(tmp_path / name, *KINDS[name], start=1 if name.endswith("mkv") else 0)
    times = [11.93, 0.0, 0.33, 0.35, 3.0, 5.99, 6.0, 6.4, 6.9, 6.9, 8.71, 30.0]
    together = extract_frames(path, times, 256, (0.1, 0.0, 1.0, 0.9))
    monkeypatch.setattr(streams, "cores", lambda: 1)
    assert together == extract_frames(path, times, 256, (0.1, 0.0, 1.0, 0.9))
    assert [f.seconds for f in together] == sorted(set(times))


def test_several_decoders_work_at_the_same_time(tmp_path, monkeypatch):
    """Four groups of moments wait for each other here: with fewer decoders this would never end."""
    path = _encode(tmp_path / "clip.mp4", *KINDS["h264.mp4"])
    meet, stills = threading.Barrier(SEVERAL, timeout=30), frames._stills

    def together(container, stream, times, *rest):
        meet.wait()
        assert stream.codec_context.thread_count == 1
        return stills(container, stream, times, *rest)

    monkeypatch.setattr(frames, "_stills", together)
    assert [f.seconds for f in extract_frames(path, [1.0, 1.4, 4.0, 7.0, 10.0], 64)] == [1.0, 1.4, 4.0, 7.0, 10.0]


def test_everything_that_was_opened_is_closed(tmp_path, opened, time_enough):
    path = _encode(tmp_path / "clip.mp4", *KINDS["h264.mp4"])
    _scenes(path)
    extract_frames(path, [1.0, 4.0, 7.0, 10.0], 64)
    some = frames.stills(path, [1.0, 4.0, 7.0, 10.0], 64)
    next(some)
    some.close()  # the server went away
    assert len(opened) > 10
    for container in opened:
        with pytest.raises((AssertionError, ValueError)):
            next(container.demux(video=0))


@pytest.mark.parametrize(
    "size, cores, places, expected",
    [
        ((1920, 1080), 4, 12, (4, 1)),
        ((1080, 1920), 4, 3, (3, 2)),
        ((1920, 1080), 2, 12, (2, 1)),
        ((1920, 1080), 1, 12, (1, 0)),
        ((1920, 1080), 16, 12, (4, 5)),
        ((640, 360), 4, 1, (1, 0)),
        ((2560, 1440), 4, 12, (2, 3)),
        ((3840, 2160), 4, 12, (1, 0)),
        ((7680, 4320), 4, 12, (1, 0)),
        ((0, 0), 4, 12, (1, 0)),
        (None, 4, 12, (1, 0)),
    ],
)
def test_as_many_decoders_as_cores_and_memory_are_enough_for(monkeypatch, size, cores, places, expected):
    monkeypatch.setattr(streams, "cores", lambda: cores)
    codec = size and SimpleNamespace(width=size[0], height=size[1])
    assert frames._decoders(SimpleNamespace(codec_context=codec), places) == expected


def test_the_picture_before_the_first_comes_once(tmp_path):
    """Each group of moments before the first picture gets that picture; in one go only the first of them does."""
    from test_frames import _camera_on_late

    path = _camera_on_late(tmp_path / "late.mp4", 3.0)
    first, *others = extract_frames(path, [0.0, 1.0, 2.0, 2.9, 3.6, 4.5], 64)
    assert first.first and first.seconds == pytest.approx(3.0, abs=0.05)
    assert [f.seconds for f in others] == [3.6, 4.5] and not any(f.first for f in others)


def _break(monkeypatch, *broken: float):
    """The decoder fails at these moments."""
    import av

    frames_at = frames._frames_at

    def failing(container, stream, times):
        if times[0] in broken:
            raise av.error.InvalidDataError(1, f"broken at {times[0]}")
        return frames_at(container, stream, times)

    monkeypatch.setattr(frames, "_frames_at", failing)


def test_a_damaged_place_costs_only_the_stills_there(tmp_path, monkeypatch):
    import av

    path = _encode(tmp_path / "clip.mp4", *KINDS["h264.mp4"])
    _break(monkeypatch, 1.0, 7.0)
    assert [f.seconds for f in extract_frames(path, [1.0, 4.0, 7.0, 10.0], 64)] == [4.0, 10.0]
    _break(monkeypatch, 1.0, 4.0, 7.0, 10.0)
    with pytest.raises(av.error.InvalidDataError, match="broken at 1.0"):
        extract_frames(path, [1.0, 4.0, 7.0, 10.0], 64)


def _give_up(monkeypatch, moment: float):
    """Decoders with one thread end at this moment, as at a damaged packet or where a file is cut off. Those with several go
    on: FFmpeg's mostly do."""
    import av

    decode = frames.decode_frames

    def failing(container, stream, *args, **kwargs):
        for frame in decode(container, stream, *args, **kwargs):
            if stream.codec_context.thread_count == 1 and frame.time >= moment:
                raise av.error.InvalidDataError(1, f"broken at {moment}")
            yield frame

    monkeypatch.setattr(frames, "decode_frames", failing)


@pytest.mark.parametrize("moment", [0.0, 5.0, 11.0])
def test_a_damaged_place_does_not_end_the_search_for_scenes(tmp_path, monkeypatch, moment, time_enough):
    path = _encode(tmp_path / "clip.mp4", *KINDS["h264.mp4"])
    duration = probe(path).duration
    scenes, seen = frames.pick_scenes(path, duration, 4), _seen(frames._scan(path, duration).fine)
    _give_up(monkeypatch, moment)
    assert _seen(frames._scan(path, duration).fine) == seen
    assert frames.pick_scenes(path, duration, 4) == scenes


def test_a_damaged_place_costs_no_still_a_patient_decoder_gives(tmp_path, monkeypatch):
    path = _encode(tmp_path / "clip.mp4", *KINDS["h264.mp4"])
    moments = [1.0, 4.0, 7.0, 7.4, 7.8, 10.0, 20.0]
    stills = extract_frames(path, moments, 64)
    _give_up(monkeypatch, 7.3)
    assert extract_frames(path, moments, 64) == stills and [f.seconds for f in stills] == moments


def test_a_file_damaged_at_many_moments_gets_no_decoder_for_each(tmp_path, monkeypatch, opened):
    """Each has threads and pictures of its own. On 16 cores they took the memory the readable rest of the file needed."""
    path = _encode(tmp_path / "clip.mp4", *KINDS["h264.mp4"])
    moments = [n + 0.5 for n in range(12)]
    _break(monkeypatch, *moments[:-1])
    assert [f.seconds for f in extract_frames(path, moments, 64)] == moments[-1:]
    assert len(opened) <= 1 + 2 * SEVERAL


@pytest.mark.parametrize("name", ["refresh.mp4", "refresh.mkv"])
def test_a_video_without_whole_pictures_is_decoded_in_one_go(tmp_path, monkeypatch, name, time_enough):
    """With gradual refresh the decoder gives no picture until some packets after a "keyframe"."""
    path = _encode(tmp_path / name, "libx264", {"x264-params": "intra-refresh=1:keyint=20"})
    scans, scan = [], frames._scan_with
    monkeypatch.setattr(frames, "_scan_with", lambda *a, together: scans.append(together) or scan(*a, together=together))
    duration = probe(path).duration
    found = frames._scan(path, duration)
    assert scans == [True, False]
    monkeypatch.setattr(streams, "cores", lambda: 1)
    assert _seen(found.fine) == _seen(frames._scan(path, duration).fine) and len(found.fine) > 40


def test_a_part_without_any_picture_makes_it_one_go(tmp_path, monkeypatch, time_enough):
    path = _encode(tmp_path / "clip.mp4", *KINDS["h264.mp4"])
    decode, duration = frames.decode_frames, probe(path).duration
    monkeypatch.setattr(frames, "decode_frames", lambda *a, **k: iter(()) if len(a) > 2 else decode(*a, **k))  # after a seek
    found = frames._scan(path, duration)
    monkeypatch.setattr(streams, "cores", lambda: 1)
    assert _seen(found.fine) == _seen(frames._scan(path, duration).fine) and len(found.fine) > 40


def test_when_one_part_gives_up_the_others_do_not_go_on(monkeypatch):
    """What they still find is thrown away, and in a long video that would be seconds."""
    pieces = [frames._Piece(None, 0.0, 5.0), frames._Piece(5, 5.0, 10.0)]
    opened = SimpleNamespace(one=lambda new: nullcontext((None, None)))
    asked = []

    def endless(*_):
        for number in range(1000):
            asked.append(number)
            time.sleep(0.01)
            yield number, True

    monkeypatch.setattr(frames, "_seek", lambda *_: None)
    monkeypatch.setattr(frames, "decode_frames", lambda *_, **__: iter(()))
    monkeypatch.setattr(frames, "_look", endless)
    with pytest.raises(frames._InOneGo):
        list(frames._look_together(opened, iter(pieces), None, 2))
    assert len(asked) < 1000


def test_every_part_is_opened_at_its_own_keyframe(tmp_path):
    """Not at the moment that was asked for: a container that has read on knows further keyframes, takes one of these, and
    the part would begin too late."""
    path = _encode(tmp_path / "clip.mp4", *KINDS["h264.mp4"])
    with frames.open_media(path) as container:
        stream = container.streams.video[0]
        keyframes = {packet.pts for packet in container.demux(stream) if packet.is_keyframe and packet.size}
        look = frames._Look(probe(path).duration, 0.25, SIZE, float(frames.file_start(stream)), float("inf"))
        pieces = list(frames._pieces(container, stream, look))
    assert len(pieces) > 2 and pieces[0].seek is None and {piece.seek for piece in pieces[1:]} <= keyframes


def test_a_video_whose_first_keyframe_comes_late_is_waited_for(tmp_path, monkeypatch, time_enough):
    """Cut out of a recording between two keyframes: more packets without a picture than a decoder holds back."""
    import av

    whole, path = _encode(tmp_path / "whole.mkv", "libx264", {"g": "50", "sc_threshold": "0"}), tmp_path / "cut.mkv"
    with av.open(str(whole)) as source, av.open(str(path), "w") as out:
        stream = out.add_stream_from_template(source.streams.video[0])
        for number, packet in enumerate(source.demux(video=0)):
            if number and packet.size:
                packet.stream = stream
                out.mux(packet)
    monkeypatch.setattr(frames, "OPENING_PACKETS", 10)
    duration = probe(path).duration
    together = frames._scan(path, duration)
    monkeypatch.setattr(streams, "cores", lambda: 1)
    one = frames._scan(path, duration)
    assert _seen(together.fine) == _seen(one.fine) and len(one.fine) > 20 and one.fine[0].seconds > 4


@pytest.mark.parametrize("name", ["mpegts", "mpeg", "ogg"])
def test_formats_whose_times_are_wrong_after_a_seek_are_decoded_in_one_go(name):
    """In Ogg the first picture after a seek had the time of the next one."""
    stream = SimpleNamespace(container=SimpleNamespace(format=SimpleNamespace(name=name)))
    assert list(frames._pieces(None, stream, None)) == []


def test_a_file_that_says_it_is_very_long_is_not_searched_for_hours(tmp_path):
    path = _encode(tmp_path / "clip.mp4", *KINDS["h264.mp4"])
    with frames.open_media(path) as container:
        seeks = []
        spy = SimpleNamespace(
            demux=container.demux, seek=lambda *a, **k: seeks.append(a) or container.seek(*a, **k)
        )
        look = frames._Look(1e9, 0.25, (240, 135), 0.0, float("inf"))
        pieces = list(frames._pieces(spy, frames.video_stream(container), look))
        assert 10 <= pieces[-1].begin < 12 and len(seeks) < 70


def test_a_decoder_that_gives_nothing_is_not_waited_for(tmp_path, monkeypatch):
    path = _encode(tmp_path / "clip.mp4", *KINDS["h264.mp4"])
    with frames.open_media(path) as container:
        read, packets = [], frames.packets

        def silent(*args):
            for packet in packets(*args):
                read.append(packet)
                yield SimpleNamespace(decode=lambda: [])

        monkeypatch.setattr(frames, "packets", silent)
        assert list(frames.decode_frames(container, frames.video_stream(container), 7)) == []
        assert len(read) == 7


def test_a_video_with_one_keyframe_is_decoded_in_one_go(tmp_path, monkeypatch, time_enough):
    path = _recording(tmp_path / "one.mp4", 12, (6.4, 7.4))
    monkeypatch.setattr(streams, "in_order", None)
    assert any(6.4 <= t < 7.4 for t in _scenes(path).times)


def test_a_container_that_read_on_goes_back_to_the_same_keyframe(tmp_path, monkeypatch):
    """In a file without an index a container finds a place by the keyframes it has met. One that has read on knows a later
    one than the search for the pieces did, and would begin behind the piece, was it not asked for the keyframe itself."""
    path = _encode(tmp_path / "single.mp4", *KINDS["single.mp4"])
    duration = probe(path).duration
    with frames.open_media(path) as container:
        stream = frames.video_stream(container)
        look = frames._Look(duration, 0.25, (240, 135), 0.0, float("inf"))
        for piece in list(frames._pieces(container, stream, look))[1:]:
            container.seek(piece.seek, stream=stream)
            packet = next(container.demux(stream))
            assert piece.seek == packet.pts and piece.begin - 0.25 < packet.pts * stream.time_base <= piece.begin


def test_time_that_runs_out_keeps_what_every_decoder_has_seen(tmp_path, monkeypatch):
    """The first part ends where the first decoder was. What the others saw behind it counts like the keyframes there."""
    path = _write(tmp_path / "long.mp4", _shots([(1.0, _look(n)) for n in range(40)]), gop=20)
    first_done, up, look = threading.Event(), threading.Event(), frames._look
    monkeypatch.setattr(frames, "time", SimpleNamespace(monotonic=lambda: 100.0 if up.is_set() else 0.0))
    monkeypatch.setattr(frames, "KEYFRAME_SECONDS", float("inf"))

    def ordered(decoded, stream, how, begin=0.0, end=float("inf")):
        """The time is up when the piece from 10 s on is at 12 s. The one from 4 s on has not begun by then."""
        if begin:
            (up if begin == 4 else first_done).wait(30)
        for scene, in_time in look(decoded, stream, how, begin, end):
            yield scene, in_time
            if begin == 10 and scene.seconds >= 12:
                up.set()
        if not begin:
            first_done.set()

    monkeypatch.setattr(frames, "_look", ordered)
    found = frames._scan(path, 40.0)
    assert found.fine_until == 4.0 and [s.seconds for s in found.fine] == pytest.approx(np.arange(0, 4, 0.25), abs=0.06)
    ahead = [s.seconds for s in found.ahead]
    assert ahead == sorted(ahead) and ahead[:9] == pytest.approx(np.arange(10, 12.1, 0.25), abs=0.06)
    assert [s.seconds for s in found.rest] == [4.0, *range(6, 40, 2)]


def test_what_was_seen_further_on_can_be_chosen(monkeypatch):
    """A message at 12 s that only a decoder ahead of the others saw."""
    from test_frames import _fake_thumb

    def scene(t, look):
        return frames._Scene(t, *_fake_thumb(look))

    found = frames._Samples(
        [scene(t / 4, 0) for t in range(20)], 0.25, 5.0, [scene(float(t), 0) for t in range(5, 20)],
        [scene(t / 4, 1 if t == 48 else 0) for t in range(44, 52)],
    )
    monkeypatch.setattr(frames, "_scan", lambda *_: found)
    selection = frames.pick_scenes(Path("unused.mp4"), 20.0, 4)
    assert 12.0 in selection.times and selection.scenes == 2
    found.rest.clear()  # the keyframes took too long: the part behind 5 s gets evenly spaced frames, as before
    assert frames.pick_scenes(Path("unused.mp4"), 20.0, 4).coarse == frames.CoarseRest(5.0, None)


def test_the_search_for_pieces_ends_with_the_time(tmp_path, monkeypatch):
    path = _write(tmp_path / "long.mp4", [_look(1)] * 400, gop=10)
    monkeypatch.setattr(frames, "time", clock := SimpleNamespace(monotonic=lambda: 0.0))
    with frames.open_media(path) as container:
        look = frames._Look(40.0, 0.25, (240, 135), 0.0, 1.0)
        pieces = frames._pieces(container, frames.video_stream(container), look)
        begun = list(itertools.islice(pieces, 3))
        clock.monotonic = lambda: 2.0
        begun += pieces
    assert [(p.begin, p.end) for p in begun] == [(0.0, 5.0), (5.0, 10.0), (10.0, 15.0), (15.0, float("inf"))]


@pytest.mark.parametrize("count", [1, 3, 4, 5, 11])
def test_changed_pixels_are_counted_exactly(count):
    rng = np.random.default_rng(count)
    a = rng.integers(-3000, 3300, (135, 240), dtype=np.int16)
    others = a + rng.integers(-27, 28, (count, 135, 240), dtype=np.int16)
    others[0, :50] = rng.integers(-3000, 3300, (50, 240), dtype=np.int16)
    expected = [np.count_nonzero(np.abs(other.astype(int) - a) > frames.PIXEL_DIFF) / a.size for other in others]
    assert frames._changed(a, others).tolist() == expected and 0.05 < min(expected)
    edge = a + np.array([24, -24, 25, -25], dtype=np.int16)[:, None, None]
    assert frames._changed(a, edge).tolist() == [0, 0, 1, 1]
    assert frames._changed(a, list(edge)).tolist() == [0, 0, 1, 1]
    assert frames._changed(a, a[None][:0]).tolist() == []


def test_a_container_goes_back_only_after_its_part_was_done(tmp_path):
    path = _write(tmp_path / "clip.mp4", [Image.new("RGB", SIZE, "red")] * 5)
    with closing(frames._Opened(path, 1, "NONREF")) as opened:
        with opened.one() as (first, stream):
            assert str(stream.codec_context.skip_frame).endswith("NONREF")
        with opened.one() as (again, _), opened.one() as (second, _):
            assert again is first and second is not first
        with opened.one(new=True) as (new, _):
            assert new not in (first, second)
        with pytest.raises(OSError), opened.one() as (broken, _):
            raise OSError
        with opened.one() as (a, _), opened.one() as (b, _), opened.one() as (c, _):
            assert broken not in (a, b, c)
