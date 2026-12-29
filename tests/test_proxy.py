"""Proxy settings that hold no valid address (proxy.py): the fixed message, and no part of the password in it,
in the log or in a traceback."""

import http.server
import sys
import threading
import traceback
import types
from urllib.error import HTTPError
from urllib.parse import urlsplit

import anyio
import pytest
import yt_dlp
from mcp.server.mcpserver.exceptions import ToolError
from urllib3.util import parse_url
from yt_dlp.networking.exceptions import CertificateVerifyError, RequestError

from reel_lens import doctor, models, newer, server
from reel_lens import download as dl
from reel_lens.config import Settings
from reel_lens.proxy import PROXY_UNREADABLE, _readable, unreadable_proxy

ASK = newer._ask  # conftest.py replaces it for all other tests

SECRETS = ("Geheim", "wort", "port=1)")  # the last one: the digits before the slash, taken for a port
# Nothing listens on port 1 and 9 of this machine, and no address here needs a name looked up.
MISSPELLED = {
    "slash": "http://eva:Geheim/wort@127.0.0.1:9",
    "hash": "http://eva:Geheim#wort@127.0.0.1:9",
    "question-mark": "http://eva:Geheim?wort@127.0.0.1:9",
    "backslash": "http://eva:Geheim\\wort@127.0.0.1:9",
    "full-width-slash": "http://eva:Geheim\uff0fwort@127.0.0.1:9",  # Python counts it as a slash and quotes the address
    "slash-after-digits": "http://127.0.0.1:1/Geheimwort@127.0.0.1:9",
    "backslash-after-digits": "http://127.0.0.1:1\\Geheimwort@127.0.0.1:9",
    "windows-domain": "http://127.0.0.1\\eva:Geheimwort@127.0.0.1:9",  # yt-dlp takes the domain for the host
    "bracket": "http://eva:Geheim[wort@127.0.0.1:9",
    "port": "http://eva:Geheimwort@127.0.0.1:Geheim",
    "no-host": "http://eva:Geheimwort@",
    "no-scheme": "eva:Geheim/wort@127.0.0.1:9",
    "socks": "socks5://eva:Geheim/wort@127.0.0.1:9",
    "other-scheme": "ftp://eva:Geheimwort@127.0.0.1:9",
}


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("REEL_LENS_CACHE", str(tmp_path / "cache"))
    return tmp_path / "cache"


def shown(error: BaseException, capsys) -> str:
    """All that is left of a failure: the message, the log and the traceback the MCP SDK writes."""
    return "\n".join([str(error), capsys.readouterr().err, "".join(traceback.format_exception(error))])


@pytest.mark.parametrize(
    "address",
    [
        "http://127.0.0.1:8080",
        "HTTP://proxy.example",
        "proxy.example:3128",
        "eva:wort@proxy.example:3128",
        "https://eva:w%2Frt@proxy.example:3128/",
        "http://eva:w@rt@proxy.example:3128",
        "http://DOMAIN%5Ceva:w rt@proxy.example:3128",
        "http://eva:wört@proxy.example:3128",
        "socks5h://127.0.0.1:1080",
        "http://[::1]:8080",
        "http://eva:wort@[fe80::1%eth0]:8080",
    ],
)
def test_addresses_that_are_fine(monkeypatch, address):
    monkeypatch.setenv("HTTPS_PROXY", address)
    assert not unreadable_proxy()


@pytest.mark.parametrize(
    "address",
    [*MISSPELLED.values(), "eva:Geheim\uff0fwort@127.0.0.1:9", "http://DOMAIN\\proxy:80"]
    + ["http://", "http://:8080", "http://a:70000", "http://a b:80"],
)
@pytest.mark.parametrize("setting", ["HTTPS_PROXY", "http_proxy", "ALL_PROXY"])
def test_addresses_that_are_none(monkeypatch, setting, address):
    monkeypatch.setenv(setting, address)
    assert unreadable_proxy()


def test_every_parser_reads_a_valid_address_alike():
    """The check must not call an address valid that another parser cuts at a character it does not know about."""
    characters = [chr(number) for number in (*range(0x3100), *range(0xFE00, 0x10000))]
    for shape in ("http://eva:Geheim{}wort@127.0.0.1:9", "http://eva:12{}wort@127.0.0.1:9", "http://e{}va:12@127.0.0.1:9"):
        valid = [address for address in map(shape.format, characters) if _readable(address)]
        assert len(valid) > 12000
        for address in valid:
            ours, theirs = urlsplit(address), parse_url(address)
            assert (ours.hostname, ours.port) == (theirs.host, theirs.port) == ("127.0.0.1", 9), ascii(address)


def test_settings_that_are_no_proxy_do_not_count(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "localhost,[::1]")
    monkeypatch.setenv("OTHER_TOOL_PROXY", "http://eva:Geheim/wort@")
    assert not unreadable_proxy()


@pytest.mark.parametrize("address", MISSPELLED.values(), ids=MISSPELLED)
def test_a_video_download_names_the_setting_and_no_part_of_it(cache_dir, monkeypatch, capsys, address):
    monkeypatch.setenv("HTTPS_PROXY", address)
    with pytest.raises(ToolError) as err:
        server.watch_video("https://videos.invalid/clip.mp4")
    assert str(err.value) == PROXY_UNREADABLE
    text = shown(err.value, capsys)
    assert not [word for word in SECRETS if word in text]
    assert not list((cache_dir / "videos").glob(f"{dl.WORK_PREFIX}*"))


@pytest.mark.parametrize("name", ["port", "no-host"])
def test_a_model_download_names_the_setting_and_no_part_of_it(tmp_path, monkeypatch, capsys, name):
    monkeypatch.setenv("HTTPS_PROXY", MISSPELLED[name])
    with pytest.raises(models.ModelDownloadError) as err:
        models.ensure_model("small", tmp_path)
    assert str(err.value) == PROXY_UNREADABLE
    text = shown(err.value, capsys)
    assert not [word for word in SECRETS if word in text]
    assert "attempt 1" not in text  # another attempt would read the same setting


def test_a_model_download_goes_on_with_a_password_urllib_can_read(tmp_path, monkeypatch, capsys):
    """urllib takes a / in the password. A proxy that is down for a moment gets its other attempts."""
    monkeypatch.setenv("HTTPS_PROXY", MISSPELLED["slash"])
    with pytest.raises(models.ModelDownloadError, match="kept stalling"):
        models.ensure_model("small", tmp_path, models.FetchPolicy(attempts=2))
    text = capsys.readouterr().err
    assert "attempt 2" in text and not [word for word in SECRETS if word in text]


@pytest.fixture
def strict_proxy(monkeypatch):
    """A proxy that opens no connection, as a company or cloud network has for what it doesn't allow. It answers with
    `strict_proxy.code` and keeps what it was asked for."""
    asked = types.SimpleNamespace(code=403, servers=[])

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_CONNECT(self):
            asked.servers.append(self.path)
            self.send_response(asked.code, "Blocked by the rules of Example Ltd")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as site:
        threading.Thread(target=site.serve_forever, daemon=True).start()
        for name in ("NO_PROXY", "no_proxy"):  # some development environments exempt PyPI
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{site.server_port}")
        yield asked
        site.shutdown()


@pytest.mark.parametrize("model", ["small", "acme/own"])  # one with a known list of files, one that asks for it first
@pytest.mark.parametrize(("code", "words"), [
    (403, "doesn't allow the download of the Whisper model: its proxy refused the connection (HTTP 403)"),
    (451, "its proxy refused the connection (HTTP 451)"),
    (407, "wants a user name and a password (HTTP 407)"),
])
def test_a_network_that_does_not_allow_the_download_is_named_at_once(strict_proxy, tmp_path, capsys, model, code, words):
    """It was asked twelve times, and then the connection was called too slow."""
    strict_proxy.code = code
    with pytest.raises(models.ModelDownloadError) as err:
        models.ensure_model(model, tmp_path)
    assert strict_proxy.servers == ["huggingface.co:443"]
    assert words in str(err.value) and "slow" not in str(err.value) and "Example" not in str(err.value)
    assert ("huggingface.co and *.hf.co" in str(err.value)) == (code != 407)
    assert "attempt" not in capsys.readouterr().err


def test_the_server_to_allow_is_the_one_of_the_mirror(strict_proxy, tmp_path, monkeypatch):
    monkeypatch.setenv("HF_ENDPOINT", "https://mirror.example")
    with pytest.raises(models.ModelDownloadError, match="to allow the server HF_ENDPOINT names, or"):
        models.ensure_model("small", tmp_path)
    assert strict_proxy.servers == ["mirror.example:443"]


@pytest.mark.parametrize(("target", "words"), [
    ("https://cas-bridge.xethub.hf.co/file", "to allow huggingface.co and *.hf.co, or"),
    ("https://files.example/file", "to allow the server the files come from (its name is in reel-lens's log), or"),
])
def test_the_server_to_allow_is_the_one_that_was_refused(strict_proxy, web, tmp_path, monkeypatch, capsys, target, words):
    """A mirror the network allows sends every file on to a server it doesn't."""
    monkeypatch.setenv("HF_ENDPOINT", web)
    monkeypatch.setattr(_Hub, "sends_on_to", target)
    with pytest.raises(models.ModelDownloadError) as err:
        models.ensure_model("small", tmp_path)
    host = urlsplit(target).hostname
    assert strict_proxy.servers == [f"{host}:443"]
    assert words in str(err.value) and "example" not in str(err.value)
    assert ("doesn't allow files.example," in capsys.readouterr().err) == (host == "files.example")


def test_a_network_that_does_not_allow_pypi_is_not_told_of_a_model(strict_proxy, tmp_path, capsys):
    """The question for a newer reel-lens goes the same way."""
    ASK(Settings(cache_dir=tmp_path))
    told = capsys.readouterr().err
    assert strict_proxy.servers == ["pypi.org:443"]
    assert "could not ask PyPI for the newest reel-lens" in told and "403" in told
    assert "Whisper" not in told and "huggingface" not in told


@pytest.mark.parametrize("model", ["small", "acme/own"])
@pytest.mark.parametrize("code", [404, 408, 425, 429, 502, 503])
def test_a_proxy_that_does_not_get_through_just_now_is_asked_again(strict_proxy, tmp_path, model, code):
    strict_proxy.code = code
    with pytest.raises(models.ModelDownloadError, match=rf"Tunnel connection failed: {code}\)") as err:
        models.ensure_model(model, tmp_path, models.FetchPolicy(attempts=3))
    assert len(strict_proxy.servers) == (3 if model == "small" else 1)  # the list of files is asked for once
    assert "allow" not in str(err.value) and "Example" not in str(err.value)


class _Hub(http.server.BaseHTTPRequestHandler):
    sends_on_to = ""  # for every file

    def do_GET(self):
        self.send_response(302 if self.path == "/redirect" or self.sends_on_to else 404)
        self.send_header("Location", self.sends_on_to or "http://[::1/no-address")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def web():
    """Answers /redirect with a redirect to something that is no address, everything else with 404."""
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Hub) as site:
        threading.Thread(target=site.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{site.server_port}"
        site.shutdown()


def test_the_hub_s_answers_are_not_blamed_on_the_proxy(web, monkeypatch):
    with pytest.raises(ValueError, match="Invalid IPv6 URL"):
        models._open(f"{web}/redirect", 5)
    monkeypatch.setenv("HTTPS_PROXY", MISSPELLED["slash"])
    with pytest.raises(HTTPError):
        models._open(f"{web}/gone", 5)


def test_the_server_s_log_shows_no_part_of_it(cache_dir, monkeypatch, tmp_path):
    """The real server over stdio: the MCP SDK logs the traceback of an error a tool did not expect."""
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    for name, value in {"HTTPS_PROXY": MISSPELLED["slash"], "REEL_LENS_CACHE": str(cache_dir)}.items():
        monkeypatch.setenv(name, value)
    log = tmp_path / "log.txt"

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "reel_lens"], env=dict(dl.os.environ))
        with log.open("w", encoding="utf-8") as errlog:
            async with stdio_client(params, errlog=errlog) as (read, write), ClientSession(read, write) as session:
                await session.initialize()
                return await session.call_tool("watch_video", {"url": "https://videos.invalid/clip.mp4"})

    answer = anyio.run(run)
    assert answer.is_error and answer.content[0].text.endswith(PROXY_UNREADABLE)
    text = log.read_text(encoding="utf-8")
    assert not [word for word in SECRETS if word in text]


def test_yt_dlp_s_messages_are_left_out_while_a_setting_is_misspelled(monkeypatch, capsys):
    logger = dl._StderrLogger()
    logger.warning("the site is slow")
    assert "the site is slow" in capsys.readouterr().err
    monkeypatch.setenv("HTTPS_PROXY", MISSPELLED["slash"])
    logger.warning("Failed to parse: 'eva:Geheim'")
    logger.error("Failed to parse: 'eva:Geheim'")
    text = capsys.readouterr().err
    assert text.count(PROXY_UNREADABLE) == 2 and "Geheim" not in text


@pytest.mark.parametrize("address", ["http://127.0.0.1:1", "http://eva:Geheimwort@127.0.0.1:1"])
def test_the_answer_does_not_name_a_proxy_that_is_down(cache_dir, monkeypatch, address):
    """The first address could be a user name and the start of a password, with the host left out. The log on this
    computer still names the host, which helps to find the wrong setting."""
    monkeypatch.setenv("HTTPS_PROXY", address)
    with pytest.raises(ToolError) as err:
        server.watch_video("https://videos.invalid/clip.mp4")
    assert str(err.value) == dl.NETWORK_HINTS["PROXY_ERROR"]
    assert "127.0.0.1" not in "".join(traceback.format_exception(err.value))


@pytest.mark.parametrize("proxy", ["http://eva:4821", None])
def test_a_failed_connection_names_the_host_only_without_a_proxy(cache_dir, monkeypatch, proxy):
    def fail(self, url, download=True, **kwargs):
        raise yt_dlp.utils.DownloadError("ERROR: HTTPSConnection(host='eva', port=4821): Connection to eva timed out")

    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", fail)
    if proxy:
        monkeypatch.setenv("HTTPS_PROXY", proxy)
    with pytest.raises(dl.DownloadError) as err:
        dl.download("https://videos.invalid/clip.mp4", Settings.from_env())
    assert err.value.kind == "NETWORK_TIMEOUT"
    assert err.value.advice == dl.NETWORK_HINTS["NETWORK_TIMEOUT"]
    assert ("eva" in err.value.quote, "eva" in str(err.value)) == (not proxy, not proxy)


@pytest.mark.parametrize("name", ["slash", None])
def test_an_answer_of_the_site_is_not_blamed_on_the_proxy(web, cache_dir, monkeypatch, name):
    """A wrong HTTPS_PROXY does no harm to a link that needs none."""
    monkeypatch.setenv("HTTPS_PROXY", MISSPELLED.get(name, "http://127.0.0.1:9"))
    with pytest.raises(dl.DownloadError) as err:
        dl.download(f"{web}/gone.mp4", Settings.from_env())
    assert err.value.kind == "VIDEO_UNAVAILABLE" and "404" in err.value.quote


def test_only_a_failed_request_is_blamed_on_the_proxy(monkeypatch):
    failed = RequestError("no connection")
    assert not dl._proxy_unreadable(failed)
    monkeypatch.setenv("HTTPS_PROXY", MISSPELLED["slash"])
    assert dl._proxy_unreadable(failed)
    assert not dl._proxy_unreadable(CertificateVerifyError(cause=ValueError("not trusted")))
    assert not dl._proxy_unreadable(dl.DownloadError("something else"))


def test_subtitles_of_the_site_name_the_setting_and_no_part_of_it(cache_dir, monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("HTTPS_PROXY", MISSPELLED["slash"])
    with dl.site_reader(tmp_path, Settings.from_env()) as read:
        with pytest.raises(ValueError) as err:
            read("https://videos.invalid/en.vtt", {}, 1000)
    assert str(err.value) == PROXY_UNREADABLE
    assert "Geheim" not in shown(err.value, capsys)


def test_the_doctor_says_that_the_setting_is_wrong(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", MISSPELLED["slash"])
    assert doctor.check_network(hosts=()) == [(doctor.FAIL, "proxy", PROXY_UNREADABLE)]
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    assert doctor.check_network(hosts=())[0][:2] == (doctor.OK, "proxy")
