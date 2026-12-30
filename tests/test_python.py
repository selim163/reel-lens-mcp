"""Every way to start reel-lens asks uv for the tested Python (reel_lens.PYTHON).

Without it, uv takes the newest Python it finds or downloads. When Python 3.15 came out, that broke
every new installation: onnxruntime, which faster-whisper needs, has no wheels for 3.15, so
`uvx reel-lens-mcp` stopped with "No solution found" on any computer without an older Python. With
only Python 3.10 installed, it quietly installed reel-lens 0.3.0, the last release for 3.10.
docs/clients.md (tests/test_clients.py), the ChatGPT plugin (tests/test_installer.py) and the Claude
Desktop extension (tests/test_extension.py) are checked where they are made; this file checks the
rest. The CI job fresh-install starts the documented command on a computer without Python.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest
import yaml  # PyYAML comes with faster-whisper (through huggingface-hub)

from reel_lens import PYTHON, limits

ROOT = Path(__file__).resolve().parents[1]
CI = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
SERVER = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


fresh = load_script("check_fresh_install")
support = load_script("check_python_support")


def test_pinned_python_is_the_one_ci_tests():
    assert PYTHON in CI["jobs"]["test"]["strategy"]["matrix"]["python"]
    assert PYTHON in support.VERSIONS


def test_registry_entry_asks_for_the_pinned_python():
    """Apps that install from the MCP Registry build `uvx --python 3.13 reel-lens-mcp==<version>`."""
    (package,) = SERVER["packages"]
    assert package["runtimeHint"] == "uvx"
    assert [(a["type"], a["name"], a["value"]) for a in package["runtimeArguments"]] == [
        ("named", "--python", PYTHON)
    ]


def test_a_checkout_asks_uv_for_the_pinned_python():
    """CONTRIBUTING.md and the README's Development section run `uv sync` in a checkout. Without a
    `.python-version` file uv took the newest Python it could download, 3.15, and stopped with
    "onnxruntime ... can't be installed because it doesn't have a source distribution or wheel for
    the current platform" before any test ran (uv 0.13.15, empty cache, no other Python)."""
    assert (ROOT / ".python-version").read_text(encoding="utf-8") == PYTHON + "\n"


def test_every_readme_starts_reel_lens_with_the_pinned_python():
    """tests/test_docs.py keeps the translations' commands equal to English; this checks English and
    the inline commands in prose, which test_docs leaves to the translators."""
    for readme in sorted(ROOT.glob("README*.md")):
        text = readme.read_text(encoding="utf-8")
        starts = re.findall(r"uvx((?: --[^\s`]+)*) reel-lens-mcp\b", text)
        # Claude Code twice, the install prompt, ChatGPT, --refresh, the troubleshooting entry, --doctor and --clear-cache
        assert len(starts) == 8, readme.name
        for command in ("--doctor", "--clear-cache"):
            assert f"`uvx --python={PYTHON} reel-lens-mcp {command}`" in text, (readme.name, command)
        assert all(options.split()[:1] == [f"--python={PYTHON}"] for options in starts), readme.name
        assert re.findall(r'"args": \[(.*)\]', text) == [f'"--python={PYTHON}", "reel-lens-mcp"']
        assert "`No solution found`" in text, f"{readme.name} has no troubleshooting entry"



def test_docs_say_what_macs_need():
    """Apple silicon needs macOS 14 (PyAV), Intel Macs build cryptography (SUPPORT): every README
    and the guide say so with the same commands."""
    assert support.SUPPORT[PYTHON]["macOS 13 Apple silicon"] == "builds from source"
    assert support.SUPPORT[PYTHON]["macOS Intel"] == "builds cryptography"
    for doc in [*sorted(ROOT.glob("README*.md")), ROOT / "docs" / "clients.md"]:
        text = doc.read_text(encoding="utf-8")
        assert "`xcode-select --install`" in text, doc.name
        assert "`brew install openssl@3 rust`" in text, doc.name
        assert "macOS 14" in text, doc.name

def test_fresh_install_check_runs_the_documented_command():
    assert fresh.documented_command() == ["uvx", f"--python={PYTHON}", "reel-lens-mcp"]


def test_fresh_install_check_can_ask_for_another_python():
    options = [f"--python={PYTHON}", "--refresh"]
    assert fresh.with_python(options, "cpython-3.13-windows-x86_64-none") == [
        "--python=cpython-3.13-windows-x86_64-none", "--refresh"
    ]
    assert fresh.with_python(["--refresh"], "3.12") == ["--python=3.12", "--refresh"]


def test_fresh_install_check_hides_every_other_python(tmp_path, monkeypatch):
    monkeypatch.setenv("UV_PYTHON", "3.15")
    env = fresh.fresh_env(tmp_path)
    assert "UV_PYTHON" not in env
    assert env["UV_PYTHON_PREFERENCE"] == "only-managed"
    assert env["UV_NO_CONFIG"] == "1"
    for name in ("UV_PYTHON_INSTALL_DIR", "UV_CACHE_DIR", "UV_TOOL_DIR"):
        assert Path(env[name]).parent == tmp_path


def test_fresh_install_check_builds_nothing_unless_allowed(tmp_path, monkeypatch):
    """CI runners have compilers, most users don't: a source build would hide a missing wheel."""
    monkeypatch.setenv("UV_NO_BUILD", "0")
    assert fresh.fresh_env(tmp_path)["UV_NO_BUILD"] == "1"
    assert "UV_NO_BUILD" not in fresh.fresh_env(tmp_path, may_build=True)
    uv_output = (
        "Resolved 56 packages in 1.2s\n"
        "   Building cryptography==51.0.1\n"
        "      Built cryptography==51.0.1\n"
        " + av==19.0.2\n"
        "Built: nothing else\n"
    )
    assert fresh.built_packages(uv_output) == ["cryptography"]
    assert fresh.built_packages("Installed 56 packages in 30ms\n") == []


def test_downloaded_pythons_leave_out_the_minor_version_links(tmp_path):
    for name in ("cpython-3.13.18-linux-x86_64-gnu", "cpython-3.13-linux-x86_64-gnu", ".lock"):
        (tmp_path / name).mkdir()
    assert fresh.downloaded_pythons(tmp_path) == ["cpython-3.13.18-linux-x86_64-gnu"]
    assert fresh.downloaded_pythons(tmp_path / "missing") == []


def test_fresh_install_check_can_insist_on_the_python_platform():
    """On Windows on ARM, uv takes an ARM64 Python unless asked for another; an x64 one would run
    under emulation and pass the same check without testing ARM64."""
    arm, x64 = "cpython-3.13.18-windows-aarch64-none", "cpython-3.13.18-windows-x86_64-none"
    fresh.expect_pythons([arm], "windows-aarch64")
    fresh.expect_pythons([x64], "windows-x86_64")
    for pythons in ([], [x64], [arm, x64], ["cpython-3.13.18-linux-aarch64-gnu"]):
        with pytest.raises(SystemExit, match="expected a windows-aarch64 Python, uv downloaded"):
            fresh.expect_pythons(pythons, "windows-aarch64")
    with pytest.raises(SystemExit, match="expected a windows-aarch6 Python"):  # whole parts of the name only
        fresh.expect_pythons([arm], "windows-aarch6")


def test_fresh_install_check_stops_on_another_python_before_it_starts(tmp_path, monkeypatch, capsys):
    wheel = tmp_path / "reel_lens_mcp-0.4.0-py3-none-any.whl"
    wheel.write_bytes(b"")
    started = []
    monkeypatch.setattr(fresh, "shutil", types.SimpleNamespace(which=lambda name: f"/bin/{name}"))
    monkeypatch.setattr(fresh, "first_start", lambda *args: [])
    monkeypatch.setattr(fresh, "prepare", lambda *args: [])
    monkeypatch.setattr(fresh, "downloaded_pythons", lambda folder: ["cpython-3.13.18-windows-x86_64-none"])
    monkeypatch.setattr(fresh, "start", lambda *args: started.append(args) or (fresh.TOOLS, {"watch_file": 4, "frames_at": 2}))
    monkeypatch.setattr(sys, "argv", ["check_fresh_install.py", str(wheel), "--expect-python", "windows-aarch64"])
    with pytest.raises(SystemExit, match="expected a windows-aarch64 Python, uv downloaded cpython-3.13.18-windows-x86_64-none"):
        fresh.main()
    assert started == []
    monkeypatch.setattr(fresh, "downloaded_pythons", lambda folder: ["cpython-3.13.18-windows-aarch64-none"])
    fresh.main()
    assert len(started) == 1
    assert "uv downloaded cpython-3.13.18-windows-aarch64-none" in capsys.readouterr().err
    python, command = started[0][:2]  # the client runs in the environment the server runs in
    whole = f"{fresh.PACKAGE}[full] @ {wheel.as_uri()}"  # which has an MCP client; reel-lens alone has none
    assert python == [*command[:-2], whole, "python"] and command[-1] == fresh.PACKAGE
    assert command[:2] == ["/bin/uvx", f"--python={PYTHON}"] and command[-3:-1] == ["--from", str(wheel)]


def test_fresh_install_client_lists_the_tools_and_gets_frames(tmp_path):
    """The check's MCP client (CLIENT) runs with the Python of the installed environment, so the
    Python that runs the check needs no mcp. Here the dev environment plays that environment, with
    this checkout's server, on the clip PREPARE writes."""
    clip = tmp_path / "clip.mp4"
    subprocess.run([sys.executable, "-c", fresh.PREPARE, str(clip)], check=True, capture_output=True)
    env = {**os.environ, "REEL_LENS_CACHE": str(tmp_path / "cache")}
    names, images = fresh.start([sys.executable], [sys.executable, "-m", "reel_lens.server"], env, tmp_path, clip)
    assert names == fresh.TOOLS
    assert isinstance(images["watch_file"], int) and images["watch_file"] >= 1 and images["frames_at"] == 2
    missing = str(tmp_path / "missing.mp4")
    names, images = fresh.start(
        [sys.executable], [sys.executable, "-m", "reel_lens.server"], env, tmp_path, Path(missing)
    )
    assert "File not found" in images["watch_file"] and "File not found" in images["frames_at"]


def test_fresh_install_client_that_fails_is_an_error(tmp_path):
    """A server that exits at once leaves the client without an answer: start() raises, and main()
    turns that into the check's failure."""
    env = dict(os.environ)
    with pytest.raises(RuntimeError, match="the MCP client ended with exit"):
        fresh.start([sys.executable], [sys.executable, "-c", "raise SystemExit(3)"], env, tmp_path, tmp_path / "x.mp4")


@pytest.mark.parametrize("python", ["", "sys.executable = '/no/python'; "])
def test_fresh_install_check_notices_a_missing_limit(tmp_path, clip, python, capsys):
    """Without a process of its own for the file the tools work as before, so only the log shows it."""
    command = [sys.executable, "-c", f"import sys; {python}from reel_lens import server; server.main()"]
    env = {**os.environ, "REEL_LENS_CACHE": str(tmp_path / "cache")}
    if python:
        with pytest.raises(SystemExit, match="a limit is missing here: .*no process of its own"):
            fresh.start([sys.executable], command, env, tmp_path, clip)
    else:
        assert fresh.start([sys.executable], command, env, tmp_path, clip)[0] == fresh.TOOLS
    assert ("[reel-lens]" in capsys.readouterr().err) == bool(python)  # it is shown in any case


def test_fresh_install_check_knows_what_the_limits_say():
    for said in (limits.NOT_MEASURED, "WARNING: Windows makes no job for a program"):
        with pytest.raises(SystemExit, match="a limit is missing here"):
            fresh.check_log(f"[reel-lens] all is well\n[reel-lens] {said}\n")
    fresh.check_log("warning: from uv\n[reel-lens] all is well\n")


def test_ci_starts_everything_on_a_computer_without_python():
    jobs = CI["jobs"]
    matrix = jobs["fresh-install"]["strategy"]["matrix"]
    assert {"ubuntu-24.04", "windows-latest", "macos-15"} <= set(matrix["os"])
    # Only Intel Macs may build a package from source, and only the one without Intel wheels.
    allowed = {entry["os"]: entry["may-build"] for entry in matrix["include"] if "may-build" in entry}
    assert allowed == {"macos-15-intel": support.SUPPORT[PYTHON]["macOS Intel"].removeprefix("builds ")}
    # Windows on ARM natively, with the Python uv picks there; the x64 Python the docs gave before
    # ctranslate2 4.9.3 stays checked for those who use it
    arm = [entry for entry in matrix["include"] if entry["os"] == "windows-11-arm"]
    assert arm == [
        {"os": "windows-11-arm", "expect-python": "windows-aarch64"},
        {"os": "windows-11-arm", "python-request": "cpython-3.13-windows-x86_64-none"},
    ]
    (start,) = [s for s in jobs["extension"]["steps"] if "check_mcpb.py" in s.get("run", "")]
    assert start["env"]["UV_PYTHON_PREFERENCE"] == "only-managed"
    assert "runner.temp" in start["env"]["UV_PYTHON_INSTALL_DIR"]


def test_pinned_python_installs_wherever_any_python_does():
    """The pin is the Python with the widest support; Macs before macOS 14 on Apple silicon and
    Intel Macs build one package from source. Windows ARM64 installs from wheels since ctranslate2
    4.9.3 (2026-12-12) shipped win_arm64 ones; before, it needed an x64 Python."""
    pinned = support.SUPPORT[PYTHON]
    for cells in support.SUPPORT.values():
        assert all(support.rank(pinned[p]) >= support.rank(cells[p]) for p in support.PLATFORMS)
    assert {p: cell for p, cell in pinned.items() if cell != support.YES} == {
        "macOS 13 Apple silicon": "builds from source",  # PyAV, which has wheels there only below its floor
        "macOS Intel": "builds cryptography",
    }
    assert set(support.SUPPORT) == set(support.VERSIONS)
    assert all(set(cells) == set(support.PLATFORMS) for cells in support.SUPPORT.values())


def test_support_check_tells_wheels_from_source_builds(monkeypatch):
    def fake_compile(version, platform, *extra):
        wheels_only = "--only-binary" in extra
        return {
            ("3.13", "Linux x86_64"): {"av": "19.0.2", "mcp": "2.3.0"},
            ("3.13", "macOS 13 Apple silicon"): {"av": "15.1.0" if wheels_only else "19.0.2", "mcp": "2.3.0"},
            ("3.13", "macOS Intel"): None if wheels_only else {"cryptography": "51.0.1"},
        }.get((version, platform))

    monkeypatch.setattr(support, "_compile", fake_compile)
    assert support.status("3.13", "Linux x86_64") == "yes"
    assert support.status("3.13", "macOS 13 Apple silicon") == "builds av"
    assert support.status("3.13", "macOS Intel") == "builds from source"
    assert support.status("3.15", "Linux x86_64") == "no"


def test_support_check_reports_new_and_lost_wheels():
    def measured_with(version, **cells):
        table = {v: dict(c) for v, c in support.SUPPORT.items()}
        table[version].update(cells)
        return table

    assert support.differences(measured_with(PYTHON), PYTHON) == []

    # onnxruntime ships wheels for 3.15 on Linux only: news, but no reason to raise the pin.
    notes = support.differences(measured_with("3.15", **{"Linux x86_64": "yes"}), PYTHON)
    assert notes == ["Python 3.15 on Linux x86_64: yes (was no)."]

    # ... and later wherever 3.13 installs, as well as 3.13 does: time to raise the pin.
    notes = support.differences(measured_with("3.15", **support.SUPPORT[PYTHON]), PYTHON)
    assert len(notes) == 8 and "consider raising reel_lens.PYTHON" in notes[-1]  # 7 platforms + advice

    # cryptography ships Intel Mac wheels again: news for the pinned Python.
    notes = support.differences(measured_with(PYTHON, **{"macOS Intel": "yes"}), PYTHON)
    assert notes == [f"Python {PYTHON} on macOS Intel: yes (was builds cryptography)."]

    # A dependency drops wheels for the pinned Python on one platform.
    notes = support.differences(measured_with(PYTHON, **{"Linux ARM64": "builds ctranslate2"}), PYTHON)
    assert notes == [
        f"Python {PYTHON} on Linux ARM64: builds ctranslate2 (was yes); "
        "new installations there fail or need build tools."
    ]


def test_support_compile_stops_on_uv_errors_other_than_no_solution(monkeypatch):
    platform = "Linux ARM64"
    result = types.SimpleNamespace(returncode=1, stdout="", stderr="No solution found when resolving dependencies")
    monkeypatch.setattr(support.subprocess, "run", lambda *args, **kwargs: result)
    assert support._compile(PYTHON, platform) is None

    result.stderr = "Network is unreachable"
    with pytest.raises(SystemExit) as error:
        support._compile(PYTHON, platform)
    assert f"uv failed for {PYTHON} on {platform}" in str(error.value)
    assert result.stderr in str(error.value)

    result.returncode = 0
    result.stderr = ""
    result.stdout = "av==19.0.2\nmcp==2.3.0\n"
    assert support._compile(PYTHON, platform) == {"av": "19.0.2", "mcp": "2.3.0"}


def test_support_check_fails_only_on_changes_and_reports_them_in_both_places(tmp_path, monkeypatch, capsys):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    measured = {version: dict(row) for version, row in support.SUPPORT.items()}
    monkeypatch.setattr(support, "measure", lambda: measured)

    support.main()
    for text in (capsys.readouterr().out, summary.read_text(encoding="utf-8")):
        assert "Same as SUPPORT" in text

    summary.write_text("", encoding="utf-8")
    measured[PYTHON]["Linux ARM64"] = support.NO
    with pytest.raises(SystemExit, match="the dependencies changed"):
        support.main()
    for text in (capsys.readouterr().out, summary.read_text(encoding="utf-8")):
        assert f"Python {PYTHON} on Linux ARM64: no (was yes)" in text
        assert "Same as SUPPORT" not in text


def test_support_table_marks_the_pinned_python():
    rows = support.table(dict(support.SUPPORT), PYTHON).splitlines()
    assert len(rows) == 2 + len(support.VERSIONS)
    (pinned,) = [r for r in rows if "(pinned)" in r]
    assert pinned.startswith(f"| **{PYTHON}** (pinned) |")
    assert pinned.count("| no ") == 0  # Windows ARM64 has wheels since ctranslate2 4.9.3
    assert pinned.count("| builds ") == 2  # PyAV on macOS 13, cryptography on Intel Macs
    assert support.pinned_python() == PYTHON
