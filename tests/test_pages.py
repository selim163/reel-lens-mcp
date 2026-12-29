"""How large the pages and lists of a site may be (pages.py): a server on this computer sends more than that.

What yt-dlp makes of them in memory is limited by the process it runs in; see test_loader.py.
"""

import gzip
import http.server
import io
import threading
import tracemalloc
from types import SimpleNamespace

import brotli
import pytest
import yt_dlp
from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.networking import Response
from yt_dlp.networking.exceptions import HTTPError

from reel_lens import download as dl
from reel_lens import pages
from reel_lens.config import Settings

MB = 1024 * 1024
SENT_AT_MOST = 100 * MB  # by one answer of the test site; the limit in these tests is 1 MB
VIDEO = b"\0\0\0\x18ftypmp42" + bytes(5000)


@pytest.fixture(autouse=True)
def without_pauses(monkeypatch):
    monkeypatch.setattr(dl, "RETRY_PAUSE_S", 0.01)


@pytest.fixture
def small_limit(monkeypatch):
    monkeypatch.setattr(pages, "PAGE_BYTES", MB)


class Site:
    def __init__(self):
        self.answers: dict[str, tuple] = {}  # path: (status, headers, the blocks of the text)
        self.asked: list[tuple[str, dict]] = []
        self.sent = 0
        self.formats: list[dict] = []
        self.first: str | None = None  # a page the extractor reads before it names the formats

    def add(self, path: str, *blocks: bytes, status: int = 200, **headers) -> str:
        self.answers[path] = (status, {name.replace("_", "-"): value for name, value in headers.items()}, blocks)
        return self.url + path


@pytest.fixture
def site(monkeypatch):
    here = Site()

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_GET(self):
            here.asked.append((self.path, dict(self.headers)))
            status, headers, blocks = here.answers.get(self.path, (404, {}, ()))
            self.send_response(status)
            for name, value in {"Connection": "close", **headers}.items():
                self.send_header(name, value)
            self.end_headers()
            self.close_connection = True
            try:
                for block in blocks:
                    chunked = headers.get("Transfer-Encoding") == "chunked"
                    self.wfile.write(b"%x\r\n%b\r\n" % (len(block), block) if chunked else block)
                    here.sent += len(block)
                if headers.get("Transfer-Encoding") == "chunked":
                    self.wfile.write(b"0\r\n\r\n")
            except OSError:
                pass  # reel-lens let go

    class SiteIE(InfoExtractor):
        _VALID_URL = r"http://127\.0\.0\.1:\d+/watch"

        def _real_extract(self, url):
            if here.first:
                try:
                    self._downloader.urlopen(here.url + here.first).read()
                except HTTPError as exc:
                    exc.response.read()
            return {"id": "1", "title": "A title", "formats": here.formats}

    original = yt_dlp.YoutubeDL.add_default_info_extractors

    def add_default_info_extractors(self):
        original(self)
        self.add_info_extractor(SiteIE())
        self._ies = {"Site": self._ies.pop("Site"), **self._ies}  # before the generic extractor

    monkeypatch.setattr(yt_dlp.YoutubeDL, "add_default_info_extractors", add_default_info_extractors)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    here.url = f"http://127.0.0.1:{server.server_address[1]}"
    here.formats = [video(here.add("/v.mp4", VIDEO))]
    yield here
    server.shutdown()
    server.server_close()


def video(url: str, **fields) -> dict:
    return {"format_id": "f", "url": url, "ext": "mp4", "vcodec": "avc1", "acodec": "mp4a", **fields}


def refused(link: str, tmp_path) -> None:
    settings = Settings(cache_dir=tmp_path / "cache")
    with pytest.raises(dl.DownloadError) as failure:
        dl.download(link, settings)
    assert failure.value.kind == "DOWNLOAD_LIMIT_EXCEEDED"
    assert "more than 32 MB" in str(failure.value) and "watch_file" in str(failure.value)
    assert not [path for path in (tmp_path / "cache" / "videos").iterdir() if path.suffix != ".lock"]


# --- what is read in one go ---


def plain(times: int = SENT_AT_MOST // MB) -> list[bytes]:
    return [b"a" * MB] * times


PACKED = gzip.compress(bytes(SENT_AT_MOST))
ENDLESS = {
    "without a length": (plain(), {}),
    "chunked": (plain(), {"Transfer_Encoding": "chunked"}),
    "gzip": ([PACKED], {"Content_Encoding": "gzip"}),
    "gzip twice": ([gzip.compress(PACKED)], {"Content_Encoding": "gzip, gzip"}),
    "brotli": ([brotli.compress(bytes(SENT_AT_MOST), quality=1)], {"Content_Encoding": "br"}),
}


def memory_of(call) -> int:
    tracemalloc.start()
    try:
        call()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


@pytest.mark.parametrize("blocks, headers", ENDLESS.values(), ids=ENDLESS)
@pytest.mark.parametrize("what", ["page", "text of an error", "playlist", "key"])
def test_reading_stops_at_the_limit(site, tmp_path, small_limit, what, blocks, headers):
    link = site.add("/long", *blocks, status=404 if what == "text of an error" else 200, **headers)
    if what in ("page", "text of an error"):
        site.first = "/long"
    elif what == "playlist":
        site.formats = [video(link, protocol="m3u8_native")]
    else:
        site.add("/s.ts", bytes(16))
        lines = ["#EXTM3U", "#EXT-X-TARGETDURATION:5", '#EXT-X-KEY:METHOD=AES-128,URI="/long"', "#EXTINF:5,", "/s.ts"]
        site.formats = [video(site.add("/list", "\n".join([*lines, "#EXT-X-ENDLIST"]).encode()), protocol="m3u8_native")]
    # what is read, what yt-dlp and Python need beside it, and none of the other 99 MB
    assert memory_of(lambda: refused(site.url + "/watch", tmp_path)) < SENT_AT_MOST / 2
    assert ("/long" in [path for path, _ in site.asked]) and site.sent < SENT_AT_MOST / 2


@pytest.mark.parametrize("more, allowed", [(0, True), (1, False)], ids=["the limit", "one byte more"])
def test_a_page_may_have_exactly_the_limit(site, tmp_path, small_limit, more, allowed):
    site.first = "/page"
    site.add("/page", b"a" * (MB + more))
    if allowed:
        assert dl.download(site.url + "/watch", Settings(cache_dir=tmp_path / "cache")).path.read_bytes() == VIDEO
    else:
        refused(site.url + "/watch", tmp_path)


def test_a_page_arrives_as_the_site_sent_it():
    text = bytes(range(256)) * 1000
    assert pages.limited(Response(io.BytesIO(text), "http://example.com/", {}), SimpleNamespace()).read() == text
    in_parts = pages.limited(Response(io.BytesIO(text), "http://example.com/", {}), SimpleNamespace())
    assert in_parts.read(512) == text[:512]  # how the generic extractor begins
    assert in_parts.read() == text[512:]
    assert pages.limited(None, SimpleNamespace()) is None  # an error without an answer


@pytest.mark.parametrize("each, allowed", [(MB // 2, True), (MB // 2 + 600, False)], ids=["the limit", "a little more"])
def test_the_pages_of_one_link_count_together(site, tmp_path, monkeypatch, each, allowed):
    """A page can lead to the next one, and yt-dlp keeps the title and the text of each until the last."""
    monkeypatch.setattr(pages, "PAGES_BYTES", 3 * MB)
    for i in range(6):
        text = f'<html><title>A title</title><meta name="twitter:player" content="{site.url}/{i + 1}">'
        site.add(f"/{i}", text.encode().ljust(each), Content_Type="text/html")
    site.add("/6", VIDEO, Content_Type="video/mp4")
    if allowed:
        assert dl.download(site.url + "/0", Settings(cache_dir=tmp_path / "cache")).path.read_bytes() == VIDEO
        assert dl.download(site.url + "/1", Settings(cache_dir=tmp_path / "cache")).path.read_bytes() == VIDEO
    else:
        refused(site.url + "/0", tmp_path)


def test_the_longest_video_fits_as_hls():
    """240 minutes (REEL_LENS_MAX_MINUTES) in pieces of 2 s with addresses of 2,000 characters."""
    lines = [line for i in range(240 * 30) for line in ("#EXTINF:2.0,", f"https://example.com/s{i}?{'a' * 2000}")]
    text = "\n".join(["#EXTM3U", "#EXT-X-TARGETDURATION:2", *lines, "#EXT-X-ENDLIST"]).encode()
    assert 14 * MB < len(text) < pages.PAGE_BYTES / 2
    assert pages.limited(Response(io.BytesIO(text), "https://example.com/list", {}), SimpleNamespace()).read() == text
