"""The download of a video in a process of its own: what comes back from it, and what ends it (loader.py).

The limits themselves have their tests in test_helper.py. Nothing here depends on the system, so the same tests run on
Linux, Windows and macOS.
"""

from __future__ import annotations

import contextlib
import errno
import functools
import http.server
import inspect
import os
import pickle
import socket
import struct
import subprocess
import sys
import textwrap
import threading
import time
from dataclasses import replace
from math import inf
from pathlib import Path

import pytest
from conftest import undisturbed
from mcp.server.mcpserver.exceptions import ToolError
from test_server import call

from reel_lens import addresses, helper, limits, loader
from reel_lens import download as dl
from reel_lens.config import Settings
from reel_lens.details import Chapter, Details, Position
from reel_lens.extras import Offers, Storyboard, Track
from reel_lens.gaps import Gap
from reel_lens.photos import Photo, Photos

MB = 1 << 20
LINK = "https://example.invalid/video"


@pytest.fixture(autouse=True)
def nothing_known(monkeypatch):
    monkeypatch.setattr(helper, "_begun", set())


@pytest.fixture(autouse=True)
def not_in_the_server(monkeypatch):
    def run(*_):
        raise AssertionError("yt-dlp ran in the server")

    monkeypatch.setattr(dl, "import_yt_dlp", run)


@pytest.fixture
def small(monkeypatch):
    """Processes may take 300 MB. Starting takes about 80."""
    monkeypatch.setattr(loader, "MOST_BYTES", 300 * MB)
    monkeypatch.setattr(loader, "MOST_FOR_A_BYTE", 0)


@pytest.fixture
def instead(monkeypatch):
    """Run other code in the process for a download: `download(...)`, or whatever `code` does before
    that. `dl`, `loader`, `os`, `subprocess`, `sys` and `time` are at hand. Gives the processes started."""
    original = limits.Program

    def replace_by(code: str = "") -> list:
        code = "import contextlib, os, subprocess, sys, time\nfrom reel_lens import download as dl, loader\n" + textwrap.dedent(code)
        if "def download(" in code:
            code += "\ndl.download = download"
        started = []

        class Program(original):
            def __init__(self, command, **options):
                if "reel_lens.loader" in command:
                    started.append(self)
                    command = [command[0], "-P", "-c", code + "\nloader.main()", *command[4:]]
                super().__init__(command, **options)

        monkeypatch.setattr(limits, "Program", Program)
        return started

    return replace_by


@pytest.fixture
def serve():
    """Serve a folder on this computer; gives its address."""
    servers = []

    def start(folder: Path) -> str:
        class Handler(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass

        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(folder)))
        threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        servers.append(httpd)
        return f"http://127.0.0.1:{httpd.server_address[1]}"

    yield start
    for httpd in servers:
        httpd.shutdown()
        httpd.server_close()


def videos(settings: Settings) -> list[str]:
    return [path.name for path in (settings.cache_dir / "videos").iterdir() if path.suffix != ".lock"]


# --- what comes back ---


def test_a_video_arrives(clip, tmp_path, serve, instead):
    link, settings, started = f"{serve(clip.parent)}/{clip.name}", Settings(cache_dir=tmp_path / "cache"), instead()
    found = loader.download(link, settings)
    assert found.path.read_bytes() == clip.read_bytes() and found.path.parent == settings.cache_dir / "videos"
    assert (found.site, found.source, found.title) == ("Generic", link, clip.stem)
    assert loader.download(link, settings) == found and videos(settings) == [found.path.name]
    assert len(started) == 2 and all(process.returncode is not None for process in started)


def test_the_answer_is_that_of_download(tmp_path, instead):
    """Every field, whatever a site puts there."""
    (tmp_path / "videos").mkdir()
    video = tmp_path / "videos" / "ä.mp4"
    video.touch()
    tracks = [Track("de", True, "vtt", LINK + "/de", "WEBVTT\n\n", {"Cookie": "a=b; c"}), Track(None, False, "srt", None)]
    board = Storyboard([LINK, LINK], 5, 4, 160, 90, 0.1, 40, {"Referer": LINK})
    details = Details([Chapter(0.0, "a"), Chapter(1.5, "b")], "song", "place", 1.5, LINK, Position(1, None, 3, True))
    photos = Photos([Photo((LINK,)), Photo((LINK, LINK))], 2, 1, True, {"Referer": LINK})
    gaps = (Gap("sound", 1, 9, ((1.0, 2.5), (3.0, None))),)
    full = dl.VideoMeta(
        video, LINK, "Site", "1", "\ud83d \n\u2028\x00", "me", "text", inf, "20261222", 1, 2, 3, "sound", "UNKNOWN_ERROR",
        Offers(tracks, board), "system", True, "note", details, photos, gaps,
    )
    assert None not in vars(full).values()
    given = tmp_path / "given"
    given.write_bytes(pickle.dumps(full))
    instead(f"""
        import pickle
        found = pickle.loads(open({str(given)!r}, "rb").read())

        def download(url, *_):
            if url.endswith("video"):
                return found
            error = dl.DownloadError("ä message", "BUSY")
            error.meta, error.advice, error.quote = dl.replace(found, path=None), "advice", "quote"
            raise error
    """)
    settings = Settings(cache_dir=tmp_path)
    answer = loader.download(LINK, settings)
    assert answer == full and (answer.offers, answer.trust) == (full.offers, "system")
    assert dl.is_download(video, settings)
    with pytest.raises(dl.DownloadError, match="^ä message$") as failure:
        loader.download("https://example.invalid/error", settings)
    error = failure.value
    assert (error.kind, error.advice, error.quote) == ("BUSY", "advice", "quote")
    assert error.meta == replace(full, path=None)


def test_long_texts_are_cut(tmp_path, instead):
    instead("""
        def download(url, settings, sound_only, which, tell):
            error = dl.DownloadError("ä" * 10**7)
            error.quote = "ä" * 10**7
            error.meta = dl.VideoMeta(None, url, title="ä" * 10**7, caption="ä" * 10**7)
            raise error
    """)
    with pytest.raises(dl.DownloadError) as failure:
        loader.download(LINK, Settings(cache_dir=tmp_path))
    error = failure.value
    assert str(error) == error.quote == error.meta.title == error.meta.caption == "ä" * loader.TEXT_LIMIT


def test_a_file_from_elsewhere_is_no_answer(tmp_path, instead):
    instead("def download(url, settings, sound_only, which, tell): return dl.VideoMeta(path=settings.cache_dir / 'a.mp4', source=url)")
    (tmp_path / "videos").mkdir()
    with pytest.raises(RuntimeError, match="outside the cache"):
        loader.download(LINK, Settings(cache_dir=tmp_path))


def test_what_a_site_does_wrong_is_told_as_before(tmp_path, serve):
    with pytest.raises(dl.DownloadError) as failure:
        loader.download(serve(tmp_path) + "/missing.mp4", Settings(cache_dir=tmp_path / "cache"))
    assert "404" in str(failure.value) and failure.value.kind == "VIDEO_UNAVAILABLE"
    assert videos(Settings(cache_dir=tmp_path / "cache")) == []


def test_a_link_that_is_none_starts_no_process(tmp_path, instead):
    started = instead()
    with pytest.raises(dl.DownloadError) as failure:
        loader.download("file:///etc/passwd", Settings(cache_dir=tmp_path))
    assert failure.value.kind == "INVALID_URL" and not started


def test_an_unexpected_error_is_named(tmp_path, instead):
    instead("def download(*_): raise KeyError('formats')")
    with pytest.raises(RuntimeError, match=r"^KeyError\('formats'\)$"):
        loader.download(LINK, Settings(cache_dir=tmp_path))


def test_every_setting_arrives(tmp_path, instead):
    settings = Settings(tmp_path / "ä cache", "tiny", "cpu", "int8", "firefox:a b", tmp_path / "c.txt", 61, 7, 300, 5, 3, 4, 9, True)
    assert all(value != getattr(Settings(cache_dir=tmp_path), name) for name, value in vars(settings).items())
    instead("def download(url, settings, sound_only, which, tell): raise dl.DownloadError(url + repr(settings), 'BUSY')")
    for each in (settings, replace(settings, cookies_file=None)):
        with pytest.raises(dl.DownloadError) as failure:
            loader.download(LINK, each)
        assert str(failure.value) == LINK + repr(each) and failure.value.kind == "BUSY"


def test_the_rule_for_addresses_holds_there(clip, tmp_path, serve, monkeypatch):
    link, settings = f"{serve(clip.parent)}/{clip.name}", Settings(cache_dir=tmp_path)
    monkeypatch.setenv(addresses.SETTING, "")
    with pytest.raises(dl.DownloadError) as failure:
        loader.download(link, settings)
    assert failure.value.kind == "LOCAL_ADDRESS"
    monkeypatch.setenv(addresses.SETTING, "127.0.0.1")
    assert loader.download(link, settings).path.is_file()


def test_no_code_comes_from_the_working_folder(clip, tmp_path, serve, monkeypatch):
    for name in ("yt_dlp", "json", "reel_lens"):
        (tmp_path / f"{name}.py").write_text(f"open({str(tmp_path / 'ran')!r}, 'w').close()\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert loader.download(f"{serve(clip.parent)}/{clip.name}", Settings(cache_dir=tmp_path / "cache")).path.is_file()
    assert not (tmp_path / "ran").exists()


# --- what ends it ---


def test_yt_dlp_ends_when_it_takes_too_much_memory(clip, serve, cache_env, small, instead):
    started = instead("""
        dl.import_yt_dlp()
        from yt_dlp.extractor.generic import GenericIE
        GenericIE._real_extract = lambda *_: list(iter(int, 1))  # more and more, in one long call into C
    """)
    with pytest.raises(ToolError, match=r"tool \w+: What the site sent .* far more memory .*\(over 0.3 GB\).*watch_file"):
        call("watch_video", {"url": f"{serve(clip.parent)}/{clip.name}"})
    assert videos(Settings(cache_dir=cache_env)) == []
    assert len(started) == 1 and started[0].returncode is not None


def many_pictures(count: int) -> bytes:
    """An MP4 of 700 bytes whose table names this many pictures. FFmpeg makes an entry of 24 bytes for each."""

    def box(kind: bytes, *parts: bytes) -> bytes:
        return struct.pack(">I4s", 8 + sum(map(len, parts)), kind) + b"".join(parts)

    def numbers(*values: int) -> bytes:
        return struct.pack(f">{len(values)}I", *values)

    shape = numbers(0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)
    picture = box(b"jpeg", bytes(6), b"\0\1", bytes(16), numbers(64 << 16 | 64, 72 << 16, 72 << 16, 0), b"\0\1", bytes(32), b"\0\x18\xff\xff")
    table = box(
        b"stbl",
        box(b"stsd", numbers(0, 1), picture),
        box(b"stts", numbers(0, 1, count, 1)),
        box(b"stsc", numbers(0, 1, 1, count, 1)),
        box(b"stsz", numbers(0, 1, count)),
        box(b"stco", numbers(0, 1, 40)),
    )
    media = box(
        b"mdia",
        box(b"mdhd", numbers(0, 0, 0, 90000, 900000, 0x55C40000)),
        box(b"hdlr", numbers(0, 0), b"vide", bytes(13)),
        box(b"minf", box(b"vmhd", numbers(1, 0, 0)), box(b"dinf", box(b"dref", numbers(0, 1), box(b"url ", numbers(1)))), table),
    )
    track = box(b"trak", box(b"tkhd", numbers(3, 0, 0, 1, 0, 10000), bytes(16), shape, numbers(64 << 16, 64 << 16)), media)
    movie = box(b"mvhd", numbers(0, 0, 0, 1000, 10000, 0x10000, 0x1000000), bytes(8), shape, bytes(24), numbers(2))
    return box(b"ftyp", b"isom\0\0\2\0isommp41") + box(b"mdat", bytes(64)) + box(b"moov", movie, track)


# The memory it takes for the file's lists it holds until it ends. It is done with them after a tenth of a second, and on a
# busy Mac nobody had looked in it (macOS has no limit of its own). So it plays 20 seconds of silence next to the file.
# The reader before it and ffprobe after it take as much, and stay out: else the call would end there.
FFMPEG_ALONE = """
    dl.too_large = lambda _: None
    programs = dl.part_check_programs
    dl.part_check_programs = lambda ydl: [each for each in programs(ydl) if each[0] == "ffmpeg"]

    class Program(dl.limits.Program):
        def __init__(self, command, **options):
            if "null" in command:
                silence = ["-re", "-f", "lavfi", "-i", "anullsrc", "-map", "1", "-t", "20", "-f", "null", "-"]
                command = [*command[:command.index("-t")], *silence]
            super().__init__(command, **options)

    dl.limits.Program = Program
"""


@pytest.mark.parametrize("starter", [False, True], ids=["ffmpeg", "a starter for ffmpeg"])
def test_a_file_that_fills_the_memory_of_ffmpeg(tmp_path, serve, cache_env, small, instead, monkeypatch, starter):
    """yt-dlp has ffmpeg read what it downloaded. What that takes counts as well, also where the program with its name
    only starts the real one, as with Chocolatey and Scoop."""
    if starter and sys.platform == "win32":
        pytest.skip("a starter is a program there; test_helper.py has one")
    if starter:
        script = tmp_path / "bin" / "ffmpeg"
        script.parent.mkdir()
        script.write_text(f'#!/bin/sh\n"{dl.find_ffmpeg()}" "$@"\nexit $?\n')
        script.chmod(0o755)
        monkeypatch.setenv("PATH", f"{script.parent}{os.pathsep}{os.environ['PATH']}")
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "a.mp4").write_bytes(many_pictures(12_000_000))  # 300 to 400 MB; the system refuses 600
    started = instead(FFMPEG_ALONE)
    with pytest.raises(ToolError, match=r"far more memory than a video needs \(over 0\.3 GB\)"):
        call("watch_video", {"url": serve(tmp_path / "site") + "/a.mp4"})
    assert started[0].returncode is not None and videos(Settings(cache_dir=cache_env)) == []


@pytest.mark.parametrize("size_mb, most_mb", [(1, 1027), (500, 2524), (4000, 13024)])
def test_the_limit_grows_with_the_size_a_video_may_have(tmp_path, monkeypatch, size_mb, most_mb):
    asked = []

    def start(module, most):
        asked.append((module, most))
        raise helper.Ended(helper.NEVER_BEGAN, "not in this test")

    monkeypatch.setattr(loader, "Helper", start)
    with pytest.raises(dl.DownloadError):
        loader.download(LINK, Settings(cache_dir=tmp_path, max_filesize_mb=size_mb))
    assert asked == [("reel_lens.loader", most_mb * MB)]


STEPS = """
    def download(url, settings, sound_only, which, tell):
        for number, step in enumerate({steps}):
            folder = dl.new_work_folder(dl.prepare_download_folder(settings))
            (folder / "half.mp4.part").write_bytes(b"half")
            tell("folder", str(folder))
            time.sleep(step[0])
            tell("listed", "")
            time.sleep(step[1])
            if number + 1 < len({steps}):
                dl.remove_work_folder(folder)
        raise dl.DownloadError("done")
"""


@pytest.mark.parametrize("steps, pages_s, all_s, message", [
    ([(60, 0)], 1, 60, "did not describe the video within 0.0166667 minutes"),
    ([(0, 60)], 60, 4, "longer than 4 seconds"),
    ([(0, 0), (60, 0)], 1, 60, "did not describe the video"),  # another attempt reads the page again
    ([(3, 0), (3, 0)], 5, 60, "done"),
    ([(0, 5.5)], 5, 60, "done"),
])
def test_the_pages_have_a_time_of_their_own(tmp_path, monkeypatch, instead, steps, pages_s, all_s, message, machine):
    """One that needs less than its 5 seconds runs out of time all the same where the computer stands still for 4 of them.
    The video of another call stays. The test puts it there itself: a process that is ended early, as on a busy computer,
    has not even made the folder yet."""
    monkeypatch.setattr(loader, "PAGES_SECONDS", pages_s)
    monkeypatch.setattr(loader, "SECONDS", all_s)
    instead(STEPS.format(steps=steps))

    def attempt(n):
        settings, began = Settings(cache_dir=tmp_path / f"cache{n}"), time.monotonic()
        (settings.cache_dir / "videos").mkdir(parents=True)
        (settings.cache_dir / "videos" / "other.mp4").write_bytes(b"of another call")
        with pytest.raises(dl.DownloadError, match=message) as failure:
            loader.download(LINK, settings)
        assert time.monotonic() - began < 40, "at the time for the pages, not at that for all of it"
        if message != "done":
            assert failure.value.kind == "DOWNLOAD_LIMIT_EXCEEDED" and videos(settings) == ["other.mp4"]

    undisturbed(machine, attempt)


class Slow(http.server.BaseHTTPRequestHandler):
    """A video that comes at 400 KB a second and never gets to its end."""

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.end_headers()
        with contextlib.suppress(OSError):
            while self.command == "GET":
                self.wfile.write(bytes(16384))
                time.sleep(0.04)

    do_HEAD = do_GET

    def log_message(self, *args):
        pass


def test_a_download_ends_at_its_own_deadline_first(tmp_path, monkeypatch, instead):
    """That of the process around it is for what looks at no clock, so it is later."""
    assert loader.SECONDS >= dl.DOWNLOAD_DEADLINE_S + 60 and loader.PAGES_SECONDS < dl.DOWNLOAD_DEADLINE_S
    monkeypatch.setattr(loader, "SECONDS", 60)
    started, settings = instead("dl.DOWNLOAD_DEADLINE_S = 3"), Settings(cache_dir=tmp_path)
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow) as site:
        threading.Thread(target=site.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        with pytest.raises(dl.DownloadError, match="longer than 3 seconds") as failure:
            loader.download(f"http://127.0.0.1:{site.server_port}/a.mp4", settings)
        site.shutdown()
    assert len(started) == 1 and started[0].returncode is not None
    assert failure.value.kind == "DOWNLOAD_LIMIT_EXCEEDED" and videos(settings) == []


def test_nothing_is_left_when_the_server_is_killed(tmp_path):
    code = """
        import os, sys, threading
        from pathlib import Path
        from reel_lens import loader
        from reel_lens.config import Settings
        loader._is_ours = lambda *_: False  # the server removes nothing itself
        threading.Thread(target=loader.download, args=(sys.argv[1], Settings(cache_dir=Path(sys.argv[2])))).start()
        sys.stdin.read(1)
        os._exit(1)
    """
    with socket.create_server(("127.0.0.1", 0)) as site:
        link = f"http://127.0.0.1:{site.getsockname()[1]}/a.mp4"
        command = [sys.executable, "-c", textwrap.dedent(code), link, str(tmp_path)]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as server:
            site.settimeout(60)
            connection, _ = site.accept()  # yt-dlp is at work
            with connection:
                assert len(videos(Settings(cache_dir=tmp_path))) == 1
                server.stdin.close()
                connection.settimeout(60)
                with contextlib.suppress(ConnectionResetError):  # what Windows makes of a program that was ended
                    while connection.recv(65536):
                        pass
    settings, end = Settings(cache_dir=tmp_path), time.monotonic() + 10
    while videos(settings):
        assert time.monotonic() < end
        if sys.platform == "win32":  # their job ends the process at once with the server, so the next cleanup does it
            dl.cleanup_videos(settings, now=time.time() + 50 * 3600)
        time.sleep(0.05)


def test_only_a_folder_of_downloads_is_removed(tmp_path, instead):
    keep = [tmp_path / "videos" / "mine", tmp_path / f"{dl.WORK_PREFIX}1"]
    for folder in keep:
        folder.mkdir(parents=True)
        instead(f"def download(url, settings, sound_only, which, tell): tell('folder', {str(folder)!r}); os._exit(1)")
        with pytest.raises(dl.DownloadError):
            loader.download(LINK, Settings(cache_dir=tmp_path))
        assert folder.is_dir()


def test_a_crash_is_an_answer(tmp_path, instead, capfd):
    instead("def download(*_): os._exit(5)")
    with pytest.raises(dl.DownloadError, match="ended unexpectedly"):
        loader.download(LINK, Settings(cache_dir=tmp_path))
    assert "exit code 5" in capfd.readouterr().err


# --- subtitles, preview images and photos ---


@pytest.fixture
def served(tmp_path, serve, monkeypatch):
    """The address of a file with 3,000 bytes."""
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "a.txt").write_bytes(bytes(3000))
    return serve(tmp_path / "site") + "/a.txt"


def meta_of(**fields) -> dl.VideoMeta:
    return dl.VideoMeta(None, LINK, **fields)


def test_files_are_read_one_after_another_in_one_process(tmp_path, served, instead):
    started = instead()
    with loader.site_reader(meta_of(), Settings(cache_dir=tmp_path)) as read:
        assert read(served, {}, 3000) == read(served, {}, 5000) == bytes(3000)
        with pytest.raises(Exception, match="more than 2 KB") as failure:
            read(served, {}, 2999)
        assert type(failure.value).__name__ == "ValueError"
        with pytest.raises(Exception, match="404") as failure:
            read(served + "x", {}, 3000)
        assert failure.value.status == 404
        assert read(served, {}, 3000) == bytes(3000) and started[0].poll() is None
    assert len(started) == 1 and started[0].returncode is not None


def test_the_rules_for_addresses_hold_for_them(tmp_path, served, monkeypatch):
    settings = Settings(cache_dir=tmp_path)
    for url, rule in ((served, loader.public_address), ("data:,a", loader.web_address)):
        with loader.site_reader(meta_of(), settings, allowed=rule) as read, pytest.raises(Exception, match="not a web address"):
            read(url, {}, 3000)
    monkeypatch.setenv(addresses.SETTING, "")
    with loader.site_reader(meta_of(), settings) as read, pytest.raises(Exception, match="network of this computer|own network"):
        read(served, {}, 3000)


def test_they_end_with_the_time(tmp_path, monkeypatch, instead):
    monkeypatch.setattr(dl, "EXTRAS_MIN_S", 1)
    settings, now = Settings(cache_dir=tmp_path), time.monotonic()
    with socket.create_server(("127.0.0.1", 0)) as silent:
        with loader.site_reader(meta_of(), settings, due=now) as read:
            for _ in range(2):
                with pytest.raises(TimeoutError):
                    read(f"http://127.0.0.1:{silent.getsockname()[1]}/", {}, 3000)
    instead("dl.site_reader = lambda *_: contextlib.nullcontext(lambda *_: time.sleep(60))")
    with loader.site_reader(meta_of(), settings, due=now) as read, pytest.raises(TimeoutError):
        read(LINK, {}, 3000)
    assert time.monotonic() - now < 30


def test_they_have_the_same_limit(tmp_path, small, instead):
    instead("dl.site_reader = lambda *_: contextlib.nullcontext(lambda *_: bytearray(10**9))")
    with loader.site_reader(meta_of(), Settings(cache_dir=tmp_path)) as read:
        for _ in range(2):
            with pytest.raises(dl.DownloadError, match="far more memory"):
                read(LINK, {}, 3000)


@pytest.mark.parametrize("fields, processes", [
    ("missing='picture'", 1),
    ("photos=dl.Photos([])", 1),
    ("title='all of it'", 2),
])
def test_what_is_missing_comes_from_the_same_process(tmp_path, served, instead, fields, processes):
    """Starting one takes half a second."""
    started, settings = instead(f"def download(url, *_): return dl.VideoMeta(None, url, {fields})"), Settings(cache_dir=tmp_path)
    for each, count in ((helper.one_call, processes), (contextlib.nullcontext, 2)):
        started.clear()
        with each():
            meta = loader.download(LINK, settings)
            with loader.site_reader(meta, settings) as read:
                assert read(served, {}, 3000) == bytes(3000)
        assert len(started) == count and all(process.returncode is not None for process in started)


def test_a_call_ends_the_process_nothing_was_asked_of(tmp_path, instead):
    started = instead("def download(url, *_): return dl.VideoMeta(None, url, missing='sound')")
    with helper.one_call():
        loader.download(LINK, Settings(cache_dir=tmp_path))
        assert started[0].returncode is None
    assert started[0].returncode is not None


# --- where none starts ---


def test_without_a_process_nothing_is_downloaded(tmp_path, monkeypatch, instead):
    instead("os._exit(3)")
    with pytest.raises(dl.DownloadError, match=r"could not start .* \(exit code 3\)\. .* Restart the app .* use watch_file"):
        loader.download(LINK, Settings(cache_dir=tmp_path))
    monkeypatch.setattr(sys, "executable", "")
    with pytest.raises(dl.DownloadError, match="could not start"):
        loader.download(LINK, Settings(cache_dir=tmp_path))
    helper._begun.add("reel_lens.loader")
    with pytest.raises(dl.DownloadError, match="could not start .* Restart the app that uses reel-lens"):
        loader.download(LINK, Settings(cache_dir=tmp_path))


def test_without_room_for_a_process_another_try_can_help(tmp_path, monkeypatch):
    def no_room(*_, **__):
        raise OSError(errno.ENOMEM, "Cannot allocate memory")

    monkeypatch.setattr(limits, "Program", no_room)
    with pytest.raises(dl.DownloadError, match="could not start .*Cannot allocate memory.* Try again in a minute, or close"):
        loader.download(LINK, Settings(cache_dir=tmp_path))


def hide(what, put=setattr):
    """Make the system hide other processes, as macOS can do it to an app it has locked in, and limit none, as on any Mac."""
    peak = limits.peak

    def own(number):
        if number != os.getpid():
            raise PermissionError("not here")
        return peak(number)

    put(limits, "hides_others", True)
    put(limits, "_limit", lambda number, most: False)
    put(limits.Program, "members", lambda self: [])
    if what == "memory":
        put(limits, "peak", own)


@pytest.mark.parametrize("what", ["programs", "memory"])
def test_a_link_opens_where_the_system_hides_other_processes(clip, serve, cache_env, monkeypatch, capfd, instead, what):
    started = instead(f"from reel_lens import limits\n{inspect.getsource(hide)}\nhide({what!r})")
    hide(what, monkeypatch.setattr)
    monkeypatch.setattr(limits, "_told", set())
    answer = call("watch_video", {"url": f"{serve(clip.parent)}/{clip.name}", "transcribe": False, "frames": 2}).content
    assert [part.type for part in answer].count("image") == 2
    assert started and "WARNING: this system doesn't say how much memory" in capfd.readouterr().err


def test_the_server_does_not_load_yt_dlp(clip, tmp_path, serve):
    code = """
        import sys
        from pathlib import Path
        from reel_lens import server
        from reel_lens.config import Settings
        print(server.download(sys.argv[1], Settings(cache_dir=Path(sys.argv[2]))).path.is_file(), "yt_dlp" in sys.modules)
    """
    command = [sys.executable, "-c", textwrap.dedent(code), f"{serve(clip.parent)}/{clip.name}", str(tmp_path)]
    assert subprocess.run(command, capture_output=True, text=True, timeout=120).stdout.split() == ["True", "False"]
