"""docs/clients.md: every setup snippet parses and starts reel-lens with the same command.

Each app wants a different file format (JSON, TOML, YAML, or a command line), so a typo in one
snippet would only show up for the users of that one app. These tests parse every fenced block the
way the app would and check that each one starts `uvx --python=3.13 reel-lens-mcp` under the name
`reel-lens`: without the Python pin, uv takes the newest Python, and with 3.15 that failed for
every new user (no onnxruntime wheels).
SHAPES and the CLI rules below also hold each snippet to its app's own schema: where the entry
sits, how the command is spelled, which other keys the app needs, and timeouts in the app's unit
and range. They come from the vendor page that the section links.
"""

from __future__ import annotations

import json
import re
import shlex
import tomllib
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

import pytest
import yaml  # PyYAML comes with faster-whisper (through huggingface-hub)

from reel_lens import PYTHON

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "clients.md"
FENCE = re.compile(r"^```(\w*)\n(.*?)^```", re.M | re.S)
LINK = re.compile(r"\]\(([^)\s]+)\)")
NAME = "reel-lens"
COMMAND = "uvx"
PACKAGE = "reel-lens-mcp"
PYTHON_ARG = f"--python={PYTHON}"  # one word: a lone 3.13 can become a number in an app's parser
ARGS = [PYTHON_ARG, PACKAGE]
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
    "Antigravity",
    "JetBrains",
    "LM Studio",
    "Zed",
    "Cline",
    "Continue",
]


@dataclass(frozen=True)
class Shape:
    """Where one app expects the reel-lens entry in its config, and what else it needs there."""

    path: tuple[str, ...] = ("mcpServers",)  # keys from the top of the file to the entries
    command: str = "command"  # the key that names the program (Goose: cmd)
    listed: bool = False  # entries form a list and carry their own name (Continue)
    joined: bool = False  # program and arguments in one list (OpenCode)
    fields: tuple[tuple[str, object], ...] = ()  # other keys the entry needs, with their value
    # (key path from the top of the file, lowest, highest or None): a timeout in the app's unit
    timeouts: tuple[tuple[tuple[str, ...], int, int | None], ...] = ()


PLAIN = Shape()
STDIO = (("type", "stdio"),)
# One shape per config block, in the order the section shows them.
SHAPES: dict[str, list[Shape]] = {
    "Claude Desktop": [PLAIN, PLAIN],
    "ChatGPT desktop app and Codex": [
        Shape(
            path=("mcp_servers",),
            timeouts=(  # seconds; defaults 10 and 60
                (("mcp_servers", NAME, "startup_timeout_sec"), 60, None),
                (("mcp_servers", NAME, "tool_timeout_sec"), 600, None),
            ),
        )
    ],
    "Cursor": [Shape(fields=STDIO)],
    "GitHub Copilot in VS Code and Copilot CLI": [
        Shape(  # milliseconds, default 30000, at most 4294967295 (copilot mcp add --timeout)
            fields=(*STDIO, ("tools", ["*"])),
            timeouts=((("mcpServers", NAME, "timeout"), 600_000, 4_294_967_295),),
        ),
        Shape(path=("servers",), fields=STDIO),
    ],
    "Visual Studio": [Shape(path=("servers",), fields=STDIO)],
    "Windsurf (Devin Desktop)": [PLAIN],
    # milliseconds as text: TRAE takes both times from env
    "TRAE": [Shape(fields=(("env", {"START_MCP_TIMEOUT_MS": "120000", "RUN_MCP_TIMEOUT_MS": "600000"}),))],
    # milliseconds; covers connecting (default 60 s), tool discovery (10 s) and each call (10 min)
    "Gemini CLI": [Shape(timeouts=((("mcpServers", NAME, "timeout"), 600_000, None),))],
    # seconds, for the connection and for each tool call; defaults 300 and 180
    "Antigravity": [Shape(timeouts=((("mcpServers", NAME, "timeoutSeconds"), 600, None),))],
    "JetBrains IDEs (Air, AI Assistant and Junie)": [
        PLAIN,
        # Junie: milliseconds from 1000 to 3600000; anything else falls back to 60 s
        Shape(timeouts=((("mcpServers", NAME, "timeout"), 600_000, 3_600_000),)),
    ],
    "Zed": [  # seconds, default 60, capped at 600
        Shape(
            path=("context_servers",),
            timeouts=((("context_servers", NAME, "timeout"), 600, 600),),
        )
    ],
    "Cline and Roo Code": [
        Shape(fields=(("disabled", False),)),
        # Roo Code: seconds from 1 to 3600, default 60
        Shape(timeouts=((("mcpServers", NAME, "timeout"), 600, 3600),)),
    ],
    # milliseconds; the source default for the first connection is 20 s
    "Continue": [Shape(listed=True, fields=(*STDIO, ("connectionTimeout", 600000)))],
    "LM Studio": [PLAIN],
    "AnythingLLM": [Shape(timeouts=((("mcpServers", NAME, "anythingllm", "timeout"), 600, None),))],  # seconds; defaults to 60
    "Cherry Studio": [Shape(timeouts=((("mcpServers", NAME, "timeout"), 600, None),))],  # seconds; defaults to 60
    "Goose": [  # timeout in seconds
        Shape(
            path=("extensions",),
            command="cmd",
            fields=(*STDIO, ("enabled", True), ("name", NAME)),
            timeouts=((("extensions", NAME, "timeout"), 600, None),),
        )
    ],
    "OpenCode": [  # timeout.startup in milliseconds, default 30000
        Shape(
            path=("mcp", "servers"),
            joined=True,
            fields=(("type", "local"),),
            timeouts=((("mcp", "servers", NAME, "timeout", "startup"), 60_000, None),),
        )
    ],
    "Kilo Code": [  # timeout in milliseconds, default 30000
        Shape(
            path=("mcp",),
            joined=True,
            fields=(("type", "local"), ("enabled", True)),
            timeouts=((("mcp", NAME, "timeout"), 600_000, None),),
        )
    ],
    "Kiro and Amazon Q Developer": [Shape(fields=(("disabled", False),))],
    "Warp": [PLAIN],
    "Factory Droid": [  # milliseconds; connectTimeout defaults to 30000
        Shape(
            fields=STDIO,
            timeouts=(
                (("mcpServers", NAME, "connectTimeout"), 60_000, None),
                (("mcpServers", NAME, "timeout"), 600_000, None),
            ),
        )
    ],
    "Amp": [Shape(path=("amp.mcpServers",))],
    "Mistral Vibe": [  # seconds; defaults 10 and 60
        Shape(
            path=("mcp_servers",),
            listed=True,
            fields=(("transport", "stdio"), ("startup_timeout_sec", 120), ("tool_timeout_sec", 600)),
        )
    ],
}

# How each CLI's `mcp add` takes the command, from the vendor pages linked in the guide.
AFTER_DASHES = {  # NAME [options] -- uvx …
    "agy", "amp", "claude", "cline", "codex", "copilot", "droid", "kilo", "opencode"
}
# [options] NAME uvx -- --python=3.13 reel-lens-mcp: server arguments that start with a dash go
# after --, as Gemini CLI's own example shows (`gemini mcp add python-server python server.py --
# --server-arg my-value`); Qwen Code uses the same parser.
AFTER_NAME = {"gemini", "qwen"}
# --command uvx --arg(s) --python=3.13 --arg(s) reel-lens-mcp, one flag per argument. Jan and Kiro
# accept values that start with a dash there (clap's allow_hyphen_values); Vibe wants them as
# --arg=--python=3.13 (tried with 3.2.8, a space is refused). The name follows `add` (None) or this option.
AS_OPTIONS: dict[str, str | None] = {"jan": None, "kiro-cli": "--name", "vibe": None}
# Options a CLI needs for reel-lens: a number in a range (None: no highest one), or None for a plain switch.
CLI_OPTIONS: dict[str, dict[str, tuple[int, int | None] | None]] = {
    "copilot": {"--timeout": (600_000, 4_294_967_295)},  # milliseconds, default 30000
    "kiro-cli": {"--timeout": (60_000, None), "--scope": None},  # milliseconds for the start; for all folders
    "jan": {"--active": None},  # otherwise the server is added switched off
    "gemini": {"--timeout": (600_000, None), "--scope": None},  # milliseconds; for all folders
    "vibe": {"--startup-timeout-sec": (60, 3600), "--tool-timeout-sec": (600, 3600)},  # defaults 10 and 60
}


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


def test_every_config_section_has_its_shapes():
    """A new app section needs its schema in SHAPES, one entry per config block."""
    counts: dict[str, int] = {}
    for heading, _, _ in config_blocks():
        counts[heading] = counts.get(heading, 0) + 1
    assert counts == {heading: len(shapes) for heading, shapes in SHAPES.items()}


def shaped_blocks() -> list[tuple[tuple[str, str, str], Shape]]:
    found: dict[str, list[tuple[str, str, str]]] = {}
    for block in config_blocks():
        found.setdefault(block[0], []).append(block)
    return [
        (block, shape)
        for heading, shapes in SHAPES.items()
        for block, shape in zip(found.get(heading, []), shapes, strict=False)
    ]


@pytest.mark.parametrize("block,shape", shaped_blocks(), ids=[block_id(b) for b, _ in shaped_blocks()])
def test_snippet_matches_its_app(block, shape):
    heading, lang, code = block
    node = PARSERS[lang](code)
    for key in shape.path:
        assert isinstance(node, dict) and key in node, (heading, f"missing {key!r}")
        node = node[key]
    if shape.listed:
        assert isinstance(node, list) and len(node) == 1, (heading, "entries must be a list")
        entry = node[0]
        assert entry["name"] == NAME
    else:
        assert isinstance(node, dict) and list(node) == [NAME], (heading, node)
        entry = node[NAME]
    other = {"command": "cmd", "cmd": "command"}[shape.command]
    assert shape.command in entry and other not in entry, (heading, entry)
    if shape.joined:
        assert entry[shape.command] == [COMMAND, *ARGS] and "args" not in entry, (heading, entry)
    else:
        assert program(entry[shape.command]) == COMMAND and entry["args"] == ARGS, (heading, entry)
    for key, value in shape.fields:
        assert entry.get(key) == value, (heading, key, entry.get(key))
    for path, low, high in shape.timeouts:
        value = PARSERS[lang](code)
        for key in path:
            assert isinstance(value, dict) and key in value, (heading, path)
            value = value[key]
        assert type(value) is int, (heading, path, value)
        assert low <= value and (high is None or value <= high), (heading, path, value)


def test_codex_waits_long_enough():
    """Codex's defaults (10 s to start, 60 s per tool call) are too short for a first start or a long video."""
    tables = [
        tomllib.loads(code)["mcp_servers"][NAME]
        for heading, lang, code in config_blocks()
        if lang == "toml" and heading == "ChatGPT desktop app and Codex"
    ]
    assert tables
    for table in tables:
        assert table["startup_timeout_sec"] >= 60
        assert table["tool_timeout_sec"] >= 600


@pytest.mark.parametrize("heading,line", shell_lines())
def test_commands_start_reel_lens_the_same_way(heading, line):
    """Every command that adds or starts reel-lens runs `uvx --python=3.13 [options] reel-lens-mcp`."""
    if "reel-lens" not in line:
        assert line.startswith("where.exe"), (heading, line)
        return
    tokens = shlex.split(line)
    if "setup" in tokens:  # the one-time setup command, checked in test_setup_commands_work
        assert tokens[:4] == [COMMAND, PYTHON_ARG, f"{PACKAGE}@latest", "setup"], (heading, line)
        return
    if "--command" in tokens:  # Kiro CLI, Jan, Vibe: --command uvx --arg(s) … per argument
        assert tokens[tokens.index("--command") + 1] == COMMAND
        flag = "--args" if "--args" in tokens else "--arg"
        if tokens[0] == "vibe":  # a value with a dash needs the = form there, and its default transport is HTTP
            assert f"--arg={PYTHON_ARG}" in tokens and "--transport stdio" in line, (heading, line)
            tokens = shlex.split(line.replace("--arg=", "--arg "))
        assert [tokens[i + 1] for i, t in enumerate(tokens) if t == flag] == ARGS
    else:
        rest = tokens[tokens.index(COMMAND) + 1 :]
        if rest[:1] == ["--"]:  # Gemini CLI, Qwen Code: the server's arguments follow --
            rest = rest[1:]
        assert rest[:1] == [PYTHON_ARG], (heading, line)
        rest = rest[1:]
        while rest and rest[0].startswith("--"):  # other options for uvx, like --refresh
            rest = rest[1:]
        assert rest[:1] == [PACKAGE], (heading, line)
        # Nothing may follow but an empty stdin, which makes the server exit after the download.
        assert rest[1:] in ([], ["<", "/dev/null"], ["<", "NUL"]), (heading, line)
    if " mcp add" in line:
        assert NAME in tokens, (heading, line)


def setup_lines() -> list[tuple[str, str]]:
    return [x for x in shell_lines() if " setup " in f"{x[1]} "]


def test_guide_shows_the_setup_command():
    assert [line for _, line in setup_lines()] == [f"uvx {PYTHON_ARG} reel-lens-mcp@latest setup chatgpt"]


def test_setup_command_in_the_text_matches_the_block():
    """The overview table and the prose name the command too; they must not drift from the block."""
    inline = re.findall(r"`([^`\n]*\bsetup\b[^`\n]*)`", FENCE.sub("", text()))
    commands = [code for code in inline if code.startswith(COMMAND)]
    assert commands, "the guide names the setup command outside its code block"
    assert set(commands) == {line for _, line in setup_lines()}, commands


def test_commands_in_the_text_ask_for_the_tested_python():
    """Steps for an app's form and other prose name the command too: each asks for the tested
    Python. A form with one field per argument lists `--python=3.13` before `reel-lens-mcp`. pip has no
    such option: it installs for the Python it belongs to."""
    prose = FENCE.sub("", text())
    with_pip = {f"pip install {PACKAGE}", f'pip install "{PACKAGE}[full]"'}
    spans = [m for m in re.finditer(r"`([^`\n]+)`", prose) if PACKAGE in m.group(1) and m.group(1) not in with_pip]
    assert len(spans) >= 5
    for match in spans:
        code = match.group(1)
        if code == PACKAGE:
            assert prose[: match.start()].endswith(f"`{PYTHON_ARG}` and "), prose[match.start() - 80 : match.end()]
        else:
            assert re.search(rf"\buvx {re.escape(PYTHON_ARG)} ", code), code


def test_codex_plugin_commands_match_the_installer():
    from reel_lens.installer import PERSONAL_MARKETPLACE, PLUGIN_NAME

    section = sections()["ChatGPT desktop app and Codex"]
    commands = re.findall(r"\bcodex plugin (?:add|remove)\b[^`\n]*", section)
    target = f"{PLUGIN_NAME}@{PERSONAL_MARKETPLACE['name']}"
    assert set(commands) == {f"codex plugin add {target}", f"codex plugin remove {target}"}


def test_readme_shows_the_same_setup_command():
    """"Install in one command" in the README repeats the command; tests/test_docs.py keeps the
    translations' code blocks equal to the English one, this keeps that one equal to the guide."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    shown = [
        line.strip()
        for _, code in FENCE.findall(readme)
        for line in code.splitlines()
        if line.strip().startswith(COMMAND) and re.search(r"\bsetup\b", line)
    ]
    assert shown == [line for _, line in setup_lines()]


@pytest.mark.parametrize("heading,line", setup_lines())
def test_setup_commands_work(heading, line, tmp_path, monkeypatch):
    """`@latest`, because an older reel-lens in uv's cache doesn't know `setup` and would start the
    server instead. The rest of the line must be what `reel-lens-mcp setup` accepts."""
    from reel_lens import installer

    tokens = shlex.split(line)
    assert tokens[:4] == [COMMAND, PYTHON_ARG, f"{PACKAGE}@latest", "setup"], (heading, line)
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    assert installer.main([*tokens[4:], "--dry-run"]) == 0
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("heading,line", [x for x in shell_lines() if " mcp add " in x[1]])
def test_mcp_add_follows_its_cli(heading, line):
    """Each CLI wants the command in its own place; with the wrong form it adds a broken server."""
    tokens = shlex.split(line)
    cli = tokens[0]
    if cli in AFTER_DASHES:
        assert "--" in tokens, (heading, line)
        dashes = tokens.index("--")
        assert tokens[dashes + 1 :] == [COMMAND, *ARGS], (heading, line)
        options = tokens[:dashes]
        assert NAME in options, (heading, line)
    elif cli in AFTER_NAME:
        start = tokens.index(COMMAND)
        assert tokens[start - 1] == NAME and tokens[start + 1 :] == ["--", *ARGS], (heading, line)
        options = tokens[:start]
    elif cli in AS_OPTIONS:
        options = tokens
        flag = AS_OPTIONS[cli]
        assert flag is None or flag in tokens, (heading, line, flag)
        after = tokens.index(flag) if flag else tokens.index("add")
        assert tokens[after + 1] == NAME, (heading, line)
    else:
        pytest.fail(f"{cli}: add it to AFTER_DASHES, AFTER_NAME or AS_OPTIONS")
    for option, bounds in CLI_OPTIONS.get(cli, {}).items():
        assert option in options, (heading, line, option)
        if bounds is not None:
            value = options[options.index(option) + 1]
            low, high = bounds
            assert value.isdigit() and low <= int(value) and (high is None or int(value) <= high), (heading, line)


def test_every_cli_with_rules_is_in_the_guide():
    clis = {shlex.split(line)[0] for _, line in shell_lines() if " mcp add " in line}
    assert clis == AFTER_DASHES | AFTER_NAME | set(AS_OPTIONS)
    assert set(CLI_OPTIONS) <= clis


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


def test_client_feedback_links_open_existing_issue_forms():
    prefix = "https://github.com/selim163/reel-lens-mcp/issues/new?template="
    links = LINK.findall(GUIDE.read_text(encoding="utf-8"))
    for name in ("client_check.yml", "bug_report.yml"):
        assert prefix + name in links
        path = ROOT / ".github" / "ISSUE_TEMPLATE" / name
        form = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert form["name"] and form["description"] and form["body"]
