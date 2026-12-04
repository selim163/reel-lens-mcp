from pathlib import Path

from reel_lens.config import Settings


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
