"""Streams (HLS) of which the site does not send every piece: the report must say what is missing, and where."""

import http.server
import importlib.util
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import av
import pytest
from test_server import call

from reel_lens import download as dl
from reel_lens import report
from reel_lens.config import Settings
from reel_lens.frames import probe
from reel_lens.gaps import Gap, Pieces, find_gap

PIECES = 10  # of one second each


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    """one.m3u8: picture and sound in the same pieces; two.m3u8: a list of the picture and one of the sound; three.m3u8:
    both; mp4.m3u8: pieces of an MP4 file, whose header comes first and by itself; long.m3u8: like two, but 8 pieces of
    4 seconds."""
    from imageio_ffmpeg import get_ffmpeg_exe

    folder = tmp_path_factory.mktemp("hls")
    picture = ["-f", "lavfi", "-i", f"testsrc=s=160x120:r=10:d={PIECES}"]
    sound = ["-f", "lavfi", "-i", f"sine=f=440:d={PIECES}"]
    x264 = ["-c:v", "libx264", "-g", "10", "-sc_threshold", "0", "-bf", "0"]

    def make(name: str, *options: str, kind: str = "ts", piece: int = 1) -> None:
        cut = ["-f", "hls", "-hls_time", str(piece), "-hls_list_size", "0", "-hls_segment_filename", f"{name}-%d.{kind}"]
        subprocess.run([get_ffmpeg_exe(), "-loglevel", "error", *options, *cut, f"{name}.m3u8"], cwd=folder, check=True)

    make("one", *picture, *sound, *x264, "-c:a", "aac")
    make("picture", *picture, *x264)
    make("sound", *sound, "-c:a", "aac")
    make("mp4", *picture, *sound, *x264, "-c:a", "aac", "-hls_segment_type", "fmp4", kind="m4s")
    slow = ["-f", "lavfi", "-i", "testsrc=s=160x120:r=2:d=32"]
    make("slow", *slow, *x264, "-g", "8", piece=4)
    make("calm", "-f", "lavfi", "-i", "sine=f=440:d=32", "-c:a", "aac", piece=4)
    apart = (
        '#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="a",DEFAULT=YES,URI="sound.m3u8"\n'
        '#EXT-X-STREAM-INF:BANDWIDTH=200000,RESOLUTION=160x120,CODECS="avc1.42c00b,mp4a.40.2",AUDIO="a"\npicture.m3u8\n'
    )
    together = '#EXT-X-STREAM-INF:BANDWIDTH=100000,RESOLUTION=80x60,CODECS="avc1.42c00b,mp4a.40.2"\none.m3u8\n'
    (folder / "two.m3u8").write_text(apart)
    (folder / "long.m3u8").write_text(apart.replace("sound.", "calm.").replace("picture.", "slow."))
    (folder / "three.m3u8").write_text(apart + together)
    assert (folder / f"one-{PIECES - 1}.ts").is_file() and not (folder / f"one-{PIECES}.ts").exists()
    return folder


class Site:
    def __init__(self, folder: Path):
        self.gone: set[str] = set()  # the names it answers with 404
        site = self

        class Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args):
                super().__init__(*args, directory=str(folder))

            def log_message(self, *args):
                pass

            def send_head(self):
                if self.path.strip("/") in site.gone:
                    self.send_error(404)
                    return None
                return super().send_head()

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"


@pytest.fixture
def site(media, monkeypatch):
    monkeypatch.setattr(dl, "RETRY_PAUSE_S", 0.0)
    site = Site(media)
    yield site
    site.server.shutdown()
    site.server.server_close()


@pytest.fixture
def settings(tmp_path):
    return Settings(cache_dir=tmp_path / "cache")


def videos(settings: Settings) -> list[str]:
    return sorted(p.name for p in (settings.cache_dir / "videos").iterdir() if p.suffix != ".lock")


@pytest.mark.parametrize(
    "gone, spans, early, said",
    [
        ([4], [(4, 5)], 0, "The picture and sound are missing from about 0:04 to 0:05."),
        ([3, 4, 5], [(3, 6)], 0, "3 pieces of 10 did not come from the site."),
        ([2, 6], [(2, 3), (6, 7)], 0, "0:02 to 0:03, 0:06 to 0:07."),
        ([9], [(9, None)], 0, "0:09 to the end."),
        ([0], [], 1, "The beginning of the picture and sound is missing, so its times here are about 1 s too early."),
        ([0, 1, 5, 8, 9], [(3, 4), (6, None)], 2, "about 2 s too early. The picture and sound are missing from about 0:03 to 0:04, 0:06"),
    ],
    ids=["one", "in a row", "two places", "the end", "the beginning", "everywhere"],
)
def test_the_report_says_which_part_is_missing(site, settings, monkeypatch, gone, spans, early, said):
    """Regression: yt-dlp goes on without a piece it can't get, and the report said nothing about it."""
    site.gone = {f"one-{number}.ts" for number in gone}
    with monkeypatch.context() as patch:
        patch.setattr(av, "open", None)  # another process reads the file
        meta = dl.download(f"{site.url}/one.m3u8", settings)
    (gap,) = meta.gaps
    assert (gap.what, gap.lost, gap.total) == ("picture and sound", len(gone), PIECES)
    assert gap.early == pytest.approx(early, abs=0.1) and len(gap.spans) == len(spans)
    for (begin, end), (true_begin, true_end) in zip(gap.spans, spans, strict=True):
        assert begin == pytest.approx(true_begin, abs=0.3)
        assert end is true_end is None or end == pytest.approx(true_end, abs=0.3)
    text = report.render(source="a link", media=probe(meta.path), frames=[], meta=meta)
    assert "\nPartial result: " in text and said in text


def test_a_whole_stream_has_no_gaps(site, settings):
    meta = dl.download(f"{site.url}/one.m3u8", settings)
    assert meta.gaps == () and "Partial result" not in report.render(source="x", media=probe(meta.path), frames=[], meta=meta)
    assert videos(settings) == [meta.path.name] and ".gaps-" not in meta.path.name


@pytest.mark.parametrize("gone, what", [("picture-4.ts", "picture"), ("sound-4.ts", "sound")], ids=["picture", "sound"])
def test_picture_and_sound_have_gaps_of_their_own(site, settings, gone, what):
    site.gone = {gone}
    (gap,) = dl.download(f"{site.url}/two.m3u8", settings).gaps
    assert (gap.what, gap.lost) == (what, 1) and gap.total >= PIECES  # the sound can end with a short piece more
    assert gap.spans == (pytest.approx((4, 5), abs=0.3),)
    assert f"The {what} is missing from about 0:04 to 0:05." in report.gap_line(gap)


def test_the_header_of_a_stream_is_not_its_beginning(site, settings):
    site.gone = {"mp4-0.m4s", "mp4-5.m4s"}
    (gap,) = dl.download(f"{site.url}/mp4.m3u8", settings).gaps
    assert gap.lost == 2 and gap.early == pytest.approx(1, abs=0.1) and gap.spans == (pytest.approx((4, 5), abs=0.3),)


def test_the_last_piece_but_one_of_mp4_pieces_is_not_the_end(site, settings):
    """Regression: yt-dlp numbers the header like a piece but does not count it, so number 10 of 10 was taken for the
    end, and a gap before it went without a word."""
    site.gone = {"mp4-3.m4s", "mp4-8.m4s"}
    (gap,) = dl.download(f"{site.url}/mp4.m3u8", settings).gaps
    assert (gap.lost, gap.total) == (2, PIECES)
    assert gap.spans == (pytest.approx((3, 4), abs=0.3), pytest.approx((8, 9), abs=0.3))


@pytest.mark.parametrize("gone, what", [("slow", "picture"), ("calm", "sound")], ids=["picture", "sound"])
def test_after_a_long_gap_picture_and_sound_keep_their_times(site, settings, gone, what):
    """Regression: ffmpeg takes a jump of over 10 s in an MPEG-TS clock for a new clock and closed the gap. All that
    came after it was 12 s too early, the picture no longer with its sound, and the report named the place as empty."""
    site.gone = {f"{gone}-{number}.ts" for number in (2, 3, 4)}
    meta = dl.download(f"{site.url}/long.m3u8", settings)
    (gap,) = meta.gaps
    assert gap.what == what and gap.joined == () and gap.spans == (pytest.approx((8, 20), abs=0.6),)
    ends = {}
    with av.open(str(meta.path)) as media:
        for packet in media.demux():
            if packet.pts is not None:
                ends[packet.stream.type] = float(packet.pts * packet.time_base)
    assert ends == {"video": pytest.approx(32, abs=0.6), "audio": pytest.approx(32, abs=0.6)}


def test_a_short_gap_does_not_take_the_place_of_a_long_one():
    """Picture and sound are merged in one go: 6 s of the picture are missing, then 1 s of the sound."""
    jumps = []
    pieces = Pieces(jumps.append)
    for name, lost in (("v", [4, 5, 6]), ("a", [3])):
        for number in lost:
            pieces.message(f"[download] fragment not found; Skipping fragment {number} ...")
        info = {"duration": 20 if name == "v" else 10}
        pieces.progress({"status": "finished", "filename": name, "fragment_count": 10, "info_dict": info})
    assert jumps == [6.0, 6.0]


def test_a_stream_with_gaps_is_read_with_the_same_limits(settings, tmp_path):
    """The option for the gap comes on top of those that let ffmpeg read media only, and only from this computer."""
    before = dl.build_options(settings, tmp_path, dl.Budget(1, 1.0, 1.0, 1), "certifi")["postprocessor_args"]
    ydl = SimpleNamespace(params={"postprocessor_args": dict(before)})
    dl.keep_holes(ydl, 12)
    after = ydl.params["postprocessor_args"]
    jump = {key: ["-dts_delta_threshold", "26"] if key.endswith("+ffmpeg_i") else [] for key in before}
    assert after == {key: [*limits, *jump[key]] for key, limits in before.items()} and any(jump.values())
    assert {key.partition("+")[2] for key in before} == {"ffmpeg_i", "ffmpeg_o"}


def test_what_replaces_a_stream_does_not_get_its_gaps(site, settings):
    """The picture came with a gap, of the sound no piece came, and one file with both came whole."""
    site.gone = {"picture-4.ts"} | {f"sound-{number}.ts" for number in range(PIECES + 1)}
    meta = dl.download(f"{site.url}/three.m3u8", settings)
    assert meta.missing is None and meta.gaps == () and probe(meta.path).has_audio


def test_a_picture_without_its_sound_keeps_its_gaps(site, settings):
    site.gone = {"picture-4.ts"} | {f"sound-{number}.ts" for number in range(PIECES + 1)}
    meta = dl.download(f"{site.url}/two.m3u8", settings)
    (gap,) = meta.gaps
    assert (meta.missing, gap.what, gap.lost) == ("sound", "picture", 1) and ".picture.gaps-" in meta.path.name


def test_the_times_of_a_gap_are_rounded():
    assert "from about 0:06 to 0:08." in report.gap_line(Gap("picture", 1, 10, ((5.8, 7.9),)))


def test_a_later_call_does_not_take_a_video_with_gaps_for_the_whole_one(site, settings):
    link = f"{site.url}/one.m3u8"
    site.gone = {"one-4.ts"}
    first, again = dl.download(link, settings), dl.download(link, settings)
    assert again.gaps == first.gaps and again.path == first.path, "the same gaps, so the same file"
    site.gone = set()
    whole = dl.download(link, settings)
    assert whole.gaps == () and whole.path != first.path and probe(whole.path).duration == pytest.approx(PIECES, abs=0.2)
    assert videos(settings) == sorted([first.path.name, whole.path.name])
    own, _, unproven = dl.own_files(settings)
    assert {first.path, whole.path} <= set(own) and unproven == [], "the cleanup can delete both"


def test_a_video_with_gaps_never_counts_as_complete(site, settings):
    """scripts/video_corpus.py measures how many videos come whole."""
    spec = importlib.util.spec_from_file_location("corpus", Path(__file__).parents[1] / "scripts" / "video_corpus.py")
    corpus = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(corpus)
    site.gone = {"one-4.ts"}
    meta = dl.download(f"{site.url}/one.m3u8", settings)
    text = report.render(source="a link", media=probe(meta.path), frames=[], meta=meta)
    assert corpus.outcome([text])["outcome"] == "partial"


def test_a_gap_that_cannot_be_placed_is_still_told(site, settings, monkeypatch):
    def broken(*args):
        raise av.error.InvalidDataError(1, "made up")

    monkeypatch.setattr(dl, "find_gap", broken)
    site.gone = {"one-4.ts"}
    (gap,) = dl.download(f"{site.url}/one.m3u8", settings).gaps
    assert gap == Gap("picture and sound", 1, PIECES, ())
    assert report.gap_line(gap).startswith("Partial result: 1 piece of 10 did not come from the site. Say so;")


def pictures_at(path: Path, seconds: list[float]) -> Path:
    """A video with a picture at each of these moments."""
    with av.open(str(path), "w") as out:
        stream = out.add_stream("mpeg4", rate=10)
        stream.width, stream.height, stream.pix_fmt = 64, 48, "yuv420p"
        for second in seconds:
            frame = av.VideoFrame(64, 48, "yuv420p")
            frame.pts = round(second * 10)
            out.mux(stream.encode(frame))
        out.mux(stream.encode())
    return path


def test_a_picture_that_seldom_changes_gives_no_gaps_of_its_own(tmp_path):
    """Pieces 5 and 6 of 10 are gone. The picture stands still for 1.5 s at other places too."""
    seconds = [0, 0.1, 0.2, 1.7, 1.8, 1.9, 2, 3.5, 3.6, 3.7, 3.8, 3.9, 6, 6.1, 6.2, 6.3, 6.4, 6.5, 8, 9, 9.9]
    gap = find_gap(pictures_at(tmp_path / "v.mp4", seconds), "picture", [5, 6], 10, 10.0)
    assert gap.spans == (pytest.approx((4, 6), abs=0.11),)


def test_a_short_piece_is_found_too(tmp_path):
    """Pieces 3 and 7 of 10 are gone, one of 0.8 s and one of 4 s. The others make up for them."""
    seconds = [n / 10 for n in range(300) if not 60 <= n < 68 and not 180 <= n < 220]
    gap = find_gap(pictures_at(tmp_path / "v.mp4", seconds), "picture", [3, 7], 10, 30.0)
    assert gap.spans == (pytest.approx((6, 6.8), abs=0.05), pytest.approx((18, 22), abs=0.05)) and not gap.joined


def test_without_a_hole_in_the_clock_the_later_times_are_too_early(tmp_path):
    """Some sites begin the clock anew with every piece, and yt-dlp's repair joins them without a hole."""
    path = pictures_at(tmp_path / "v.mp4", [n / 10 for n in range(80)])
    gap = find_gap(path, "picture", [1, 5], 10, 10.0)
    assert gap.early == 1.0 and gap.spans == () and gap.joined == (pytest.approx((3, 1)),)
    assert " left out about 1 s at 0:03 without a hole, so later times are up to 2 s too early." in report.gap_line(gap)


def test_a_gap_is_told_from_one_the_file_went_on_without(tmp_path):
    """Of pieces 3, 5 and 8 the first and the last left no hole: the clock starts anew there."""
    path = pictures_at(tmp_path / "v.mp4", [n / 10 for n in range(80) if not 30 <= n < 40])
    gap = find_gap(path, "picture", [3, 5, 8], 10, 10.0)
    assert gap.spans == (pytest.approx((3, 4), abs=0.05),) and gap.joined == (pytest.approx((2, 1)), pytest.approx((6, 1)))


def test_a_piece_belongs_to_the_file_that_is_finished_next():
    pieces = Pieces()
    skip = "[download] fragment not found; Skipping fragment {} ..."
    pieces.message(skip.format(1))
    pieces.progress({"status": "downloading", "filename": "v", "fragment_count": 7})
    pieces.message(skip.format(3))
    pieces.message("[download] Got error: HTTP Error 404: Not Found")
    pieces.progress({"status": "finished", "filename": "v"})
    pieces.progress({"status": "finished", "filename": "a"})
    pieces.message(skip.format(2))
    pieces.restart()  # that file failed, and another one comes in its place
    pieces.progress({"status": "finished", "filename": "b", "fragment_count": 9})
    assert pieces.lost == {"v": ([1, 3], 7)}


@pytest.mark.parametrize("protocol, listed", [("m3u8_native", 9), ("http_dash_segments", 10)])
def test_the_header_is_not_counted_as_a_piece(protocol, listed):
    """A stream of a header and nine MP4 pieces: the first piece has number 2, for HLS and for DASH."""
    jumps = []
    pieces, info = Pieces(jumps.append), {"protocol": protocol, "duration": 18}
    for number in (2, 5, 6, 7):
        pieces.message(f"[download] fragment not found; Skipping fragment {number} ...")
    pieces.progress({"status": "downloading", "filename": "v", "fragment_count": listed, "fragment_index": 6})
    pieces.progress({"status": "finished", "filename": "v", "info_dict": info})
    assert pieces.lost == {"v": ([1, 4, 5, 6], 9)} and jumps == [6.0]


def test_a_dash_stream_without_a_header_begins_with_a_piece():
    """Some sites cut a video into files that play by themselves, and yt-dlp fetches them like DASH."""
    pieces, files = Pieces(), [{"url": f"http://127.0.0.1/{number}.flv", "duration": 2.0} for number in range(9)]
    pieces.message("[download] fragment not found; Skipping fragment 2 ...")
    info = {"protocol": "http_dash_segments", "duration": 18, "fragments": files}
    pieces.progress({"status": "finished", "filename": "v", "fragment_count": 9, "info_dict": info})
    assert pieces.lost == {"v": ([2], 9)}
    pieces.message("[download] fragment not found; Skipping fragment 2 ...")
    info["fragments"] = [{"url": "http://127.0.0.1/init.mp4"}, *files]
    pieces.progress({"status": "finished", "filename": "v", "fragment_count": 10, "info_dict": info})
    assert pieces.lost == {"v": ([1], 9)}


@pytest.mark.parametrize("words", ["; Skipping fragment 3 ...", "Skipping fragment " + "9" * 5000 + " ..."])
def test_a_site_cannot_make_up_a_missing_piece(words):
    """yt-dlp's message can hold them."""
    pieces = Pieces()
    pieces.message(f"[download] Got error: HTTP Error 503: {words}. Retrying fragment 2 (1/3)...")
    pieces.progress({"status": "finished", "filename": "v", "fragment_count": 9})
    assert pieces.lost == {}


def test_a_long_list_of_gaps_is_cut():
    gap = Gap("sound", 20, 100, tuple((float(n), n + 1.0) for n in range(0, 40, 2)))
    assert report.gap_line(gap).count(" to 0:") == report.GAPS_LISTED and "at 12 more places" in report.gap_line(gap)
    line = report.gap_line(Gap("sound", 20, 100, (), joined=tuple((float(n), 1.0) for n in range(0, 40, 2))))
    assert line.count(" 1 s at 0:") == report.GAPS_LISTED
    assert "at 12 more places without a hole, so later times are up to 20 s too early" in line


@pytest.mark.parametrize("scenes", [True, False])
def test_a_link_to_a_moment_in_a_gap(site, monkeypatch, tmp_path, scenes):
    """The gap, the moment the link points to and the age of the picture shown for it, all in one answer."""
    monkeypatch.setenv("REEL_LENS_CACHE", str(tmp_path / "cache"))
    site.gone = {"one-3.ts", "one-4.ts"}
    link = f"{site.url}/one.m3u8#t=4.5"
    texts = [c.text for c in call("watch_video", {"url": link, "transcribe": False, "scenes": scenes}).content if c.type == "text"]
    assert "missing from about 0:03 to 0:05." in texts[0] and "The link points to 0:04" in texts[0]
    assert [text.partition(" at ")[2] for text in texts if "picture from" in text][1:] == ["0:04, picture from 0:02 (2.93 s)"]
