import functools
import http.server
import os
import shutil
import sys
import threading
from pathlib import Path

import pytest

from reel_lens import download as dl
from reel_lens.config import Settings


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
    settings = Settings(cache_dir=tmp_path, cookies_from_browser="firefox", cookies_file=tmp_path / "c.txt")
    opts = dl.build_options(settings, tmp_path)
    assert opts["cookiesfrombrowser"] == ("firefox",)
    assert opts["cookiefile"] == str(tmp_path / "c.txt")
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
