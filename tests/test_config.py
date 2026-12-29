import os
import stat
from pathlib import Path

import pytest

from reel_lens import transcribe as tr
from reel_lens.config import REPLY_SECONDS, Settings, cache_folder
from reel_lens.download import prepare_download_folder


def test_default_cache_is_outside_appdata(monkeypatch, tmp_path):
    """Regression (Windows, Dec 2026): Claude Desktop is an MSIX app and Windows redirects AppData
    writes of its child processes into a hidden package folder, so the cache must not live there."""
    for name in ("REEL_LENS_CACHE", "XDG_CACHE_HOME"):
        monkeypatch.delenv(name, raising=False)
    appdata = tmp_path / "AppData" / "Local"
    monkeypatch.setenv("LOCALAPPDATA", str(appdata))
    cache = Settings.from_env().cache_dir
    assert cache == Path.home() / ".cache" / "reel-lens"
    assert appdata not in cache.parents


def test_cache_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("REEL_LENS_CACHE", str(tmp_path / "mine"))
    assert Settings.from_env().cache_dir == tmp_path / "mine"
    monkeypatch.delenv("REEL_LENS_CACHE")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert Settings.from_env().cache_dir == tmp_path / "xdg" / "reel-lens"


def test_the_time_to_answer_is_a_setting(monkeypatch):
    monkeypatch.delenv("REEL_LENS_REPLY_SECONDS", raising=False)
    assert Settings.from_env().reply_seconds == REPLY_SECONDS < 30, "the shortest limit of an app in docs/clients.md"
    monkeypatch.setenv("REEL_LENS_REPLY_SECONDS", "170")
    assert Settings.from_env().reply_seconds == 170


@pytest.mark.skipif(os.name != "posix", reason="on Windows the user's profile is closed to others anyway")
def test_other_users_cannot_look_into_the_default_cache(monkeypatch, tmp_path):
    """It holds what was said in the user's own recordings."""
    before = os.umask(0o022)
    try:
        monkeypatch.delenv("REEL_LENS_CACHE", raising=False)
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
        settings = Settings.from_env()

        def rights(folder):
            return stat.S_IMODE(folder.stat().st_mode)

        assert cache_folder(settings, "videos") == settings.cache_dir / "videos" and settings.cache_dir.is_dir()
        assert rights(settings.cache_dir) == 0o700
        settings.cache_dir.chmod(0o755)  # made with other rights
        cache_folder(settings, "locks")
        assert rights(settings.cache_dir) == 0o700

        # A folder the user chose keeps its rights, whether by the setting or by a link.
        monkeypatch.setenv("REEL_LENS_CACHE", str(tmp_path / "mine"))
        mine = Settings.from_env()
        cache_folder(mine, "videos")
        assert rights(mine.cache_dir) == 0o755
        monkeypatch.delenv("REEL_LENS_CACHE")
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "linked"))
        (tmp_path / "linked").mkdir()
        (tmp_path / "linked" / "reel-lens").symlink_to(tmp_path / "mine")
        cache_folder(Settings.from_env(), "locks")
        assert (tmp_path / "mine" / "locks").is_dir() and rights(tmp_path / "mine") == 0o755
    finally:
        os.umask(before)


@pytest.mark.skipif(os.name != "posix", reason="as above")
def test_a_download_and_a_transcript_each_close_the_default_cache(monkeypatch, tmp_path):
    """Either can be the first to make it."""
    monkeypatch.delenv("REEL_LENS_CACHE", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    settings = Settings.from_env()
    prepare_download_folder(settings)
    assert stat.S_IMODE(settings.cache_dir.stat().st_mode) == 0o700
    settings.cache_dir.chmod(0o755)
    monkeypatch.setattr(tr, "_transcribe", lambda *_: "made")
    (tmp_path / "own.mp4").write_bytes(b"video")
    assert tr.transcribe(tmp_path / "own.mp4", settings) == "made"
    assert stat.S_IMODE(settings.cache_dir.stat().st_mode) == 0o700


def test_a_cache_that_takes_no_rights_is_used_as_it_is(monkeypatch, tmp_path):
    """Some network drives refuse them, and so does a folder of another user."""

    def refused(self, mode):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.delenv("REEL_LENS_CACHE", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    settings = Settings.from_env()
    settings.cache_dir.mkdir()
    settings.cache_dir.chmod(0o755)
    monkeypatch.setattr(Path, "chmod", refused)
    assert cache_folder(settings, "videos").is_dir()
