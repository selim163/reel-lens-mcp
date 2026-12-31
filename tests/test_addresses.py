"""Links that lead into the user's own network: what counts as one, on which ways requests go out, and the setting.

"Outside" is a server on 127.0.0.1, which these tests allow, and "inside" one on 127.0.0.2, which they don't. A Mac
has no 127.0.0.2, so there it is ::1.
"""

import base64
import http.server
import ipaddress
import re
import socket
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import yt_dlp
from test_connection import https_site  # noqa: F401
from test_download import _one_file, media_site  # noqa: F401
from test_gaps import media, site  # noqa: F401
from test_server import call
from yt_dlp.networking import Request

from reel_lens import addresses as ad
from reel_lens import download as dl
from reel_lens.config import Settings
from reel_lens.frames import probe


@pytest.fixture(autouse=True)
def in_force():
    dl.import_yt_dlp()


class Inside(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        """Without the name of the address, for which http.server would ask the network."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class Inside6(Inside):
    address_family = socket.AF_INET6


@pytest.fixture
def inside(media_site, monkeypatch, clip):  # noqa: F811
    """A server in the "own network", which answers everything with a video and notes what it was asked."""
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(clip.stat().st_size))
            self.end_headers()
            self.wfile.write(clip.read_bytes())

        def log_message(self, *args):
            pass

    try:
        server = Inside(("127.0.0.2", 0), Handler)
        server.url = f"http://127.0.0.2:{server.server_address[1]}"
    except OSError:
        server = Inside6(("::1", 0), Handler)
        server.url = f"http://[::1]:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    server.asked, server.address = asked, server.server_address[0]
    monkeypatch.setenv(ad.SETTING, "127.0.0.1")
    monkeypatch.setattr(dl, "RETRY_PAUSE_S", 0.01)  # yt-dlp asks again for a stream it did not get
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def leads_inside(inside, media_site, monkeypatch):  # noqa: F811
    """Everything under /to on the server outside redirects to the one inside."""
    original = http.server.SimpleHTTPRequestHandler.do_GET

    def do_GET(self):
        if self.path.startswith("/to"):
            self.send_response(302)
            self.send_header("Location", inside.url + self.path)
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            original(self)

    monkeypatch.setattr(http.server.SimpleHTTPRequestHandler, "do_GET", do_GET)
    return media_site.url + "/to/a.mp4"


@pytest.fixture
def names(monkeypatch):
    """Names of the internet and where they lead, one address after the other for a name that changes it."""
    known: dict[str, list[str]] = {}
    real = socket.getaddrinfo

    def getaddrinfo(host, port, *args, **kwargs):
        if host not in known:
            return real(host, port, *args, **kwargs)
        places = known[host]
        place = places.pop(0) if len(places) > 1 else places[0]
        family, more = (socket.AF_INET6, (0, 0)) if ":" in place else (socket.AF_INET, ())
        return [(family, socket.SOCK_STREAM, 6, "", (place, port or 0, *more))]

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    return known


def fails(tmp_path, url, **settings) -> dl.DownloadError:
    with pytest.raises(dl.DownloadError) as failure:
        dl.download(url, Settings(cache_dir=tmp_path / "cache", **settings))
    return failure.value


# --- the rule ---


@pytest.mark.parametrize(
    "host",
    [
        *("127.0.0.1", "127.1", "2130706433", "0x7f000001", "0x7f.1", "0177.0.0.1", "127.0.0.1.", "127.0.0.1%lo", "0.0.0.0", "0"),
        *("10.1.2.3", "172.16.0.1", "172.31.255.255", "192.168.1.1", "169.254.169.254", "100.64.0.1", "100.100.100.200"),
        *("224.0.0.1", "239.255.255.250", "240.0.0.1", "255.255.255.255", "192.0.0.1"),
        *("::1", "::", "[::1]", "fe80::1", "fe80::1%eth0", "fc00::1", "fd12:3456::1", "fec0::1", "ff02::1"),
        *("::ffff:192.168.1.1", "::ffff:7f00:1", "::192.168.1.1", "64:ff9b::10.0.0.1", "64:ff9b:1::a00:1", "2002:c0a8:101::1"),
    ],
)
def test_addresses_of_the_own_network(monkeypatch, host):
    monkeypatch.delenv(ad.SETTING)
    for check in (ad.check_address, ad.check_name):
        with pytest.raises(ad.OwnNetwork):
            check(host)


@pytest.mark.parametrize(
    "host",
    [
        *("8.8.8.8", "134744072", "172.15.0.1", "172.32.0.1", "100.63.0.1", "100.128.0.1", "192.169.0.1", "223.255.255.255"),
        *("2606:4700::1111", "::ffff:8.8.8.8", "64:ff9b::8.8.8.8", "2002:808:808::1"),
        "198.18.0.5",  # what VPN apps answer every name with
    ],
)
def test_addresses_of_the_internet(monkeypatch, host):
    monkeypatch.delenv(ad.SETTING)
    ad.check_address(host)
    ad.check_name(host)


@pytest.mark.parametrize("host", ["localhost", "LOCALHOST.", "a.localhost", "nas", "nas.local", "router.lan", "fritz.box", "a.home.arpa", "x.internal", "192.168.1.1\\.a.example", "%31%39%32.168.1.1", "localhost%00.a.example"])
def test_names_of_the_own_network(monkeypatch, host):
    monkeypatch.delenv(ad.SETTING)
    monkeypatch.setattr(ad, "_looked_up", lambda host: [])
    with pytest.raises(ad.OwnNetwork) as refused:
        ad.check_name(host)
    assert refused.value.address is None and host.strip(".") not in ad.explain([refused.value]), "a stranger may have written it"
    assert "leads to a server in the network" in ad.explain([refused.value])
    assert "to the name or address of that server in the MCP" in ad.explain([refused.value])


@pytest.mark.parametrize("address", ["0.0.0.0", "::"])
def test_a_name_a_filter_blocks(monkeypatch, address):
    """Pi-hole and others answer so. The setting would not help."""
    monkeypatch.delenv(ad.SETTING)
    with pytest.raises(ad.OwnNetwork) as refused:
        ad.check_address(address)
    told = ad.explain([refused.value])
    assert f"leads to {address}, which is no server" in told and "Pi-hole" in told and ad.SETTING not in told


@pytest.mark.parametrize("host", ["www.tiktok.com", "video.example", "a_b-c.example", "xn--mnchen-3ya.example", "münchen.example", "mylocal.example", "local.example", "1.2.3.4.5", "notfritz.box.example"])
def test_other_names_are_not_looked_up_for_a_proxy(monkeypatch, host):
    monkeypatch.delenv(ad.SETTING)
    monkeypatch.setattr(ad, "_looked_up", lambda host: 1 / 0)
    ad.check_name(host)


@pytest.mark.parametrize(
    "setting, host, passes",
    [
        ("192.168.1.20", "192.168.1.20", True), ("192.168.1.20", "192.168.1.21", False), ("", "192.168.1.20", False),
        ("10.0.0.1, 192.168.1.20;::5", "192.168.1.20", True), ("192.168.1.0/24", "192.168.1.20", True), ("192.168.1.7/24", "192.168.2.1", False),
        ("http://192.168.1.20:8096/web", "192.168.1.20", True), ("192.168.1.20:8096", "192.168.1.20", True), ("fd00::1", "fd00::1", True),
        ("192.168.1.20", "nas", True), ("nas", "192.168.1.20", True), ("NAS", "nas", True), ("nas/films", "nas", True), ("nas", "other", False),
        ("https://nas:5001", "nas", True), ("all", "127.0.0.1", True), ("ALL", "nas", True), ("alle", "127.0.0.1", False), (",; ", "nas", False),
        ("0.0.0.0", "192.168.1.20", False), ("BOX", "box", True), ("192.168.1.20", "twins", False), ("192.168.1.20,192.168.1.21", "twins", True),
    ],
)
def test_the_setting(monkeypatch, setting, host, passes):
    monkeypatch.setenv(ad.SETTING, setting)
    first, second = ipaddress.ip_address("192.168.1.20"), ipaddress.ip_address("192.168.1.21")
    known = {"nas": [first], "twins": [first, second], "192.168.1.20": [first]}

    def looked_up(name):
        assert name, "on Windows the empty name is this computer"
        return known.get(name.lower(), [])

    monkeypatch.setattr(ad, "_looked_up", looked_up)
    try:
        ad.check_name(host)
        assert passes
    except ad.OwnNetwork:
        assert not passes


# --- the ways out ---


def test_a_link_into_the_own_network(inside, tmp_path):
    error = fails(tmp_path, inside.url + "/a.mp4")
    assert error.kind == "LOCAL_ADDRESS" and inside.asked == []
    assert f"leads to {inside.address} in the network of this computer" in str(error)
    assert f"REEL_LENS_LOCAL_SERVERS to {inside.address}" in str(error)
    assert "HTTPConnectionPool" not in str(error)


def test_the_tool_says_what_to_set(inside, cache_env, monkeypatch):
    with pytest.raises(Exception, match=f"can set REEL_LENS_LOCAL_SERVERS to {inside.address} in the MCP server's settings"):
        call("watch_video", {"url": inside.url + "/a.mp4"})
    monkeypatch.setenv(ad.SETTING, inside.address)
    assert call("watch_video", {"url": inside.url + "/a.mp4", "transcribe": False, "frames": 1})
    assert "/a.mp4" in inside.asked


@pytest.mark.parametrize("legacy", [False, True], ids=["requests", "urllib"])
def test_a_redirect_into_the_own_network(leads_inside, inside, media_site, tmp_path, monkeypatch, legacy):  # noqa: F811
    """With both of yt-dlp's ways to open an address."""
    original = dl.build_options
    if legacy:
        monkeypatch.setattr(dl, "build_options", lambda *args: {**original(*args), "compat_opts": ["prefer-legacy-http-handler"]})
    assert fails(tmp_path, leads_inside).kind == "LOCAL_ADDRESS"
    assert media_site.requests[0] == "/to/a.mp4" or inside.asked == []
    assert inside.asked == []


def test_a_stream_in_the_own_network(inside, media_site, tmp_path):  # noqa: F811
    media_site.pages["a"] = lambda ie, base: {"id": "a", "title": "a", "url": inside.url + "/a.mp4", "ext": "mp4"}
    assert fails(tmp_path, media_site.page("a")).kind == "LOCAL_ADDRESS" and inside.asked == []


def test_a_playlist_with_a_part_in_the_own_network(inside, media_site, tmp_path):  # noqa: F811
    lines = ["#EXTM3U", "#EXT-X-TARGETDURATION:4", "#EXTINF:4,", inside.url + "/a.ts", "#EXT-X-ENDLIST"]
    (media_site.root / "a.m3u8").write_text("\n".join(lines))
    media_site.pages["a"] = lambda ie, base: {
        "id": "a", "title": "a", "url": base + "/a.m3u8", "ext": "mp4", "protocol": "m3u8_native",
    }
    fails(tmp_path, media_site.page("a"))
    assert "/a.m3u8" in media_site.requests and inside.asked == []


def test_a_piece_of_a_stream_in_the_own_network(inside, media, site, tmp_path):  # noqa: F811
    """yt-dlp goes on without a piece it may not get, so the report has to say that it is missing."""
    lines = (media / "one.m3u8").read_text()
    (media / "a_piece_inside.m3u8").write_text(lines.replace("one-4.ts", inside.url + "/one-4.ts"))
    (gap,) = dl.download(f"{site.url}/a_piece_inside.m3u8", Settings(cache_dir=tmp_path / "cache")).gaps
    assert inside.asked == [] and (gap.lost, gap.total) == (1, 10)


def test_a_name_that_leads_into_the_own_network(inside, names, tmp_path):
    names["video.example"] = [inside.address]
    port = inside.server_address[1]
    error = fails(tmp_path, f"http://video.example:{port}/a.mp4")
    assert error.kind == "LOCAL_ADDRESS" and inside.asked == [] and f"REEL_LENS_LOCAL_SERVERS to {inside.address}" in str(error)


def test_a_name_that_changes_its_address(inside, names, monkeypatch):
    """The address that counts is the one the connection goes to, not one looked up before."""
    names["video.example"] = ["127.0.0.1", inside.address]
    socket.getaddrinfo("video.example", 80)
    with yt_dlp.YoutubeDL({"quiet": True}) as ydl, pytest.raises(yt_dlp.networking.exceptions.TransportError):
        dl.open_checked(ydl)(f"http://video.example:{inside.server_address[1]}/a.mp4")
    assert inside.asked == []


def test_a_name_with_an_address_outside_too(inside, names, media_site, clip, monkeypatch):  # noqa: F811
    """A VPN app can give an address of its own besides the real one: the one that may be taken is taken."""
    media_site.put("a.mp4", clip)
    real = socket.getaddrinfo
    port = int(media_site.url.rpartition(":")[2])

    def both(host, *args, **kwargs):
        if host != "video.example":
            return real(host, *args, **kwargs)
        return [
            (inside.address_family, socket.SOCK_STREAM, 6, "", inside.server_address),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port)),
        ]

    monkeypatch.setattr(socket, "getaddrinfo", both)
    with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
        assert dl.open_checked(ydl)("http://video.example/a.mp4").read() == clip.read_bytes()
    assert inside.asked == []


def test_the_first_address_is_looked_at_before_the_connection(media_site, clip, tmp_path, monkeypatch):  # noqa: F811
    """For the page, the video and the site's pictures. A SOCKS proxy would get the start of the connection first."""
    media_site.put("a.mp4", clip)
    media_site.pages["a"] = _one_file("a.mp4")
    looked, original = [], ad.check_link
    monkeypatch.setattr(ad, "check_link", lambda url: (looked.append(url), original(url)))
    dl.download(media_site.page("a"), Settings(cache_dir=tmp_path / "cache"))
    with dl.site_reader(tmp_path, Settings(cache_dir=tmp_path)) as read:
        read(media_site.url + "/a.mp4?picture", {}, 10**9)
    assert looked == [media_site.url + "/a.mp4", media_site.url + "/a.mp4?picture"]


def test_what_an_error_without_a_cause_goes_back_to(monkeypatch):
    """Two calls can run at once: a refusal counts for an error only if it is named there, or ffmpeg can't name it."""
    ours, other = ad.OwnNetwork("192.168.1.1"), ad.OwnNetwork("192.168.1.2")
    monkeypatch.setattr(ad, "refusals", [(1.0, ours, False), (2.0, other, False)])
    assert ad.refused_since(0.5, f"[download] Got error: {ours}. Giving up after 3 retries") is ours
    assert ad.refused_since(0.5, "Got error: no space left") is None and ad.refused_since(1.5, str(ours)) is None
    ad.refusals.append((3.0, ours, True))
    assert ad.refused_since(2.5, "ffmpeg exited with code 1") is ours


def test_the_rule_is_put_in_force_once(monkeypatch):
    hooks = []
    monkeypatch.setattr(sys, "addaudithook", hooks.append)
    monkeypatch.setattr(ad, "_watching", False)
    ad.watch()
    ad.watch()
    assert hooks == [ad._watch]


@pytest.mark.parametrize("event", ["open", "os.mkdir", "os.remove", "os.rename", "os.rmdir", "os.truncate"])
def test_the_address_rule_does_nothing_at_a_file(event):
    """Python asks it there too. What a step at a small file waits for, the tests with a time take for the disk's
    (time_files in conftest.py), so a wait of this rule would be hidden there."""
    called = []

    def seen(frame, what, _):
        if what == "c_call" and frame.f_code is ad._watch.__code__ or what == "call" and frame.f_back.f_code is ad._watch.__code__:
            called.append(what)

    before = sys.getprofile()
    sys.setprofile(seen)
    try:
        ad._watch(event, ("a.mp4.lock", 0, 0))
    finally:
        sys.setprofile(before)
    assert not called


def test_pictures_and_subtitles_of_a_site(leads_inside, inside, media_site, tmp_path):  # noqa: F811
    """site_reader, which also loads the photos of a post."""
    with dl.site_reader(tmp_path, Settings(cache_dir=tmp_path)) as read:
        for url in (leads_inside, inside.url + "/a.jpg"):
            with pytest.raises(yt_dlp.networking.exceptions.TransportError, match="is in the network of this computer"):
                read(url, {}, 10**9)
    assert inside.asked == []


def test_only_yt_dlp_is_looked_at(inside):
    """The Whisper model may come from a server in a company's network."""
    dl.import_yt_dlp()
    with urllib.request.urlopen(inside.url + "/model") as answer:
        assert answer.status == 200
    assert inside.asked == ["/model"]


def test_curl_cffi_shows_no_connection(inside, names, monkeypatch):
    """Users can install it for yt-dlp. Then the name is looked up once more before the first request."""
    names["video.example"] = [inside.address]
    ad.check_link("http://video.example/")
    monkeypatch.setitem(sys.modules, "curl_cffi", object())
    with pytest.raises(ad.OwnNetwork):
        ad.check_link("http://video.example/")
    monkeypatch.setenv("http_proxy", "http://proxy.example:3128")
    ad.check_link("http://video.example/")


def test_a_yt_dlp_with_another_error_for_a_connection(inside, media_site, clip, tmp_path, monkeypatch):  # noqa: F811
    """Only a refusal needs it. Everything else must go on, and the refusal still say what it is."""
    media_site.put("a.mp4", clip)
    exceptions = yt_dlp.networking.exceptions

    class Changed(exceptions.RequestError):
        def __init__(self, text):
            super().__init__(text)

    for change in (lambda: monkeypatch.setattr(exceptions, "TransportError", Changed), lambda: monkeypatch.delattr(exceptions, "TransportError")):
        change()
        assert dl.download(media_site.url + "/a.mp4", Settings(cache_dir=tmp_path / "cache")).path.is_file()
        error = fails(tmp_path, inside.url + "/a.mp4")
        assert error.kind == "LOCAL_ADDRESS" and f"REEL_LENS_LOCAL_SERVERS to {inside.address}" in str(error)
    assert inside.asked == []


def test_a_yt_dlp_that_fetches_past_pythons_sockets(inside, names, media_site, clip, tmp_path, monkeypatch, capfd):  # noqa: F811
    """No event tells of a connection then. The log says so, and the first address is looked up before each request."""
    media_site.put("a.mp4", clip)
    monkeypatch.setattr(ad, "_blind", False)
    settings = Settings(cache_dir=tmp_path / "cache")
    dl.download(media_site.url + "/a.mp4", settings)
    assert not ad._blind and "WARNING" not in capfd.readouterr().err, "an ordinary download is seen"

    original = yt_dlp.YoutubeDL.urlopen
    with ThreadPoolExecutor(1) as elsewhere:
        monkeypatch.setattr(yt_dlp.YoutubeDL, "urlopen", lambda self, request: elsewhere.submit(original, self, request).result())
        for name in ("b.mp4", "c.mp4"):
            media_site.put(name, clip)
            dl.download(f"{media_site.url}/{name}", settings)
        assert ad._blind and capfd.readouterr().err.count("WARNING: yt-dlp fetches in a way") == 1
        names["video.example"] = [inside.address]
        asked = []
        monkeypatch.setattr(yt_dlp.YoutubeDL, "urlopen", lambda self, request: asked.append(request))
        error = fails(tmp_path, f"http://video.example:{inside.server_address[1]}/a.mp4")
    assert error.kind == "LOCAL_ADDRESS" and asked == [] and inside.asked == []


@pytest.mark.parametrize("legacy", [False, True], ids=["requests", "urllib"])
def test_every_request_is_seen(proxy_or_not, monkeypatch, legacy):
    """Also a second one on a connection that is open already."""
    monkeypatch.setattr(http.server.BaseHTTPRequestHandler, "protocol_version", "HTTP/1.1")
    with yt_dlp.YoutubeDL({"quiet": True, "compat_opts": ["prefer-legacy-http-handler"] if legacy else []}) as ydl:
        for _ in range(3):
            before = ad.events()
            dl.open_checked(ydl)(proxy_or_not).read()
            assert ad.events() > before


def test_a_key_that_stands_in_the_playlist(monkeypatch):
    monkeypatch.delenv(ad.SETTING)
    monkeypatch.setattr(ad, "_blind", False)
    with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
        for link in ("data:text/plain;base64,aGFsbG8=", "DATA:,hallo"):
            assert dl.open_checked(ydl)(link).read() == b"hallo"
    assert not ad._blind, "no connection was needed"


# --- through a proxy ---


class Proxy(http.server.BaseHTTPRequestHandler):
    """An HTTP proxy that notes what it is asked for and answers for all servers itself."""

    asked: list[str]
    users: list[str]
    answers: dict[str, bytes]

    def do_GET(self):
        self.asked.append(self.path)
        self.users.append(self.headers["Proxy-Authorization"])
        body = self.answers.get(self.path)
        self.send_response(302 if body and body.startswith(b"http") else 200)
        if body and body.startswith(b"http"):
            self.send_header("Location", body.decode())
        self.send_header("Content-Length", str(len(body or b"ok")))
        self.end_headers()
        self.wfile.write(body or b"ok")

    def do_CONNECT(self):
        self.asked.append(self.path)
        self.send_error(502)

    def log_message(self, *args):
        pass


@pytest.fixture
def proxy(monkeypatch):
    monkeypatch.delenv(ad.SETTING)
    handler = type("Handler", (Proxy,), {"asked": [], "users": [], "answers": {}})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    for name in ("http_proxy", "https_proxy"):
        monkeypatch.setenv(name, f"http://127.0.0.1:{server.server_address[1]}")
    monkeypatch.setenv("no_proxy", "")
    yield handler
    server.shutdown()
    server.server_close()


@pytest.fixture(params=["direct", "proxy"])
def proxy_or_not(request):
    if request.param == "proxy":
        request.getfixturevalue("proxy")
        return "http://video.example/a"
    site = request.getfixturevalue("media_site")
    (site.root / "a.txt").write_text("a")
    return site.url + "/a.txt"


@pytest.mark.parametrize("legacy", [False, True], ids=["requests", "urllib"])
def test_a_proxy_on_this_computer(proxy, names, legacy):
    """It is used as before, but not for an address of the own network, also not after a redirect."""
    names["nas"] = ["192.168.1.1"]
    proxy.answers["http://video.example/to"] = b"http://192.168.1.1/reboot"
    proxy.answers["http://video.example/tls"] = b"https://192.168.1.1/reboot"
    redirects = list(proxy.answers)
    options = {"quiet": True, "compat_opts": ["prefer-legacy-http-handler"] if legacy else []}
    with yt_dlp.YoutubeDL(options) as ydl:
        read = dl.open_checked(ydl)
        assert read("http://video.example/a").read() == b"ok"
        for url in ("http://192.168.1.1/", "https://192.168.1.1/", "http://localhost/", "http://nas/", *redirects):
            with pytest.raises(yt_dlp.networking.exceptions.RequestError) as refused:
                read(url)
            chain = dl.failure_chain(refused.value)
            assert dl.classify_download_error(str(refused.value), chain) == "LOCAL_ADDRESS"
            assert "localhost" in url or "REEL_LENS_LOCAL_SERVERS to 192.168.1.1 " in ad.explain(chain)
        with pytest.raises(yt_dlp.networking.exceptions.ProxyError):
            read("https://video.example/")
    assert proxy.asked == ["http://video.example/a", *redirects, "video.example:443"]


@pytest.mark.parametrize(
    "setting, passes",
    [
        ("http://127.0.0.1:3128", True), ("127.0.0.1:3128", True), ("http://me:pw@localhost:3128/", True), ("socks5h://127.0.0.1:3128", True),
        ("http://127.0.0.1:3129", False), ("http://127.0.0.1", False), ("http://127.0.0.2:3128", False), ("http://:3128", False), ("http://a:b", False),
    ],
)
def test_what_is_the_users_proxy(monkeypatch, setting, passes):
    for name in ("https_proxy", "ftp_proxy", "all_proxy"):
        monkeypatch.setenv(name, setting)
        assert ad._is_proxy("127.0.0.1", 3128) is passes
        monkeypatch.delenv(name)
    assert not ad._is_proxy("127.0.0.1", 3128)


@pytest.mark.parametrize("setting, port", [("http://127.0.0.1", 80), ("https://127.0.0.1", 443), ("socks5://127.0.0.1", 1080)])
def test_the_usual_port_of_a_proxy(monkeypatch, setting, port):
    monkeypatch.setenv("all_proxy", setting)
    assert ad._is_proxy("127.0.0.1", port) and not ad._is_proxy("127.0.0.1", port + 1)


def test_a_tunnel_through_a_proxy_on_this_computer():
    """The connection then names the proxy as its server, and the request does not say who it is for."""
    connection = type("Connection", (), {"host": "127.0.0.1", "_tunnel_host": "video.example"})()
    code = compile("watch('http.client.send', (connection, b'GET / HTTP/1.1'))", "x", "exec")
    exec(code, {"__name__": "yt_dlp.x", "watch": ad._watch, "connection": connection})
    connection._tunnel_host = "192.168.1.1"
    with pytest.raises(ad.OwnNetwork):
        exec(code, {"__name__": "yt_dlp.x", "watch": ad._watch, "connection": connection})


class Socks(socketserver.BaseRequestHandler):
    """SOCKS5 without a password. Whatever it is asked for, it connects to `site`."""

    def handle(self):
        self.request.recv(1024)
        self.request.sendall(b"\5\0")
        wanted = self.request.recv(1024)
        self.server.asked.append(wanted[5:-2].decode() if wanted[3] == 3 else socket.inet_ntoa(wanted[4:8]))
        self.request.sendall(b"\5\0\0\1" + bytes(6))
        with socket.create_connection(self.server.site) as site:
            site.sendall(self.request.recv(65536))
            while block := site.recv(65536):
                self.request.sendall(block)


def test_a_socks_proxy_on_this_computer(leads_inside, inside, media_site, clip, monkeypatch):  # noqa: F811
    monkeypatch.delenv(ad.SETTING)
    media_site.put("a.mp4", clip)
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Socks)
    server.asked, server.site = [], ("127.0.0.1", int(media_site.url.rpartition(":")[2]))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    monkeypatch.setenv("all_proxy", f"socks5h://127.0.0.1:{server.server_address[1]}")
    try:
        with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
            read = dl.open_checked(ydl)
            answer = read("http://video.example/a.mp4")
            assert answer.read() == clip.read_bytes()
            for url in ("http://192.168.1.1/", "https://192.168.1.1/", "http://video.example/to"):
                with pytest.raises(yt_dlp.networking.exceptions.TransportError, match="in the network of this computer"):
                    read(url)
    finally:
        server.shutdown()
        server.server_close()
    assert server.asked[:2] == ["video.example", "video.example"] and "192.168.1.1" not in server.asked
    assert "/to" in media_site.requests and inside.asked == []


# --- ffmpeg and other programs ---


def to_gateway(setting: str) -> tuple[tuple[str, int], str]:
    parts = urllib.parse.urlsplit(setting)
    password = base64.b64encode(f"{parts.username}:{parts.password}".encode()).decode()
    return (parts.hostname, parts.port), f"Proxy-Authorization: Basic {password}"


def part_of(url: str):
    """A part of a video, as a YouTube clip is one: yt-dlp lets ffmpeg fetch it."""
    return lambda ie, base: {
        "id": "a", "title": "a", "url": url, "ext": "mp4", "section_start": 0.5, "section_end": 2.0, "duration": 1.5,
        "http_headers": {"Referer": "https://example.com/"},
    }


def test_ffmpeg_fetches_from_outside(inside, media_site, clip, tmp_path):  # noqa: F811
    media_site.put("a.mp4", clip)
    media_site.pages["a"] = part_of(media_site.url + "/a.mp4?token=1&b=2")
    meta = dl.download(media_site.page("a"), Settings(cache_dir=tmp_path / "cache"))
    assert meta.path.stat().st_size > 1000 and "/a.mp4?token=1&b=2" in media_site.requests


@pytest.mark.parametrize("no_proxy", ["", "*"])
def test_ffmpeg_does_not_reach_the_own_network(leads_inside, inside, media_site, tmp_path, monkeypatch, no_proxy):  # noqa: F811
    monkeypatch.setenv("NO_PROXY", no_proxy)
    for url in (inside.url + "/a.mp4", leads_inside):
        media_site.pages["a"] = part_of(url)
        error = fails(tmp_path, media_site.page("a"))
        assert error.kind == "LOCAL_ADDRESS" and f"REEL_LENS_LOCAL_SERVERS to {inside.address}" in str(error)
    assert inside.asked == [] and "/to/a.mp4" in media_site.requests


def hls(*lines: str) -> str:
    return "\n".join(["#EXTM3U", "#EXT-X-TARGETDURATION:4", *lines, "#EXTINF:4,", "a.ts", "#EXT-X-ENDLIST"])


@pytest.fixture
def only_for_ffmpeg(media_site, monkeypatch):  # noqa: F811
    """a.m3u8 with a key method yt-dlp leaves to ffmpeg, and what ffmpeg gets for the same address."""
    (media_site.root / "a.m3u8").write_text(hls('#EXT-X-KEY:METHOD=SAMPLE-AES,URI="key"'))
    answer = {}
    original = http.server.SimpleHTTPRequestHandler.do_GET

    def do_GET(self):
        if self.path == "/a.m3u8" and self.headers.get("Icy-MetaData"):  # only ffmpeg sends it
            (media_site.root / "a.m3u8").write_text(answer["text"])
            answer["given"] = True
        original(self)

    monkeypatch.setattr(http.server.SimpleHTTPRequestHandler, "do_GET", do_GET)
    return answer


@pytest.mark.parametrize("scheme", ["httpproxy", "tcp", "http"])
@pytest.mark.parametrize(
    "lines",
    [
        ["#EXTM3U", "#EXT-X-STREAM-INF:BANDWIDTH=1000", "{}"],
        ["#EXTM3U", '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="a",URI="{}"', '#EXT-X-STREAM-INF:BANDWIDTH=1000,AUDIO="a"', "b.m3u8"],
        ["#EXTM3U", "#EXT-X-TARGETDURATION:4", "#EXTINF:4,", "{}", "#EXT-X-ENDLIST"],
        ["#EXTM3U", "#EXT-X-TARGETDURATION:4", '#EXT-X-KEY:METHOD=AES-128,URI="{}"', "#EXTINF:4,", "a.ts", "#EXT-X-ENDLIST"],
    ],
    ids=["stream", "sound", "segment", "key"],
)
def test_a_playlist_can_not_lead_ffmpeg_past_our_proxy(inside, media_site, only_for_ffmpeg, tmp_path, monkeypatch, lines, scheme):  # noqa: F811
    """yt-dlp leaves streams with another encryption than AES-128 to it."""
    reached = []
    monkeypatch.setattr(inside, "verify_request", lambda request, place: reached.append(place) or False)
    only_for_ffmpeg["text"] = "\n".join(lines).format(f"{scheme}://{inside.url.partition('//')[2]}/reboot")
    error = fails(tmp_path, media_site.url + "/a.m3u8")
    assert only_for_ffmpeg["given"] and reached == []
    assert error.kind == "UNSUPPORTED_MEDIA" and "encrypted in a way reel-lens doesn't read" in str(error)
    assert "ffmpeg is missing" not in str(error) and error.advice == str(error)


def test_no_playlist_of_a_site_that_is_not_named(inside, media_site, only_for_ffmpeg, tmp_path, monkeypatch):  # noqa: F811
    """A later yt-dlp could have parts cut out for any link."""
    monkeypatch.setattr(dl, "SITES_WITH_PARTS", dl.SITES_WITH_PARTS - {"LocalSite"})
    reached = []
    monkeypatch.setattr(inside, "verify_request", lambda request, place: reached.append(place) or False)
    place = inside.url.partition("//")[2]
    only_for_ffmpeg["text"] = f"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1000\nhttpproxy://{place}/reboot"
    media_site.pages["a"] = lambda ie, base: {
        "id": "a", "title": "a", "url": base + "/a.m3u8", "ext": "mp4", "protocol": "m3u8_native", "section_end": 2,
    }
    assert "encrypted" not in str(fails(tmp_path, media_site.page("a")))
    assert only_for_ffmpeg["given"] and reached == []


def test_other_failures_of_ffmpeg_keep_their_message(media_site, clip, tmp_path):  # noqa: F811
    """A part whose pieces are gone, a part of an mp4 that is gone, and picture and sound that can't be put together."""
    (media_site.root / "a.m3u8").write_text(hls())
    media_site.pages["a"] = lambda ie, base: {
        "id": "a", "title": "a", "url": base + "/a.m3u8", "ext": "mp4", "protocol": "m3u8_native", "section_end": 2,
    }
    broken = "ERROR: Postprocessing: ffmpeg exited with code 1"
    media_site.put("b.mp4", clip)
    media_site.pages["b"] = _one_file("b.mp4")
    media_site.pages["c"] = lambda ie, base: {"id": "c", "title": "c", "url": base + "/gone.mp4", "ext": "mp4", "section_end": 2}
    failures = [fails(tmp_path, media_site.page("a")), fails(tmp_path, media_site.page("c"))]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(yt_dlp.YoutubeDL, "post_process", lambda *args, **kwargs: (_ for _ in ()).throw(yt_dlp.utils.DownloadError(broken)))
        failures.append(fails(tmp_path, media_site.page("b")))
    for error in failures:
        assert error.kind == "FFMPEG_ERROR" and "exited with code" in str(error) and "encrypted" not in str(error)


def test_only_a_part_that_comes_as_a_list_is_read_as_one(tmp_path):
    """A part of an mp4 must be an mp4, whatever the site sends."""
    def lists(**info):
        ydl = type("YDL", (), {"params": dl.build_options(Settings(cache_dir=tmp_path), tmp_path)})()
        told = dl.lists_for_a_part(ydl, {"extractor_key": "YoutubeClip", **info})
        options = ydl.params["external_downloader_args"]["ffmpeg_i"]
        formats = options[options.index("-format_whitelist") + 1].split(",")
        assert formats[: len(dl.CONTAINERS)] == list(dl.CONTAINERS)
        assert formats[len(dl.CONTAINERS) :] == (["hls", "dash"] if told else [])
        return told

    assert lists(protocol="m3u8_native", section_start=1) and lists(protocol="m3u8", section_end=2)
    assert lists(protocol="http_dash_segments", section_start=1, section_end=2)
    assert lists(protocol="https+m3u8_native", section_end=2, requested_formats=[{"protocol": "https"}, {"protocol": "m3u8_native"}])
    assert not lists(protocol="m3u8_native") and not lists(protocol="m3u8_native", section_start=0)
    assert not lists(protocol="https", section_end=2) and not lists(section_end=2)
    assert not lists(protocol="m3u8_native", section_end=2, extractor_key="Generic")


def test_the_sites_with_parts_are_the_ones_yt_dlp_has():
    """Fails when yt-dlp cuts parts out for another site. Name it only if nobody else can write the lists it sends."""
    root = Path(yt_dlp.extractor.__file__).parent
    sources = {path: path.read_text(encoding="utf-8") for path in root.rglob("*.py") if path.name != "common.py"}
    found = {path.stem for path, text in sources.items() if re.search(r"""['"]section_(?:start|end)['"]""", text)}
    assert found == {"_clip", "digiview", "omnyfm", "onsen"}
    for key in dl.SITES_WITH_PARTS:
        assert yt_dlp.extractor.get_info_extractor(key).ie_key() == key


@pytest.mark.parametrize("part", [{}, {"section_start": 0.5, "section_end": 2.0, "duration": 1.5}], ids=["whole", "part"])
def test_an_ordinary_playlist(media_site, clip, tmp_path, monkeypatch, part):  # noqa: F811
    """yt-dlp fetches it itself, with a key in the playlist too. For a part, ffmpeg does."""
    command = [dl.find_ffmpeg(), "-v", "error", "-i", str(clip), "-c:v", "libx264", "-g", "10", "-c:a", "aac", "-hls_time", "1"]
    if not part:
        (tmp_path / "key").write_bytes(b"0123456789abcdef")
        inline = "data:text/plain;base64," + base64.b64encode(b"0123456789abcdef").decode()
        (tmp_path / "about").write_text(f"{inline}\n{tmp_path / 'key'}\n")
        command += ["-hls_key_info_file", str(tmp_path / "about")]
    subprocess.run([*command, "-hls_list_size", "0", str(media_site.root / "a.m3u8")], check=True, stdin=subprocess.DEVNULL)
    assert ('URI="data:' in (media_site.root / "a.m3u8").read_text()) is not bool(part)
    media_site.pages["a"] = lambda ie, base: {
        "id": "a", "title": "a", "url": base + "/a.m3u8", "ext": "mp4", "protocol": "m3u8_native", **part,
    }
    monkeypatch.setenv(ad.SETTING, "127.0.0.1")
    meta = dl.download(media_site.page("a"), Settings(cache_dir=tmp_path / "cache"))
    assert probe(meta.path).duration == pytest.approx(1.5 if part else probe(clip).duration, abs=0.7)


def test_a_clip_of_youtube(media_site, clip, tmp_path, monkeypatch):  # noqa: F811
    """yt-dlp puts it together from two extractors; the name of the clip's own one must be left at the end."""
    from yt_dlp.extractor.youtube import YoutubeClipIE, YoutubeIE

    command = [dl.find_ffmpeg(), "-v", "error", "-i", str(clip), "-c:v", "libx264", "-g", "10", "-c:a", "aac", "-hls_time", "1"]
    subprocess.run([*command, "-hls_list_size", "0", str(media_site.root / "a.m3u8")], check=True, stdin=subprocess.DEVNULL)
    part = {"section_start": 0.5, "section_end": 2.0}
    video = {"id": "a", "title": "a", "url": media_site.url + "/a.m3u8", "ext": "mp4", "protocol": "m3u8_native", "duration": 4}
    whole = {"_type": "url_transparent", "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa", "ie_key": "Youtube", "id": "c"}
    monkeypatch.setattr(YoutubeClipIE, "_real_extract", lambda ie, url: whole | part)
    monkeypatch.setattr(YoutubeIE, "_real_extract", lambda ie, url: dict(video))
    meta = dl.download("https://www.youtube.com/clip/abc", Settings(cache_dir=tmp_path / "cache"))
    assert probe(meta.path).duration == pytest.approx(1.5, abs=0.7) and "/a.m3u8" in media_site.requests


def test_a_playlist_for_ffmpeg_with_a_part_in_the_own_network(inside, media_site, tmp_path):  # noqa: F811
    lines = ["#EXTM3U", "#EXT-X-TARGETDURATION:4", '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="' + inside.url + '/key"', "#EXTINF:4,"]
    lines += [inside.url + "/a.ts", "#EXT-X-ENDLIST"]
    (media_site.root / "a.m3u8").write_text("\n".join(lines))
    media_site.pages["a"] = lambda ie, base: {
        "id": "a", "title": "a", "url": base + "/a.m3u8", "ext": "mp4", "protocol": "m3u8_native", "section_end": 2,
    }
    assert fails(tmp_path, media_site.page("a")).kind == "LOCAL_ADDRESS"
    assert "/a.m3u8" in media_site.requests
    assert inside.asked == []


def test_a_stream_description_for_ffmpeg(media_site, tmp_path):  # noqa: F811
    """SDP makes ffmpeg talk to any address over UDP, which no proxy sees."""
    lines = ["v=0", "o=- 0 0 IN IP4 192.168.1.1", "s=a", "c=IN IP4 192.168.1.1", "t=0 0", "m=video 4567 RTP/AVP 96", "a=rtpmap:96 H264/90000"]
    (media_site.root / "a.sdp").write_text("\r\n".join([*lines, ""]))
    options = dl.build_options(Settings(cache_dir=tmp_path), tmp_path)["external_downloader_args"]["ffmpeg_i"]
    command = [dl.find_ffmpeg(), *options, "-i", media_site.url + "/a.sdp", "-f", "null", "-"]
    ran = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    assert ran.returncode and "Format not on whitelist" in ran.stderr
    command[command.index("-format_whitelist") + 1] += ",sdp"
    ran = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    assert ran.returncode and "Protocol 'rtp' not on whitelist" in ran.stderr


def test_ffmpeg_through_the_users_proxy(proxy, clip, tmp_path):
    proxy.answers["http://video.example/a.mp4"] = clip.read_bytes()
    env = {"HTTP_PROXY": dl.os.environ["http_proxy"].replace("http://", "http://me:p%40ss@"), "NO_PROXY": "", "PATH": ""}
    ad._through_gateway(env)
    assert set(env) == {"http_proxy", "https_proxy", "PATH"}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": env["http_proxy"]}))
    assert opener.open("http://video.example/a.mp4").read() == clip.read_bytes()
    with pytest.raises(urllib.error.HTTPError, match="403"):
        opener.open("http://192.168.1.1/")
    assert proxy.asked == ["http://video.example/a.mp4"]
    assert proxy.users == ["Basic " + base64.b64encode(b"me:p@ss").decode()]


@pytest.mark.parametrize(
    "asked, passed_on",
    [
        ("GET http://192.168.1.1\\@video.example/a?b=1#c", "http://video.example/a?b=1"), ("GET http://video.example:81", "http://video.example:81/"),
        ("GET http://[2606:4700::1111]:81/a", "http://[2606:4700::1111]:81/a"), ("CONNECT [2606:4700::1111]:443", "[2606:4700::1111]:443"),
        ("GET http://video.example\\@192.168.1.1/a", None), ("CONNECT 192.168.1.1:443", None), ("CONNECT nas:443", None), ("GET /a", None),
    ],
)
def test_the_users_proxy_is_asked_for_what_was_checked(proxy, monkeypatch, asked, passed_on):
    """It may read an odd address in another way than Python does."""
    monkeypatch.setattr(ad, "_looked_up", lambda host: [])
    place, password = to_gateway(ad._gateway(dl.os.environ["http_proxy"]))
    with socket.create_connection(place) as ffmpeg:
        ffmpeg.sendall(f"{asked} HTTP/1.1\r\n{password}\r\n\r\n".encode())
        answer = ffmpeg.makefile("rb").read()
    assert proxy.asked == ([passed_on] if passed_on else []) and answer.startswith(b"HTTP/1.1 403") == (not passed_on)


def test_ffmpeg_past_the_users_proxy(media_site, proxy, monkeypatch):  # noqa: F811
    """Where the user's settings leave the proxy out, and where ffmpeg could not use it before either."""
    (media_site.root / "a.txt").write_bytes(b"direct")
    monkeypatch.setenv(ad.SETTING, "127.0.0.1")
    upstream = dl.os.environ["http_proxy"]
    for left_out, setting in (("127.0.0.1", upstream), ("", "socks5://127.0.0.1:9")):
        monkeypatch.setenv("no_proxy", left_out)
        env = {"http_proxy": setting}
        ad._through_gateway(env)
        place, password = to_gateway(env["http_proxy"])
        with socket.create_connection(place) as gateway:
            gateway.sendall(f"GET {media_site.url}/a.txt?b=1 HTTP/1.1\r\n{password}\r\n\r\n".encode())
            assert gateway.makefile("rb").read().endswith(b"\r\n\r\ndirect")
    assert proxy.asked == [] and media_site.requests == ["/a.txt?b=1"] * 2


@pytest.mark.parametrize("password", ["", "Proxy-Authorization: Basic ZmZtcGVnOng="])
def test_others_on_this_computer_can_not_use_ffmpegs_way(proxy, password):
    """It would pass on the password of the user's proxy."""
    place, right = to_gateway(ad._gateway(dl.os.environ["http_proxy"]))
    for line, answer in ((password, b"HTTP/1.1 407 "), (right, b"HTTP/1.0 200 ")):
        with socket.create_connection(place) as other:
            other.sendall("\r\n".join(["GET http://video.example/ HTTP/1.1", "A: b", *filter(None, [line]), "", ""]).encode())
            assert other.makefile("rb").read().startswith(answer)
    assert proxy.asked == ["http://video.example/"] and proxy.users == [None], "ours is not for the next proxy"


def test_ffmpeg_over_https(https_site, monkeypatch):  # noqa: F811
    monkeypatch.setenv(ad.SETTING, "127.0.0.1")
    for url, code in ((https_site.url, 0), (https_site.url.replace("127.0.0.1", "127.0.0.2"), 1)):
        # Newer versions of ffmpeg check certificates unless told, and this site made its own.
        command = [dl.find_ffmpeg(), "-tls_verify", "0", "-i", url, "-frames:v", "1", "-f", "null", "-"]
        env = dict(dl.os.environ)
        ad._check_program(command[0], command, None, env)
        began = time.monotonic()
        ran = subprocess.run(command, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        assert bool(ran.returncode) == bool(code) and bool(ad.refused_since(began, "")) == bool(code), ran.stderr
    assert https_site.requests == ["/reel.mp4"]


def test_one_request_for_each_connection_of_ffmpeg(monkeypatch):
    """A second one down the same connection would go to the same server unseen."""
    servers = []
    with socket.create_server(("127.0.0.1", 0)) as server:
        place, password = to_gateway(ad._gateway(""))
        with socket.create_connection(place) as ffmpeg:
            monkeypatch.setattr(ad, "_connect", lambda *to: (servers.append(to), socket.create_connection(server.getsockname()))[1])
            head = ["GET http://video.example HTTP/1.1", password, "Connection: keep-alive", "Proxy-Connection: x", "Host: a", "", ""]
            ffmpeg.sendall("\r\n".join(head).encode())
            with server.accept()[0] as connection:
                assert connection.recv(65536) == b"GET / HTTP/1.1\r\nConnection: close\r\nHost: a\r\n\r\n"
    assert servers == [("video.example", 80)]


def answer_to(*lines: str) -> bytes:
    """What ffmpeg gets for a request."""
    place, password = to_gateway(ad._gateway(""))
    with socket.create_connection(place, timeout=30) as ffmpeg:
        ffmpeg.sendall("\r\n".join([lines[0], password, *lines[1:], "", ""]).encode())
        return ffmpeg.makefile("rb").read()


def test_a_server_ffmpeg_does_not_reach(monkeypatch, capfd):
    monkeypatch.setenv(ad.SETTING, "127.0.0.1")
    with socket.create_server(("127.0.0.1", 0)) as nobody:
        port = nobody.getsockname()[1]
    assert answer_to(f"GET http://127.0.0.1:{port}/a HTTP/1.1").startswith(b"HTTP/1.1 502 ")
    assert answer_to(f"CONNECT 127.0.0.1:{port} HTTP/1.1").startswith(b"HTTP/1.1 502 ")
    assert capfd.readouterr().err.count("ffmpeg could not be connected: ConnectionRefusedError") == 2


def test_a_request_that_makes_no_sense(capfd):
    for line in ("GET", "GET http://[::1 HTTP/1.1", "CONNECT video.example:x HTTP/1.1"):
        assert answer_to(line).startswith(b"HTTP/1.1 502 ")
    assert capfd.readouterr().err.count("ffmpeg could not be connected: ValueError") == 3


def test_an_error_nobody_expected_ends_only_that_connection(monkeypatch, capfd):
    def fails(host, port):
        raise RuntimeError("no idea")

    with monkeypatch.context() as patch:
        patch.setattr(ad, "_connect", fails)
        assert answer_to("GET http://video.example/ HTTP/1.1") == b""
    said = capfd.readouterr()
    assert "a connection of ffmpeg ended: RuntimeError('no idea')" in said.err and said.out == ""
    monkeypatch.delenv(ad.SETTING)
    assert answer_to("GET http://127.0.0.2/ HTTP/1.1").startswith(b"HTTP/1.1 403 "), "the next one is served"


@pytest.mark.parametrize("sent", [b"GET http://video.example/ HTTP/1.1\r\nA: b", b"A" * 3_000_000])
def test_a_request_without_an_end(sent):
    place, _ = to_gateway(ad._gateway(""))
    with socket.create_connection(place, timeout=30) as ffmpeg:
        try:
            ffmpeg.sendall(sent)
            if len(sent) < 1_000_000:
                ffmpeg.shutdown(socket.SHUT_WR)
            answer = ffmpeg.recv(1)
        except ConnectionError:  # closed before all of it was sent
            answer = b""
    assert answer == b""


def test_a_name_that_leads_nowhere(monkeypatch):
    def unknown(*args, **kwargs):
        raise socket.gaierror(socket.EAI_NONAME, "unknown")

    monkeypatch.setattr(socket, "getaddrinfo", unknown)
    ad.check_address("video.example")  # whoever opens it says what is wrong
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [])
    with pytest.raises(OSError, match="no address for video.example"):
        ad._connect("video.example", 80)
    for no_address in ("1.2.3.256", "1.2.3.4.5", "", "x"):
        assert ad._address(no_address) is None
    # macOS takes a number that is too large for the last address of all, which no link may lead to.
    too_large = ad._address("0x1ffffffff")
    assert too_large is None if sys.platform != "darwin" else ad.internal(too_large)


@pytest.mark.parametrize(
    "program, passes",
    [
        (["rtmpdump", "-r", "rtmp://example.com/a"], False), (["/opt/PhantomJS.exe", "a.js"], False), (["curl", "https://example.com/"], False),
        (["C:\\bin\\ffmpeg.EXE", "-i", "rtmp://example.com/a"], False), (["ffmpeg", "-i", "file:/a", "-i", "tcp:a.example:80"], False),
        (["/usr/bin/ffmpeg", "-y", "-i", "file:/a b.mp4", "-metadata", "a=http://b"], True), (["ffprobe", "file:/a.mp4"], True), (["ffprobe", "file://a/b.mp4"], True),
        (["ffmpeg", "-i", "C:\\a.mp4", "-i", "//host/a"], True), (["ffprobe", "-i", "http://example.com/a"], False),
        (["ffmpeg-linux-x86_64-v9.0.2", "-headers", "Referer: https://a/", "-i", "https://example.com/a"], True), (["deno", "run", "-"], True),
    ],
)
def test_programs(program, passes):
    """Once as a list and once as the one string Windows makes of it, where the program can be missing."""
    for form in ((program[0], program), (None, subprocess.list2cmdline(program))):
        env = {"no_proxy": "example.com"}
        try:
            ad._check_program(*form, None, env)
            assert passes
        except ad.OwnConnections as exc:
            assert not passes and "Save the video yourself" in ad.explain([exc])
        assert ("no_proxy" not in env) == ("https://example.com/a" in program)


def test_ffmpeg_without_an_environment_to_change():
    with pytest.raises(ad.OwnConnections):
        ad._check_program("ffmpeg", ["ffmpeg", "-i", "https://example.com/a"], None, None)


def test_a_stream_only_another_protocol_offers(media_site, tmp_path):  # noqa: F811
    media_site.pages["a"] = lambda ie, base: {
        "id": "a", "title": "a", "url": "rtmp://video.example/a", "ext": "flv", "protocol": "rtmp_ffmpeg",
    }
    error = fails(tmp_path, media_site.page("a"))
    assert error.kind == "UNCHECKED_PROGRAM" and "use watch_file" in str(error) and error.advice == str(error)


def test_a_program_yt_dlp_starts(monkeypatch):
    dl.import_yt_dlp()
    monkeypatch.setenv(ad.SETTING, "")
    assert yt_dlp.utils.Popen.run([sys.executable, "-c", "print(1)"], stdout=subprocess.PIPE)[0].strip() == b"1"
    with pytest.raises(ad.OwnConnections):
        yt_dlp.utils.Popen.run([sys.executable, "-c", "print(1)", "rtmp://example.com"])
    assert subprocess.run([sys.executable, "-c", "print(1)", "rtmp://example.com"], capture_output=True).returncode == 0
    monkeypatch.setenv(ad.SETTING, "all")
    assert yt_dlp.utils.Popen.run([sys.executable, "-c", "print(1)", "rtmp://example.com"], stdout=subprocess.PIPE)[0]
