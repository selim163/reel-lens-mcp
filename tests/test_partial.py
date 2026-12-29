"""A download whose picture or sound the site refuses still gives what arrived, marked as partial.

The site here is a DASH manifest on 127.0.0.1 with the picture and the sound as separate files, the way
YouTube and many other sites serve them, plus optionally one file with both. Any of them can be made to
answer with an error status. yt-dlp downloads the picture first, then the sound, then merges them.
"""

import dataclasses
import functools
import http.server
import os
import threading
import time
from pathlib import Path

import pytest
from conftest import make_video

from reel_lens import download as dl
from reel_lens import server
from reel_lens.config import Settings
from reel_lens.frames import probe

PICTURE = '<AdaptationSet mimeType="video/mp4"><Representation id="v1" bandwidth="200000" width="180" height="320" codecs="mp4v.20.9"><BaseURL>video.mp4</BaseURL></Representation></AdaptationSet>'  # noqa: E501
SOUND = '<AdaptationSet mimeType="audio/mp4" lang="en"><Representation id="a1" bandwidth="64000" codecs="mp4a.40.2" audioSamplingRate="16000"><BaseURL>audio.m4a</BaseURL></Representation></AdaptationSet>'  # noqa: E501
# Announced smaller than the picture alone, so yt-dlp's first choice is the separate picture and sound.
BOTH = '<AdaptationSet mimeType="video/mp4"><Representation id="m1" bandwidth="100000" width="90" height="160" codecs="mp4v.20.9,mp4a.40.2"><BaseURL>both.mp4</BaseURL></Representation></AdaptationSet>'  # noqa: E501

# The same picture and sound as HLS playlists of one segment each.
HLS = """#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="sound",NAME="en",DEFAULT=YES,URI="audio.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=300000,CODECS="mp4v.20.9,mp4a.40.2",RESOLUTION=180x320,AUDIO="sound"
video.m3u8
"""


def manifest(*sets: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" '
        'profiles="urn:mpeg:dash:profile:isoff-on-demand:2011" type="static" mediaPresentationDuration="PT4S" '
        f'minBufferTime="PT1S"><Period>{"".join(sets)}</Period></MPD>\n'
    )


class Site:
    def __init__(self, root: Path, base: str):
        self.root = root
        self.base = base
        self.refuse: dict[str, int] = {}  # file name -> HTTP status it answers with
        self.asked: list[str] = []

    def url(self, name: str = "clip.mpd") -> str:
        return f"{self.base}/{name}"


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    folder = tmp_path_factory.mktemp("dash-media")
    return {
        "video.mp4": make_video(folder / "video.mp4", with_audio=False),
        "audio.m4a": make_video(folder / "audio.m4a", with_video=False),
        "both.mp4": make_video(folder / "both.mp4"),
    }


@pytest.fixture
def site(media, tmp_path, monkeypatch):
    root = tmp_path / "site"
    root.mkdir()
    for name, path in media.items():
        (root / name).write_bytes(path.read_bytes())
    (root / "clip.mpd").write_text(manifest(PICTURE, SOUND), encoding="utf-8")
    (root / "single.mpd").write_text(manifest(PICTURE, SOUND, BOTH), encoding="utf-8")
    (root / "master.m3u8").write_text(HLS, encoding="utf-8")
    for name, segment in (("video", "video.mp4"), ("audio", "audio.m4a")):
        text = f"#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\n{segment}\n#EXT-X-ENDLIST\n"
        (root / f"{name}.m3u8").write_text(text, encoding="utf-8")
    state: dict[str, Site] = {}

    class Handler(http.server.SimpleHTTPRequestHandler):
        extensions_map = {
            **http.server.SimpleHTTPRequestHandler.extensions_map,
            ".mpd": "application/dash+xml",
            ".m3u8": "application/vnd.apple.mpegurl",
        }

        def log_message(self, *args):
            pass

        def do_GET(self):
            name = self.path.lstrip("/")
            state["site"].asked.append(name)
            status = state["site"].refuse.get(name)
            if status:
                self.send_error(status)
                return
            super().do_GET()

    handler = functools.partial(Handler, directory=str(root))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    state["site"] = Site(root, f"http://127.0.0.1:{httpd.server_address[1]}")
    yield state["site"]
    httpd.shutdown()


@pytest.fixture
def settings(tmp_path):
    return Settings(cache_dir=tmp_path / "cache")


def videos(settings) -> list[str]:
    folder = settings.cache_dir / "videos"
    return sorted(p.name for p in folder.iterdir() if not p.name.endswith(".lock"))


def test_the_whole_video_when_nothing_is_refused(site, settings):
    meta = dl.download(site.url(), settings)
    info = probe(meta.path)
    assert (info.has_video, info.has_audio) == (True, True)
    assert meta.missing is None
    assert meta.missing_because is None


def test_refused_sound_still_gives_the_picture(site, settings):
    """The reported case: the picture arrived, then the site refused the sound with 403."""
    site.refuse["audio.m4a"] = 403
    meta = dl.download(site.url(), settings)

    info = probe(meta.path)
    assert (info.has_video, info.has_audio) == (True, False)
    assert (meta.missing, meta.missing_because) == ("sound", "HTTP_403")
    assert site.asked.count("video.mp4") == 1, "the picture that had arrived is used, not fetched again"
    # Under its own name, so a later call does not take it for the whole video.
    assert videos(settings) == [meta.path.name]
    assert meta.path.name.endswith(".picture.mp4")


def test_a_partial_file_is_cleaned_up_in_a_folder_the_user_chose(site, settings):
    """Its proof lies in a lock file of its own, because it is not named as planned."""
    site.refuse["audio.m4a"] = 403
    meta = dl.download(site.url(), settings)
    recording = settings.cache_dir / "videos" / "my recording.mp4"
    recording.write_bytes(b"mine")
    os.utime(recording, (1, 1))

    dl.cleanup_videos(settings, now=time.time() + 25 * 3600)
    assert not meta.path.exists()
    assert [item.name for item in recording.parent.iterdir()] == [recording.name]


def test_refused_picture_still_gives_the_sound(site, settings):
    site.refuse["video.mp4"] = 403
    meta = dl.download(site.url(), settings)

    info = probe(meta.path)
    assert (info.has_video, info.has_audio) == (False, True)
    assert (meta.missing, meta.missing_because) == ("picture", "HTTP_403")


def test_the_sound_alone_never_stands_in_for_the_whole_video(site, settings):
    """In HLS both streams can end in .mp4, so the sound got the name of the whole video."""
    site.refuse["video.m3u8"] = 403
    first = dl.download(site.url("master.m3u8"), settings)
    assert (first.missing, probe(first.path).has_video) == ("picture", False)
    assert first.path.name.endswith(".sound.mp4")

    site.asked.clear()
    only_sound = dl.download(site.url("master.m3u8"), settings, sound_only=True)
    assert only_sound.path == first.path and "audio.m4a" not in site.asked, "the sound that arrived is used again"

    site.refuse.clear()
    second = dl.download(site.url("master.m3u8"), settings)
    info = probe(second.path)
    assert (second.missing, info.has_video, info.has_audio) == (None, True, True)


def test_a_file_with_both_comes_before_a_partial_result(site, settings):
    site.refuse["audio.m4a"] = 403
    meta = dl.download(site.url("single.mpd"), settings)

    info = probe(meta.path)
    assert (info.has_video, info.has_audio) == (True, True)
    assert meta.missing is None
    assert site.asked.index("video.mp4") < site.asked.index("audio.m4a") < site.asked.index("both.mp4")


def test_the_picture_alone_when_the_file_with_both_fails_too(site, settings):
    site.refuse.update({"audio.m4a": 403, "both.mp4": 403})
    meta = dl.download(site.url("single.mpd"), settings)

    assert (meta.missing, meta.missing_because) == ("sound", "HTTP_403")
    assert probe(meta.path).has_audio is False


def test_a_fallback_file_must_have_what_it_promises(site, settings, media):
    """A "file with both" that has no sound is no complete result: the picture that arrived is kept instead."""
    site.refuse["audio.m4a"] = 403
    (site.root / "both.mp4").write_bytes(media["video.mp4"].read_bytes())
    meta = dl.download(site.url("single.mpd"), settings)

    assert "both.mp4" in site.asked
    assert (meta.missing, meta.missing_because) == ("sound", "HTTP_403")
    assert meta.path.name.endswith(".picture.mp4")
    assert videos(settings) == [meta.path.name]


def test_a_picture_that_does_not_open_is_no_partial_result(site, settings):
    """FFmpeg cannot read it at all, so the check of the parts leaves it to the analysis."""
    site.refuse["audio.m4a"] = 403
    (site.root / "video.mp4").write_bytes(b"no video at all" * 1000)
    with pytest.raises(dl.DownloadError) as err:
        dl.download(site.url(), settings)
    assert err.value.kind == "HTTP_403"
    assert videos(settings) == []


def test_a_server_error_on_a_stream_falls_back_too(site, settings):
    site.refuse["audio.m4a"] = 503
    meta = dl.download(site.url(), settings)
    assert (meta.missing, meta.missing_because) == ("sound", "HTTP_5XX")


def test_nothing_left_gives_the_first_error(site, settings):
    site.refuse.update({"audio.m4a": 403, "video.mp4": 403})
    with pytest.raises(dl.DownloadError) as err:
        dl.download(site.url(), settings)
    assert err.value.kind == "HTTP_403"
    assert "403" in str(err.value)
    assert videos(settings) == []
    assert not list((settings.cache_dir / "videos").glob(f"{dl.WORK_PREFIX}*")), "no work folder left behind"


@pytest.mark.parametrize("portrait", [False, True], ids=["landscape", "portrait"])
def test_the_one_file_with_both_is_chosen_like_every_video(site, settings, portrait):
    """At most 1080 pixels on the short side. Regression: it went by the height alone, so a portrait video whose
    streams were refused came as 360x640 although 720x1280 was there."""
    sets = [PICTURE.replace('width="180" height="320"', 'width="1080" height="1920"' if portrait else 'width="1920" height="1080"')]
    for side, rate in ((360, 100_000), (720, 150_000), (1440, 200_000)):
        long, name = side * 16 // 9, f"both{side}"
        width, height = (side, long) if portrait else (long, side)
        sets.append(
            BOTH.replace('width="90" height="160"', f'width="{width}" height="{height}"')
            .replace('id="m1" bandwidth="100000"', f'id="{name}" bandwidth="{rate}"')
            .replace("both.mp4", f"{name}.mp4")
        )
        (site.root / f"{name}.mp4").write_bytes((site.root / "both.mp4").read_bytes())
    (site.root / "sizes.mpd").write_text(manifest(*sets, SOUND), encoding="utf-8")
    site.refuse = {"video.mp4": 403}
    meta = dl.download(site.url("sizes.mpd"), settings)
    assert [name for name in site.asked if name.startswith("both")] == ["both720.mp4"]
    assert meta.missing is None


def test_a_rate_limit_is_not_answered_with_more_requests(site, settings):
    """HTTP 429 means too many requests: another stream from the same site would only make it worse."""
    site.refuse["audio.m4a"] = 429
    with pytest.raises(dl.DownloadError) as err:
        dl.download(site.url(), settings)
    assert err.value.kind == "HTTP_429"
    assert site.asked.count("video.mp4") == 1
    assert videos(settings) == []


def test_the_next_call_tries_the_whole_video_again(site, settings):
    site.refuse["audio.m4a"] = 403
    partial = dl.download(site.url(), settings)
    assert partial.missing == "sound"
    first = partial.path.stat().st_ino
    again = dl.download(site.url(), settings)
    assert (again.path, again.path.stat().st_ino) == (partial.path, first), "another call may be reading that file"

    site.refuse.clear()
    whole = dl.download(site.url(), settings)
    assert whole.missing is None
    assert probe(whole.path).has_audio is True
    assert whole.path != partial.path


def test_the_size_limit_still_holds_for_the_fallback(site, settings, monkeypatch):
    """A fallback runs within the same budget: a stop ends the call instead of starting another download."""
    site.refuse["audio.m4a"] = 403
    tiny = Settings(cache_dir=settings.cache_dir, max_filesize_mb=1)
    monkeypatch.setattr(dl.Budget, "_check", lambda self: self._stop("size") if self.fetched() else None)
    with pytest.raises(dl.DownloadError) as err:
        dl.download(site.url(), tiny)
    assert err.value.kind == "DOWNLOAD_LIMIT_EXCEEDED"
    assert "audio.m4a" not in site.asked


@pytest.mark.parametrize(
    ("holder", "sign", "kind"),
    [(dl.Budget, "stopped", "DOWNLOAD_LIMIT_EXCEEDED"), (dl.PartCheck, "refused", "UNSUPPORTED_MEDIA")],
    ids=["limit", "unsafe file"],
)
def test_a_stop_that_arrives_as_an_error_of_the_download_ends_the_call(site, settings, monkeypatch, holder, sign, kind):
    """yt-dlp can wrap what a progress hook raises; the stop still counts, not the error it comes as."""
    dl.import_yt_dlp()
    from yt_dlp.utils import DownloadError

    def stop(self, status):
        if status.get("status") == "finished":
            setattr(self, sign, "size")
            raise DownloadError("ERROR: unable to download video data: HTTP Error 403: Forbidden")

    monkeypatch.setattr(holder, "progress", stop)
    with pytest.raises(dl.DownloadError) as err:
        dl.download(site.url("single.mpd"), settings)
    assert err.value.kind == kind
    assert "both.mp4" not in site.asked, "no other stream is tried"


def test_the_report_says_what_is_missing_and_why(site, settings):
    site.refuse["audio.m4a"] = 403
    meta = dl.download(site.url(), settings)
    content = server._analyse(
        meta.path,
        source=meta.source,
        settings=settings,
        frames=2,
        language=None,
        with_transcript=True,
        until=time.monotonic() + 30,
        meta=meta,
    )
    text = content[0]
    assert "Partial result: only the picture could be downloaded (the site refused a stream (HTTP 403))" in text
    assert "Transcript: none, because the sound could not be downloaded" in text
    assert "the file has no audio track" not in text
    assert sum(1 for item in content if not isinstance(item, str)) == 2, "the frames are there"


def test_a_track_in_a_picture_without_the_sound_of_the_video_is_not_transcribed(site, settings, monkeypatch):
    """The transcript would be one of something else."""
    site.refuse["audio.m4a"] = 403
    meta = dl.download(site.url(), settings)
    info = dataclasses.replace(server.probe(meta.path), has_audio=True)
    monkeypatch.setattr(server, "probe", lambda _path: info)
    monkeypatch.setattr(server.background, "begun", lambda *_: pytest.fail("nothing to hear"))
    content = server._analyse(
        meta.path, source=meta.source, settings=settings, frames=2, language=None, with_transcript=True,
        until=time.monotonic() + 30, meta=meta,
    )
    assert "Transcript: none, because the sound could not be downloaded" in content[0]


def test_the_report_of_a_sound_only_result(site, settings, monkeypatch):
    site.refuse["video.mp4"] = 403
    meta = dl.download(site.url(), settings)
    content = server._analyse(
        meta.path,
        source=meta.source,
        settings=settings,
        frames=None,
        language=None,
        with_transcript=False,
        until=time.monotonic() + 30,
        meta=meta,
    )
    assert "Partial result: only the sound could be downloaded" in content[0]
    assert "so there are no frames" in content[0]
    assert len(content) == 1


def test_a_complete_report_has_no_partial_line(site, settings):
    meta = dl.download(site.url(), settings)
    content = server._analyse(
        meta.path,
        source=meta.source,
        settings=settings,
        frames=1,
        language=None,
        with_transcript=False,
        until=time.monotonic() + 30,
        meta=meta,
    )
    assert "Partial result" not in content[0]


def test_fresh_info_forgets_the_earlier_choice():
    info = {
        "id": "x",
        "title": "Clip",
        "formats": [{"format_id": "v1", "url": "https://a.test/v", "vcodec": "avc1", "acodec": "none"}],
        "requested_formats": [{"format_id": "v1", "url": "https://a.test/v", "fragment_base_url": "https://a.test/"}],
        "format_id": "v1+a1",
        "url": "https://a.test/v",
        "fragment_base_url": "https://a.test/",
        "requested_downloads": [{}],
    }
    fresh = dl._fresh(info)
    assert fresh == {"id": "x", "title": "Clip", "formats": info["formats"]}
    assert fresh["formats"] is not info["formats"], "a deep copy: downloaders change the formats"


def test_info_that_cannot_be_copied_gives_no_fallback():
    info = {"id": "x", "formats": [], "fragments": (n for n in range(3))}
    assert dl._fresh(info) is None


def test_every_partial_kind_has_a_reason():
    assert dl.PART_FAILURES == set(dl.PARTIAL_REASONS)
    assert dl.PART_FAILURES <= set(dl.KINDS)


def test_a_failed_merge_is_an_ffmpeg_error_without_a_fallback():
    """yt-dlp names no program when its merge fails; FFmpeg's refusal of an unlisted format looks like this."""
    message = "ERROR: Postprocessing: Error opening input files: Invalid argument"
    assert dl.classify_download_error(message) == "FFMPEG_ERROR"
    assert "FFMPEG_ERROR" not in dl.PART_FAILURES
