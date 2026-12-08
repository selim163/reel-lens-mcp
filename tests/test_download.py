import contextlib
import functools
import hashlib
import http.server
import io
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import warnings
from pathlib import Path

import pytest
from hypothesis import example, given, strategies as st
from hypothesis import settings as hypothesis_settings

from reel_lens import download as dl
from reel_lens.config import Settings

# A made-up cookie for the local test site; no real cookies anywhere in the tests.
COOKIE_FILE = "# Netscape HTTP Cookie File\n127.0.0.1\tFALSE\t/\tFALSE\t4102444800\tfromfile\tfile-value\n"


@pytest.mark.parametrize("url", ["", "ftp://x/y", "file:///etc/passwd", "instagram.com/reel/x", "https://"])
def test_validate_url_rejects(url):
    with pytest.raises(dl.DownloadError):
        dl.validate_url(url)


def test_validate_url_accepts_and_strips():
    assert dl.validate_url("  https://www.instagram.com/reel/abc/ ") == "https://www.instagram.com/reel/abc/"


def test_valid_ipv6_link_keeps_port_query_and_fragment():
    url = "http://[::1]:8080/clip?q=two%20words#t=2"
    assert dl.validate_url(url) == url


def test_first_entry():
    single = {"id": "a"}
    assert dl.first_entry(single) is single
    assert dl.first_entry({"_type": "playlist", "entries": [None, {"id": "b"}]}) == {"id": "b"}
    with pytest.raises(dl.DownloadError):
        dl.first_entry({"_type": "playlist", "entries": []})


def test_pick_filepath():
    assert dl.pick_filepath({"requested_downloads": [{"filepath": "a.mp4"}]}) == Path("a.mp4")
    assert dl.pick_filepath({"_filename": "b.mp4"}) == Path("b.mp4")
    assert dl.pick_filepath({}) is None


@pytest.mark.parametrize("message", ["HTTP Error 429", "Too Many Requests", "rate-limit reached", "rate limited"])
def test_rate_limit_suggests_waiting_without_credentials(message):
    hint = dl.explain_download_error(message)
    assert "wait" in hint.lower()
    assert "COOKIES" not in hint


def test_ambiguous_rate_limit_and_login_explains_both():
    hint = dl.explain_download_error("rate-limit reached or login required")
    assert "wait" in hint.lower()
    assert "If the site requires" in hint
    assert "REEL_LENS_COOKIES_FROM_BROWSER" in hint


def test_explain_download_error_adds_hints():
    login = dl.explain_download_error("ERROR: [Instagram] abc: Requested content is not available, rate-limit reached or login required")
    assert login.startswith("[Instagram]")
    assert "REEL_LENS_COOKIES_FROM_BROWSER" in login
    assert "watch_file" in dl.explain_download_error("ERROR: Unsupported URL: https://example.com")


@pytest.mark.parametrize(
    "message",
    [
        "ERROR: unable to open for writing: [Errno 13] Permission denied: 'videos/Generic-reel.mp4.part'",
        "ERROR: unable to write data: [Errno 28] No space left on device",
        "ERROR: Unable to create directory: [Errno 30] Read-only file system: 'videos'",
    ],
)
def test_write_failures_point_to_the_download_folder(message):
    explained = dl.explain_download_error(message)
    assert explained.startswith(message.removeprefix("ERROR: "))
    assert "REEL_LENS_CACHE" in explained
    assert "watch_file" in explained


def test_options_keep_stdout_clean_and_pass_cookies(tmp_path, capsys):
    (tmp_path / "c.txt").write_bytes(COOKIE_FILE.encode())
    settings = Settings(cache_dir=tmp_path, cookies_from_browser="firefox", cookies_file=tmp_path / "c.txt")
    opts = dl.build_options(settings, tmp_path)
    assert opts["cookiesfrombrowser"] == ("firefox",)
    # A copy in memory, never the path: yt-dlp writes cookies back into whatever it was given.
    assert isinstance(opts["cookiefile"], io.StringIO)
    assert opts["cookiefile"].read() == COOKIE_FILE
    assert opts["quiet"] and opts["noprogress"]
    assert not opts.get("remote_components"), "yt-dlp must not fetch solver code at runtime"
    assert opts.get("ffmpeg_location"), "ffmpeg should be found via PATH or imageio-ffmpeg"
    opts["logger"].warning("w")
    opts["logger"].info("i")
    out = capsys.readouterr()
    assert out.out == ""
    assert "[yt-dlp] w" in out.err


def test_downloads_keep_their_download_time(tmp_path):
    """Without this yt-dlp copies the server's Last-Modified date and fresh files look old."""
    assert dl.build_options(Settings(cache_dir=tmp_path), tmp_path)["updatetime"] is False


def test_cleanup_removes_only_old_videos(tmp_path):
    import os
    import time

    folder = tmp_path / "videos"
    folder.mkdir()
    old, fresh, partial = folder / "old.mp4", folder / "fresh.mp4", folder / "old.mp4.part"
    for item in (old, fresh, partial):
        item.write_bytes(b"x")
    two_days_ago = time.time() - 48 * 3600
    os.utime(old, (two_days_ago, two_days_ago))
    os.utime(partial, (two_days_ago, two_days_ago))

    assert dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=0)) == 0
    assert dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=24)) == 2
    assert sorted(p.name for p in folder.iterdir()) == ["fresh.mp4"]
    assert dl.cleanup_videos(Settings(cache_dir=tmp_path / "missing")) == 0


def test_keep_hours_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("REEL_LENS_CACHE", str(tmp_path))
    monkeypatch.setenv("REEL_LENS_KEEP_HOURS", "0")
    assert Settings.from_env().keep_hours == 0
    monkeypatch.setenv("REEL_LENS_KEEP_HOURS", "-1")
    with pytest.raises(ValueError, match="REEL_LENS_KEEP_HOURS"):
        Settings.from_env()


def test_find_ffmpeg_falls_back_to_imageio(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    path = dl.find_ffmpeg()
    assert path and Path(path).is_file()


def test_youtube_challenge_solver_matches_yt_dlp():
    """yt-dlp solves YouTube's JavaScript challenges with Deno and the scripts in yt-dlp-ejs.

    Without that package (or with another version of it) yt-dlp reports "n challenge solving
    failed" even when Deno is installed. yt-dlp[default] pins the version this yt-dlp expects.
    """
    import hashlib

    import yt_dlp_ejs.yt.solver as solver
    from yt_dlp.extractor.youtube.jsc._builtin import vendor  # the scripts this yt-dlp accepts

    def sha3(code: str) -> str:
        return hashlib.sha3_512(code.encode()).hexdigest()

    assert sha3(solver.core()) == vendor.HASHES["yt.solver.core.min.js"]
    assert sha3(solver.lib()) == vendor.HASHES["yt.solver.lib.min.js"]


@pytest.fixture
def local_site(clip, tmp_path, monkeypatch):
    root = tmp_path / "site"
    root.mkdir()
    shutil.copy(clip, root / "reel.mp4")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    handler.log_message = lambda *args, **kwargs: None
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def test_download_direct_link_end_to_end(local_site, tmp_path):
    settings = Settings(cache_dir=tmp_path / "cache")
    meta = dl.download(f"{local_site}/reel.mp4", settings)
    assert meta.path.is_file()
    assert meta.path.parent == settings.cache_dir / "videos"
    assert meta.site == "Generic"
    again = dl.download(f"{local_site}/reel.mp4", settings)
    assert again.path == meta.path


def test_download_reports_http_errors(local_site, tmp_path):
    with pytest.raises(dl.DownloadError) as err:
        dl.download(f"{local_site}/missing.mp4", Settings(cache_dir=tmp_path))
    assert "404" in str(err.value)


def test_download_enforces_duration_limit(local_site, tmp_path, monkeypatch):
    import yt_dlp

    original = yt_dlp.YoutubeDL.extract_info

    def long_video(self, url, download=True, **kwargs):
        info = original(self, url, download=download, **kwargs)
        info["duration"] = 3600
        return info

    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", long_video)
    with pytest.raises(dl.DownloadError, match="limit is 20 minutes"):
        dl.download(f"{local_site}/reel.mp4", Settings(cache_dir=tmp_path))


def _no_fetch(monkeypatch):
    import yt_dlp

    def fetch(*_args, **_kwargs):
        pytest.fail("the download folder must be checked before anything is fetched")

    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", fetch)


@pytest.mark.parametrize("blocked", ["videos", "cache"])
def test_unusable_download_folder_is_explained_before_fetching(tmp_path, monkeypatch, blocked):
    """Regression: a download folder that could not be created gave a bare OS error with no way out."""
    _no_fetch(monkeypatch)
    cache = tmp_path / "cache"
    if blocked == "videos":
        cache.mkdir()
    (cache / "videos" if blocked == "videos" else cache).write_text("not a folder", encoding="utf-8")

    with pytest.raises(dl.DownloadError) as err:
        dl.download("https://example.invalid/reel.mp4", Settings(cache_dir=cache))

    message = str(err.value)
    assert str(cache / "videos") in message
    assert "REEL_LENS_CACHE" in message
    assert "watch_file" in message


@pytest.mark.skipif(sys.platform == "win32", reason="folder permissions are ACLs on Windows")
@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root may write to read-only folders")
def test_read_only_download_folder_is_explained_before_fetching(tmp_path, monkeypatch):
    """Regression: a download folder without write permission failed only after fetching the page,
    with yt-dlp's bare "unable to open for writing"."""
    _no_fetch(monkeypatch)
    videos = tmp_path / "cache" / "videos"
    videos.mkdir(parents=True)
    videos.chmod(0o555)
    try:
        with pytest.raises(dl.DownloadError) as err:
            dl.download("https://example.invalid/reel.mp4", Settings(cache_dir=tmp_path / "cache"))
    finally:
        videos.chmod(0o755)

    message = str(err.value)
    assert str(videos) in message
    assert "REEL_LENS_CACHE" in message


def test_failed_cleanup_does_not_block_a_download(tmp_path, monkeypatch, capsys):
    def unreadable(_settings):
        raise PermissionError("cannot list the folder")

    monkeypatch.setattr(dl, "cleanup_videos", unreadable)
    settings = Settings(cache_dir=tmp_path / "cache")

    assert dl.prepare_download_folder(settings) == settings.cache_dir / "videos"
    captured = capsys.readouterr()
    assert not captured.out
    assert "cache cleanup skipped: cannot list the folder" in captured.err


def test_stdout_untouched_during_download(local_site, tmp_path, capfd):
    dl.download(f"{local_site}/reel.mp4", Settings(cache_dir=tmp_path))
    assert capfd.readouterr().out == "", "anything on stdout would corrupt the MCP stdio stream"
    sys.stdout.flush()


PROBE_PLUGIN = """
from pathlib import Path
Path({marker!r}).write_text("loaded")
"""


def _run_python(code: str, plugin_dir: Path) -> None:
    """A fresh interpreter, because yt-dlp loads plugins only once per process."""
    import os
    import subprocess

    env = {k: v for k, v in os.environ.items() if k != "YTDLP_NO_PLUGINS"}
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(plugin_dir), env.get("PYTHONPATH")]))
    subprocess.run([sys.executable, "-c", code], env=env, check=True, timeout=120)


def test_yt_dlp_plugins_are_never_loaded(local_site, tmp_path):
    """yt-dlp runs plugin code from its config folders and sys.path; reel-lens must not."""
    plugin_dir = tmp_path / "plugins"
    package = plugin_dir / "yt_dlp_plugins" / "extractor"
    package.mkdir(parents=True)
    marker = tmp_path / "plugin-ran.txt"
    (package / "reel_lens_probe.py").write_text(PROBE_PLUGIN.format(marker=str(marker)))

    # Control: plain yt-dlp loads the probe, so the check below can see a loaded plugin.
    _run_python("import yt_dlp; yt_dlp.YoutubeDL({'quiet': True})", plugin_dir)
    assert marker.read_text() == "loaded", "this yt-dlp no longer finds plugins on sys.path; update the probe"
    marker.unlink()

    code = (
        "from pathlib import Path\n"
        "from reel_lens import download as dl\n"
        "from reel_lens.config import Settings\n"
        f"meta = dl.download({local_site + '/reel.mp4'!r}, Settings(cache_dir=Path({str(tmp_path / 'cache')!r})))\n"
        "assert meta.path.is_file()\n"
    )
    _run_python(code, plugin_dir)
    assert not marker.exists(), "a yt-dlp plugin ran inside reel-lens"


# --- cookies (REEL_LENS_COOKIES_FILE, REEL_LENS_COOKIES_FROM_BROWSER) ---


def _serve(handler, monkeypatch) -> tuple[str, http.server.ThreadingHTTPServer]:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{httpd.server_address[1]}", httpd


@pytest.fixture
def cookie_site(clip, tmp_path, monkeypatch):
    """Serves the clip like a site that logs you in: records each request's cookies and sets a new one."""
    root = tmp_path / "site"
    root.mkdir()
    shutil.copy(clip, root / "reel.mp4")
    seen: list[str] = []

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(root), **kwargs)

        def log_message(self, *args):
            pass

        def end_headers(self):
            seen.append(self.headers.get("Cookie") or "")
            self.send_header("Set-Cookie", "fromsite=new; Path=/; Max-Age=3600")
            super().end_headers()

    url, httpd = _serve(Handler, monkeypatch)
    yield url, seen
    httpd.shutdown()


def _write_cookie_file(path: Path) -> tuple[bytes, int]:
    path.write_bytes(COOKIE_FILE.encode())
    return hashlib.sha256(path.read_bytes()).digest(), path.stat().st_mtime_ns


def test_cookie_file_is_read_but_never_written(cookie_site, tmp_path):
    """Regression: given the path, yt-dlp rewrote the user's cookies.txt after every download."""
    site, seen = cookie_site
    cookies = tmp_path / "cookies.txt"
    digest, mtime = _write_cookie_file(cookies)

    dl.download(f"{site}/reel.mp4", Settings(cache_dir=tmp_path / "cache", cookies_file=cookies))

    assert any("fromfile=file-value" in header for header in seen), "the file's cookies must reach the site"
    assert hashlib.sha256(cookies.read_bytes()).digest() == digest
    assert cookies.stat().st_mtime_ns == mtime


def test_missing_cookie_file_is_refused_and_not_created(tmp_path, monkeypatch):
    """Regression: yt-dlp created a missing cookies file, so a typo in the path went unnoticed."""
    _no_fetch(monkeypatch)
    missing = tmp_path / "cookeis.txt"
    with pytest.raises(dl.DownloadError) as err:
        dl.download("https://www.example.com/v/1", Settings(cache_dir=tmp_path / "cache", cookies_file=missing))
    message = str(err.value)
    assert message.startswith(f"The cookies file {missing} (REEL_LENS_COOKIES_FILE) does not exist.")
    assert not missing.exists()


@pytest.mark.parametrize("kind", ["folder", "not text"])
def test_unreadable_cookie_file_is_explained(tmp_path, monkeypatch, kind):
    _no_fetch(monkeypatch)
    target = tmp_path / "cookies.txt"
    if kind == "folder":
        target.mkdir()
    else:
        target.write_bytes(b"\xff\xfe\x00binary\x00\x9c")
    with pytest.raises(dl.DownloadError) as err:
        dl.download("https://www.example.com/v/1", Settings(cache_dir=tmp_path / "cache", cookies_file=target))
    assert str(err.value).startswith(f"The cookies file {target} (REEL_LENS_COOKIES_FILE)")


BROWSER_SECRET = "made-up-bank-session"


def _fake_firefox(home: Path, monkeypatch) -> list[Path]:
    """A Firefox profile with made-up cookies wherever yt-dlp looks for one on Linux, macOS and Windows."""
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(home / "AppData" / "Local"))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    databases = []
    for root in (
        ".mozilla/firefox",
        ".config/mozilla/firefox",
        "Library/Application Support/Firefox/Profiles",
        "AppData/Roaming/Mozilla/Firefox/Profiles",
    ):
        profile = home / root / "test.default"
        profile.mkdir(parents=True)
        db = sqlite3.connect(profile / "cookies.sqlite")
        db.execute("PRAGMA user_version = 15")
        db.execute(
            "CREATE TABLE moz_cookies (host TEXT, name TEXT, value TEXT, path TEXT, expiry INTEGER,"
            " isSecure INTEGER, originAttributes TEXT)"
        )
        db.executemany(
            "INSERT INTO moz_cookies VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                ("127.0.0.1", "frombrowser", "browser-value", "/", 4102444800, 0, ""),
                (".bank.example", "SESSION", BROWSER_SECRET, "/", 4102444800, 1, ""),
            ],
        )
        db.commit()
        db.close()
        databases.append(profile / "cookies.sqlite")
    return databases


def test_browser_cookies_never_reach_the_disk(cookie_site, tmp_path, monkeypatch):
    """Regression: with both cookie settings yt-dlp wrote every cookie of the browser profile, for all
    sites and in plain text, into the user's cookies file."""
    site, seen = cookie_site
    databases = _fake_firefox(tmp_path / "home", monkeypatch)
    scratch = tmp_path / "temp"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    cookies = tmp_path / "cookies.txt"
    digest, mtime = _write_cookie_file(cookies)
    settings = Settings(cache_dir=tmp_path / "cache", cookies_from_browser="firefox", cookies_file=cookies)

    dl.download(f"{site}/reel.mp4", settings)

    assert any("fromfile=file-value" in h and "frombrowser=browser-value" in h for h in seen), (
        "both cookie sources must reach the site, otherwise this test checks nothing"
    )
    assert hashlib.sha256(cookies.read_bytes()).digest() == digest
    assert cookies.stat().st_mtime_ns == mtime
    leaked = [
        path
        for path in tmp_path.rglob("*")
        if path.is_file() and path not in databases and BROWSER_SECRET.encode() in path.read_bytes()
    ]
    assert leaked == []


# --- live streams ---


@pytest.fixture
def live_site(tmp_path, monkeypatch):
    """A local HLS live stream with no end: a window of three 2 s segments, a new one every 2 s."""
    from conftest import make_video

    segment = make_video(tmp_path / "segment.ts", seconds=2.0).read_bytes()
    started = time.monotonic()
    fetched: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path.startswith("/live.m3u8"):
                newest = int((time.monotonic() - started) / 2) + 3
                lines = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:2", f"#EXT-X-MEDIA-SEQUENCE:{newest - 3}"]
                for number in range(newest - 3, newest):
                    lines += ["#EXTINF:2.0,", f"segment{number}.ts"]
                body, kind = ("\n".join(lines) + "\n").encode(), "application/vnd.apple.mpegurl"
            else:
                fetched.append(self.path)
                body, kind = segment, "video/mp2t"
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    url, httpd = _serve(Handler, monkeypatch)
    yield f"{url}/live.m3u8", fetched
    httpd.shutdown()


def test_live_stream_is_refused_before_anything_is_recorded(live_site, tmp_path):
    """Regression: a live stream has no duration, so the length limit never applied and the download
    ran until the stream ended (hours), with a growing .part file."""
    url, fetched = live_site
    outcome: list[BaseException | None] = []

    def run():
        try:
            dl.download(url, Settings(cache_dir=tmp_path / "cache"))
            outcome.append(None)
        except BaseException as exc:  # noqa: BLE001 - handed to the test thread
            outcome.append(exc)

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(30)
    assert not worker.is_alive(), "the live stream was still downloading after 30 s"
    assert isinstance(outcome[0], dl.DownloadError)
    assert "live" in str(outcome[0]).lower()
    assert fetched == [], "no part of the stream may be downloaded"
    assert not list((tmp_path / "cache" / "videos").glob("*.part"))


def _pretend(monkeypatch, **fields):
    import yt_dlp

    original = yt_dlp.YoutubeDL.extract_info

    def extract_info(self, url, download=True, **kwargs):
        info = original(self, url, download=download, **kwargs)
        info.update(fields)
        return info

    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", extract_info)


@pytest.mark.parametrize(
    "fields, words",
    [
        ({"live_status": "is_live", "is_live": True, "duration": None}, "live stream"),
        ({"live_status": None, "is_live": True, "duration": None}, "live stream"),
        ({"live_status": "is_live", "is_live": True, "duration": 30}, "live stream"),
        ({"live_status": "is_upcoming", "duration": None}, "has not started"),
        ({"live_status": "post_live", "duration": None}, "still processing"),
        ({"live_status": "not_live", "is_live": True, "duration": 30}, "live stream"),
        ({"live_status": "was_live", "is_live": True, "duration": 30}, "live stream"),
    ],
)
def test_live_states_are_refused_before_downloading(local_site, tmp_path, monkeypatch, fields, words):
    _pretend(monkeypatch, **fields)
    with pytest.raises(dl.DownloadError, match=words):
        dl.download(f"{local_site}/reel.mp4", Settings(cache_dir=tmp_path))
    assert not list((tmp_path / "videos").glob("*.mp4"))


@pytest.mark.parametrize(
    "fields",
    [
        {"live_status": "post_live", "duration": 4.0},
        {"live_status": "was_live", "duration": None},
        {"live_status": "not_live", "is_live": False},
    ],
)
def test_finished_recordings_of_streams_still_download(local_site, tmp_path, monkeypatch, fields):
    _pretend(monkeypatch, **fields)
    assert dl.download(f"{local_site}/reel.mp4", Settings(cache_dir=tmp_path)).path.is_file()


# --- messages for mix-ups (links, paths, limits) ---


@pytest.mark.parametrize(
    "path",
    [
        r"C:\Users\me\Videos\clip.mp4",
        "C:/Users/me/Videos/clip.mp4",
        r"\\server\share\clip.mp4",
        "/home/me/clip.mp4",
        "~/clip.mp4",
        "./clip.mp4",
        "../clip.mp4",
        "file:///home/me/clip.mp4",
        "FILE:///home/me/clip.mp4",
        r'"C:\Users\me\Videos\clip.mp4"',
        "'/home/me/clip.mp4'",
        r"Videos\clip.mp4",
    ],
)
def test_local_path_points_to_watch_file(path):
    with pytest.raises(dl.DownloadError) as err:
        dl.validate_url(path)
    message = str(err.value)
    assert "This looks like a file on this computer: call watch_file" in message
    assert "add https://" not in message, "a path is not a link that only lacks https://"
    assert path not in message


@pytest.mark.parametrize(
    "link",
    ["www.example.com/reel/abc/", "example.com/v/123", "example.com:8080/v?x=1", "example.com?v=1", "localhost:8080/v"],
)
def test_link_without_scheme_asks_for_https(link):
    with pytest.raises(dl.DownloadError) as err:
        dl.validate_url(link)
    message = str(err.value)
    assert "add https:// in front" in message
    assert "watch_file" in message
    assert link not in message


def test_other_inputs_get_the_fitting_hint():
    relative = str(pytest.raises(dl.DownloadError, dl.validate_url, "videos/clip.mp4").value)
    assert "watch_file" in relative
    assert "add https://" not in relative
    other_scheme = str(pytest.raises(dl.DownloadError, dl.validate_url, "ftp://example.com/clip.mp4").value)
    assert "watch_file" not in other_scheme
    assert "add https://" not in other_scheme


@pytest.mark.parametrize(
    "duration, limit_s, expected",
    [
        (1210, 1200, "The video is 20 min 10 s long; the limit is 20 minutes"),
        (1200.4, 1200, "The video is 20 min 1 s long; the limit is 20 minutes"),
        (3600, 1200, "The video is 60 min long; the limit is 20 minutes"),
        (61, 60, "The video is 1 min 1 s long; the limit is 1 minute "),
    ],
)
def test_duration_limit_message_never_looks_equal(duration, limit_s, expected):
    """Regression: 1210 s against a 20 minute limit read "20 minutes long; the limit is 20 minutes"."""
    assert dl.duration_limit_message(duration, limit_s).startswith(expected)


def test_ffmpeg_hint_matches_the_bundled_ffmpeg():
    """Regression: the hint only said "winget install ffmpeg", though reel-lens brings its own ffmpeg."""
    hint = dl.explain_download_error("ERROR: ffmpeg exited with code 1")
    assert "reinstall reel-lens" in hint
    assert "imageio-ffmpeg" in hint
    assert "brew install ffmpeg" in hint


# --- cookies.txt lines yt-dlp would quote in its warnings and errors ---

FILE_SECRET = "made-up-file-secret"


@pytest.mark.parametrize(
    "bad_line",
    [
        f"127.0.0.1 FALSE / FALSE 4102444800 spaced {FILE_SECRET}\n",  # spaces instead of tabs
        f".wrong-flag.example\tFALSE\t/\tFALSE\t4102444800\tdot\t{FILE_SECRET}\n",  # dot without TRUE
        f"wrong-flag.example\tTRUE\t/\tFALSE\t4102444800\tdot\t{FILE_SECRET}\n",  # TRUE without dot
        f"127.0.0.1\tFALSE\t/\tFALSE\tnever\texpiry\t{FILE_SECRET}\n",  # expiry not a number
        f"  $dollar\t{FILE_SECRET}\n",  # indented: no comment for yt-dlp
        f"#HttpOnly_#HttpOnly_.a.example\tFALSE\t/\tFALSE\t0\tn\t{FILE_SECRET}\n",
        f"#HttpOnly_.a.example\tFALSE\t/\tFALSE\t0\tn\t{FILE_SECRET}\n",  # dot without TRUE behind the prefix
        f".a.example\ttrue\t/\tFALSE\t0\tlower\t{FILE_SECRET}\n",  # only TRUE in capitals counts
        f"127.0.0.1\tFALSE\t/\tFALSE\t{'9' * 400}\thuge\t{FILE_SECRET}\n",  # expiry too large for a float
        f"127.0.0.1\tFALSE\t/\tFALSE\t4102444800x\ttail\t{FILE_SECRET}\n",  # expiry with a tail
        f"127.0.0.1\tFALSE\t/\tFALSE\t4102444800\t{FILE_SECRET}\n",  # six fields
        f"127.0.0.1\tFALSE\t/\tFALSE\t0\tn\t{FILE_SECRET}\textra\n",  # eight fields
        f"127.0.0.1\tFALSE\t/\tFALSE\t0\teuro\t{FILE_SECRET}\u20ac\n",  # not Latin-1: the request would fail
    ],
)
def test_bad_cookie_lines_are_skipped_by_number_never_by_content(cookie_site, tmp_path, capfd, bad_line):
    """Regression: yt-dlp printed a malformed line, cookie value included, to stderr (kept in the MCP
    host's log files), and http.cookiejar put it into the error for the model."""
    site, seen = cookie_site
    cookies = tmp_path / "cookies.txt"
    cookies.write_bytes((COOKIE_FILE + bad_line).encode())

    meta = dl.download(f"{site}/reel.mp4", Settings(cache_dir=tmp_path / "cache", cookies_file=cookies))

    assert meta.path.is_file()
    assert any("fromfile=file-value" in header for header in seen), "the good line must still be used"
    output = capfd.readouterr()
    assert FILE_SECRET not in output.out + output.err
    assert "cookies file: skipped line 3, not in cookies.txt format" in output.err


@pytest.mark.parametrize(
    "content, kind",
    [
        (f'[{{"domain": ".a.example", "name": "n", "value": "{FILE_SECRET}"}}]', "a JSON file"),
        (f"127.0.0.1\tFALSE\t/\tFALSE\t0\tn\t{FILE_SECRET}\n", "not in Netscape cookies.txt format"),
        ("", "not in Netscape cookies.txt format"),
        (f"junk # Netscape HTTP Cookie File\n127.0.0.1\tFALSE\t/\tFALSE\t0\tn\t{FILE_SECRET}\n", "not in Netscape cookies.txt format"),
    ],
)
def test_cookie_file_without_header_is_refused_without_its_content(tmp_path, monkeypatch, capfd, content, kind):
    """Regression: the model got "<_io.StringIO object at 0x…> does not look like a Netscape format
    cookies file" and the advice to set the cookie setting that was already set."""
    _no_fetch(monkeypatch)
    cookies = tmp_path / "cookies.txt"
    cookies.write_bytes(content.encode())
    with pytest.raises(dl.DownloadError) as err:
        dl.download("https://www.example.com/v/1", Settings(cache_dir=tmp_path / "cache", cookies_file=cookies))
    message = str(err.value)
    assert message.startswith(f"The cookies file {cookies} (REEL_LENS_COOKIES_FILE) is {kind}: its first line")
    output = capfd.readouterr()
    assert FILE_SECRET not in message + output.out + output.err


def test_session_and_httponly_cookies_are_kept(cookie_site, tmp_path, capfd):
    site, seen = cookie_site
    cookies = tmp_path / "cookies.txt"
    cookies.write_bytes(
        b"# Netscape HTTP Cookie File\n"
        b"127.0.0.1\tFALSE\t/\tFALSE\t\tsession\tsession-value\n"
        b"#HttpOnly_127.0.0.1\tFALSE\t/\tFALSE\t4102444800\thttponly\thttponly-value\n"
        + "127.0.0.1\tFALSE\t/\tFALSE\t0\tlatin\tcaf\u00e9\n".encode()  # Latin-1 is fine in a header
    )
    dl.download(f"{site}/reel.mp4", Settings(cache_dir=tmp_path / "cache", cookies_file=cookies))
    assert any(
        "session=session-value" in h and "httponly=httponly-value" in h and "latin=caf\u00e9" in h for h in seen
    )
    assert "skipped" not in capfd.readouterr().err


def test_many_bad_cookie_lines_are_summed_up(tmp_path, capfd):
    cookies = tmp_path / "cookies.txt"
    cookies.write_bytes((COOKIE_FILE + "".join(f"bad {n} {FILE_SECRET}\n" for n in range(12))).encode())
    assert dl.read_cookie_file(cookies).read() == COOKIE_FILE
    err = capfd.readouterr().err
    assert "skipped line 3, 4, 5, 6, 7, 8, 9, 10, 11, 12 and more, not in cookies.txt format" in err
    assert FILE_SECRET not in err


def test_cookie_file_with_byte_order_mark_still_works(cookie_site, tmp_path):
    site, seen = cookie_site
    cookies = tmp_path / "cookies.txt"
    cookies.write_bytes(("\ufeff" + COOKIE_FILE).encode())
    dl.download(f"{site}/reel.mp4", Settings(cache_dir=tmp_path / "cache", cookies_file=cookies))
    assert any("fromfile=file-value" in header for header in seen)


COOKIE_TEXT_PARTS = st.sampled_from(
    ["\n", "\t", " ", "#", "$", ".", "#HttpOnly_", "TRUE", "FALSE", "true", "a.example", ".a.example", "/", "0", "1.5"]
    + ["x", "[", "9" * 160, "\u20ac", "\xe9"]
)


@hypothesis_settings(max_examples=400, deadline=None)
@given(st.lists(COOKIE_TEXT_PARTS, max_size=40).map("".join))
@example("a.example\tTRUE\t/\tFALSE\t0\tn\tv\n.a.example\tFALSE\t/\tFALSE\t0\tn\tv\n")
@example("a.example\tFALSE\t/\tFALSE\tx\tn\tv\nx y\n  $x\n")
@example(f"a.example\tFALSE\t/\tFALSE\t{'9' * 400}\tn\tv\n")
@example("#HttpOnly_#HttpOnly_.a.example\tFALSE\t/\tFALSE\t0\tn\tv\n#HttpOnly_.a.example\tTRUE\t/\tFALSE\t1.5\tn\tv")
def test_every_kept_cookie_line_loads_without_a_word(body):
    """Whatever cookie_line_ok keeps, yt-dlp and http.cookiejar load without printing or raising."""
    from yt_dlp.cookies import YoutubeDLCookieJar

    usable, _ = dl.usable_cookie_lines("# Netscape HTTP Cookie File\n" + body)
    printed = io.StringIO()
    with contextlib.redirect_stderr(printed), warnings.catch_warnings():
        warnings.simplefilter("error")
        YoutubeDLCookieJar(io.StringIO(usable)).load()
    assert printed.getvalue() == ""


@pytest.mark.parametrize("source", ["file", "browser"])
def test_login_hint_knows_cookies_are_already_set(local_site, tmp_path, monkeypatch, source):
    """Regression: with cookies set, a login wall still advised to set the cookie settings."""
    import yt_dlp

    def login_wall(self, url, download=True, **kwargs):
        raise yt_dlp.utils.DownloadError("ERROR: [Generic] reel: This video requires login")

    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", login_wall)
    cookies = tmp_path / "cookies.txt"
    _write_cookie_file(cookies)
    if source == "file":
        settings = Settings(cache_dir=tmp_path / "cache", cookies_file=cookies)
    else:
        settings = Settings(cache_dir=tmp_path / "cache", cookies_from_browser="firefox")
    with pytest.raises(dl.DownloadError) as err:
        dl.download(f"{local_site}/reel.mp4", settings)
    assert "already sends cookies" in str(err.value)
    assert "set REEL_LENS_COOKIES_FROM_BROWSER" not in str(err.value)
    plain = dl.explain_download_error("ERROR: This video requires login")
    assert "set REEL_LENS_COOKIES_FROM_BROWSER" in plain
