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
import json
import math
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from reel_lens import updater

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


def test_the_option_reaches_the_start(monkeypatch):
    started = []
    monkeypatch.setattr(check_mcpb, "check_contents", lambda mcpb, version: {"manifest": True})
    monkeypatch.setattr(check_mcpb, "start", lambda *args, **kwargs: started.append(kwargs["like_app"]))
    check_mcpb.main(["reel-lens.mcpb", "--like-macos-app"])
    check_mcpb.main(["reel-lens.mcpb"])
    assert started == [True, False]


def test_start_unpacks_into_a_folder_with_spaces_and_umlauts_and_starts_like_an_app(tmp_path, monkeypatch):
    """Claude Desktop's folders have spaces, and user names often have letters beyond ASCII."""
    assert " " in str(check_mcpb.UNPACK_FOLDER) and not str(check_mcpb.UNPACK_FOLDER).isascii()
    mcpb = load_script("build_mcpb").build(tmp_path / "reel-lens.mcpb")
    manifest = check_mcpb.check_contents(mcpb, check_mcpb.json.loads((ROOT / "server.json").read_text())["version"])
    seen = {}
    real_host_config = check_mcpb.host_config

    def host_config(manifest, dirname):
        seen["folder"] = dirname
        return real_host_config(manifest, dirname)

    def launch(command, env, folder, like_app, search=None):
        seen["like_app"] = like_app
        raise RuntimeError("stop before starting anything")

    monkeypatch.setattr(check_mcpb, "host_config", host_config)
    monkeypatch.setattr(check_mcpb, "launch", launch)
    with pytest.raises(RuntimeError, match="stop before"):
        check_mcpb.start(mcpb, manifest, "0.0.0", None, like_app=True)
    assert seen["folder"].parts[-2:] == check_mcpb.UNPACK_FOLDER.parts
    assert (seen["like_app"]) is True


def test_the_script_checks_the_archive_when_started(tmp_path):
    """The CI job runs the file as a script; without its main() call every check would pass."""
    mcpb = load_script("build_mcpb").build(tmp_path / "reel-lens.mcpb")
    version = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))["version"]
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_mcpb.py"), str(mcpb), "--no-start"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert f"reel-lens.mcpb holds {len(check_mcpb.BUNDLE_FILES)} files for {version}" in result.stderr
    assert result.stdout == ""
    mcpb.write_bytes(b"not a zip")
    broken = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_mcpb.py"), str(mcpb), "--no-start"],
        capture_output=True, text=True, check=False,
    )
    assert broken.returncode != 0


def lock_with(folder: Path, version: str) -> None:
    (folder / "uv.lock").write_text(f'version = 1\n\n[[package]]\nname = "yt-dlp"\nversion = "{version}"\n', encoding="utf-8")


def answers(monkeypatch, stdout: str = "", stderr: str = "", effect=None):
    """uv_call without uv: records the arguments, runs an optional effect, returns the output."""
    calls = []

    def uv_call(uv, args, env, stdin=subprocess.DEVNULL):
        calls.append(args)
        if effect:
            effect(args) if stdin is subprocess.DEVNULL else effect(args, stdin)
        return subprocess.CompletedProcess([uv, *args], 0, stdout, stderr)

    monkeypatch.setattr(check_mcpb, "uv_call", uv_call)
    return calls


def test_going_back_needs_an_older_yt_dlp(tmp_path, monkeypatch):
    lock_with(tmp_path, "2026.12.6")
    calls = answers(monkeypatch, effect=lambda args: args[0] == "lock" and lock_with(tmp_path, "2026.11.23"))
    assert check_mcpb.take_back_yt_dlp("uv", tmp_path, {}) == ("2026.11.23", "2026.12.6")
    assert calls[0] == ["lock", "--directory", str(tmp_path), "--upgrade-package", "yt-dlp<2026.12.6"]
    assert calls[1] == ["sync", "--locked", "--directory", str(tmp_path)]
    answers(monkeypatch)  # uv found nothing older
    with pytest.raises(SystemExit, match="could not go back from yt-dlp 2026.11.23"):
        check_mcpb.take_back_yt_dlp("uv", tmp_path, {})


def test_the_update_check_must_prepare_a_newer_yt_dlp_and_leave_uv_lock(tmp_path, monkeypatch):
    lock_with(tmp_path, "2026.1.1")
    ready = "[reel-lens update] 2026-12-08 12:00:00 update check: ready (yt-dlp 2026.1.1 -> 2026.2.2)\n"
    calls = answers(monkeypatch, stderr=ready)
    check_mcpb.run_update_check("uv", tmp_path, {}, "2026.1.1")
    assert calls == [["run", "--locked", "--directory", str(tmp_path), "python", "-I", "-m", "reel_lens.updater", "check", str(tmp_path), "--until-stdin-closes"]]
    assert check_mcpb.WATCH_FLAG == updater.WATCH_FLAG
    answers(monkeypatch, stderr="... update check: up to date (yt-dlp 2026.1.1)\n")
    with pytest.raises(SystemExit, match="did not prepare"):
        check_mcpb.run_update_check("uv", tmp_path, {}, "2026.1.1")
    answers(monkeypatch, stdout="hello", stderr=ready)
    with pytest.raises(SystemExit, match="wrote to stdout"):
        check_mcpb.run_update_check("uv", tmp_path, {}, "2026.1.1")
    answers(monkeypatch, stderr=ready)
    assert check_mcpb.run_update_check("uv", tmp_path, {}, "2026.1.1") is True
    answers(monkeypatch, stderr=ready, effect=lambda args, stdin: lock_with(tmp_path, "2026.2.2"))
    with pytest.raises(SystemExit, match="changed uv.lock"):
        check_mcpb.run_update_check("uv", tmp_path, {}, "2026.1.1")
    stopped = "[reel-lens update] 2026-12-08 12:00:00 update check stopped: the server ended\n"
    answers(monkeypatch, stderr=ready + stopped)
    with pytest.raises(SystemExit, match="stopped although its stdin was still open"):
        check_mcpb.run_update_check("uv", tmp_path, {}, "2026.1.1")


# Reads its stdin in a thread: exit 0 while the pipe stays open, 1 as soon as it closes.
STDIN_OPEN = "import os, threading; t = threading.Thread(target=os.read, args=(0, 1), daemon=True); t.start(); t.join(2); os._exit(0 if t.is_alive() else 1)"


def test_the_update_check_gets_a_stdin_that_stays_open_while_it_runs(tmp_path, monkeypatch):
    """As the server gives it: a pipe that closes only when the check is done, not an empty one."""
    lock_with(tmp_path, "2026.1.1")
    ready = "[reel-lens update] 2026-12-08 12:00:00 update check: ready (yt-dlp 2026.1.1 -> 2026.2.2)\n"
    pipes = []

    def check_stdin(args, stdin):
        pipes.append(stdin)
        assert subprocess.run([sys.executable, "-c", STDIN_OPEN], stdin=stdin, check=False).returncode == 0, "stdin open"

    answers(monkeypatch, stderr=ready, effect=check_stdin)
    assert check_mcpb.run_update_check("uv", tmp_path, {}, "2026.1.1") is True
    assert len(pipes) == 1
    with pytest.raises(OSError):  # closed again afterwards
        os.fstat(pipes[0])
    assert subprocess.run([sys.executable, "-c", STDIN_OPEN], stdin=subprocess.DEVNULL, check=False).returncode == 1  # the probe tells


def test_a_newest_yt_dlp_under_a_day_old_must_make_the_check_wait(tmp_path, monkeypatch):
    lock_with(tmp_path, "2026.1.1")
    waiting = "[reel-lens update] ... update check: waiting (yt-dlp 2026.2.2 (3 h old); an update takes only files at least 24 h old)\n"
    answers(monkeypatch, stderr=waiting)
    assert check_mcpb.run_update_check("uv", tmp_path, {}, "2026.1.1", 3 * 3600) is False
    (tmp_path / ".update").mkdir()
    (tmp_path / ".update" / "next.lock").write_text("", encoding="utf-8")
    with pytest.raises(SystemExit, match="did not wait"):
        check_mcpb.run_update_check("uv", tmp_path, {}, "2026.1.1", 3 * 3600)
    answers(monkeypatch, stderr="... update check: ready (yt-dlp 2026.1.1 -> 2026.2.2)\n")
    with pytest.raises(SystemExit, match="3 h old, but the check did not wait"):
        check_mcpb.run_update_check("uv", tmp_path, {}, "2026.1.1", 3 * 3600)


def test_the_age_of_the_newest_yt_dlp_comes_from_the_lock(tmp_path):
    assert check_mcpb.MIN_AGE_S == updater.MIN_AGE_S
    (tmp_path / "uv.lock").write_text(
        'version = 1\n\n[[package]]\nname = "yt-dlp"\nversion = "2"\n'
        'sdist = { url = "u", hash = "sha256:a", upload-time = "2026-12-07T10:00:00Z" }\n'
        'wheels = [{ url = "w", hash = "sha256:b", upload-time = "2026-12-07T11:00:00.500Z" }]\n\n'
        '[[package]]\nname = "yt-dlp-ejs"\nversion = "1"\n'
        'wheels = [{ url = "e", hash = "sha256:c", upload-time = "2026-12-06T11:00:00Z" }]\n\n'
        '[[package]]\nname = "other"\nversion = "1"\n'
        'wheels = [{ url = "o", hash = "sha256:d", upload-time = "2026-12-08T11:00:00Z" }]\n',
        encoding="utf-8",
    )
    noon = datetime(2026, 12, 7, 12, tzinfo=timezone.utc).timestamp()
    assert check_mcpb.age_of_newest(tmp_path, noon) == 3599.5
    lock_with(tmp_path, "2")  # an index without upload times
    assert check_mcpb.age_of_newest(tmp_path, noon) == math.inf


def test_the_second_start_must_switch_and_leave_nothing_behind(tmp_path, monkeypatch):
    (tmp_path / ".update").mkdir()
    lock_with(tmp_path, "2026.1.1")
    calls = answers(monkeypatch)
    took = "[reel-lens] updated yt-dlp 2026.1.1 -> 2026.2.2, yt-dlp-ejs 0.8.0 -> 0.9.0\n"
    with pytest.raises(SystemExit, match="did not switch"):  # uv.lock still has the old one
        check_mcpb.check_updated("uv", tmp_path, {}, "2026.1.1", took)
    lock_with(tmp_path, "2026.2.2")
    with pytest.raises(SystemExit, match="did not switch"):  # the server never said so
        check_mcpb.check_updated("uv", tmp_path, {}, "2026.1.1", "")
    (tmp_path / ".update" / "next.lock").write_text("x", encoding="utf-8")
    with pytest.raises(SystemExit, match=r"left \['next.lock'\] behind"):
        check_mcpb.check_updated("uv", tmp_path, {}, "2026.1.1", took)
    (tmp_path / ".update" / "next.lock").unlink()
    check_mcpb.check_updated("uv", tmp_path, {}, "2026.1.1", took)
    assert calls[-1] == ["sync", "--locked", "--offline", "--check", "--directory", str(tmp_path)]


def test_a_failing_uv_call_stops_the_check():
    with pytest.raises(SystemExit, match=r"failed \(exit 3\): boom"):
        check_mcpb.uv_call(sys.executable, ["-c", "import sys; sys.stderr.write('boom'); sys.exit(3)"], dict(os.environ))


def test_uv_call_hands_on_the_stdin_it_gets():
    read_end, write_end = os.pipe()
    try:
        check_mcpb.uv_call(sys.executable, ["-c", STDIN_OPEN], dict(os.environ), stdin=read_end)  # exit 1 would fail
    finally:
        os.close(read_end)
        os.close(write_end)
