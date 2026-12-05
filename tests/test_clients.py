"""docs/clients.md: every setup snippet parses and starts reel-lens with the same command.

Each app wants a different file format (JSON, TOML, YAML, or a command line), so a typo in one
snippet would only show up for the users of that one app. These tests parse every fenced block the
way the app would and check that each one starts `uvx reel-lens-mcp` under the name `reel-lens`.
"""

from __future__ import annotations

import json
import re
import shlex
import tomllib
from pathlib import Path, PureWindowsPath

import pytest
import yaml  # PyYAML comes with faster-whisper (through huggingface-hub)

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "clients.md"
FENCE = re.compile(r"^```(\w*)\n(.*?)^```", re.M | re.S)
LINK = re.compile(r"\]\(([^)\s]+)\)")
NAME = "reel-lens"
COMMAND = "uvx"
ARGS = ["reel-lens-mcp"]
PARSERS = {"json": json.loads, "toml": tomllib.loads, "yaml": yaml.safe_load}
SHELLS = {"sh", "bat"}
# Sections that describe general steps instead of one app.
GENERAL = {"Before you start", "Overview", "Your app is missing?"}
# The apps the guide must cover (by words in their section heading).
REQUIRED_APPS = [
    "Claude Code",
    "Claude Desktop",
    "Codex",
    "ChatGPT in the browser",
    "Cursor",
    "VS Code",
    "Windsurf",
    "Gemini CLI",
    "JetBrains",
    "LM Studio",
    "Zed",
    "Cline",
    "Continue",
]


def text() -> str:
    return GUIDE.read_text(encoding="utf-8")


def sections() -> dict[str, str]:
    """Second-level sections by heading, code blocks included."""
    parts = re.split(r"^## (.+)$", text(), flags=re.M)
    return {parts[i].strip(): parts[i + 1] for i in range(1, len(parts), 2)}


def blocks() -> list[tuple[str, str, str]]:
    """(section, language, body) of every fenced block."""
    found = []
    for heading, body in sections().items():
        found += [(heading, lang, code) for lang, code in FENCE.findall(body)]
    return found


def config_blocks() -> list[tuple[str, str, str]]:
    return [b for b in blocks() if b[1] in PARSERS]


def shell_lines() -> list[tuple[str, str]]:
    return [
        (heading, line.strip())
        for heading, lang, code in blocks()
        if lang in SHELLS
        for line in code.splitlines()
        if line.strip()
    ]


def block_id(block: tuple[str, str, str]) -> str:
    heading, lang, code = block
    return f"{heading}:{lang}:{code.count(chr(10))}"


def servers(node: object, name: str | None = None) -> list[tuple[str | None, object, object]]:
    """Every server entry in a parsed config: (name, command, args).

    An entry is a mapping with `command` (most apps) or `cmd` (Goose). Its name is the key it sits
    under, or its `name` field when the servers form a list (Continue).
    """
    found = []
    if isinstance(node, dict):
        if "command" in node or "cmd" in node:
            command = node.get("command", node.get("cmd"))
            args = node.get("args", [])
            if isinstance(command, list):  # OpenCode: one list with the program first
                command, args = command[0], command[1:]
            return [(node.get("name", name) if name is None else name, command, args)]
        for key, value in node.items():
            found += servers(value, key)
    elif isinstance(node, list):
        for item in node:
            found += servers(item)
    return found


def program(command: object) -> str:
    """`uvx` for `uvx` and for a full path to it, like C:\\Users\\<you>\\.local\\bin\\uvx.exe."""
    assert isinstance(command, str), command
    name = PureWindowsPath(command).name.lower()
    return name.removesuffix(".exe")


def test_guide_has_config_snippets():
    langs = {lang for _, lang, _ in config_blocks()}
    assert langs == set(PARSERS), langs
    assert len(config_blocks()) >= 20


@pytest.mark.parametrize("block", config_blocks(), ids=block_id)
def test_snippet_parses(block):
    _, lang, code = block
    PARSERS[lang](code)


@pytest.mark.parametrize("block", config_blocks(), ids=block_id)
def test_snippet_starts_reel_lens_the_same_way(block):
    _, lang, code = block
    found = servers(PARSERS[lang](code))
    assert len(found) == 1, found
    name, command, args = found[0]
    assert name == NAME
    assert program(command) == COMMAND
    assert args == ARGS


def test_only_the_full_path_example_spells_out_uvx():
    full = [
        command
        for _, lang, code in config_blocks()
        for _, command, _ in servers(PARSERS[lang](code))
        if command != COMMAND
    ]
    assert full == ["C:\\Users\\<you>\\.local\\bin\\uvx.exe"]


def test_codex_waits_long_enough():
    """Codex's defaults (10 s to start, 60 s per tool call) are too short for a first start or a long video."""
    tables = [
        tomllib.loads(code)["mcp_servers"][NAME]
        for _, lang, code in config_blocks()
        if lang == "toml"
    ]
    assert tables
    for table in tables:
        assert table["startup_timeout_sec"] >= 60
        assert table["tool_timeout_sec"] >= 600


@pytest.mark.parametrize("heading,line", shell_lines())
def test_commands_start_reel_lens_the_same_way(heading, line):
    """Every command that adds or starts reel-lens runs `uvx [options] reel-lens-mcp`."""
    if "reel-lens" not in line:
        assert line.startswith("where.exe"), (heading, line)
        return
    tokens = shlex.split(line)
    if "--command" in tokens:  # Kiro CLI, Jan: --command uvx --arg(s) reel-lens-mcp
        assert tokens[tokens.index("--command") + 1] == COMMAND
        flag = "--args" if "--args" in tokens else "--arg"
        assert [tokens[i + 1] for i, t in enumerate(tokens) if t == flag] == ARGS
    else:
        rest = tokens[tokens.index(COMMAND) + 1 :]
        while rest and rest[0].startswith("--"):  # options for uvx itself, like --refresh
            rest = rest[1:]
        assert rest[: len(ARGS)] == ARGS, (heading, line)
        # Nothing may follow but an empty stdin, which makes the server exit after the download.
        assert rest[len(ARGS) :] in ([], ["<", "/dev/null"], ["<", "NUL"]), (heading, line)
    if " mcp add" in line:
        assert NAME in tokens, (heading, line)


def test_guide_covers_the_main_apps():
    headings = list(sections())
    for app in REQUIRED_APPS:
        assert any(app in heading for heading in headings), app


def test_every_app_section_links_its_documentation():
    for heading, body in sections().items():
        if heading in GENERAL:
            continue
        assert re.search(r"^Sources?: .*\]\(https://", body, re.M), heading


def test_relative_links_point_to_files():
    for target in LINK.findall(text()):
        if target.startswith(("https://", "#")):
            continue
        path = target.split("#")[0]
        assert (GUIDE.parent / path).is_file(), target


def test_anchor_links_reach_a_heading():
    """#anchors in the guide and in links to the README match a heading (GitHub's slug rules)."""

    def slugs(markdown: str) -> set[str]:
        out = set()
        for line in FENCE.sub("", markdown).splitlines():
            if line.startswith("#"):
                heading = line.lstrip("#").strip().lower()
                out.add(re.sub(r"[^\w\- ]", "", heading).replace(" ", "-"))
        return out

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for target in LINK.findall(text()):
        if target.startswith("#"):
            assert target[1:] in slugs(text()), target
        elif target.startswith("../README.md#"):
            assert target.split("#")[1] in slugs(readme), target
