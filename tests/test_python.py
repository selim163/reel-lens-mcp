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
import re
import sys
from pathlib import Path

import yaml  # PyYAML comes with faster-whisper (through huggingface-hub)

from reel_lens import PYTHON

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


def test_every_readme_starts_reel_lens_with_the_pinned_python():
    """tests/test_docs.py keeps the translations' commands equal to English; this checks English and
    the inline commands in prose, which test_docs leaves to the translators."""
    for readme in sorted(ROOT.glob("README*.md")):
        text = readme.read_text(encoding="utf-8")
        starts = re.findall(r"uvx((?: --?[\w=.-]+)*) reel-lens-mcp\b", text)
        # Claude Code twice, the install prompt, ChatGPT, --refresh and the troubleshooting entry
        assert len(starts) == 6, readme.name
        assert all(options.split()[:1] == [f"--python={PYTHON}"] for options in starts), readme.name
        assert re.findall(r'"args": \[(.*)\]', text) == [f'"--python={PYTHON}", "reel-lens-mcp"']
        assert "`No solution found`" in text, f"{readme.name} has no troubleshooting entry"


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


def test_downloaded_pythons_leave_out_the_minor_version_links(tmp_path):
    for name in ("cpython-3.13.18-linux-x86_64-gnu", "cpython-3.13-linux-x86_64-gnu", ".lock"):
        (tmp_path / name).mkdir()
    assert fresh.downloaded_pythons(tmp_path) == ["cpython-3.13.18-linux-x86_64-gnu"]
    assert fresh.downloaded_pythons(tmp_path / "missing") == []


def test_ci_starts_everything_on_a_computer_without_python():
    jobs = CI["jobs"]
    matrix = jobs["fresh-install"]["strategy"]["matrix"]
    assert {"ubuntu-24.04", "windows-latest"} <= set(matrix["os"])
    assert any(os.startswith("macos") for os in matrix["os"])
    (start,) = [s for s in jobs["extension"]["steps"] if "check_mcpb.py" in s.get("run", "")]
    assert start["env"]["UV_PYTHON_PREFERENCE"] == "only-managed"
    assert "runner.temp" in start["env"]["UV_PYTHON_INSTALL_DIR"]


def test_pinned_python_installs_wherever_any_python_does():
    """The pin is the Python with the widest support; Windows ARM64 needs an x64 Python."""
    pinned = support.SUPPORT[PYTHON]
    assert all(pinned >= platforms for platforms in support.SUPPORT.values())
    assert set(support.PLATFORMS) - pinned == {"Windows ARM64"}
    assert set(support.SUPPORT) == set(support.VERSIONS)


def test_support_check_reports_new_and_lost_wheels(monkeypatch):
    measured = dict(support.SUPPORT)
    assert support.differences(measured, PYTHON) == []

    # onnxruntime ships wheels for 3.15 on Linux only: news, but no reason to raise the pin.
    measured["3.15"] = frozenset({"Linux x86_64"})
    notes = support.differences(measured, PYTHON)
    assert notes == ["Python 3.15 now installs on Linux x86_64 (new wheels)."]

    # ... and later everywhere 3.13 installs: time to raise the pin.
    measured["3.15"] = support.SUPPORT[PYTHON]
    notes = support.differences(measured, PYTHON)
    assert len(notes) == 2 and "consider raising reel_lens.PYTHON" in notes[1]

    # A dependency drops wheels for the pinned Python on one platform.
    measured = dict(support.SUPPORT, **{PYTHON: support.SUPPORT[PYTHON] - {"macOS Intel"}})
    assert support.differences(measured, PYTHON) == [
        f"Python {PYTHON} no longer installs on macOS Intel; new installations there fail."
    ]


def test_support_table_marks_the_pinned_python():
    rows = support.table(dict(support.SUPPORT), PYTHON).splitlines()
    assert len(rows) == 2 + len(support.VERSIONS)
    (pinned,) = [r for r in rows if "(pinned)" in r]
    assert pinned.startswith(f"| **{PYTHON}** (pinned) |")
    assert pinned.count("| no ") == 1  # Windows ARM64
    assert support.pinned_python() == PYTHON
