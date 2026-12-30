import contextlib
import errno
import functools
import hashlib
import http.server
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.parse
import warnings
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import in_good_time, undisturbed
from hypothesis import example, given, strategies as st
from hypothesis import settings as hypothesis_settings

from reel_lens import download as dl
from reel_lens.config import Settings
from reel_lens.transcribe import cache_path

# A made-up cookie for the local test site; no real cookies anywhere in the tests.
COOKIE_FILE = "# Netscape HTTP Cookie File\n127.0.0.1\tFALSE\t/\tFALSE\t4102444800\tfromfile\tfile-value\n"


@pytest.fixture(autouse=True)
def home(tmp_path_factory, monkeypatch):
    """The home folder of every test here, with none of the tests' temporary folders inside it.

    Messages show the home folder as ~ (dl.hide_home). On Windows runners the temporary folders sit in
    the real home folder, where a path a test asserts would read ~\\AppData\\Local\\Temp\\... instead.
    """
    folder = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))
    return folder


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


def _aged(path, hours=48):
    path.write_bytes(b"x" if path.suffix != ".lock" else b"")
    then = time.time() - hours * 3600
    os.utime(path, (then, then))
    return path


def _no_home(self):
    raise RuntimeError("Could not determine home directory.")


def _made(folder, name, hours=48, lock=None):
    """A finished download as reel-lens leaves it: the video, and its lock file with the proof."""
    video, lock = _aged(folder / name, hours), folder / (lock or f"{name}.lock")
    lock.write_bytes(dl._proof(video, video.stat()))
    os.utime(lock, (video.stat().st_atime, video.stat().st_mtime))
    return [video, lock]


def test_cleanup_removes_only_old_videos(tmp_path):
    folder = tmp_path / "videos"
    folder.mkdir(parents=True)
    old, fresh = _made(folder, "Youtube-old.mp4"), _made(folder, "Youtube-fresh.mp4", hours=0)

    assert dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=0)) == 0
    assert dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=24)) == 2
    assert not any(item.exists() for item in old)
    assert sorted(folder.iterdir()) == sorted(fresh)
    assert dl.cleanup_videos(Settings(cache_dir=tmp_path / "missing")) == 0


def test_cleanup_never_removes_the_users_own_videos(tmp_path):
    """With REEL_LENS_CACHE set to the user's profile (or a drive) on Windows, <cache>/videos is the user's
    Videos folder, and every start of the server deleted what lay in it for more than a day."""
    folder = tmp_path / "videos"
    folder.mkdir()
    own = [_aged(folder / name) for name in ("Wedding 2019.mp4", "Clip-1.mov", "notes.txt", "desktop.ini")]
    downloads = _made(folder, "Youtube-abc.mp4")
    # Asked for as WebM and merged into MP4: the lock file has the planned name.
    downloads += _made(folder, "Generic.0123.mp4", lock="Generic.0123.webm.lock")

    assert dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=24)) == len(downloads)
    assert sorted(folder.iterdir()) == sorted(own)


@pytest.mark.parametrize("where", ["cache folder", "videos folder"])
def test_cleanup_deletes_nothing_behind_a_link_to_the_users_folder(tmp_path, monkeypatch, where):
    """Regression: in the default cache folder every old file counted as a download, also when the folder was a
    link to one of the user's, for example on a larger drive."""
    monkeypatch.delenv("REEL_LENS_CACHE", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "home"))
    cache, mine = Settings.from_env().cache_dir, tmp_path / "mine"
    (mine / "videos").mkdir(parents=True)
    own = [_aged(mine / "videos" / name) for name in ("holiday.mp4", "Cargo.lock", "party-2024.mp4")]
    link, target = (cache, mine) if where == "cache folder" else (cache / "videos", mine / "videos")
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:  # Windows without the right to make links
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    assert dl.cleanup_videos(Settings.from_env()) == 0
    assert sorted((mine / "videos").iterdir()) == sorted(own)


def test_cleanup_leaves_a_video_next_to_another_programs_empty_lock_file(tmp_path, capsys):
    """Regression: an empty <name>.lock counted as the sign of a download, but other programs leave the same."""
    folder = tmp_path / "videos"
    folder.mkdir()
    names = ("party-2024.mp4", "party-2024.mp4.lock", "party-2025.mp4", "party-2025.mov.lock")
    own = [_aged(folder / name) for name in names]
    assert dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=24)) == 0
    assert sorted(folder.iterdir()) == sorted(own)
    # Downloads of 0.5.0 and 0.5.1 look the same, so the log says what stays, once.
    assert "delete them yourself if you don't need them: party-2024.mp4\n" in capsys.readouterr().err
    dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=24))
    assert capsys.readouterr().err == ""


def _renamed(video, lock):
    """The user keeps the video under another name and copies the lock file along."""
    lock.with_name("holiday-1.mp4.lock").write_bytes(lock.read_bytes())
    return video.rename(video.with_name("holiday-1.mp4"))


def _replaced(video, lock):
    """The user's own cut of the video, under the same name, by a program that keeps the date."""
    info = video.stat()
    video.write_bytes(b"my own cut")
    os.utime(video, ns=(info.st_atime_ns, info.st_mtime_ns))
    return video


def _same_size(video, lock):
    video.write_bytes(bytes(video.stat().st_size))
    os.utime(video, (0, 0))
    return video


def _newer(video, lock):
    video.write_bytes(bytes(video.stat().st_size))
    then = video.stat().st_mtime + 3
    os.utime(video, (then, then))
    return video


def _linked(video, lock):
    target = video.parent.parent / "holiday.mp4"
    shutil.copy2(video, target)
    video.unlink()
    video.symlink_to(target)
    return video


def _linked_with_a_proof(video, lock):
    _linked(video, lock)
    lock.write_bytes(dl._proof(video, video.lstat()))
    return video


def _linked_lock(video, lock):
    target = video.parent.parent / "note.txt"
    target.write_bytes(lock.read_bytes())
    lock.unlink()
    lock.symlink_to(target)
    return video


def _other_name(video, lock):
    """A proof that names a file which its lock file does not belong to."""
    other = _aged(video.with_name("holiday.mp4"))
    lock.write_bytes(dl._proof(other, other.stat()))
    return other


def _outside(video, lock):
    other = _aged(video.parent.parent / video.name)
    facts = json.loads(dl._proof(video, other.stat())) | {"name": f"../{video.name}"}
    lock.write_bytes(json.dumps(facts).encode())
    return other


def _damaged(video, lock):
    lock.write_bytes(lock.read_bytes()[:-5])
    return video


def _without_time(video, lock):
    facts = json.loads(lock.read_bytes())
    del facts["mtime_ns"]
    lock.write_bytes(json.dumps(facts).encode())
    return video


def _emptied(video, lock):
    lock.write_bytes(b"")
    return video


def _number_as_name(video, lock):
    lock.write_bytes(json.dumps(json.loads(lock.read_bytes()) | {"name": 7}).encode())
    return video


def _too_long(video, lock):
    lock.write_bytes(lock.read_bytes().ljust(dl.PROOF_LIMIT + 1))
    return video


def _deeply_nested(video, lock):
    lock.write_bytes(b"[" * 100_000)
    return video


def _name_with_nul(video, lock):
    lock.write_bytes(json.dumps(json.loads(lock.read_bytes()) | {"name": f"{video.stem}.m\0p4"}).encode())
    return video


def _name_with_half_a_character(video, lock):
    lock.write_bytes(json.dumps(json.loads(lock.read_bytes()) | {"name": f"{video.stem}.\ud800"}).encode())
    return video


@pytest.mark.parametrize(
    "change",
    [_renamed, _replaced, _same_size, _newer, _linked, _linked_with_a_proof, _linked_lock]
    + [_other_name, _outside, _damaged, _without_time, _emptied, _number_as_name, _too_long, _deeply_nested]
    + [_name_with_nul, _name_with_half_a_character],
    ids=lambda change: change.__name__.strip("_"),
)
def test_cleanup_deletes_a_video_only_as_its_proof_describes_it(local_site, tmp_path, change):
    settings = Settings(cache_dir=tmp_path / "cache", keep_hours=24)
    video = dl.download(f"{local_site}/reel.mp4", settings).path
    lock = video.with_name(f"{video.name}.lock")
    try:
        own = change(video, lock)
    except OSError as exc:  # Windows without the right to make links
        pytest.skip(str(exc))
    content = own.read_bytes()
    dl.cleanup_videos(settings, now=time.time() + 25 * 3600)
    assert own.read_bytes() == content


def test_a_damaged_proof_stops_no_download(local_site, tmp_path):
    settings = Settings(cache_dir=tmp_path / "cache", keep_hours=24)
    video = dl.download(f"{local_site}/reel.mp4", settings).path
    _name_with_nul(video, video.with_name(f"{video.name}.lock"))
    assert dl.download(f"{local_site}/reel.mp4", settings).path == video


def test_cleanup_knows_its_video_on_a_drive_that_rounds_times(tmp_path):
    """FAT keeps the time of a file to 2 s."""
    folder = tmp_path / "videos"
    folder.mkdir()
    video, lock = _made(folder, "Youtube-abc.mp4")
    then = video.stat().st_mtime + 1.9
    os.utime(video, (then, then))
    assert dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=24)) == 2
    assert not video.exists() and not lock.exists()


def test_cleanup_looks_at_a_video_once_more_before_it_deletes_it(tmp_path, monkeypatch):
    folder = tmp_path / "videos"
    folder.mkdir()
    video, lock = _made(folder, "Youtube-abc.mp4")
    find = dl.own_files

    def replaced_right_after(settings):
        found = find(settings)
        video.write_bytes(b"holiday")
        os.utime(video, (1, 1))
        return found

    monkeypatch.setattr(dl, "own_files", replaced_right_after)
    assert dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=24)) == 0
    assert video.read_bytes() == b"holiday" and lock.exists()


def test_cleanup_names_what_it_leaves_after_the_cache_was_moved(tmp_path, capsys):
    old, new = tmp_path / "old", tmp_path / "new"
    (old / "videos").mkdir(parents=True)
    video, _ = _made(old / "videos", "Youtube-abc.mp4")
    changed, _ = _made(old / "videos", "Youtube-changed.mp4")
    changed.write_bytes(b"holiday")
    old.rename(new)
    assert dl.cleanup_videos(Settings(cache_dir=new, keep_hours=24)) == 0
    said = capsys.readouterr().err
    assert (new / "videos" / video.name).exists()
    assert "a moved cache folder" in said and video.name in said and changed.name not in said


def test_cleanup_knows_its_downloads_by_any_path_to_the_same_folder(local_site, tmp_path):
    """Two apps can name one cache folder differently, for example through a link."""
    (tmp_path / "cache").mkdir()
    try:
        (tmp_path / "link").symlink_to(tmp_path / "cache", target_is_directory=True)
    except OSError as exc:
        pytest.skip(str(exc))
    dl.download(f"{local_site}/reel.mp4", Settings(cache_dir=tmp_path / "link"))
    assert dl.cleanup_videos(Settings(cache_dir=tmp_path / "cache"), now=time.time() + 25 * 3600) == 2


def test_a_failed_download_keeps_the_proof_of_an_earlier_merged_video(local_site, tmp_path, monkeypatch):
    """Planned as WebM and merged into MP4, so the next call does not find it and downloads again."""
    planned = dl.planned_file
    monkeypatch.setattr(dl, "planned_file", lambda *args: planned(*args).with_suffix(".webm"))
    video = dl.download(f"{local_site}/reel.mp4", Settings(cache_dir=tmp_path)).path
    assert video.suffix == ".mp4" and video.with_suffix(".webm.lock").is_file()
    with pytest.raises(dl.DownloadError):
        dl.download(f"{local_site}/reel.mp4", Settings(cache_dir=tmp_path, max_filesize_mb=0))
    assert video.is_file()
    assert dl.cleanup_videos(Settings(cache_dir=tmp_path), now=time.time() + 25 * 3600) == 2


def test_cleanup_removes_a_video_with_two_lock_files(tmp_path, capsys):
    """Merged into MP4 from WebM once, and downloaded as MP4 later."""
    folder = tmp_path / "videos"
    folder.mkdir()
    made = _made(folder, "Youtube-abc.mp4", lock="Youtube-abc.webm.lock") + _made(folder, "Youtube-abc.mp4")[1:]
    assert dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=24)) == len(made)
    assert capsys.readouterr().err == ""


def test_a_work_folder_without_its_proof_is_not_left_behind(local_site, tmp_path, monkeypatch):
    def full(self, data):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(Path, "write_bytes", full)
    with pytest.raises(dl.DownloadError, match="No space left on device") as err:
        dl.download(f"{local_site}/reel.mp4", Settings(cache_dir=tmp_path))
    assert err.value.kind == "CACHE_FOLDER_ERROR"
    assert list((tmp_path / "videos").iterdir()) == []


def test_cleanup_deletes_no_copy_of_the_cache(local_site, tmp_path):
    """The user copied the videos folder to keep it, then points reel-lens there: a copy is the user's file."""
    video = dl.download(f"{local_site}/reel.mp4", Settings(cache_dir=tmp_path / "cache")).path
    shutil.copytree(video.parent, tmp_path / "kept" / "videos")  # keeps the times
    kept = sorted((tmp_path / "kept" / "videos").iterdir())
    assert len(kept) == 2
    assert dl.cleanup_videos(Settings(cache_dir=tmp_path / "kept"), now=time.time() + 25 * 3600) == 0
    assert sorted((tmp_path / "kept" / "videos").iterdir()) == kept


@pytest.mark.parametrize("held", [b"pid 4711", b"[1, 2]", b'{"made_by": "someone else"}'])
def test_a_download_never_writes_into_a_file_of_someone_else(local_site, tmp_path, held):
    """The lock file's name can already be taken, also by a link to an empty file."""
    settings = Settings(cache_dir=tmp_path / "cache", keep_hours=24)
    first = dl.download(f"{local_site}/reel.mp4", settings).path
    lock = first.with_name(f"{first.name}.lock")
    first.unlink()
    lock.write_bytes(held)
    assert dl.download(f"{local_site}/reel.mp4", settings).path == first
    assert lock.read_bytes() == held
    dl.cleanup_videos(settings, now=time.time() + 25 * 3600)
    assert first.exists() and lock.read_bytes() == held

    first.unlink()
    lock.unlink()
    target = tmp_path / "empty.txt"
    target.write_bytes(b"")
    try:
        lock.symlink_to(target)
    except OSError as exc:
        pytest.skip(str(exc))
    dl.download(f"{local_site}/reel.mp4", settings)
    assert target.read_bytes() == b""


def test_a_download_works_when_its_proof_cannot_be_written(local_site, tmp_path, monkeypatch, capsys):
    def full(fd, length):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "ftruncate", full)
    settings = Settings(cache_dir=tmp_path, keep_hours=24)
    video = dl.download(f"{local_site}/reel.mp4", settings).path
    assert "the cleanup will not delete this video" in capsys.readouterr().err
    assert dl.cleanup_videos(settings, now=time.time() + 25 * 3600) == 0
    assert video.is_file()


@pytest.mark.parametrize(
    "names",
    [
        ["Wedding 2019.mp4", "README.md"],  # the user's own folder happens to be called reel-lens
        ["Cargo.toml", "Cargo.lock", "flake.nix", "flake.lock", "yarn.lock"],
        ["Youtube-abc.txt", "Youtube-abc.srt"],  # notes next to a download
        ["my-app.toml", "my-app.v1.lock"],
    ],
)
def test_cleanup_leaves_files_of_others_alone(tmp_path, names):
    cache = tmp_path / "reel-lens"
    folder = cache / "videos"
    folder.mkdir(parents=True)
    own = [_aged(folder / name) for name in names]
    for item in own:
        item.write_bytes(b"content")
        os.utime(item, (0, 0))
    downloads = _made(folder, "Youtube-abc.webm")
    assert dl.cleanup_videos(Settings(cache_dir=cache, keep_hours=24)) == len(downloads)
    assert sorted(folder.iterdir()) == sorted(own)


def test_cleanup_ignores_an_empty_lock_file_of_another_program(tmp_path):
    folder = tmp_path / "videos"
    folder.mkdir()
    own = [_aged(folder / name) for name in ("Wedding 2019.mp4", "Wedding 2019.mp4.lock", "film.mp4", "film.mp4.lock")]
    assert dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=24)) == 0
    assert sorted(folder.iterdir()) == sorted(own)


@pytest.mark.parametrize("linked", ["cache folder", "videos folder"])
def test_a_link_in_place_of_the_default_folder_leads_to_a_folder_of_the_users(tmp_path, monkeypatch, linked):
    """There a file counts as a download only with its proof, as in every other folder."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    cache, elsewhere = tmp_path / "reel-lens", tmp_path / "drive"
    link = cache if linked == "cache folder" else cache / "videos"
    target = elsewhere if linked == "cache folder" else elsewhere / "videos"
    target.mkdir(parents=True)
    link.parent.mkdir(exist_ok=True)
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:  # Windows without developer mode; a junction needs no rights there
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    folder = cache / "videos"
    folder.mkdir(exist_ok=True)
    own = _aged(folder / "Wedding 2019.mp4")
    _made(folder, "Youtube-abc.mp4")

    assert dl.cleanup_videos(Settings(cache_dir=cache, keep_hours=24)) == 2
    assert list(folder.iterdir()) == [own]


def test_only_work_folders_as_reel_lens_names_them_are_removed(tmp_path):
    folder = tmp_path / "videos"
    own = [folder / name for name in (".download-2019 raw", ".download-", ".download-HOLIDAYS", ".download-my-films")]
    for item in own:
        item.mkdir(parents=True)
        os.utime(item, (0, 0))
    work = dl.new_work_folder(folder)  # what a killed server leaves behind
    (work / "Youtube-abc.mp4.part").write_bytes(b"x")
    os.utime(work, (0, 0))

    assert dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=24)) == 1
    assert sorted(folder.iterdir()) == sorted(own)


def test_cleanup_works_without_a_home_folder(tmp_path, monkeypatch):
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.setattr(Path, "expanduser", _no_home)
    folder = tmp_path / "videos"
    folder.mkdir()
    own = _aged(folder / "Wedding 2019.mp4")
    assert dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=24)) == 0
    assert own.exists()


@pytest.mark.skipif(os.name == "nt", reason="needs a link that cannot be followed")
def test_one_unreadable_entry_does_not_stop_the_cleanup(tmp_path):
    folder = tmp_path / "videos"
    folder.mkdir()
    os.symlink("x" * 300, folder / "broken-1.mp4.lock")
    _made(folder, "Youtube-abc.mp4")
    assert dl.cleanup_videos(Settings(cache_dir=tmp_path, keep_hours=24)) == 2


def test_cleanup_keeps_the_lock_file_as_long_as_its_video(tmp_path):
    """The lock file is a little older than the video. Removed first, it would leave a video that no later
    cleanup takes for a download."""
    folder = tmp_path / "videos"
    folder.mkdir()
    video, lock = _made(folder, "Youtube-abc.mp4", hours=23.9)
    then = time.time() - 24.1 * 3600
    os.utime(lock, (then, then))
    settings = Settings(cache_dir=tmp_path, keep_hours=24)
    assert dl.cleanup_videos(settings) == 0
    assert lock.exists() and video.exists()
    assert dl.cleanup_videos(settings, now=time.time() + 3600) == 2
    assert list(folder.iterdir()) == []


def test_cleanup_removes_the_transcripts_of_a_video_with_it(tmp_path):
    """They hold what was said in it, and no later download of the same video finds them again."""
    folder = tmp_path / "reel-lens" / "videos"
    folder.mkdir(parents=True)
    old, fresh = _made(folder, "Youtube-old.mp4")[0], _aged(folder / "Youtube-new.mp4", hours=0)
    recording = _aged(tmp_path / "my recording.mp4")
    settings = Settings(cache_dir=tmp_path / "reel-lens", keep_hours=24)
    kept = [cache_path(settings, path, language) for path in (fresh, recording) for language in (None, "de")]
    gone = [cache_path(settings, old, None), cache_path(replace(settings, whisper_model="tiny"), old, "pt-br")]
    for path in kept + gone:
        path.parent.mkdir(exist_ok=True)
        path.write_text("{}", encoding="utf-8")

    assert dl.cleanup_videos(settings) == 2  # the video and its lock file
    assert sorted(path.parent.iterdir()) == sorted(kept)
    assert recording.exists()


def test_a_real_download_is_removed_from_a_shared_folder(local_site, tmp_path):
    settings = Settings(cache_dir=tmp_path, keep_hours=24)
    meta = dl.download(f"{local_site}/reel.mp4", settings)
    own = meta.path.with_name("Wedding 2019.mp4")
    own.write_bytes(b"x")
    assert dl.cleanup_videos(settings, now=time.time() + 25 * 3600) == 2
    assert list(meta.path.parent.iterdir()) == [own]


def test_the_lock_file_of_a_failed_download_is_removed(local_site, tmp_path):
    settings = Settings(cache_dir=tmp_path, keep_hours=24, max_filesize_mb=0)
    with pytest.raises(dl.DownloadError):
        dl.download(f"{local_site}/reel.mp4", settings)
    assert len(list((tmp_path / "videos").iterdir())) == 1
    assert dl.cleanup_videos(settings, now=time.time() + 25 * 3600) == 1


def test_keep_hours_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("REEL_LENS_CACHE", str(tmp_path))
    monkeypatch.setenv("REEL_LENS_KEEP_HOURS", "0")
    assert Settings.from_env().keep_hours == 0
    monkeypatch.setenv("REEL_LENS_KEEP_HOURS", "-1")
    with pytest.raises(ValueError, match="REEL_LENS_KEEP_HOURS"):
        Settings.from_env()


def test_find_ffmpeg_falls_back_to_imageio(monkeypatch, tmp_path):
    import imageio_ffmpeg

    monkeypatch.setenv("PATH", str(tmp_path))  # no ffmpeg on PATH
    path = dl.find_ffmpeg()
    assert path and Path(path).is_file()
    assert path == imageio_ffmpeg.get_ffmpeg_exe()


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
    # shutdown() waits for the next poll. The default adds up to half a second per test.
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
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


def test_html_video_pages_with_the_same_basename_keep_their_own_clips(local_site, tmp_path, clip, silent_clip):
    root = tmp_path / "site"
    (root / "sub").mkdir()
    settings = Settings(cache_dir=tmp_path / "cache")
    for folder, source, name in [(root, clip, "a.mp4"), (root / "sub", silent_clip, "b.mp4")]:
        shutil.copy(source, root / name)
        (folder / "page.html").write_text(f'<html><video src="/{name}"></video></html>', encoding="utf-8")

    first = dl.download(f"{local_site}/page.html", settings)
    second = dl.download(f"{local_site}/sub/page.html", settings)
    assert first.site == second.site == "HTML5MediaEmbed"
    assert first.video_id == second.video_id
    assert first.path.read_bytes() == clip.read_bytes()
    assert second.path.read_bytes() == silent_clip.read_bytes()
    assert first.path != second.path


def test_direct_links_keep_percent_fields_in_the_cache_folder_literal(local_site, tmp_path, clip):
    home = tmp_path / "home"
    settings = Settings(cache_dir=home / "100%(id)s")
    meta = dl.download(f"{local_site}/reel.mp4", settings)
    assert meta.path.parent == settings.cache_dir / "videos"
    assert meta.path.name.startswith("Generic.")
    assert meta.path.read_bytes() == clip.read_bytes()
    assert list(home.iterdir()) == [settings.cache_dir]


def test_direct_links_follow_a_changed_video_on_the_same_page(media_site, tmp_path, clip, silent_clip):
    settings = Settings(cache_dir=tmp_path / "cache")
    page = media_site.page("watch")
    for take, source in [("first", clip), ("second", silent_clip)]:
        (media_site.root / take).mkdir()
        media_site.put(f"{take}/reel.mp4", source)
        media_site.pages["watch"] = lambda ie, base, folder=take: ie.url_result(f"{base}/{folder}/reel.mp4")
        assert dl.download(page, settings).path.read_bytes() == source.read_bytes()


def test_direct_links_with_the_same_basename_keep_their_own_videos(local_site, tmp_path, clip, silent_clip):
    settings = Settings(cache_dir=tmp_path / "cache")
    other = tmp_path / "site" / "other"
    other.mkdir()
    shutil.copy(silent_clip, other / "reel.mp4")

    first = dl.download(f"{local_site}/reel.mp4", settings)
    second = dl.download(f"{local_site}/other/reel.mp4", settings)

    assert first.video_id == second.video_id == "reel"
    assert first.path != second.path
    assert first.path.read_bytes() == clip.read_bytes()
    assert second.path.read_bytes() == silent_clip.read_bytes()
    assert dl.download(f"{local_site}/reel.mp4", settings).path == first.path


def test_two_servers_with_the_same_id_keep_their_own_videos(tmp_path, monkeypatch, clip, silent_clip):
    """Mediasite runs on many servers, and each names its videos itself."""
    number, servers = "a" * 32, []

    def university(video):
        class Handler(http.server.BaseHTTPRequestHandler):
            def answer(self, body, kind):
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == "/talk.mp4":
                    return self.answer(video.read_bytes(), "video/mp4")
                self.answer(b"<html><title>a talk</title></html>", "text/html")

            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                stream = {"StreamType": 0, "VideoUrls": [{"Location": f"{url}/talk.mp4", "MimeType": "video/mp4"}]}
                talk = {"d": {"Presentation": {"Title": "a talk", "Streams": [stream]}}}
                self.answer(json.dumps(talk).encode(), "application/json")

        url, server = _serve(Handler, monkeypatch)
        servers.append(server)
        return f"{url}/Mediasite/Play/{number}"

    settings = Settings(cache_dir=tmp_path / "cache")
    try:
        links = [university(clip), university(silent_clip)]
        first, second = (dl.download(link, settings) for link in links)
        assert first.site == second.site == "Mediasite" and first.video_id == second.video_id
        assert first.path.read_bytes() == clip.read_bytes()
        assert second.path.read_bytes() == silent_clip.read_bytes()
        assert dl.download(links[0], settings).path == first.path
    finally:
        for server in servers:
            server.shutdown()


@pytest.mark.parametrize(
    ("site", "address", "page", "alone"),
    [
        ("Youtube", "https://www.youtube.com/watch?v=BaW_jenozKc", None, True),
        ("TikTok", "https://www.tiktok.com/@someone/video/7000000000000000000", None, True),
        ("Vimeo", "https://vimeo.com/76979871", None, True),
        ("Mediasite", f"https://media.example/Mediasite/Play/{'a' * 32}", None, False),
        ("PeerTube", "https://framatube.org/w/9c9de5e8-0a1e-484a-b099-e80766180a6d", None, False),
        # What a page can write: any server, in a form of the extractor's own. The site's own address comes after it.
        ("PeerTube", "peertube:tube.example:9c9de5e8-0a1e-484a-b099-e80766180a6d", "https://tube.example/w/1", False),
        ("Kaltura", "kaltura:269692:1_1jc2y3e4", None, False),
        ("Kaltura", "kaltura:269692:1_1jc2y3e4", "https://cdnapisec.kaltura.com/p/269692/1_1jc2y3e4", False),
        ("Vimeo", "https://vimeo.com/76979871#__youtubedl_smuggle=%7B%22server%22%3A+%22tube.example%22%7D", None, False),
        ("Generic", "https://media.example/talk.mp4", None, False),
        # Found in any page: pages made from the same template have the same id.
        ("ElementorEmbed", "https://media.example/talk", None, False),
        ("NoSuchSite", "https://media.example/1", None, False),
        (None, "https://media.example/1", None, False),
    ],
)
def test_the_id_names_a_video_alone_only_where_one_site_gives_it(site, address, page, alone):
    yt_dlp = dl.import_yt_dlp()
    info = {"extractor_key": site, "original_url": address, "webpage_url": page or address}
    with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
        assert dl.id_of_one_site(ydl, info) is alone
        for name in dl.OPEN_SITES | dl.BASENAME_EXTRACTORS:
            assert ydl.get_info_extractor(name)


def test_direct_links_distinguish_query_values_without_showing_them(local_site, tmp_path):
    settings = Settings(cache_dir=tmp_path / "cache")
    first = dl.download(f"{local_site}/reel.mp4?take=morning", settings)
    second = dl.download(f"{local_site}/reel.mp4?take=evening", settings)
    assert first.path != second.path
    assert "morning" not in first.path.name and "evening" not in second.path.name


def test_download_reports_http_errors(local_site, tmp_path):
    with pytest.raises(dl.DownloadError) as err:
        dl.download(f"{local_site}/missing.mp4", Settings(cache_dir=tmp_path))
    assert "404" in str(err.value)


def test_download_enforces_duration_limit(local_site, tmp_path, monkeypatch):
    import yt_dlp

    original = yt_dlp.YoutubeDL.extract_info

    def long_video(self, url, download=True, **kwargs):
        info = original(self, url, download=download, **kwargs)
        info["duration"] = 5 * 3600
        return info

    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", long_video)
    with pytest.raises(dl.DownloadError, match="limit is 240 minutes"):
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
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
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
        _fake_firefox(tmp_path / "home", monkeypatch)  # the cookies load; the site still wants a login
        settings = Settings(cache_dir=tmp_path / "cache", cookies_from_browser="firefox")
    with pytest.raises(dl.DownloadError) as err:
        dl.download(f"{local_site}/reel.mp4", settings)
    assert "already sends cookies" in str(err.value)
    assert "set REEL_LENS_COOKIES_FROM_BROWSER" not in str(err.value)
    plain = dl.explain_download_error("ERROR: This video requires login")
    assert "set REEL_LENS_COOKIES_FROM_BROWSER" in plain


# --- the safeguards in build_options, checked by what they do (a local site with its own extractor) ---

MIB = 1024 * 1024


class LocalMediaSite:
    """A local site: static files, a log of what was fetched, and pages made by a test extractor.

    `pages[name]` is called by the extractor for <site>/page/<name> with (extractor, site address)
    and returns what a real extractor would: an info dict, or a playlist of links.
    """

    def __init__(self, root: Path, url: str):
        self.root, self.url = root, url
        self.requests: list[str] = []
        self.pages: dict = {}

    def put(self, name: str, source: Path, size: int | None = None) -> None:
        """Serve a copy of `source` as `name`, padded with zeros to `size` bytes."""
        data = source.read_bytes()
        (self.root / name).write_bytes(data + bytes(max(0, (size or 0) - len(data))))

    def page(self, name: str) -> str:
        return f"{self.url}/page/{urllib.parse.quote(name, safe='')}"

    def media_requests(self) -> set[str]:
        return {path for path in self.requests if path.endswith((".mp4", ".m4a"))}


@pytest.fixture
def media_site(tmp_path, monkeypatch, yt_dlp_here):
    import yt_dlp
    from yt_dlp.extractor.common import InfoExtractor

    root = tmp_path / "site"
    root.mkdir()
    requests: list[str] = []

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(root), **kwargs)

        def log_message(self, *args):
            pass

        def do_GET(self):
            requests.append(self.path)
            try:
                super().do_GET()
            except (BrokenPipeError, ConnectionResetError):  # yt-dlp gave up on a file that is too big
                pass

    class QuietServer(http.server.ThreadingHTTPServer):
        def handle_error(self, request, client_address):
            pass

    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    httpd = QuietServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    site = LocalMediaSite(root, f"http://127.0.0.1:{httpd.server_address[1]}")
    site.requests = requests

    class LocalSiteIE(InfoExtractor):
        IE_NAME = "local:site"  # not its key, "LocalSite": the file name must be made of the key
        _VALID_URL = r"http://127\.0\.0\.1:\d+/page/(?P<name>[^?#]+)"

        def _real_extract(self, url):
            return site.pages[urllib.parse.unquote(self._match_valid_url(url)["name"])](self, site.url)

    original = yt_dlp.YoutubeDL.add_default_info_extractors

    def add_default_info_extractors(self):
        original(self)
        self.add_info_extractor(LocalSiteIE())
        # before the generic extractor, which would try the page as a video
        self._ies = {"LocalSite": self._ies.pop("LocalSite"), **self._ies}

    monkeypatch.setattr(yt_dlp.YoutubeDL, "add_default_info_extractors", add_default_info_extractors)
    monkeypatch.setattr(dl, "SITES_WITH_PARTS", dl.SITES_WITH_PARTS | {"LocalSite"})
    yield site
    httpd.shutdown()


def _one_file(name: str, ident: str = "f"):
    return lambda ie, base: {"id": ident, "title": "A title", "url": f"{base}/{name}", "ext": "mp4"}


def test_a_link_to_one_video_of_a_playlist_downloads_that_video(media_site, tmp_path, clip):
    """noplaylist: sites such as YouTube answer a link like watch?v=b&list=L with the whole playlist
    unless yt-dlp is told it only wants the video; the first entry would be another video."""
    for name in "abc":
        media_site.put(f"{name}.mp4", clip)

    def watch(ie, base):
        if ie._yes_playlist("L", "b"):  # the question YouTube's extractor asks
            return ie.playlist_result([ie.url_result(f"{base}/{n}.mp4") for n in "abc"], "L")
        return ie.url_result(f"{base}/b.mp4")

    media_site.pages["watch"] = watch
    meta = dl.download(media_site.page("watch"), Settings(cache_dir=tmp_path / "cache"))

    assert meta.video_id == "b"
    assert media_site.media_requests() == {"/b.mp4"}


def test_a_playlist_link_looks_at_its_first_video_only(media_site, tmp_path, clip):
    """playlist_items: yt-dlp resolves every entry of a playlist, so a link to a channel or a list of
    hundreds would cost hundreds of requests before the first video starts."""
    names = "abcde"
    for name in names:
        media_site.put(f"{name}.mp4", clip)
    media_site.pages["list"] = lambda ie, base: ie.playlist_result(
        [ie.url_result(f"{base}/{n}.mp4") for n in names], "L"
    )
    meta = dl.download(media_site.page("list"), Settings(cache_dir=tmp_path / "cache"))

    assert meta.video_id == "a"
    assert media_site.media_requests() == {"/a.mp4"}


def _offered(base: str, sides: list[int], split: bool, portrait: bool = False, sizes: dict | None = None) -> list[dict]:
    """One format per short side in `sides`, 16:9 or 9:16, with the size in bytes from `sizes` if the site tells it."""
    formats = [
        {
            "format_id": f"v{side}",
            "url": f"{base}/v{side}.mp4",
            "ext": "mp4",
            "height": side * 16 // 9 if portrait else side,
            "width": side if portrait else side * 16 // 9,
            "vcodec": "mpeg4",
            "acodec": "none" if split else "aac",
            **(sizes or {}).get(side, {}),
        }
        for side in sides
    ]
    if split:
        formats.append({"format_id": "audio", "url": f"{base}/audio.m4a", "ext": "m4a", "vcodec": "none", "acodec": "aac"})
    return formats


def _put_formats(site: LocalMediaSite, sides: list[int], split: bool, clip: Path, silent_clip: Path, tmp_path: Path, **kind):
    from conftest import make_video

    for side in sides:
        site.put(f"v{side}.mp4", silent_clip if split else clip)
    if split:
        site.put("audio.m4a", make_video(tmp_path / "audio-source.m4a", with_video=False))
    site.pages["offer"] = lambda ie, base: {
        "id": "o", "title": "A title", "duration": 60, "formats": _offered(base, sides, split, **kind)
    }


SPLIT_OR_NOT = pytest.mark.parametrize("split", [False, True], ids=["video with sound", "separate video and audio"])


PORTRAIT_OR_NOT = pytest.mark.parametrize("portrait", [False, True], ids=["landscape", "portrait"])


@PORTRAIT_OR_NOT
@pytest.mark.parametrize("told", [{}, {"height": None, "width": None}, {"filesize": 10**9}], ids=["", "no size", "too large"])
def test_one_file_with_picture_and_sound_is_always_found(portrait, told):
    """What replaces a refused stream (fallback()), also when the site tells little or nothing of the limit is left:
    then the limit says so itself."""
    import yt_dlp

    formats = _offered("https://a.test", [2160], False, portrait, {2160: told})
    with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
        ydl.format_selector = ydl.build_format_selector(dl.format_choice(0, portrait, one_file=True))
        info = ydl.process_ie_result({"id": "o", "title": "A title", "formats": formats}, download=False)
    assert info["format_id"] == "v2160"


@SPLIT_OR_NOT
@PORTRAIT_OR_NOT
def test_the_picture_is_never_larger_than_1080p(media_site, tmp_path, clip, silent_clip, split, portrait):
    """The format selector caps the short side at 1080, for the best video plus the best audio and for
    the best single file. Regression: it capped the height, so portrait videos came as 480x854."""
    _put_formats(media_site, [360, 480, 720, 1080, 1440, 2160], split, clip, silent_clip, tmp_path, portrait=portrait)
    meta = dl.download(media_site.page("offer"), Settings(cache_dir=tmp_path / "cache"))

    assert meta.path.is_file()
    assert media_site.media_requests() == {"/v1080.mp4"} | ({"/audio.m4a"} if split else set())


@SPLIT_OR_NOT
@pytest.mark.parametrize("told", ["filesize", "filesize_approx"])
def test_a_portrait_version_over_the_size_limit_gives_way_to_a_smaller_one(
    media_site, tmp_path, clip, silent_clip, split, told
):
    """A portrait video that was downloaded in a small version before must not be refused for its large one."""
    sizes = {1080: {told: 451 * MIB}, 720: {told: 449 * MIB}, 480: {told: 100 * MIB}}  # a tenth is for the sound
    _put_formats(media_site, [480, 720, 1080], split, clip, silent_clip, tmp_path, portrait=True, sizes=sizes)
    dl.download(media_site.page("offer"), Settings(cache_dir=tmp_path / "cache"))

    assert media_site.media_requests() == {"/v720.mp4"} | ({"/audio.m4a"} if split else set())


@SPLIT_OR_NOT
@PORTRAIT_OR_NOT
def test_a_site_with_only_larger_formats_is_still_downloaded(media_site, tmp_path, clip, silent_clip, split, portrait):
    """The 1080p cap is a preference: with nothing at or below it, the best that exists is taken."""
    _put_formats(media_site, [2160, 1440], split, clip, silent_clip, tmp_path, portrait=portrait)
    meta = dl.download(media_site.page("offer"), Settings(cache_dir=tmp_path / "cache"))

    assert meta.path.is_file()
    assert media_site.media_requests() == {"/v2160.mp4"} | ({"/audio.m4a"} if split else set())


@SPLIT_OR_NOT
def test_a_site_that_does_not_tell_the_height_is_still_downloaded(media_site, tmp_path, clip, silent_clip, split):
    """The two last branches of the format selector have no height filter: a filter on height drops
    formats whose height is unknown, so without them such a site would have nothing to download."""
    from conftest import make_video

    media_site.put("only.mp4", silent_clip if split else clip)
    if split:
        media_site.put("audio.m4a", make_video(tmp_path / "audio-source.m4a", with_video=False))

    def offer(ie, base):
        formats = [
            {
                "format_id": "only",
                "url": f"{base}/only.mp4",
                "ext": "mp4",
                "vcodec": "mpeg4",
                "acodec": "none" if split else "aac",
            }
        ]
        if split:
            formats.append(
                {"format_id": "audio", "url": f"{base}/audio.m4a", "ext": "m4a", "vcodec": "none", "acodec": "aac"}
            )
        return {"id": "u", "title": "A title", "formats": formats}

    media_site.pages["unknown"] = offer
    meta = dl.download(media_site.page("unknown"), Settings(cache_dir=tmp_path / "cache"))

    assert meta.path.is_file()
    assert media_site.media_requests() == {"/only.mp4"} | ({"/audio.m4a"} if split else set())


@pytest.mark.parametrize("delta, refused", [(-1000, False), (1000, True)], ids=["just under", "just over"])
def test_size_limit_counts_mebibytes_and_refuses_what_is_over(media_site, tmp_path, clip, delta, refused):
    media_site.put("big.mp4", clip, size=MIB + delta)
    media_site.pages["file"] = _one_file("big.mp4")
    settings = Settings(cache_dir=tmp_path / "cache", max_filesize_mb=1)

    if refused:
        with pytest.raises(dl.DownloadError, match=r"may exceed 1 MB \(REEL_LENS_MAX_FILESIZE_MB\)"):
            dl.download(media_site.page("file"), settings)
        assert [p.name for p in (tmp_path / "cache" / "videos").glob("*") if not p.name.endswith(".lock")] == []
    else:
        assert dl.download(media_site.page("file"), settings).path.stat().st_size == MIB + delta


WEIRD_IDS = [
    'a b:c?d*e"f<g>h|i',
    "café über 中文 \U0001f3ac",
    "../../evil",
    "x/y\\z",
    "with&amp;$ and 'quotes'",
    "trailing dot. ",
    "..",
    "NUL",
]


@pytest.mark.parametrize("ident", WEIRD_IDS)
def test_file_names_are_plain_whatever_the_site_calls_the_video(media_site, tmp_path, clip, ident):
    """restrictfilenames: the id of a video comes from the site. The file name keeps to letters, digits
    and . _ - % (no spaces, no & or quotes, no non-ASCII), and the file stays in the videos folder."""
    media_site.put("clip.mp4", clip)
    media_site.pages["weird"] = _one_file("clip.mp4", ident)
    settings = Settings(cache_dir=tmp_path / "cache")
    meta = dl.download(media_site.page("weird"), settings)

    assert meta.path.parent == settings.cache_dir / "videos"
    assert re.fullmatch(r"[A-Za-z0-9._%-]+", meta.path.name), meta.path.name
    assert meta.path.name.startswith("LocalSite-") and meta.path.suffix == ".mp4"
    assert sorted(p.name for p in settings.cache_dir.iterdir()) == ["videos"]


def test_the_file_name_is_the_site_and_the_id_never_the_title(media_site, tmp_path, clip):
    """The title is the site's text: it can be hundreds of characters long, hold path separators and
    repeat between videos. The name is the extractor's key, a hyphen, the id and the extension."""
    media_site.put("clip.mp4", clip)
    media_site.pages["titled"] = lambda ie, base: {
        "id": "abc123",
        "title": "../../Lovely title: part 1 " + "very long " * 60,
        "url": f"{base}/clip.mp4",
        "ext": "mp4",
    }
    meta = dl.download(media_site.page("titled"), Settings(cache_dir=tmp_path / "cache"))

    assert meta.path.name == "LocalSite-abc123.mp4"
    assert [p.name for p in meta.path.parent.iterdir() if not p.name.endswith(".lock")] == ["LocalSite-abc123.mp4"]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows cannot create folders named like these")
@pytest.mark.parametrize("folder", ["trailing space ", "trailing dot.", "colon:name", "question?mark"])
def test_a_download_lands_in_the_cache_folder_whatever_its_name(media_site, tmp_path, clip, folder):
    """Regression: with windowsfilenames, yt-dlp cleaned the whole path on every system and wrote to
    "trailing space#/videos" next to the cache folder, where the 24 h cleanup never looks."""
    media_site.put("clip.mp4", clip)
    media_site.pages["one"] = _one_file("clip.mp4")
    home = tmp_path / "home"
    home.mkdir()
    settings = Settings(cache_dir=home / folder)
    meta = dl.download(media_site.page("one"), settings)

    assert meta.path.parent == settings.cache_dir / "videos"
    assert [p.name for p in home.iterdir()] == [folder], "yt-dlp wrote to a folder next to the cache"


# --- errors that say what to do: yt-dlp too old, cookies of the browser not readable ---


def _yt_dlp_version() -> str:
    import yt_dlp.version

    return yt_dlp.version.__version__


AGE = r"\((?:\d+ days? old|released today)\)"


def test_an_extractor_failure_names_the_yt_dlp_version_its_age_and_the_way_to_update(media_site, tmp_path):
    """The error yt-dlp gives when a site's page no longer looks as its extractor expects."""
    from yt_dlp.utils import ExtractorError

    def broken(ie, base):
        raise ExtractorError("Unable to extract the video data")

    media_site.pages["broken"] = broken
    with pytest.raises(dl.DownloadError) as caught:
        dl.download(media_site.page("broken"), Settings(cache_dir=tmp_path / "cache"))
    message = str(caught.value)

    assert "Unable to extract the video data" in message  # what yt-dlp said stays
    assert re.search(rf"This yt-dlp is {re.escape(_yt_dlp_version())} {AGE}", message), message
    assert f"uvx --python={dl.PYTHON} --refresh reel-lens-mcp --version" in message
    assert "pip install --upgrade yt-dlp" in message
    # yt-dlp's own advice (report it, run `yt-dlp -U`) cannot be followed from here
    for text in ("report this issue", "yt-dlp -U", "github.com/yt-dlp", "issue template"):
        assert text not in message, message


def test_a_site_error_that_a_newer_yt_dlp_cannot_change_gets_no_update_note(media_site, tmp_path):
    from yt_dlp.utils import ExtractorError

    def removed(ie, base):
        raise ExtractorError("This video has been removed by the uploader", expected=True)

    media_site.pages["removed"] = removed
    with pytest.raises(dl.DownloadError) as caught:
        dl.download(media_site.page("removed"), Settings(cache_dir=tmp_path / "cache"))

    assert "removed by the uploader" in str(caught.value)
    assert "This yt-dlp is" not in str(caught.value)


@pytest.mark.parametrize(
    ("version", "age"),
    [
        ("2026.12.8", "(released today)"),
        ("2026.12.7", "(1 day old)"),
        ("2026.11.23", "(15 days old)"),
        ("2026.7.4", "(157 days old)"),
        ("2026.12.7.232651.dev0", "(1 day old)"),  # a nightly build
        ("2026.12.9", "(released today)"),  # a clock that is a day behind
    ],
)
def test_the_note_gives_the_age_of_the_yt_dlp_release(version, age):
    note = dl.yt_dlp_update_note(version, extension=False, today=dl.date(2026, 12, 8))
    assert note.startswith(f"This yt-dlp is {version} {age}. ")


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="Windows has no time.tzset")
def test_the_age_counts_in_utc_days_whatever_the_time_zone(monkeypatch):
    try:
        with monkeypatch.context() as patched:
            patched.setattr(time, "time", lambda: 1796731200.0)  # 2026-12-08 12:00 UTC
            patched.setenv("TZ", "Pacific/Kiritimati")  # UTC+14: the 9th has begun there
            time.tzset()
            assert dl.yt_dlp_age_days("2026.12.8") == 0
            assert dl.yt_dlp_age_days("2026.12.7") == 1
    finally:
        time.tzset()  # back to the zone the test run was started in


@pytest.mark.parametrize("version", ["", "unknown", "2026.13.40", "2026.2.30", "26.12.7"])
def test_a_version_number_that_is_no_date_gets_no_age(version):
    note = dl.yt_dlp_update_note(version, extension=False, today=dl.date(2026, 12, 8))
    assert note.startswith(f"This yt-dlp is {version}. Sites change")


def test_the_note_for_the_extension_says_to_restart_claude_desktop():
    note = dl.yt_dlp_update_note("2026.11.23", extension=True, today=dl.date(2026, 12, 8))
    assert "quit Claude Desktop completely" in note
    assert "fetches new releases itself, a day after they appear" in note and "next start" in note
    assert "uvx" not in note and "pip" not in note


@pytest.mark.parametrize("extension", [True, False])
def test_the_note_stays_short_and_ends_the_same_way(extension):
    """Every error that carries it is that much longer for the model to read (it was 470 and 399
    characters, 324 and 302 now)."""
    note = dl.yt_dlp_update_note("2026.11.23", extension=extension, today=dl.date(2026, 12, 8))
    assert len(note) < 340
    assert note.endswith(" If it still fails, yt-dlp may have no fix yet.")


def test_the_note_for_uvx_and_pip_gives_both_commands():
    note = dl.yt_dlp_update_note("2026.11.23", extension=False, today=dl.date(2026, 12, 8))
    assert f"`uvx --python={dl.PYTHON} --refresh reel-lens-mcp --version`" in note
    assert "`pip install --upgrade yt-dlp`" in note
    assert "Claude Desktop" not in note


def test_the_uvx_command_in_the_note_is_the_one_the_readme_gives():
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    assert f"uvx --python={dl.PYTHON} --refresh reel-lens-mcp" in readme


# What an installed extension looks like: the files of the .mcpb in a folder with spaces and umlauts
# (Claude Desktop unpacks it into its own folder), started as `uv run --directory <folder> server/main.py`.
@pytest.fixture
def unpacked_extension(tmp_path):
    import importlib.util
    import zipfile

    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("build_mcpb_for_download_tests", root / "scripts" / "build_mcpb.py")
    build_mcpb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build_mcpb)
    folder = tmp_path / "Claude Extensions" / "reel lens Ä ü"
    with zipfile.ZipFile(build_mcpb.build(tmp_path / "reel-lens.mcpb")) as archive:
        archive.extractall(folder)
    return folder


def test_the_extension_is_recognised_by_its_launcher_and_by_its_environment(unpacked_extension, monkeypatch):
    main = sys.modules["__main__"]
    monkeypatch.setattr(sys, "prefix", str(unpacked_extension.parent / "elsewhere"))
    monkeypatch.setattr(main, "__file__", str(unpacked_extension / "server" / "main.py"), raising=False)
    assert dl.running_as_extension()  # started as server/main.py

    monkeypatch.setattr(main, "__file__", str(unpacked_extension.parent / "bin" / "reel-lens-mcp"), raising=False)
    monkeypatch.setattr(sys, "prefix", str(unpacked_extension / ".venv"))
    assert dl.running_as_extension()  # uv's environment of the extension folder, whoever started it


def test_uvx_pip_and_a_checkout_are_not_the_extension(unpacked_extension, tmp_path, monkeypatch):
    main = sys.modules["__main__"]
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setattr(main, "__file__", str(root / ".venv" / "bin" / "reel-lens-mcp"), raising=False)
    monkeypatch.setattr(sys, "prefix", str(root / ".venv"))
    assert not dl.running_as_extension()  # a checkout
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "uv-cache" / "archive-v0" / "abc"))
    assert not dl.running_as_extension()  # uvx
    # a server/main.py of some other program, next to a manifest of another extension
    other = tmp_path / "other"
    (other / "server").mkdir(parents=True)
    (other / "server" / "main.py").write_text("")
    (other / "manifest.json").write_text('{"name": "something-else", "server": {"type": "uv"}}')
    monkeypatch.setattr(main, "__file__", str(other / "server" / "main.py"), raising=False)
    assert not dl.running_as_extension()


@pytest.mark.parametrize(
    "damage",
    ["no manifest", "unreadable manifest", "other name", "other server type", "no launcher", "manifest is a list"],
)
def test_a_folder_that_is_not_a_complete_extension_is_not_one(unpacked_extension, monkeypatch, damage):
    import json

    manifest = unpacked_extension / "manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if damage == "no manifest":
        manifest.unlink()
    elif damage == "unreadable manifest":
        manifest.write_text("{not json")
    elif damage == "other name":
        manifest.write_text(json.dumps({**data, "name": "other"}))
    elif damage == "other server type":
        manifest.write_text(json.dumps({**data, "server": {**data["server"], "type": "python"}}))
    elif damage == "no launcher":
        (unpacked_extension / "server" / "main.py").unlink()
    else:
        manifest.write_text("[]")
    monkeypatch.setattr(sys.modules["__main__"], "__file__", str(unpacked_extension / "server" / "main.py"), raising=False)
    monkeypatch.setattr(sys, "prefix", str(unpacked_extension / ".venv"))
    assert not dl.running_as_extension()


def test_the_note_picks_the_way_by_where_the_server_runs(unpacked_extension, monkeypatch):
    monkeypatch.setattr(sys.modules["__main__"], "__file__", str(unpacked_extension / "server" / "main.py"), raising=False)
    assert "quit Claude Desktop" in dl.yt_dlp_update_note("2026.11.23")
    monkeypatch.setattr(sys.modules["__main__"], "__file__", "/usr/bin/reel-lens-mcp", raising=False)
    monkeypatch.setattr(sys, "prefix", "/usr")
    assert "quit Claude Desktop" not in dl.yt_dlp_update_note("2026.11.23")


def test_the_error_still_reaches_the_model_when_the_version_cannot_be_read(media_site, tmp_path, monkeypatch):
    """The note is a help; an install too broken to name its yt-dlp version must not lose the error."""
    from yt_dlp.utils import ExtractorError

    def broken(ie, base):
        raise ExtractorError("Unable to extract the video data")

    media_site.pages["broken"] = broken
    real = dl.import_yt_dlp
    calls = []

    def only_the_first_import(*args):
        calls.append(1)
        if len(calls) > 1:  # the download imported it already; the note's own import fails
            raise ImportError("broken install")
        return real()

    monkeypatch.setattr(dl, "import_yt_dlp", only_the_first_import)
    with pytest.raises(dl.DownloadError, match="Unable to extract the video data") as caught:
        dl.download(media_site.page("broken"), Settings(cache_dir=tmp_path / "cache"))
    assert len(calls) > 1 and "This yt-dlp is" not in str(caught.value)


def footer(before: str = ";") -> str:
    from yt_dlp.utils import bug_reports_message

    return bug_reports_message(before)


@pytest.mark.parametrize(
    "message",
    [
        "ERROR: [Youtube] abc: Unable to extract player response" + footer(),
        "ERROR: [Foo] abc: Something went wrong. " + footer("."),  # the sentence starts with a capital
        "ERROR: [Foo] abc: Unable to download JSON metadata: boom" + footer() + " (caused by KeyError('x'))",
        "ERROR: [Foo] abc: Unable to extract title; Please Report This Issue On https://x.test/issues, yt-dlp -U",
        # a message a host wrapped at the commas of the sentence
        "ERROR: [Foo] abc: Unable to extract title" + footer().replace(", ", ",\n") + " (caused by KeyError('x'))",
    ],
)
def test_yt_dlps_report_sentence_goes_and_the_note_comes(message):
    explained = dl.explain_download_error(message, update_note="NOTE")
    for text in ("eport this issue", "yt-dlp -U", "github.com", "issue template"):
        assert text not in explained, explained
    assert explained.count("NOTE") == 1 and explained.endswith("NOTE")
    assert explained.startswith(("[Foo] abc: ", "[Youtube] abc: "))
    assert "; NOTE" not in explained  # no dangling semicolon where the sentence was cut out


def test_the_message_before_and_after_yt_dlps_sentence_stays():
    message = "ERROR: [Foo] abc: Unable to download JSON metadata: boom" + footer() + " (caused by KeyError('x'))"
    assert dl.explain_download_error(message, update_note="NOTE") == (
        "[Foo] abc: Unable to download JSON metadata: boom (caused by KeyError('x')) NOTE"
    )


@pytest.mark.parametrize(
    "message",
    [
        "ERROR: [Foo] abc: Requested format is not available. Use --list-formats for a list of available formats",
        "ERROR: [Foo] abc: No video formats found!",
        "ERROR: Unsupported URL: https://example.test/page",
        "ERROR: unable to download video data: HTTP Error 403: Forbidden",
        "ERROR: [Youtube] abc: n challenge solving failed: Some formats may be missing",
        "ERROR: [Youtube] abc: nsig extraction failed: Some formats may be missing",
        "ERROR: [Foo] abc: Unable to extract the thing",
    ],
)
def test_errors_that_a_newer_yt_dlp_may_fix_get_the_note_without_yt_dlps_sentence(message):
    assert dl.explain_download_error(message, update_note="NOTE").endswith(" NOTE")
    assert "NOTE" not in dl.explain_download_error(message)  # no note given, none added


def test_a_site_cannot_make_the_error_text_take_long_to_read(machine):
    """Regression: the pattern for yt-dlp's "please report" sentence took cubic time on a long run of
    spaces (1,500 of them: 20 s; 4,000: no end in sight), and the site writes the error text. Run in
    a process of its own, because a pattern that never ends would hang the test run. What the pattern costs is the
    time it computes, whatever else the computer does. The clock is for what waits instead of computing."""
    import subprocess

    code = (
        "import time\n"
        "from reel_lens import download as dl\n"
        "sentence = '; please report this issue on  https://github.com/yt-dlp/yt-dlp/issues?q= , filling out the "
        "appropriate issue template. Confirm you are on the latest version using  yt-dlp -U'\n"
        "n = 100_000\n"
        "computed = took = 0.0\n"
        "for text in (\n"
        "    'ERROR: [Foo] abc: Unable to extract' + ' ' * n + sentence,\n"
        "    'ERROR: [Foo] abc: Unable to extract' + ' ' * n + 'x',\n"
        "    'ERROR: x; please report this issue on' + ' ' * n,\n"
        "    'please report this issue on yt-dlp' + ' ' * n + 'x',\n"
        "    'please report this issue on ' * 20_000,\n"
        "    ';' * n + sentence,\n"
        "    '. ' * n + sentence,\n"
        "    '\\t' * n + sentence,\n"
        "):\n"
        "    for explain in (dl.explain_download_error, dl.explain_cookie_load_error):\n"
        "        began, worked = time.perf_counter(), time.process_time()\n"
        "        explain(text)\n"
        "        computed = max(computed, time.process_time() - worked)\n"
        "        took = max(took, time.perf_counter() - began)\n"
        "print(computed, took)\n"
    )

    def attempt(_):
        try:
            done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            pytest.fail("reading an error text with a long run of spaces took more than a minute")
        assert done.returncode == 0, done.stderr
        computed, took = map(float, done.stdout.split())
        assert in_good_time(took, computed, 1.0), f"it took {took:.2f} s and computed for {computed:.2f} s of them"
        return computed

    assert undisturbed(machine, attempt) < 1.0


@pytest.mark.parametrize(
    ("before", "text"),
    [
        (";", "Unable to extract"),
        (".", "Unable to extract"),
        ("", "Unable to extract"),
        ("   ;   ", "Unable to extract"),
        (" \t\n", "Unable to extract"),
    ],
)
def test_the_please_report_sentence_goes_with_the_separator_before_it(before, text):
    assert dl.explain_download_error(text + footer(before)) == text
    assert dl.explain_download_error(text + footer(before), update_note="NOTE") == f"{text} NOTE"
    assert dl.cut_bug_report_footer(text + footer(before)) == (text, True)
    assert dl.cut_bug_report_footer(text) == (text, False)


def test_the_cut_leaves_one_space_where_the_sentence_was_and_none_at_the_ends():
    after = " Retry later."
    assert dl.cut_bug_report_footer("Unable to extract   " + footer(";") + after) == ("Unable to extract Retry later.", True)
    assert dl.cut_bug_report_footer(footer("") + "  Retry later.") == ("Retry later.", True)  # the sentence first
    assert dl.cut_bug_report_footer("Unable to extract" + footer() + "   ") == ("Unable to extract", True)
    assert dl.cut_bug_report_footer("  no sentence here  ") == ("  no sentence here  ", False)


def test_text_after_the_please_report_sentence_stays():
    assert dl.cut_bug_report_footer("Unable to extract" + footer() + " Retry later.") == (
        "Unable to extract Retry later.",
        True,
    )


@pytest.mark.parametrize(
    "message",
    [
        "ERROR: [Foo] abc: This video has been removed by the uploader",
        "ERROR: [Foo] abc: Video unavailable. This video is not available in your country",
        "ERROR: [Foo] abc: HTTP Error 404: Not Found",
        "ERROR: [Foo] abc: Unable to download webpage: HTTP Error 429: Too Many Requests" + footer(),
        "ERROR: unable to open for writing: [Errno 13] Permission denied: 'x.part'" + footer(),
        "ERROR: [Foo] abc: ffmpeg not found" + footer() + " ffmpeg",
    ],
)
def test_other_errors_get_no_update_note(message):
    explained = dl.explain_download_error(message, cookies_set=True, browser="chrome", windows=True, update_note="NOTE")
    assert "NOTE" not in explained


def test_a_login_wall_with_the_yt_dlp_sentence_gets_both_hints():
    message = "ERROR: [Foo] abc: Log in to see this" + footer()
    explained = dl.explain_download_error(message, update_note="NOTE")
    assert "REEL_LENS_COOKIES_FROM_BROWSER=firefox" in explained and explained.endswith("NOTE")


# What yt-dlp 2026.11.23 says when it cannot read the browser's cookies (yt_dlp/cookies.py).
LOCKED = "ERROR: Could not copy Chrome cookie database. See  https://github.com/yt-dlp/yt-dlp/issues/7271  for more info"
DPAPI = "ERROR: Failed to decrypt with DPAPI. See  https://github.com/yt-dlp/yt-dlp/issues/10927  for more info"
NO_PROFILE = 'ERROR: could not find chrome cookies database in "C:\\Users\\u\\AppData\\Local\\Google\\Chrome\\User Data"'
LOGIN_HINT = "log in there again"


def test_a_locked_cookie_database_says_to_close_the_browser_then_names_firefox():
    explained = dl.explain_cookie_load_error(LOCKED, browser="chrome")
    assert "Close the browser completely, also in the system tray" in explained
    assert "REEL_LENS_COOKIES_FROM_BROWSER=firefox" in explained and "REEL_LENS_COOKIES_FILE" in explained
    assert LOGIN_HINT not in explained  # the login is not the problem


def test_cookies_windows_would_not_decrypt_say_that_chromium_browsers_guard_them():
    explained = dl.explain_cookie_load_error(DPAPI, browser="edge")
    assert "Chromium browsers" in explained and "130" in explained
    assert "REEL_LENS_COOKIES_FROM_BROWSER=firefox" in explained
    assert LOGIN_HINT not in explained and "Close the browser" not in explained


def test_a_missing_browser_profile_names_the_browser_and_does_not_ask_to_log_in_again():
    explained = dl.explain_cookie_load_error(NO_PROFILE, browser="chrome")
    assert "cannot find the chrome profile" in explained and "default profile" in explained
    assert LOGIN_HINT not in explained
    explained = dl.explain_cookie_load_error(NO_PROFILE.replace("chrome", "firefox"), browser="firefox")
    assert "cannot find the firefox profile" in explained


@pytest.mark.parametrize("reason", ["[Errno 1] Operation not permitted", "[Errno 13] Permission denied"])
def test_safari_access_denied_explains_the_mac_permission_and_an_alternative(reason):
    message = f"ERROR: {reason}: 'Cookies.binarycookies'"
    explained = dl.explain_cookie_load_error(message, browser="safari")
    assert "Full Disk Access" in explained and "app that starts reel-lens" in explained
    assert "REEL_LENS_COOKIES_FROM_BROWSER=firefox" in explained
    assert "system tray" not in explained
    assert "Full Disk Access" not in dl.explain_cookie_load_error(message, browser="firefox")
    assert "Full Disk Access" not in dl.explain_cookie_load_error("unsupported platform", browser="safari")


def test_safari_access_denied_reaches_the_caller_through_yt_dlp(tmp_path, monkeypatch):
    import yt_dlp.cookies

    def denied(profile, logger):
        raise PermissionError(1, "Operation not permitted", "Cookies.binarycookies")

    monkeypatch.setattr(yt_dlp.cookies, "_extract_safari_cookies", denied)
    settings = Settings(cache_dir=tmp_path, cookies_from_browser="safari")
    with pytest.raises(dl.DownloadError, match="Full Disk Access"):
        dl.download("http://127.0.0.1:9/clip.mp4", settings)


def test_safari_off_a_mac_says_so():
    explained = dl.explain_cookie_load_error("ERROR: unsupported platform: linux", browser="safari")
    assert "can only be read on a Mac" in explained and "firefox" in explained
    plain = dl.explain_cookie_load_error("ERROR: unsupported platform: linux", browser="firefox")
    assert "Safari" not in plain


def test_an_unknown_browser_lists_the_known_ones_in_lowercase_without_a_profile():
    from yt_dlp.cookies import SUPPORTED_BROWSERS

    explained = dl.explain_cookie_load_error('ERROR: unsupported browser: "netscape"', browser="netscape")
    assert set(dl.BROWSERS) == set(SUPPORTED_BROWSERS)  # the list in the hint is yt-dlp's list
    for browser in SUPPORTED_BROWSERS:
        assert browser in explained
    assert "in lowercase, without a profile" in explained
    assert "REEL_LENS_COOKIES_FROM_BROWSER=firefox" in explained


# What reel-lens hands to yt-dlp is the setting as typed, and yt-dlp wants a bare lowercase name: a
# capital letter, a space or a profile ("chrome:Profile 1", which yt-dlp's command line accepts)
# fails with "unsupported browser". Run through yt-dlp itself, on any system, before anything is fetched.
@pytest.mark.parametrize("setting", ["Chrome", "FIREFOX", "chrome ", "chrome:Profile 1", "firefox:default", "chrome+basictext"])
def test_a_browser_setting_yt_dlp_does_not_take_is_explained_from_a_real_yt_dlp_run(tmp_path, setting):
    settings = Settings(cache_dir=tmp_path / "cache", cookies_from_browser=setting)
    with pytest.raises(dl.DownloadError) as caught:
        dl.download("http://127.0.0.1:9/clip.mp4", settings)

    assert f'unsupported browser: "{setting}"' in str(caught.value)
    assert "must be exactly one of brave, chrome, chromium, edge, opera, vivaldi, whale, firefox, safari" in str(caught.value)


CHROMIUM = ["brave", "chrome", "chromium", "edge", "opera", "vivaldi", "whale"]


@pytest.mark.parametrize("loaded", [0, 3])
def test_browser_decryption_warning_reaches_only_the_affected_login_error(tmp_path, monkeypatch, loaded):
    import yt_dlp
    import yt_dlp.cookies

    summary = f"Extracted {loaded} cookies from chrome (2 could not be decrypted)"
    failure = "Login required"

    def read_browser(browser_name, profile, keyring, logger):
        logger.info(summary)
        return yt_dlp.cookies.YoutubeDLCookieJar()

    def fail(self, url, download=True, **kwargs):
        # A site message printed after the browser was read must not count as a browser warning.
        self.to_screen("Extracted 0 cookies from chrome (9 could not be decrypted)")
        raise yt_dlp.utils.DownloadError(failure)

    monkeypatch.setattr(yt_dlp.cookies, "_extract_chrome_cookies", read_browser)
    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", fail)
    settings = Settings(cache_dir=tmp_path, cookies_from_browser="chrome")

    def error():
        with pytest.raises(dl.DownloadError) as caught:
            dl.download("http://127.0.0.1:9/clip.mp4", settings)
        return str(caught.value)

    explained = error()
    assert "could not decrypt" in explained
    assert "REEL_LENS_COOKIES_FROM_BROWSER=firefox" in explained
    assert "already sends cookies" not in explained
    assert summary not in explained

    failure = "HTTP Error 429"
    limited = error()
    assert "Wait before trying again" in limited and "could not decrypt" not in limited

    failure = "Login required"
    summary = "Extracted 3 cookies from chrome"
    ordinary = error()
    assert "already sends cookies" in ordinary and "could not decrypt" not in ordinary


def test_the_chromium_browsers_are_the_ones_yt_dlp_treats_so():
    from yt_dlp.cookies import CHROMIUM_BASED_BROWSERS

    assert sorted(dl.CHROMIUM_BROWSERS) == sorted(CHROMIUM_BASED_BROWSERS) == CHROMIUM


@pytest.mark.parametrize("browser", CHROMIUM)
def test_a_login_wall_despite_chromium_cookies_on_windows_suggests_firefox_or_a_file(browser):
    message = "ERROR: [Instagram] abc: Requested content is not available, rate-limit reached or login required"
    explained = dl.explain_download_error(message, cookies_set=True, browser=browser, windows=True)
    assert f"{browser.capitalize()} on Windows often hides its cookies" in explained
    assert "REEL_LENS_COOKIES_FROM_BROWSER=firefox" in explained and "cookies.txt" in explained


@pytest.mark.parametrize(
    ("browser", "windows"),
    [("chrome", False), ("firefox", True), ("safari", True), (None, True), ("", True)],
)
def test_that_hint_stays_away_where_it_does_not_apply(browser, windows):
    message = "ERROR: This video requires login"
    explained = dl.explain_download_error(message, cookies_set=True, browser=browser, windows=windows)
    assert "often hides its cookies" not in explained
    assert "log in there again" in explained  # the older advice for a cookies file or Firefox is the same


@pytest.mark.parametrize(("platform", "hint"), [("win32", True), ("linux", False), ("darwin", False)])
def test_without_a_given_system_the_hint_follows_the_computer_the_server_runs_on(monkeypatch, platform, hint):
    monkeypatch.setattr(sys, "platform", platform)
    explained = dl.explain_download_error("ERROR: This video requires login", cookies_set=True, browser="chrome")
    assert ("often hides its cookies" in explained) is hint


def test_a_login_wall_without_cookies_asks_for_the_setting_as_before():
    explained = dl.explain_download_error("ERROR: This video requires login", cookies_set=False, windows=True)
    assert "set REEL_LENS_COOKIES_FROM_BROWSER=firefox" in explained
    assert "often hides" not in explained


@pytest.mark.skipif(sys.platform == "win32", reason="the profile folders searched differ on Windows")
@pytest.mark.parametrize("browser", ["chrome", "firefox"])
def test_a_browser_without_a_profile_gets_the_hint_from_a_real_yt_dlp_run(tmp_path, monkeypatch, browser):
    """yt-dlp itself looks for the profile, in this empty home folder, and its message gets the hint."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(cache_dir=tmp_path / "cache", cookies_from_browser=browser)
    with pytest.raises(dl.DownloadError) as caught:
        dl.download("http://127.0.0.1:9/clip.mp4", settings)

    assert f"could not find {browser} cookies database" in str(caught.value)
    assert f"cannot find the {browser} profile" in str(caught.value)
    assert LOGIN_HINT not in str(caught.value)
    assert str(home) not in str(caught.value)  # the user name stays out of the message
    assert "~/" in str(caught.value)


def _chromium_cookie_database(home: Path, content: bytes | None = None) -> Path:
    """Chrome's cookie database where yt-dlp looks on Linux, as a file of the given bytes or an empty sqlite file."""
    profile = home / ".config" / "google-chrome" / "Default"
    profile.mkdir(parents=True)
    database = profile / "Cookies"
    if content is not None:
        database.write_bytes(content)
    else:
        sqlite3.connect(database).close()
    return database


def _firefox_database_without_cookie_table(home: Path) -> Path:
    profile = home / ".mozilla" / "firefox" / "test.default"
    profile.mkdir(parents=True)
    database = profile / "cookies.sqlite"
    db = sqlite3.connect(database)
    db.execute("CREATE TABLE unrelated (x TEXT)")
    db.commit()
    db.close()
    return database


# What yt-dlp says when it finds the browser's cookie database but cannot use it (measured with
# yt-dlp 2026.11.23, whose messages are sqlite's own): none of them is a login wall.
@pytest.mark.skipif(sys.platform != "linux", reason="the profile folders searched differ per system")
@pytest.mark.parametrize(
    ("browser", "make_database", "says"),
    [
        ("chrome", lambda home: _chromium_cookie_database(home, b"not a database " * 40), "file is not a database"),
        ("chrome", _chromium_cookie_database, "no such table: meta"),
        ("firefox", _firefox_database_without_cookie_table, "no such table: moz_cookies"),
    ],
    ids=["damaged-chrome", "empty-chrome", "firefox-without-cookie-table"],
)
def test_a_cookie_database_yt_dlp_cannot_load_is_not_called_a_login_problem(
    home, tmp_path, monkeypatch, browser, make_database, says
):
    """Regression: "no such table: moz_cookies" ended with "log in there again in that browser", the
    others with no advice at all, though the site had not been asked for anything yet."""
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    make_database(home)
    settings = Settings(cache_dir=tmp_path / "cache", cookies_from_browser=browser)
    with pytest.raises(dl.DownloadError) as caught:
        dl.download("http://127.0.0.1:9/clip.mp4", settings)

    message = str(caught.value)
    assert says in message
    assert f"reel-lens could not load the cookies of {browser}." in message
    assert dl.GENERIC_COOKIE_HINT in message
    assert LOGIN_HINT not in message and "already sends cookies" not in message
    assert "This yt-dlp is" not in message  # a newer yt-dlp would not read a damaged database either


@pytest.mark.skipif(sys.platform != "linux", reason="the profile folders searched differ per system")
def test_cookies_are_loaded_before_the_site_is_asked(tmp_path, monkeypatch):
    """A login wall the site would answer is not what the user sees when the cookies cannot be loaded."""
    import yt_dlp

    def login_wall(self, url, download=True, **kwargs):
        raise yt_dlp.utils.DownloadError("ERROR: [Generic] reel: This video requires login")

    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", login_wall)
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(cache_dir=tmp_path / "cache", cookies_from_browser="chrome")
    with pytest.raises(dl.DownloadError) as caught:
        dl.download("http://127.0.0.1:9/clip.mp4", settings)

    assert "reel-lens cannot find the chrome profile" in str(caught.value)
    assert "requires login" not in str(caught.value)
    assert LOGIN_HINT not in str(caught.value)


def test_the_general_cookie_hint_names_the_source_it_was_given_or_none():
    named = dl.explain_cookie_load_error("ERROR: database disk image is malformed", browser="brave")
    assert named.startswith("database disk image is malformed reel-lens could not load the cookies of brave. ")
    unnamed = dl.explain_cookie_load_error("ERROR: failed to load cookies")
    assert unnamed.startswith("failed to load cookies reel-lens could not load the cookies it was given. ")
    for explained in (named, unnamed):
        assert explained.endswith(dl.GENERIC_COOKIE_HINT)
        assert "close it completely, also in the system tray" in explained
        assert "export a cookies.txt and set REEL_LENS_COOKIES_FILE" in explained
        assert "log in" not in explained.lower()
    # a message with a known hint gets that one, not the general one
    assert dl.GENERIC_COOKIE_HINT not in dl.explain_cookie_load_error(LOCKED, browser="chrome")


# --- the home folder is shown as ~ ---


def test_the_home_folder_is_shown_as_a_tilde_wherever_it_appears():
    text = 'could not find firefox cookies database in \'/home/al/.mozilla\', "/home/al/snap/firefox", /home/al.'
    assert dl.hide_home(text, home="/home/al") == (
        "could not find firefox cookies database in '~/.mozilla', \"~/snap/firefox\", ~."
    )
    assert dl.hide_home("/home/al", home="/home/al/") == "~"  # a trailing separator does not matter


def test_a_folder_that_only_starts_like_the_home_folder_stays():
    for text in ("/home/alice/x", "/home/al-2/x", "/home/al.old/x", "/srv/home/al/x", "x/home/al/y", "/home/al_/x"):
        assert dl.hide_home(text, home="/home/al") == text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (r"C:\Users\Al\AppData\Local\x.part", r"~\AppData\Local\x.part"),
        ("C:/Users/Al/AppData/Local/x.part", "~/AppData/Local/x.part"),  # yt-dlp and URLs
        (r"[Errno 13] Permission denied: 'C:\\Users\\Al\\x.part'", r"[Errno 13] Permission denied: '~\\x.part'"),
        (r"C:\Users\Alice\x", r"C:\Users\Alice\x"),
    ],
    ids=["backslashes", "slashes", "repr of a path", "other user"],
)
def test_a_windows_home_folder_is_found_as_typed_with_slashes_and_doubled(text, expected):
    assert dl.hide_home(text, home="C:\\Users\\Al", ignore_case=True) == expected


def test_case_counts_only_where_the_system_ignores_it(monkeypatch):
    text = r"c:\users\AL\x"
    assert dl.hide_home(text, home=r"C:\Users\Al", ignore_case=True) == r"~\x"
    assert dl.hide_home(text, home=r"C:\Users\Al", ignore_case=False) == text
    for platform, shown in (("win32", True), ("linux", False), ("darwin", False)):
        monkeypatch.setattr(sys, "platform", platform)
        assert (dl.hide_home(text, home=r"C:\Users\Al") != text) is shown


@pytest.mark.parametrize("home", ["", "/", "//", "C:\\", "C:", "\\", "no separator"])
def test_nothing_changes_when_the_home_folder_is_no_more_than_a_root(home):
    text = "/home/al/x C:\\Users\\Al\\x / C: no separator"
    assert dl.hide_home(text, home=home) == text


def test_the_computers_home_folder_is_used_unless_given(home):
    assert dl.hide_home(f"in {home}/x") == "in ~/x"


def test_a_computer_without_a_home_folder_keeps_the_text(monkeypatch):
    def no_home():
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "home", no_home)
    assert dl.hide_home("in /home/al/x") == "in /home/al/x"


def test_yt_dlp_messages_show_the_home_folder_as_a_tilde(home):
    message = f"ERROR: unable to open for writing: [Errno 13] Permission denied: '{home}/videos/x.part'"
    explained = dl.explain_download_error(message)
    assert "Permission denied: '~/videos/x.part'" in explained
    assert str(home) not in explained


def test_a_cookies_file_in_the_home_folder_is_named_with_a_tilde(home, tmp_path, monkeypatch):
    _no_fetch(monkeypatch)
    with pytest.raises(dl.DownloadError) as err:
        dl.download("https://www.example.com/v/1", Settings(cache_dir=tmp_path / "cache", cookies_file=home / "c.txt"))
    assert str(err.value).startswith(f"The cookies file ~{os.sep}c.txt (REEL_LENS_COOKIES_FILE) does not exist.")


def test_a_download_folder_in_the_home_folder_is_named_with_a_tilde(home, monkeypatch):
    """The OS error repeats the path too: both are shown with ~."""
    _no_fetch(monkeypatch)
    cache = home / ".cache" / "reel-lens"
    cache.parent.mkdir()
    cache.write_text("not a folder", encoding="utf-8")
    with pytest.raises(dl.DownloadError) as err:
        dl.download("https://example.invalid/reel.mp4", Settings(cache_dir=cache))
    message = str(err.value)
    assert message.startswith(f"Cannot use the download folder {Path('~/.cache/reel-lens/videos')}: ")
    assert str(home) not in message and "REEL_LENS_CACHE" in message


def _over_stdio(tmp_path: Path, url: str, extra_env: dict[str, str] | None = None):
    import anyio
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    home = str(tmp_path / "home")
    env = {"REEL_LENS_CACHE": str(tmp_path / "cache"), "HOME": home, "USERPROFILE": home}
    env |= {"REEL_LENS_LOCAL_SERVERS": "127.0.0.1", **(extra_env or {})}

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "reel_lens"], env=env)
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            return await session.call_tool("watch_video", {"url": url})

    result = anyio.run(run)
    return result.is_error, " ".join(c.text for c in result.content if c.type == "text")


@pytest.fixture
def plain_page_site(tmp_path, monkeypatch):
    """A local web page that is no video, for the real server to be pointed at."""
    root = tmp_path / "site"
    root.mkdir()
    (root / "page.html").write_text("<html><body>No video here.</body></html>")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    handler.func.log_message = lambda *args: None
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/page.html"
    httpd.shutdown()


def test_over_stdio_a_page_yt_dlp_cannot_use_comes_back_with_the_note(plain_page_site, tmp_path):
    is_error, text = _over_stdio(tmp_path, plain_page_site)

    assert is_error
    assert "Unsupported URL" in text and "yt-dlp does not know this site" in text
    assert re.search(rf"This yt-dlp is {re.escape(_yt_dlp_version())} {AGE}", text), text
    assert f"uvx --python={dl.PYTHON} --refresh reel-lens-mcp --version" in text


def test_over_stdio_a_link_to_this_computer_comes_back_with_the_setting_for_it(plain_page_site, tmp_path):
    is_error, text = _over_stdio(tmp_path, plain_page_site, {"REEL_LENS_LOCAL_SERVERS": ""})

    assert is_error
    assert "they can set REEL_LENS_LOCAL_SERVERS to 127.0.0.1 in the MCP server's settings" in text
    assert "yt-dlp is" not in text and "No video here" not in text


def test_over_stdio_a_path_in_the_home_folder_comes_back_with_a_tilde(tmp_path):
    home = tmp_path / "home"
    is_error, text = _over_stdio(
        tmp_path, "https://example.test/video", {"REEL_LENS_COOKIES_FILE": str(home / "missing-cookies.txt")}
    )

    assert is_error
    assert "The cookies file ~" in text and "missing-cookies.txt (REEL_LENS_COOKIES_FILE) does not exist" in text
    assert str(home) not in text


def test_over_stdio_a_browser_setting_with_a_capital_comes_back_with_the_list_of_browsers(tmp_path):
    is_error, text = _over_stdio(
        tmp_path, "https://example.test/video", {"REEL_LENS_COOKIES_FROM_BROWSER": "Chrome"}
    )

    assert is_error
    assert 'unsupported browser: "Chrome"' in text
    assert "must be exactly one of brave, chrome, chromium, edge, opera, vivaldi, whale, firefox, safari" in text
    assert "in lowercase, without a profile" in text


def test_camtasia_pages_with_the_same_basename_keep_their_own_clips(media_site, tmp_path, clip, silent_clip):
    """yt-dlp's CamtasiaEmbedIE still calls Element.getchildren() (removed in Python 3.9), so media_site supplies
    the extracted entries with extractor_key='CamtasiaEmbed'."""
    settings = Settings(cache_dir=tmp_path / "cache")
    for name, source in [("first", clip), ("second", silent_clip)]:
        media_site.put(f"{name}.mp4", source)
        media_site.pages[name] = lambda ie, base, file=f"{name}.mp4": {
            "id": "clip",
            "title": "Lesson",
            "url": f"{base}/{file}",
            "ext": "mp4",
            "extractor": "CamtasiaEmbed",
            "extractor_key": "CamtasiaEmbed",
        }

    first = dl.download(media_site.page("first"), settings)
    second = dl.download(media_site.page("second"), settings)
    assert first.site == second.site == "CamtasiaEmbed"
    assert first.video_id == second.video_id == "clip"
    assert first.path.read_bytes() == clip.read_bytes()
    assert second.path.read_bytes() == silent_clip.read_bytes()
    assert first.path != second.path


def test_wordpress_playlist_pages_with_the_same_basename_keep_their_own_clips(local_site, tmp_path, clip, silent_clip):
    root = tmp_path / "site"
    settings = Settings(cache_dir=tmp_path / "cache")
    for name, source in [("first", clip), ("second", silent_clip)]:
        folder = root / name
        folder.mkdir()
        (folder / "clip.mp4").write_bytes(source.read_bytes())
        payload = json.dumps({"tracks": [{"src": f"{local_site}/{name}/clip.mp4", "title": "Clip"}]})
        (folder / "page.html").write_text(
            f'<html><script type="application/json" class="wp-playlist-script">{payload}</script></html>',
            encoding="utf-8",
        )

    first = dl.download(f"{local_site}/first/page.html", settings)
    second = dl.download(f"{local_site}/second/page.html", settings)
    assert first.site == second.site == "WordpressPlaylistEmbed"
    assert first.video_id == second.video_id == "clip"
    assert first.path.read_bytes() == clip.read_bytes()
    assert second.path.read_bytes() == silent_clip.read_bytes()
    assert first.path != second.path


def test_wordpress_mini_audio_player_pages_with_the_same_basename_keep_their_own_clips(
    local_site, tmp_path, clip, silent_clip
):
    root = tmp_path / "site"
    settings = Settings(cache_dir=tmp_path / "cache")
    for name, source in [("first", clip), ("second", silent_clip)]:
        folder = root / name
        folder.mkdir()
        (folder / "clip.mp4").write_bytes(source.read_bytes())
        (folder / "page.html").write_text(
            "<html><script>function initializeMiniAudioPlayer(){ "
            'jQuery("a[href*=\'.mp4\']").mb_miniPlayer(); }</script>'
            f'<a href="{local_site}/{name}/clip.mp4">Clip</a></html>',
            encoding="utf-8",
        )

    first = dl.download(f"{local_site}/first/page.html", settings)
    second = dl.download(f"{local_site}/second/page.html", settings)
    assert first.site == second.site == "WordpressMiniAudioPlayerEmbed"
    assert first.video_id == second.video_id == "clip"
    assert first.path.read_bytes() == clip.read_bytes()
    assert second.path.read_bytes() == silent_clip.read_bytes()
    assert first.path != second.path


def test_rtmp_pages_with_the_same_basename_keep_their_own_clips(media_site, tmp_path, monkeypatch, clip, silent_clip):
    from yt_dlp.downloader.rtmp import RtmpFD

    sources = {"rtmp://example.com/first/clip": clip, "rtmp://example.com/second/clip": silent_clip}

    def fake_rtmp(self, filename, info_dict):
        media_site.put(filename, sources[info_dict["url"]])  # an absolute path, so it lands right there
        self._hook_progress(
            {"status": "finished", "filename": filename, "downloaded_bytes": Path(filename).stat().st_size},
            info_dict,
        )
        return True

    monkeypatch.setattr(RtmpFD, "real_download", fake_rtmp)
    media_site.pages["first"] = lambda ie, base: ie.url_result("rtmp://example.com/first/clip")
    media_site.pages["second"] = lambda ie, base: ie.url_result("rtmp://example.com/second/clip")
    settings = Settings(cache_dir=tmp_path / "cache")

    first = dl.download(media_site.page("first"), settings)
    second = dl.download(media_site.page("second"), settings)
    assert first.site == second.site == "Rtmp"
    assert first.video_id == second.video_id == "clip"
    assert first.path.read_bytes() == clip.read_bytes()
    assert second.path.read_bytes() == silent_clip.read_bytes()
    assert first.path != second.path
