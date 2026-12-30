"""Files that hold less than the length they state: an interrupted copy, download or recording."""

import itertools
import subprocess
from pathlib import Path

import av
import imageio_ffmpeg
import pytest
from conftest import quick, sound_of

from reel_lens import cut_short, server
from reel_lens import transcribe as tr
from reel_lens.download import VideoMeta
from reel_lens.frames import TooSlow, probe

SECONDS = 40
KINDS = {
    ".mp4": ["-c", "copy", "-movflags", "+faststart"],
    ".mkv": ["-c", "copy"],
    ".flv": ["-c", "copy"],
    ".flac": ["-vn"],
}


def _ffmpeg(*args):
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", *map(str, args)], check=True, timeout=60)


@pytest.fixture(scope="module")
def whole(tmp_path_factory) -> dict[str, Path]:
    """One recording of 40 s with a keyframe every half second, in each kind of file."""
    folder = tmp_path_factory.mktemp("whole")
    source = folder / "source.mp4"
    picture = ["-f", "lavfi", "-i", f"testsrc2=s=320x240:r=10:d={SECONDS}"]
    sound = ["-f", "lavfi", "-i", f"anoisesrc=a=0.1:r=44100:d={SECONDS}"]
    _ffmpeg(*picture, *sound, "-c:v", "libx264", "-preset", "ultrafast", "-g", 5, "-c:a", "aac", source)
    files = {}
    for ending, options in KINDS.items():
        files[ending] = folder / f"video{ending}"
        _ffmpeg("-i", source, *options, files[ending])
    return files


def _cut(path: Path, folder: Path, share: float) -> Path:
    data = path.read_bytes()
    short = folder / f"short{path.suffix}"
    short.write_bytes(data[: int(len(data) * share)])
    return short


@pytest.mark.parametrize("ending", KINDS)
def test_whole_files_are_not_called_incomplete(whole, ending):
    assert cut_short.data_ends(whole[ending], probe(whole[ending]).duration) is None


def test_two_seconds_less_than_stated_are_no_cut_file(whole):
    """Some programs round the length up, and tracks seldom end together."""
    assert cut_short.data_ends(whole[".mp4"], SECONDS + 2) is None


@pytest.mark.parametrize("share", [0.85, 0.5, 0.2])
@pytest.mark.parametrize("ending", KINDS)
def test_the_end_of_a_cut_file_is_found(whole, tmp_path, ending, share, time_if_held_up):
    short = _cut(whole[ending], tmp_path, share)
    assert probe(short).duration == pytest.approx(SECONDS, abs=0.2)
    assert cut_short.data_ends(short, SECONDS) == pytest.approx(SECONDS * share, abs=1.5)


@pytest.mark.parametrize("pictures", [1, 2])
def test_pictures_that_stay_are_not_a_cut_file(tmp_path, pictures):
    """The last packet begins long before the end and lasts until then."""
    still = tmp_path / "still.mp4"
    with av.open(str(still), "w") as container:
        stream = container.add_stream("libx264", rate=25)
        stream.width, stream.height, stream.pix_fmt = 64, 64, "yuv420p"
        packets = [p for _ in range(pictures) for p in stream.encode(av.VideoFrame(64, 64, "yuv420p"))]
        for number, packet in enumerate([*packets, *stream.encode(None)]):
            packet.duration = round(60 / pictures / packet.time_base)
            packet.pts = packet.dts = number * packet.duration
            container.mux(packet)
    assert probe(still).duration == pytest.approx(60, abs=0.1)
    assert cut_short.data_ends(still, probe(still).duration) is None


def test_sound_or_picture_alone_may_end_early(tmp_path):
    uneven = tmp_path / "uneven.mp4"
    _ffmpeg(
        "-f", "lavfi", "-i", "testsrc2=s=160x120:r=10:d=10", "-f", "lavfi", "-i", "sine=d=40", uneven
    )
    assert cut_short.data_ends(uneven, probe(uneven).duration) is None


def test_the_search_is_short_and_gives_no_verdict_when_it_takes_too_long(whole, tmp_path, monkeypatch):
    """Three hours of video must not be read from the beginning, and half a search would name the wrong end."""
    assert cut_short.SEARCH_SECONDS == 2.0, "no other test sees a larger number"
    short = _cut(whole[".mp4"], tmp_path, 0.35)
    with av.open(str(short)) as container:
        there = sum(1 for _ in container.demux())
    looks = itertools.count()
    monkeypatch.setattr(cut_short.time, "monotonic", lambda: next(looks))
    monkeypatch.setattr(cut_short, "SEARCH_SECONDS", 1_000_000)
    assert cut_short.data_ends(short, SECONDS) == pytest.approx(SECONDS * 0.35, abs=1.5)
    needed = next(looks) - 1  # it looks at the clock once for each packet
    assert needed < there / 2

    for limit, found in ((needed + 1, True), (needed - 5, False)):  # it gets all of its time, and no more
        looks = itertools.count()
        monkeypatch.setattr(cut_short, "SEARCH_SECONDS", limit)
        assert (cut_short.data_ends(short, SECONDS) is not None) == found, limit


def test_an_ordinary_search_needs_far_less_than_its_limit(whole, tmp_path, monkeypatch, machine):
    """It has 2 seconds. The other tests pass as long as it is over by then."""
    monkeypatch.setattr(cut_short, "SEARCH_SECONDS", 60.0)
    short = _cut(whole[".mp4"], tmp_path, 0.35)
    assert quick(machine, lambda: cut_short.data_ends(short, SECONDS), 1) == pytest.approx(SECONDS * 0.35, abs=1.5)


def test_a_file_whose_end_nobody_could_look_for_counts_as_whole(monkeypatch, capsys):
    def stopped(path, duration):
        raise TooSlow("Reading the file took longer than 60 seconds.")

    monkeypatch.setattr(cut_short.reader, "data_ends", stopped)
    assert cut_short.shortened(Path("a.mp4"), 40, None) == (40, None)
    assert "took longer than 60 seconds" in capsys.readouterr().err


def test_a_short_clip_can_be_cut_too(tmp_path, time_if_held_up):
    clip = tmp_path / "clip.flac"
    _ffmpeg("-f", "lavfi", "-i", "anoisesrc=a=0.1:d=5", clip)
    assert cut_short.data_ends(clip, 5) is None
    assert cut_short.data_ends(_cut(clip, tmp_path, 0.2), 5) == pytest.approx(1, abs=0.3)


def test_report_says_that_the_file_is_not_the_whole_video(whole, tmp_path):
    """Regression: half a file gave its frames and text as if it were all of the video."""
    text = server.watch_file(str(_cut(whole[".mp4"], tmp_path, 0.5)), transcribe=False)[0]
    assert "Note: this file is NOT the whole video: it ends at 0:" in text
    assert " of 0:40 (probably a copy or recording broke off). Tell the user" in text
    assert "Duration: 0:40" not in text
    assert "NOT the whole video" not in server.watch_file(str(whole[".mp4"]), transcribe=False)[0]


def test_frames_are_spread_over_what_is_there(whole, tmp_path):
    result = server.watch_file(str(_cut(whole[".mp4"], tmp_path, 0.5)), frames=6, transcribe=False, scenes=False)
    assert len([part for part in result if isinstance(part, server.Image)]) == 6


@pytest.mark.parametrize(("site", "said"), [(600.0, True), (41.0, False), (None, False)])
def test_a_download_shorter_than_the_site_says_is_named(whole, monkeypatch, site, said):
    meta = VideoMeta(path=whole[".mp4"], source="https://example.com/v", duration=site)
    monkeypatch.setattr(server, "download", lambda *_: meta)
    text = server.watch_video("https://example.com/v", transcribe=False)[0]
    assert ("it ends at 0:40 of 10:00 (probably the site offers only a part" in text) == said
    assert ("NOT the whole video" in text) == said


@pytest.mark.parametrize("count", [20, 400], ids=["half a second", "nine seconds"])
def test_a_read_error_keeps_the_sound_before_it(whole, monkeypatch, count):
    """Regression: one place the disk could not read cost the whole transcript."""
    original = tr.packets

    def breaks_off(container, stream):
        for number, packet in enumerate(original(container, stream)):
            if number == count:
                raise av.error.OSError(5, "Input/output error")
            yield packet

    monkeypatch.setattr(tr, "packets", breaks_off)
    assert len(sound_of(whole[".mp4"])) / tr.SAMPLE_RATE == pytest.approx(count * 1024 / 44100, abs=0.1)

    def breaks_at_once(container, stream):
        raise av.error.OSError(5, "Input/output error")
        yield

    monkeypatch.setattr(tr, "packets", breaks_at_once)
    with pytest.raises(av.FFmpegError):
        sound_of(whole[".mp4"])
