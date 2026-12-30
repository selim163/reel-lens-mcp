"""`uvx reel-lens-mcp` installs reel-lens without any other package (src/reel_lens/launch.py fetches the rest). What was
true of its dependencies before must hold for the extra `full`: what is locked, checked and listed."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml
from packaging.requirements import Requirement
from test_updater import find_uv

ROOT = Path(__file__).resolve().parents[1]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
FULL = PROJECT["project"]["optional-dependencies"]["full"]
WORKFLOWS = {path.name: yaml.safe_load(path.read_text(encoding="utf-8")) for path in (ROOT / ".github" / "workflows").glob("*.yml")}

sys.path.insert(0, str(ROOT / "scripts"))
import check_fresh_install  # noqa: E402


def test_the_package_itself_needs_nothing():
    """With one dependency of the server the first start is again as slow as its download."""
    assert PROJECT["project"]["dependencies"] == []
    assert PROJECT["project"]["scripts"] == {"reel-lens-mcp": "reel_lens.launch:main"}


@pytest.mark.parametrize("name", ["reel_lens.server", "reel_lens.download"])
def test_who_imports_it_without_its_parts_reads_how_to_get_them(name):
    code = f"import sys; sys.modules['mcp'] = sys.modules['pydantic'] = None; import {name}"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 1 and done.stderr.rstrip().endswith('pip install "reel-lens-mcp[full]"'), done.stderr


def test_a_checkout_and_the_tests_get_all_parts():
    whole = "reel-lens-mcp[full]"
    assert whole in PROJECT["project"]["optional-dependencies"]["dev"]
    assert PROJECT["dependency-groups"] == {"dev": [whole]}, "`uv run reel-lens-mcp` in a checkout"


def command(workflow: str, text: str) -> list[str]:
    """The uv command with `text` in a workflow, without the file it writes to."""
    lines = [line for job in WORKFLOWS[workflow]["jobs"].values() for step in job.get("steps", []) for line in step.get("run", "").splitlines()]
    (line,) = [line.strip() for line in lines if text in line]
    words = line.split()
    for option in ("-o", "--output-file"):
        if option in words:
            del words[words.index(option) : words.index(option) + 2]
    return [find_uv(), *words[1:], "--offline"]


def test_the_list_of_parts_in_a_release_has_all_of_them_and_no_tool_of_ours():
    done = subprocess.run(command("release.yml", "uv export"), cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    listed = {part["name"] for part in json.loads(done.stdout)["components"]}
    assert {Requirement(text).name for text in FULL} <= listed
    assert not {"pytest", "ruff", "hypothesis", "coverage"} & listed


def test_the_search_for_known_faults_sees_all_parts():
    done = subprocess.run(command("ci.yml", "uv export"), cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    listed = {line.split("==")[0] for line in done.stdout.splitlines() if "==" in line and not line.startswith((" ", "#"))}
    assert {Requirement(text).name for text in FULL} <= listed


def test_the_weekly_check_of_python_versions_asks_for_all_parts(monkeypatch):
    import check_python_support

    asked = []
    monkeypatch.setattr(
        check_python_support.subprocess, "run",
        lambda command, **options: asked.append(command) or subprocess.CompletedProcess(command, 0, "av==1\n", ""),
    )
    assert check_python_support._compile("3.13", "Linux x86_64") == {"av": "1"}
    assert asked[0][asked[0].index("--extra") + 1] == "full"


# --- scripts/check_fresh_install.py -------------------------------------------------------------


def test_the_check_of_a_new_installation_sees_what_was_built_for_the_parts():
    log = "[uv]    Building cryptography==51.0.1\n[uv]       Built cryptography==51.0.1\n[reel-lens] Built x==1\n"
    assert check_fresh_install.built_packages(log) == ["cryptography"]


SERVER = """
import json, sys
calls = 0
print("[uv]       Built cryptography==51.0.1", file=sys.stderr, flush=True)
for line in sys.stdin:
    if sys.argv[1] == "gone":
        break
    message = json.loads(line)
    if "id" not in message:
        continue
    if message["method"] == "initialize":
        result = {"protocolVersion": "2025-11-25", "capabilities": {"tools": {}}, "serverInfo": {"name": "x", "version": "1"}}
    elif message["method"] == "tools/list":
        result = {"tools": [{"name": name, "inputSchema": {"type": "object"}} for name in ("watch_file", "frames_at")]}
    else:
        calls += 1
        text = "Then make the same call again: ..." if calls < 3 else "File not found" if sys.argv[1] == "good" else "?"
        result = {"content": [{"type": "text", "text": text}], "isError": True}
    print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}), flush=True)
"""


def test_the_check_of_a_new_installation_waits_for_the_parts(tmp_path, capsys):
    built = check_fresh_install.first_start([sys.executable, "-c", SERVER, "good"], dict(os.environ), tmp_path)
    assert built == ["cryptography"], "read from the log of the server, whose uv builds it"
    said = capsys.readouterr().err
    assert said.index("connected after") < said.index("all parts there after")


@pytest.mark.parametrize(("how", "why"), [("gone", "ended at its first start"), ("odd", r"watch_file answered .*\?")])
def test_the_check_of_a_new_installation_fails_with_the_first_start(tmp_path, how, why):
    with pytest.raises(SystemExit, match=why):
        check_fresh_install.first_start([sys.executable, "-c", SERVER, how], dict(os.environ), tmp_path)


@pytest.mark.parametrize("words", ["still being set up", "could not download"])
def test_the_scripts_know_what_reel_lens_says_while_it_waits(words):
    import check_dist

    from reel_lens import launch

    starter = launch.Starter(None, 25)
    starter.why = "no network" if words == "could not download" else ""
    text = starter._how_far()
    assert words in text and check_fresh_install.SETTING_UP in text and check_dist.SETTING_UP in text
