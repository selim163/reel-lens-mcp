"""Programs come from the folders PATH names (programs.py)."""

import ctypes
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from reel_lens import download as dl
from reel_lens import installer, programs, server, updater


def _program(folder: Path, name: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (f"{name}.exe" if sys.platform == "win32" else name)
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(0o755)
    return path


@pytest.fixture
def project(tmp_path, monkeypatch):
    """The working folder has its own ffmpeg, uvx, uv and deno; PATH names no folder with one."""
    folder = tmp_path / "project"
    for name in ("ffmpeg", "uvx", "uv", "deno"):
        _program(folder, name)
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.chdir(folder)
    monkeypatch.setenv("PATH", os.pathsep.join([".", "", os.path.join("..", "project"), str(empty)]))
    monkeypatch.delenv("UV", raising=False)
    return folder


def test_ffmpeg_comes_from_path_or_imageio_ffmpeg(project):
    import imageio_ffmpeg

    assert dl.find_ffmpeg() == imageio_ffmpeg.get_ffmpeg_exe()
    assert Path(dl.find_ffmpeg()).is_absolute()


def test_setup_takes_uvx_from_path(project, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(programs, "known_folders", lambda _name: [])  # this computer may have Node.js there
    home = tmp_path / "home"
    home.mkdir()
    installer.install(home)
    entry = json.loads((home / ".codex" / "plugins" / "reel-lens" / ".mcp.json").read_text(encoding="utf-8"))
    assert entry["mcpServers"]["reel-lens"]["command"] == "uvx"
    err = capsys.readouterr().err
    assert "uvx was not found" in err and "YouTube needs Deno" in err


def test_the_updater_takes_uv_from_path(project):
    assert updater._uv() is None


@pytest.mark.parametrize("quoted", [False, True])
def test_a_program_on_path_is_found_by_its_full_path(tmp_path, monkeypatch, quoted):
    first, second = _program(tmp_path / "first", "tool"), _program(tmp_path / "second", "tool")
    folder = f'"{first.parent}"' if quoted else str(first.parent)
    monkeypatch.setenv("PATH", os.pathsep.join([str(tmp_path / "missing"), folder, str(second.parent)]))
    assert programs.on_path("tool") == str(first)


def test_the_working_folder_counts_when_path_names_it(project, monkeypatch):
    monkeypatch.setenv("PATH", str(project))
    assert Path(programs.on_path("ffmpeg")).parent == project


def test_only_a_file_that_can_be_run_is_taken(tmp_path, monkeypatch):
    folder = tmp_path / "bin"
    (folder / ("tool.exe" if sys.platform == "win32" else "tool")).mkdir(parents=True)
    monkeypatch.setenv("PATH", str(folder))
    assert programs.on_path("tool") is None  # a folder of that name
    monkeypatch.delenv("PATH")
    assert programs.on_path("tool") is None


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no execute bit")
def test_a_file_without_the_execute_bit_is_not_taken(tmp_path, monkeypatch):
    path = _program(tmp_path / "bin", "tool")
    path.chmod(0o644)
    monkeypatch.setenv("PATH", str(path.parent))
    assert programs.on_path("tool") is None


@pytest.mark.parametrize("argument", ["--version", "setup"])
def test_the_server_sets_the_search_rule_first(monkeypatch, argument):
    done = []
    monkeypatch.setattr(server, "leave_out_working_folder", lambda: done.append("rule"))
    monkeypatch.setattr(server, "_command_line", lambda _args: done.append("work") or 0)
    monkeypatch.setattr(installer, "main", lambda _args: done.append("work") or 0)
    monkeypatch.setattr(sys, "argv", ["reel-lens-mcp", argument])
    with pytest.raises(SystemExit):
        server.main()
    assert done == ["rule", "work"]


@pytest.mark.parametrize("answer", [1, 0])
def test_the_search_rule_as_windows_is_asked_for_it(monkeypatch, capfd, answer):
    """With stand-ins, so that every system runs this. The next test asks a real Windows."""
    asked = []

    def system_folder(text, size):
        text.value = "C:\\Windows\\System32"
        return len(text.value)

    kernel32 = SimpleNamespace(GetSystemDirectoryW=system_folder, SetDllDirectoryW=lambda text: asked.append(text.value) or answer)
    monkeypatch.setattr(programs, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(ctypes, "WinDLL", lambda name, **_: kernel32, raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 5, raising=False)
    monkeypatch.setattr(ctypes, "WinError", lambda code: OSError(f"error {code}"), raising=False)
    monkeypatch.setenv("NoDefaultCurrentDirectoryInExePath", "")
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath")
    programs.leave_out_working_folder()
    assert os.environ["NoDefaultCurrentDirectoryInExePath"] == "1" and asked == ["C:\\Windows\\System32"]
    assert ("Windows kept its own search order for libraries: error 5" in capfd.readouterr().err) == (not answer)


def test_a_folder_on_path_that_can_not_be_looked_into(tmp_path, monkeypatch):
    tool, look = _program(tmp_path / "second", "tool"), Path.is_file

    def is_file(path):
        if path.parent.name == "first":
            raise PermissionError("no")
        return look(path)

    monkeypatch.setattr(Path, "is_file", is_file)
    monkeypatch.setenv("PATH", os.pathsep.join([str(tmp_path / "first"), str(tool.parent)]))
    assert programs.on_path("tool") == str(tool)


LOOK_UP = """
import ctypes, subprocess, sys
from reel_lens.programs import leave_out_working_folder

kind, rule = sys.argv[1:]
if rule == "rule":
    leave_out_working_folder()
if kind == "library":  # as CTranslate2 loads cublas64_12.dll
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.LoadLibraryA.restype = ctypes.c_void_p
    found = kernel32.LoadLibraryA(b"reel-lens-probe.dll")
else:
    try:
        found = subprocess.run(["reel-lens-probe"], capture_output=True, timeout=60)
    except FileNotFoundError:
        found = None
print("found" if found else "not found")
"""


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own search")
@pytest.mark.parametrize("kind, file", [("program", "hostname.exe"), ("library", "version.dll")])
@pytest.mark.parametrize(
    "rule, place, expected",
    [
        ("plain", "working folder", "found"),  # Windows' own way, which the rule is there for
        ("rule", "working folder", "not found"),
        ("rule", "PATH", "found"),  # CUDA's libraries are often there
    ],
)
def test_a_bare_name_is_looked_up_on_path_on_windows(tmp_path, kind, file, rule, place, expected):
    project, on_path = tmp_path / "project", tmp_path / "on-path"
    project.mkdir()
    on_path.mkdir()
    folder = on_path if place == "PATH" else project
    shutil.copy(Path(os.environ["SystemRoot"]) / "System32" / file, folder / f"reel-lens-probe{file[-4:]}")
    env = {k: v for k, v in os.environ.items() if k.upper() != "NODEFAULTCURRENTDIRECTORYINEXEPATH"}
    env["PATH"] = os.pathsep.join([str(on_path), env.get("PATH", "")])
    run = subprocess.run(
        [sys.executable, "-c", LOOK_UP, kind, rule], cwd=project, env=env, capture_output=True, text=True, timeout=120
    )
    assert run.stdout.strip() == expected, run.stderr
