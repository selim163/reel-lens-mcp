"""scripts/check_mcpb.py starting the extension the way a Mac app would (`--like-macos-app`).

A Mac app started from the Dock or Finder doesn't read the shell profile: it gets launchd's default
PATH, /usr/bin:/bin:/usr/sbin:/sbin, and Claude Desktop was reported to look for commands only in
fixed folders such as /usr/local/bin and /opt/homebrew/bin, where Homebrew puts them. The official
uv installer uses ~/.local/bin, which none of these cover. The CI job `extension` starts the
extension on macOS this way, from the root folder, with a server that only has that PATH. It
shows whether the start works in this assumed environment, not how the real app behaves.
The rest of check_mcpb.py is covered by tests/test_extension.py.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


load_script("build_mcpb")  # check_mcpb imports BUNDLE_FILES from it
check_mcpb = load_script("check_mcpb")
UV = "uv.bat" if os.name == "nt" else "uv"


def fake_uv(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    uv = folder / UV
    uv.write_text("@echo off\n" if os.name == "nt" else "#!/bin/sh\n", encoding="utf-8")
    uv.chmod(0o755)
    return uv


def test_a_mac_app_finds_uv_only_in_its_own_folders(tmp_path, monkeypatch):
    shell_uv = fake_uv(tmp_path / "home" / ".local" / "bin")  # the official installer's folder
    brew_uv = fake_uv(tmp_path / "opt" / "homebrew" / "bin")
    monkeypatch.setenv("PATH", str(shell_uv.parent))
    search = [str(tmp_path / "usr" / "local" / "bin"), str(brew_uv.parent)]

    executable, env, cwd = check_mcpb.launch("uv", {"PATH": "x", "UV_NO_BUILD": "1"}, tmp_path, like_app=True, search=search)
    assert Path(executable) == brew_uv
    assert env == {"PATH": check_mcpb.APP_PATH, "UV_NO_BUILD": "1"}
    assert cwd == os.path.abspath(os.sep)

    # The same start in a shell finds the uv on PATH and keeps the folder it was given.
    executable, env, cwd = check_mcpb.launch("uv", {"PATH": "x"}, tmp_path, like_app=False)
    assert Path(executable) == shell_uv
    assert env == {"PATH": "x"}
    assert cwd == str(tmp_path)


def test_a_mac_app_without_uv_in_its_folders_says_what_to_do(tmp_path, monkeypatch):
    fake_uv(tmp_path / "home" / ".local" / "bin")
    monkeypatch.setenv("PATH", str(tmp_path / "home" / ".local" / "bin"))
    with pytest.raises(SystemExit) as error:
        check_mcpb.launch("uv", {}, tmp_path, like_app=True, search=[str(tmp_path / "empty")])
    message = str(error.value)
    assert "brew install uv" in message and "/usr/local/bin" in message


def test_app_folders_are_launchds_path_and_homebrews():
    assert check_mcpb.APP_PATH == "/usr/bin:/bin:/usr/sbin:/sbin"
    assert check_mcpb.APP_SEARCH == [*check_mcpb.APP_PATH.split(":"), "/usr/local/bin", "/opt/homebrew/bin"]
