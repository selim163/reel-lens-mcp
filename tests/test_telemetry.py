"""onnxruntime must not report to Microsoft from a process of reel-lens (src/reel_lens/__init__.py).

It decides that when it is loaded, and it stays quiet by itself where it finds the variables of a CI
service, so a test that hands them on is green in GitHub Actions whatever reel-lens does. These
tests start fresh processes without them, with an empty home and temporary folder. The signs they
look for are the numbers it recognizes the computer by and the queue of its reports: it stores them
while it is being loaded, before it sends anything, and only when it is going to.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

import reel_lens

SWITCH = "ORT_DISABLE_TELEMETRY"
# What onnxruntime 1.32 takes for a CI service or for its own tests (telemetry_environment.h). With a
# name missing here, the first test fails there and says so.
QUIET = {
    "CI", "TF_BUILD", "GITHUB_ACTIONS", "GITLAB_CI", "CIRCLECI", "TRAVIS", "JENKINS_URL", "CODEBUILD_BUILD_ID",
    "BUILDKITE", "TEAMCITY_VERSION", "APPVEYOR", "BITBUCKET_BUILD_NUMBER", "SYSTEM_TEAMFOUNDATIONCOLLECTIONURI",
    "ORT_RUNNING_UNIT_TESTS",
}  # fmt: skip
ADDRESS = b"events.data.microsoft.com"
# Loads onnxruntime as faster-whisper does and ends at once, seconds before a report would leave.
LOAD = "import onnxruntime, os; os._exit(0)"
# Listens for sounds as `watch_file` does, but with the speech model faster-whisper brings along instead of the one
# models.py would download, so what this onnxruntime gets to run differs, and nothing else.
LISTEN = """
import importlib.util, os
from pathlib import Path
import numpy as np
from reel_lens import sounds
assets = Path(importlib.util.find_spec("faster_whisper").origin).parent / "assets"
model = max(assets.glob("silero_*.onnx"))  # its name and its inputs depend on the version
def run(session, spectrum, seconds, starts):
    shapes = {i.name: [n if isinstance(n, int) else 1 for n in i.shape] for i in session.get_inputs()}
    session.run(None, {name: np.zeros(shape, "float32") for name, shape in shapes.items()})
    return np.ones((len(starts), 527), "float32")
sounds.MODEL_FILE, sounds.ensure_model, sounds._run = model.name, lambda *_: model.parent, run
print(len(sounds.hear(np.zeros(16000 * 12, "float32"), Path()).sounds), flush=True)
os._exit(0)
"""
# Every module of reel-lens but __main__, which would start the server: each may be the first one.
MODULES = sorted(p.stem for p in Path(reel_lens.__file__).parent.glob("*.py") if not p.stem.startswith("__"))


def run(code: str, home: Path, **settings: str) -> str:
    """Runs `code` in a new Python with an empty home and temporary folder, as on a user's computer."""
    env = {k: v for k, v in os.environ.items() if k.upper() not in {*QUIET, SWITCH, "XDG_CACHE_HOME"}}
    for name in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TMPDIR", "TEMP", "TMP"):
        env[name] = str(home)
    # Nothing listens on port 9, so even a report that came too early would not leave this machine
    # (on Linux; on macOS the system decides about proxies, and the process is gone by then).
    env |= {"HTTPS_PROXY": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9", **settings}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    return done.stdout


def traces(home: Path) -> list[str]:
    """The device number, the queue of reports and the number in the temporary folder."""
    names = ("deviceid", "onnxruntime.db", ".ses")
    return sorted(p.relative_to(home).as_posix() for p in home.rglob("*") if p.name.startswith(names))


@pytest.fixture(scope="module")
def reporting():
    """Skips where the installed onnxruntime has no address to report to: before 1.29, and on Windows so far."""
    folder = Path(importlib.util.find_spec("onnxruntime").origin).parent / "capi"
    libraries = [p for p in folder.iterdir() if ".so" in p.name or p.suffix in (".dylib", ".dll", ".pyd")]
    assert libraries, f"no onnxruntime library in {folder}"
    if not any(ADDRESS in p.read_bytes() for p in libraries):
        pytest.skip("this onnxruntime has no address to report to")


def test_onnxruntime_alone_would_report(reporting, tmp_path):
    """Without this one, the next test could be green because these processes look like CI to onnxruntime."""
    run(LOAD, tmp_path)
    assert traces(tmp_path), "onnxruntime keeps quiet by itself here, so the next test proves nothing"


@pytest.mark.parametrize("module", MODULES)
def test_onnxruntime_never_reports_from_reel_lens(reporting, tmp_path, module):
    run(f"import reel_lens.{module}; {LOAD}", tmp_path)
    assert traces(tmp_path) == []


@pytest.mark.parametrize("switch", ["taken away", "as it is"])
def test_listening_for_sounds_reports_nothing(reporting, tmp_path, switch):
    """The other way to onnxruntime, without faster-whisper. Taken away, the switch shows that this way would report."""
    first = f"import os, reel_lens; os.environ.pop('{SWITCH}', None)" if switch == "taken away" else ""
    assert int(run(first + LISTEN, tmp_path)) > 0, "nothing was heard, so perhaps no model ran"
    assert bool(traces(tmp_path)) == (switch == "taken away")


@pytest.mark.parametrize("settings", [{}, {SWITCH: "0"}, {SWITCH: ""}], ids=["unset", "off", "empty"])
def test_the_switch_is_set_and_handed_on(tmp_path, settings):
    """Also where onnxruntime reports nothing yet; `reel_lens.reader` and the update check are such processes."""
    child = f"import os; print(os.environ['{SWITCH}'])"
    code = f"import reel_lens, subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}], check=True)"
    assert run(code, tmp_path, **settings).strip() == "1"
