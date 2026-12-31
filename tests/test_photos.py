"""Photo posts from TikTok and Instagram: which photos are shown, from where they may come, and what the report says.

Neither site can be reached from the tests. Their answers are rebuilt here in the form yt-dlp's extractors read (and, for
the photos, gallery-dl), and go through yt-dlp's own code from the page on.
"""

import base64
import http.server
import io
import json
import threading
import time
import types
import wave

import pytest
import yt_dlp
from conftest import explained, time_files
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image as PILImage
from test_details import fenced
from test_download import media_site  # noqa: F401
from test_extras import jpeg_in_passes
from test_server import call, images, texts
from yt_dlp.extractor import instagram, tiktok

from reel_lens import details as dt
from reel_lens import download as dl
from reel_lens import loader
from reel_lens import photos as ph
from reel_lens import server as srv
from reel_lens.apps import ANSWER_TOKENS, picture_tokens, text_tokens
from reel_lens.config import Settings
from reel_lens.frames import Frame
from reel_lens.photos import Loaded, Photo, Photos, as_video_link, load, public_address
from reel_lens.transcribe import Segment, Transcript

VIDEO = "https://www.tiktok.com/@me/video/7253412088251534594"
PHOTO = "https://www.tiktok.com/@me/photo/7253412088251534594"
SHORT = "https://vm.tiktok.com/ZMabc/"
PROFILE = "https://www.tiktok.com/@me"
POST = "https://www.instagram.com/p/CtdGMRVJfAv/"


def jpeg(width: int = 540, height: int = 960, color: str = "teal", kind: str = "JPEG") -> bytes:
    out = io.BytesIO()
    PILImage.new("RGB", (width, height), color).save(out, kind)
    return out.getvalue()


class Posts:
    """The posts of the two sites: what the test sets here is what their pages say."""

    def __init__(self, site):
        self.site = site
        self.sound = "sound.wav"
        self.photos = 3
        self.items: list[dict] = []  # Instagram's; empty: one photo alone
        self.asked: list[str] = []
        with wave.open(str(site.root / "sound.wav"), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(16000)
            out.writeframes(bytes(2 * 16000 * 2))

    def link(self, name: str) -> str:
        return f"{self.site.url}/{name}"

    def put(self, number: int, data: bytes | None = None) -> str:
        (self.site.root / f"{number}.jpg").write_bytes(data or jpeg())
        return self.link(f"{number}.jpg")

    def tiktok(self) -> dict:
        shown = [{"imageURL": {"urlList": [self.put(n)]}, "imageWidth": 540, "imageHeight": 960} for n in range(1, self.photos + 1)]
        return {
            "id": "7253412088251534594",
            "desc": "Three days in Kyoto",
            "createTime": "1688816612",
            "author": {"uniqueId": "me", "nickname": "Me"},
            "poi": {"name": "Kyoto"},
            "video": {"duration": 0, "cover": self.link("cover.jpg")},
            "music": {"title": "Night", "authorName": "Someone", "duration": 2, "playUrl": self.sound and self.link(self.sound)},
            "imagePost": {"images": shown},
        }

    def tiktok_page(self, url: str) -> str:
        self.asked.append(url)
        detail = {"statusCode": 0, "itemInfo": {"itemStruct": self.tiktok()}}
        data = json.dumps({"__DEFAULT_SCOPE__": {"webapp.video-detail": detail}})
        return f'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">{data}</script>'

    def photo(self, number: int) -> dict:
        sizes = [{"url": self.put(number), "width": 1080, "height": 1350}, {"url": self.link("small.jpg"), "width": 320, "height": 400}]
        return {"pk": str(number), "media_type": 1, "image_versions2": {"candidates": sizes}}

    def video(self, name: str) -> dict:
        cover = {"candidates": [{"url": self.link("cover.jpg"), "width": 540, "height": 960}]}
        streams = [{"type": 101, "url": self.link(name), "width": 540, "height": 960}] if name else None
        return {"pk": "99", "media_type": 2, "image_versions2": cover, "video_versions": streams}

    def instagram(self) -> dict:
        post = {"pk": "3126", "taken_at": 1688816612, "user": {"username": "me"}, "caption": {"text": "The recipe"}}
        post["music_metadata"] = {"music_info": {"music_asset_info": {"title": "Late Night", "display_artist": "Someone"}}}
        return post | ({"carousel_media": self.items} if self.items else self.photo(1))


@pytest.fixture
def posts(media_site, cache_env, monkeypatch):  # noqa: F811
    posts = Posts(media_site)

    def page(self, url, *args, **kwargs):
        return posts.tiktok_page(url), types.SimpleNamespace(url=url, extensions={})

    def answer(self, url, *args, **kwargs):
        media = {"if_not_gated_logged_out": posts.instagram()}
        return {"data": {"xig_polaris_media": media}} if "graphql" in url else {"status": "ok"}

    monkeypatch.setattr(tiktok.TikTokBaseIE, "_download_webpage_handle", page)
    leads_to = types.SimpleNamespace(url=PHOTO + "?_r=1&_t=abc")
    monkeypatch.setattr(tiktok.TikTokVMIE, "_request_webpage", lambda *args, **kwargs: leads_to)
    monkeypatch.setattr(instagram.InstagramIE, "_real_initialize", lambda self: None)
    monkeypatch.setattr(instagram.InstagramIE, "_can_impersonate", True)
    monkeypatch.setattr(instagram.InstagramIE, "_download_json", answer)
    # The test's photos come from this computer, which public_address refuses.
    monkeypatch.setitem(loader.RULES, "public_address", lambda url: url.startswith(media_site.url))
    return posts


def watch(url: str, **arguments) -> tuple[str, list[str], list]:
    """The report, the labels of the pictures and the pictures."""
    result = call("watch_video", {"url": url, "transcribe": False, **arguments})
    report, *labels = texts(result)
    return report, labels, [PILImage.open(io.BytesIO(base64.b64decode(picture.data))) for picture in images(result)]


# --- TikTok ---


@pytest.mark.parametrize("url", [VIDEO, PHOTO, SHORT, PHOTO.replace("www.", "m.") + "?is_from_webapp=1"])
def test_the_photos_of_a_tiktok(posts, url):
    """A link to a photo post ended with "Unsupported URL", and with /video/ in it the sound came alone."""
    report, labels, shown = watch(url)
    assert labels == ["Photo 1 of 3", "Photo 2 of 3", "Photo 3 of 3"]
    assert [picture.size for picture in shown] == [(540, 960)] * 3
    assert posts.asked == [VIDEO], "the page is asked for once"
    assert posts.site.requests == ["/sound.wav", "/1.jpg", "/2.jpg", "/3.jpg"]
    assert "Post: 3 photos with a sound of 0:02." in report and "Photos 1 to 3 of 3 follow." in report
    assert "Three days in Kyoto" in fenced(report) and "Place: Kyoto" in fenced(report)
    assert "Music: Night – Someone" in fenced(report)
    assert "Local file: " in report and "Upload date: 2023-07-08" in report and "Uploader: me" in report
    assert srv.PHOTO_NOTICE in report
    assert "frame" not in report.replace("frames_at", "") and "Duration" not in report


def test_a_tiktok_without_sound(posts):
    """It ended with "No video formats found" and the advice to update yt-dlp."""
    posts.sound = ""
    report, labels, shown = watch(PHOTO, transcribe=True)
    assert len(shown) == 3 and "Post: 3 photos." in report
    assert "Transcript: none, because the post has no sound that yt-dlp finds" in report
    assert "Partial result" not in report and "Local file" not in report
    assert "Site: TikTok" in report and "Upload date: 2023-07-08" in report and "Place: Kyoto" in fenced(report)
    assert posts.asked == [VIDEO], "the page is asked for once"


def test_a_post_that_plays_a_part_of_a_song_is_whole(posts, monkeypatch):
    described = posts.tiktok()
    described["music"]["duration"] = 60
    monkeypatch.setattr(posts, "tiktok", lambda: described)
    report, _, shown = watch(PHOTO)
    assert len(shown) == 3 and "Post: 3 photos with a sound of 0:02." in report and "NOT the whole" not in report


def test_a_sound_that_fails_does_not_cost_the_photos(posts):
    posts.sound = "gone.wav"
    report, _, shown = watch(PHOTO, transcribe=True)
    assert len(shown) == 3
    assert "Partial result: the post's sound could not be downloaded (the site no longer had a stream)." in report
    assert "Transcript: none, because the sound could not be downloaded" in report


def test_the_words_of_the_sound_come_with_the_photos(posts, monkeypatch):
    heard = Transcript("de", 0.9, "small", [Segment(0, 2, "Drei Tage in Kyoto", unsure=True)])
    monkeypatch.setattr(srv, "transcribe", lambda *args, **kwargs: heard)
    report, _, shown = watch(PHOTO, transcribe=True)
    assert len(shown) == 3 and "Drei Tage in Kyoto" in fenced(report)
    assert "Rely on the photos and the caption instead." in report


@pytest.mark.parametrize("stream", ["a.mp4", "gone.mp4"])
def test_a_photo_post_whose_page_names_a_video(posts, media_site, clip, monkeypatch, stream):  # noqa: F811
    """The photos are the post. Frames of a slideshow the site made of them would show the same again."""
    media_site.put("a.mp4", clip)
    page = Posts.tiktok
    video = {"duration": 3, "width": 540, "height": 960, "playAddr": media_site.url + "/" + stream}
    monkeypatch.setattr(Posts, "tiktok", lambda self: page(self) | {"video": video})
    report, labels, _ = watch(PHOTO)
    assert labels == ["Photo 1 of 3", "Photo 2 of 3", "Photo 3 of 3"]
    with_sound = "Post: 3 photos with a sound of 0:0" in report
    assert with_sound != ("Partial result: the post's sound could not be downloaded" in report)
    assert with_sound or stream == "gone.mp4", "an older yt-dlp names the music only where there is no video"


def test_a_transcript_that_takes_longer_is_named_after_the_photos(posts, monkeypatch):
    monkeypatch.setattr(srv.background, "follow", lambda *args: srv.background.Unfinished())
    result = call("watch_video", {"url": PHOTO})
    assert len(images(result)) == 3 and texts(result)[-1] == srv.REST_REMINDER


def test_a_long_transcript_leaves_room_for_the_photos(posts, monkeypatch):
    posts.photos = 12
    heard = Transcript("en", 0.9, "small", [Segment(n, n + 1, f"This is sentence number {n} of a long talk.") for n in range(3000)])
    monkeypatch.setattr(srv, "transcribe", lambda *args, **kwargs: heard)
    report, _, shown = watch(PHOTO, transcribe=True)
    pictures = [Frame(0.0, b"", *picture.size) for picture in shown]
    assert len(shown) == 12 and text_tokens(report) + picture_tokens(pictures) <= ANSWER_TOKENS


def test_many_photos_come_in_parts(posts):
    posts.photos = 14
    report, labels, shown = watch(PHOTO)
    assert len(shown) == ph.PHOTOS == 12 and labels[-1] == "Photo 12 of 14"
    assert "Photos 1 to 12 of 14 follow. For the photos from 13 on, call watch_video with the same link and number=13." in report
    posts.site.requests.clear()
    report, labels, shown = watch(PHOTO, number=13, transcribe=True)
    assert labels == ["Photo 13 of 14", "Photo 14 of 14"] and "Photos 13 to 14 of 14 follow." in report
    assert "from 15 on" not in report
    assert "Transcript: left out here; if the post has a sound, it comes with number=1" in report
    assert posts.site.requests == ["/13.jpg", "/14.jpg"], "the sound is not fetched for them"
    assert len(watch(PHOTO, frames=14)[2]) == 14
    with pytest.raises(ToolError, match="There is no number 15: the post has 14 photos"):
        watch(PHOTO, number=15)


@pytest.mark.parametrize("how", ["leads on and on", "a line without end"])
def test_a_photo_that_never_comes_does_not_hold_the_call(posts, monkeypatch, machine, how):
    """Regression: every redirect may take its time and yt-dlp follows 20 or more, so a slow server held the call for
    minutes, and one that sent the lines before its answer byte by byte for as long as it liked."""
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(302)
            self.flush_headers()
            try:
                if how == "leads on and on":
                    done.wait(2)
                    self.wfile.write(b"Location: /2.jpg\r\nContent-Length: 0\r\n\r\n")
                while how == "a line without end" and not done.wait(0.02):
                    self.wfile.write(b".")
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass  # the reader gave up

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    slow, original = f"http://127.0.0.1:{server.server_address[1]}/2.jpg", Posts.put
    monkeypatch.setattr(Posts, "put", lambda self, number: slow if number == 2 else original(self, number))
    monkeypatch.setitem(loader.RULES, "public_address", lambda url: True)
    monkeypatch.setattr(dl, "EXTRAS_DEADLINE_S", 3)
    time_files(machine, monkeypatch)  # the site has the photos on the disk
    threading.Timer(20, done.set).start()
    try:
        report, labels, _ = watch(PHOTO)
        assert not done.is_set()
        if not labels and explained(machine, "the first photo did not come within the 3 s either", 2):
            return
        assert labels == ["Photo 1 of 3"], "what came before stays"
        assert "For the photos from 2 on, call watch_video with the same link and number=2." in report
    finally:
        done.set()
        server.shutdown()


def test_one_photo_comes_larger(posts, monkeypatch):
    """For small text: the answer's note on smaller pictures points here."""
    original = Posts.put
    monkeypatch.setattr(Posts, "put", lambda self, number: original(self, number, jpeg(1080, 1920)))
    calls = ({}, {"frames": 1, "number": 2}, {"number": 3})
    assert [watch(PHOTO, **arguments)[2][0].size for arguments in calls] == [(576, 1024), (864, 1536), (864, 1536)]
    report, labels, _ = watch(PHOTO, frames=1, number=2)
    assert labels == ["Photo 2 of 3"] and "Photo 2 of 3 follows. For the photos from 3 on" in report


def test_pictures_made_smaller_say_how_to_see_small_text(posts, monkeypatch):
    monkeypatch.setattr(srv, "answer_bytes", lambda app: 9_000)
    report, _, shown = watch(PHOTO)
    assert len(shown) == 3 and "call watch_video with frames=1 and the number of that photo." in report


def test_words_only_leaves_the_photos_where_they_are(posts, monkeypatch):
    monkeypatch.setattr(srv, "transcribe", lambda *args, **kwargs: Transcript("de", 0.9, "small", []))
    report, _, shown = watch(PHOTO, frames=0, transcribe=True)
    assert not shown and "Post: 3 photos" in report and "No photos: skipped on request." in report
    assert posts.site.requests == ["/sound.wav"]


def test_a_photo_post_in_a_profile(posts, monkeypatch):
    """There `number` counts the posts of the profile, so it can't ask for the later photos."""
    entries = [tiktok.TikTokUserIE.url_result(VIDEO), tiktok.TikTokUserIE.url_result(PHOTO)]
    monkeypatch.setattr(tiktok.TikTokUserIE, "_real_extract", lambda self, url: self.playlist_result(entries, "me"))
    posts.photos = 14
    for number in (1, 2):
        report, labels, _ = watch(PROFILE, number=number)
        assert labels[0] == "Photo 1 of 14" and f"This is video {number} of 2 behind this link." in report
        assert "For the photos from 13 on, call watch_video with the link of the post itself and number=13." in report
        assert "The post also has" not in report


# --- Instagram ---


def test_a_single_photo_on_instagram(posts):
    """It ended with "There is no video in this post"."""
    report, labels, shown = watch(POST, transcribe=True)
    assert labels == ["Photo 1 of 1"] and len(shown) == 1
    assert "Post: 1 photo." in report and "The photo follows." in report
    assert "The recipe" in fenced(report) and "Music: Late Night – Someone" in fenced(report)
    assert "Uploader: me" in report and "Site: Instagram" in report and "Upload date: 2023-07-08" in report
    assert "Title" not in report, "yt-dlp calls it a video"
    assert posts.site.requests == ["/1.jpg"], "the largest size, once"


def test_a_row_of_photos_on_instagram(posts):
    posts.items = [posts.photo(n) for n in (1, 2, 3, 4)]
    report, labels, shown = watch(POST)
    assert len(shown) == 4 and "Post: 4 photos." in report and "The recipe" in fenced(report)
    report, labels, _ = watch(POST, number=3)
    assert labels == ["Photo 3 of 4", "Photo 4 of 4"]


def test_photos_and_videos_in_one_post(posts, media_site, clip):  # noqa: F811
    """The videos have the first numbers, as before, and the photos the next ones."""
    media_site.put("a.mp4", clip)
    posts.items = [posts.photo(1), posts.video("a.mp4"), posts.photo(2), posts.video("a.mp4"), posts.video("")]
    report, labels, _ = watch(POST, frames=1)
    assert labels[0].startswith("Frame 1 at") and "This is video 1 of 2 behind this link." in report
    assert "The post also has 2 photos. To see them, call watch_video with the same link and number=3." in report
    assert "In the post there is 1 item without a video" in report, "a video without its stream is no photo"
    posts.site.requests.clear()
    report, labels, _ = watch(POST, number=3)
    assert labels == ["Photo 1 of 2", "Photo 2 of 2"] and posts.site.requests == ["/1.jpg", "/2.jpg"]
    assert "Post: 2 photos. It also has 2 videos: call watch_video with the same link and number=1 to 2." in report
    report, labels, _ = watch(POST, number=4, transcribe=True)
    assert labels == ["Photo 2 of 2"] and "it comes with number=3" in report
    with pytest.raises(ToolError, match="There is no number 5: the post has 2 videos and 2 photos"):
        watch(POST, number=5)


def test_one_video_and_photos_in_parts(posts, media_site, clip):  # noqa: F811
    media_site.put("a.mp4", clip)
    posts.items = [posts.video("a.mp4"), posts.photo(1), posts.photo(2)]
    report, labels, _ = watch(POST, number=2, frames=1)
    assert labels == ["Photo 1 of 2"] and "It also has 1 video: call watch_video with the same link and number=1.\n" in report
    assert "For the photos from 2 on, call watch_video with the same link and number=3." in report


def test_a_post_with_a_failed_video_keeps_its_error(posts):
    """Photos stand in for a missing sound, never for a video that was asked for."""
    posts.items = [posts.photo(1), posts.video("gone.mp4")]
    with pytest.raises(ToolError, match="404"):
        watch(POST)
    assert "/1.jpg" not in posts.site.requests


# --- what yt-dlp gives ---


@pytest.mark.parametrize("url", [VIDEO, POST])
def test_a_changed_yt_dlp_costs_only_the_photos(posts, monkeypatch, capsys, url):
    monkeypatch.setattr(dt, "_photo", lambda *links: 1 / 0)
    if url == VIDEO:
        report, _, shown = watch(url)
        assert not shown and "Duration: 0:02" in report and "Place: Kyoto" in report
    else:
        with pytest.raises(ToolError, match="There is no video in this post"):
            watch(url)
    assert "no photos from this post" in capsys.readouterr().err


@pytest.mark.parametrize("number", [1, 2])
def test_a_yt_dlp_that_gives_a_post_piece_by_piece(posts, clip, monkeypatch, capsys, number):
    """What yields the videos one by one can be read once only. Reading it for the place and the photos left yt-dlp an
    empty post, and the photos came in place of the video that was asked for."""
    (posts.site.root / "clip.mp4").write_bytes(clip.read_bytes())
    posts.items = [posts.video("clip.mp4"), posts.photo(1), posts.video("clip.mp4")]
    original = instagram.InstagramIE._extract_product

    def piece_by_piece(self, *args, **kwargs):
        info = original(self, *args, **kwargs)
        return {**info, "entries": (entry for entry in info["entries"] if entry.get("formats"))}

    monkeypatch.setattr(instagram.InstagramIE, "_extract_product", piece_by_piece)
    # Today's _real_extract goes through the entries once more itself, for the comments.
    monkeypatch.setattr(instagram.InstagramIE, "_real_extract", lambda self, url: self._extract_product(posts.instagram()))
    report, labels, _ = watch(POST, number=number)
    assert f"This is video {number}" in report and "Duration:" in report and labels[0].startswith("Frame 1")
    assert "no photos from this post" in capsys.readouterr().err


def test_a_post_yt_dlp_describes_in_another_way(posts):
    """Photos of an earlier answer don't stay when a later one can't be read."""
    post = dt.Post()
    post.keep("Instagram", dt._instagram_photos, posts.instagram(), {"title": "a"})
    assert len(post.photos) == 1 and post.info["http_headers"] == {}
    for info in ({"http_headers": "Referer"}, {"entries": iter([])}):
        with pytest.raises((TypeError, ValueError)):
            post.keep("Instagram", dt._instagram_photos, posts.instagram(), info)
        assert not post.photos


@pytest.mark.parametrize("timestamp, day", [(1688816612, "20230708"), (0, "19700101"), (None, None), ("text", None), (1e30, None)])
def test_the_day_of_a_post(timestamp, day):
    assert dl._day(timestamp) == day


@pytest.mark.parametrize(
    "images, links",
    [
        ([{"imageURL": {"urlList": ["https://a.example/1", "//b.example/1", None, 7]}}], [("https://a.example/1", "https://b.example/1")]),
        ([{"imageURL": {"urlList": []}}, {"imageURL": None}, None], [(), (), ()]),
        ([], []), (None, []), ("text", None), (7, None),
    ],
)
def test_the_photos_in_tiktoks_page(images, links):
    """A photo without an address keeps its number. Anything else than a list gives none, and no error leaves `complete`."""
    if links is None:
        links, found = [(), (), (), ()] if images == "text" else None, None
    try:
        found = [photo.links for photo in dt._tiktok_photos({"imagePost": {"images": images}})]
    except TypeError:
        found = None
    assert found == links
    assert dt._tiktok_photos({"desc": "a video"}) == [] and dt._tiktok_photos({"imagePost": None}) == []


@pytest.mark.parametrize(
    "item, photos",
    [
        ({"media_type": 1}, 1), ({}, 1), ({"media_type": 2}, 0), ({"video_versions": [{"url": "x"}]}, 0),
        ({"video_dash_manifest": "<MPD/>"}, 0), ({"image_versions2": None}, 0), ({"image_versions2": {"candidates": []}}, 0),
    ],
)
def test_what_is_a_photo_on_instagram(item, photos):
    item = {"image_versions2": {"candidates": [{"url": "https://a.example/1"}]}, **item}
    assert len(dt._instagram_photos(item)) == len(dt._instagram_photos({"carousel_media": [item]})) == photos


def test_a_post_that_comes_in_a_list(posts):
    """One of the ways Instagram answers, which yt-dlp takes as well."""
    post, ydl = dt.Post(), yt_dlp.YoutubeDL({"quiet": True})
    dt.complete(ydl, POST, post)
    ydl.get_info_extractor("Instagram")._extract_product([posts.instagram()], get_comments=False)
    assert [photo.links[0] for photo in post.photos] == [posts.link("1.jpg")] and post.info["extractor_key"] == "Instagram"


@pytest.mark.parametrize(
    "url, link",
    [
        (PHOTO, VIDEO), (PHOTO + "?a=/photo/1", VIDEO), (PHOTO.replace("www.", ""), VIDEO), (PHOTO.upper().replace("@ME", "@me"), VIDEO),
        ("https://www.tiktok.com/@/photo/7253412088251534594", "https://www.tiktok.com/@/video/7253412088251534594"),
        ("https://www.tiktok.com/share/photo/72", "https://www.tiktok.com/share/video/72"),
        (VIDEO, VIDEO), (SHORT, SHORT), ("https://www.tiktok.com/@me/photo/x", "https://www.tiktok.com/@me/photo/x"),
        ("https://example.com/https://www.tiktok.com/@me/photo/72", "https://example.com/https://www.tiktok.com/@me/photo/72"),
        ("https://www.tiktok.com.example.com/@me/photo/72", "https://www.tiktok.com.example.com/@me/photo/72"),
    ],
)
def test_the_link_yt_dlp_knows(url, link):
    assert as_video_link(url) == link


# --- where photos may come from ---


@pytest.mark.parametrize(
    "url",
    [
        "https://p16-sign-va.tiktokcdn.com/tos/1~tplv-photomode-image.jpeg?x-expires=1", "https://p16-sign.tiktokcdn-us.com:443/a",
        "https://scontent-fra3-1.cdninstagram.com/v/t51/1_n.jpg?stp=dst-jpg", "https://instagram.fber1-2.fna.fbcdn.net/v/1.jpg",
        "https://xn--e1afmkfd.xn--p1ai/1.jpg",
    ],
)
def test_addresses_of_photos(url):
    assert public_address(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://p16-sign-va.tiktokcdn.com/1.jpg", "ftp://a.example/1.jpg", "file:///etc/passwd", "data:image/png;base64,AA", "//a.example/1", "",
        "https://127.0.0.1/1.jpg", "https://192.168.1.1/1.jpg", "https://8.8.8.8/1.jpg", "https://[::1]/1.jpg", "https://[::ffff:10.0.0.1]/",
        "https://127.1/", "https://2130706433/", "https://0x7f.1/", "https://0x7f000001/", "https://169.254.169.254/latest", "https://10.0.0.0x1/",
        "https://localhost/1.jpg", "https://router/1.jpg", "https://nas.local/1.jpg", "https://nas.local./1.jpg", "https://a.localhost/", "https://db.internal/",
        "https://box.home/", "https://pc.lan/", "https://a.example:8443/1.jpg", "https://me:pw@a.example/1.jpg", "https://me@a.example/", "https://a.example:x/",
        "https://[::1/", "https://.example/", "https:///1.jpg", "https://a_.example\\@127.0.0.1/",
    ],
)
def test_addresses_no_photo_is_read_from(url):
    assert not public_address(url)


@pytest.mark.parametrize("url, page", [(PHOTO, VIDEO), (POST, "https://www.instagram.com/")])
def test_the_picture_servers_hear_from_which_page(posts, monkeypatch, url, page):
    """As they do for a video: yt-dlp gives the headers of the post."""
    seen = []
    monkeypatch.setattr(srv, "load", lambda photos, *args: seen.append(photos.headers) or Loaded([], [], [1]))
    watch(url)
    assert [headers["Referer"] for headers in seen] == [page]


def test_the_photos_of_a_post_go_through_that_check(posts, monkeypatch):
    monkeypatch.setitem(loader.RULES, "public_address", public_address)
    report, _, shown = watch(PHOTO)
    assert not shown and "No photo could be loaded (ValueError). Asking again later may help." in report
    assert "Three days in Kyoto" in report
    assert posts.site.requests == ["/sound.wav"], "nothing was asked for the photos"


def test_a_redirect_to_another_place_is_not_read(posts, monkeypatch, tmp_path):
    """The address a redirect ends at has to pass as well, before anything of the answer is read."""
    seen = []

    def allowed(url):
        seen.append(url.rpartition("/")[2])
        return "2.jpg" not in url

    posts.put(1), posts.put(2)
    from yt_dlp import YoutubeDL

    opened = YoutubeDL.urlopen
    monkeypatch.setattr(YoutubeDL, "urlopen", lambda self, request: opened(self, posts.link("2.jpg")))
    with dl.site_reader(tmp_path, srv._settings(), allowed=allowed) as read:
        with pytest.raises(ValueError, match="redirected"):
            read(posts.link("1.jpg"), {}, 10_000_000)
    assert seen == ["1.jpg", "2.jpg"]


# --- loading ---


def loaded(answers: dict, count: int = 12, first: int = 1, side: int = 1024, most: int = 10**9, photos: int | None = None) -> tuple[Loaded, list]:
    """`answers`: per address the bytes, or an error to raise."""
    asked = []

    def read(url, headers, limit):
        asked.append((url, limit))
        answer = answers[url]
        if isinstance(answer, Exception):
            raise answer
        if len(answer) > limit:
            raise ValueError("too large")
        return answer

    links = sorted({url[0] for url in answers})
    all_photos = [Photo(tuple(url for url in answers if url[0] == name)) for name in links] + [Photo(())] * (photos or 0)
    return load(Photos(all_photos, first), read, count, side, most), [url for url, _ in asked]


def test_the_next_address_when_one_fails():
    got, asked = loaded({"a1": OSError("gone"), "a2": b"<html>", "a3": jpeg(), "b1": jpeg(), "b2": jpeg()})
    assert asked == ["a1", "a2", "a3", "b1"] and got.numbers == [1, 2] and got.lost == []


def test_a_photo_that_is_lost_is_named(posts, monkeypatch):
    original = Posts.put
    monkeypatch.setattr(Posts, "put", lambda self, number: self.link("no.jpg") if number == 2 else original(self, number))
    report, labels, shown = watch(PHOTO)
    assert labels == ["Photo 1 of 3", "Photo 3 of 3"] and len(shown) == 2
    assert "Photos 1 to 3 of 3 follow. Photo 2 could not be loaded (HTTP 404); asking again later may help." in report


def test_at_most_three_addresses_of_a_photo_are_tried():
    got, asked = loaded({f"a{n}": OSError() for n in range(9)}, photos=1)
    assert asked == ["a0", "a1", "a2"] and got.lost == [1, 2] and got.why == "OSError" and not got.pictures


@pytest.mark.parametrize("data", [b"", b"GIF89a" + bytes(99), jpeg(10, 10, kind="BMP"), jpeg(10, 10, kind="TIFF"), jpeg()[:200], jpeg(5001, 5000), jpeg_in_passes(101)])
def test_what_is_no_photo(data):
    """Three formats only, whole, and with limits on what they need in memory and time."""
    got, _ = loaded({"a": data, "b": jpeg()})
    assert got.lost == [1] and got.numbers == [2]


@pytest.mark.parametrize("kind", ["JPEG", "WEBP", "PNG"])
def test_formats_of_photos(kind):
    got, _ = loaded({"a": jpeg(2000, 1000, kind=kind), "b": jpeg()})
    assert (got.pictures[0].width, got.pictures[0].height) == (1024, 512) and got.pictures[0].jpeg[:2] == b"\xff\xd8"


def test_the_size_limits():
    """Each photo has its own, and all together have the one of a video (REEL_LENS_MAX_FILESIZE_MB)."""
    photo = jpeg()
    got, _ = loaded({"a": photo + bytes(ph.PHOTO_BYTES + 1 - len(photo)), "b": photo + bytes(ph.PHOTO_BYTES - len(photo))})
    assert got.lost == [1] and got.numbers == [2]
    got, _ = loaded({"a": photo, "b": photo, "c": photo}, most=len(photo) * 2)
    assert got.numbers == [1, 2] and got.lost == [3]


def test_the_limit_of_a_video_holds_for_the_photos_too(posts, monkeypatch):
    seen = []
    monkeypatch.setattr(srv, "load", lambda *args: seen.append(args[2:]) or Loaded([], [], [1]))
    monkeypatch.setenv("REEL_LENS_MAX_FILESIZE_MB", "7")
    monkeypatch.setenv("REEL_LENS_FRAME_MAX_SIDE", "800")
    watch(PHOTO, frames=5)
    assert seen == [(5, 800, 7 * 1024 * 1024)]


def test_a_full_answer_leaves_the_rest_for_the_next_call():
    """24 square photos need 33,000 tokens, and Claude Code takes 25,000 in one answer."""
    square = jpeg(1024, 1024)
    got, _ = loaded({chr(97 + n): square for n in range(24)}, count=24)
    assert got.numbers == list(range(1, 15)) and got.rest == 15 and picture_tokens(got.pictures) <= ph.PHOTO_TOKENS


def test_no_time_left(posts, monkeypatch):
    got, asked = loaded({"a": jpeg(), "b": TimeoutError("no time left"), "c": jpeg()})
    assert got.numbers == [1] and got.lost == [] and got.rest == 2 and asked == ["a", "b"]
    monkeypatch.setattr(dl, "EXTRAS_MIN_S", -1.0)
    monkeypatch.setenv("REEL_LENS_REPLY_SECONDS", "1")
    began = time.monotonic()
    monkeypatch.setattr(dl.time, "monotonic", lambda: began + 1000)
    monkeypatch.setattr(dl, "EXTRAS_DEADLINE_S", -1.0)
    report, _, shown = watch(PHOTO)
    assert not shown and "There was no time left to load photos. For the photos from 1 on, call watch_video" in report


def test_a_reader_that_cannot_be_set_up_leaves_the_text(posts, monkeypatch):
    monkeypatch.setattr(srv, "site_reader", lambda *args: 1 / 0)
    report, _, shown = watch(PHOTO)
    assert not shown and "No photo could be loaded (ZeroDivisionError)." in report and "Three days in Kyoto" in report


def test_the_settings_are_the_ones_of_the_call(tmp_path):
    assert ph.PHOTOS <= Settings(cache_dir=tmp_path).max_frames
