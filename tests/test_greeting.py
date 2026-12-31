"""reel_lens.greeting: what an AI app hears while the parts of the server are still being downloaded must be what the
server itself would say."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from mcp_types.version import HANDSHAKE_PROTOCOL_VERSIONS, MODERN_PROTOCOL_VERSIONS

from reel_lens import __version__, greeting
from reel_lens.greeting import Greeting

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import make_greeting  # noqa: E402

RUN = "run: uv run --extra dev python scripts/make_greeting.py"
UNKNOWN = "2099-01-01"


@pytest.fixture(autouse=True)
def _cache(cache_env):
    """The server under test gets a cache of its own."""


def light(messages: list[dict]) -> list[dict | None]:
    """Greeting's answers to what scripts/make_greeting.py asks the server."""
    one = Greeting()
    return [answer and {"jsonrpc": "2.0", "id": m["id"], **answer} for m in messages for answer in [one.answer(m)] if "id" in m]


@pytest.fixture
def both(monkeypatch):
    """Ask the server and Greeting the same: both answers."""
    ask = make_greeting.ask

    def asked(kind, version: str, *methods: str):
        said = []
        monkeypatch.setattr(make_greeting, "ask", lambda messages: said.append(messages) or ask(messages))
        server = make_greeting.plain(kind(version, *([methods] if methods else [])))
        return server, light(json.loads(json.dumps(said[0])))

    return asked


def test_only_titles_pydantic_made_are_left_out():
    schema = {"type": "object", "title": "fArguments", "properties": {"title": {"title": "Title", "anyOf": [{"type": "null"}]}}}
    tool = {"name": "f", "title": "Ours", "annotations": {"title": "Ours too"}, "inputSchema": schema}
    left = {"type": "object", "properties": {"title": {"anyOf": [{"type": "null"}]}}}
    assert make_greeting.plain([tool]) == [{**tool, "inputSchema": left}]


def test_the_file_holds_what_the_server_says():
    assert json.loads(greeting.FILE.read_text(encoding="utf-8")) == make_greeting.greeting(), RUN


@pytest.mark.parametrize("version", [*HANDSHAKE_PROTOCOL_VERSIONS, UNKNOWN])
def test_an_older_app_hears_the_same_as_from_the_server(both, version):
    server, here = both(make_greeting.older, version, *make_greeting.LISTS, "ping")
    assert here == server
    assert len(here) == 6 and here[0]["result"]["serverInfo"]["version"] == __version__


def test_the_first_page_can_be_asked_for_in_two_ways():
    """Some apps write out that they have no page to go on from."""
    hello = {"protocolVersion": HANDSHAKE_PROTOCOL_VERSIONS[-1], "capabilities": {}, "clientInfo": make_greeting.CLIENT}
    messages = [
        {"id": 0, "method": "initialize", "params": hello}, {"method": "notifications/initialized"},
        {"id": 1, "method": "tools/list", "params": {"cursor": None}},
    ]
    assert light(messages) == make_greeting.plain(make_greeting.ask(messages))


@pytest.mark.parametrize("version", [*MODERN_PROTOCOL_VERSIONS, UNKNOWN])
def test_a_newer_app_hears_the_same_as_from_the_server(both, version):
    server, here = both(make_greeting.modern, version)
    for one, other in zip(server, here, strict=True):
        assert ("error" in one) == ("error" in other) == (version == UNKNOWN)
        assert one.get("result") == other.get("result")
        if "error" in one:
            assert (one["error"]["code"], one["error"]["data"]) == (other["error"]["code"], other["error"]["data"])


@pytest.mark.parametrize(
    "message",
    [
        {"id": 1, "method": "tools/call", "params": {"name": "watch_video", "arguments": {}}},
        {"id": 1, "method": "prompts/get", "params": {"name": "bug_report"}},
        {"id": 1, "method": "tools/list", "params": {"cursor": "2"}},
        {"id": 1, "method": "tools/unheard-of"},
        {"id": 1, "method": 7},
        {"id": 1, "result": {}},
        {"method": "notifications/initialized"},
        {},
    ],
)
def test_all_else_is_left_to_the_server(message):
    one = Greeting()
    assert one.answer({"id": 0, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}})
    assert one.answer(message) is None
    if "params" in message:
        meta = {f"{greeting.META}protocolVersion": MODERN_PROTOCOL_VERSIONS[-1]}
        assert Greeting().answer({**message, "params": {**message["params"], "_meta": meta}}) is None


@pytest.mark.parametrize("params", [None, [], {}, {"protocolVersion": 7}])
def test_an_opening_the_server_would_refuse_is_left_to_it(params):
    one = Greeting()
    assert one.answer({"id": 0, "method": "initialize", "params": params}) is None
    assert one.answer({"id": 1, "method": "tools/list"}) is None, "no list before an opening that worked"


def test_it_needs_nothing_but_python():
    """uvx runs it before anything else is installed."""
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); before = set(sys.modules)\n"
        "import reel_lens.launch, reel_lens.greeting, reel_lens.config, reel_lens.installer, reel_lens.updater\n"
        "new = {name.partition('.')[0] for name in set(sys.modules) - before}\n"
        "print(sorted(new - set(sys.stdlib_module_names) - {'reel_lens'}))"
    )
    src = Path(greeting.__file__).parents[1]
    done = subprocess.run([sys.executable, "-I", "-S", "-c", code, str(src)], capture_output=True, text=True)
    assert (done.returncode, done.stdout.strip()) == (0, "[]"), done.stderr


def test_no_word_of_it_depends_on_a_setting(monkeypatch):
    """The file is the same on every computer, so what the server says must be, too."""
    for name, value in {"FRAME_MAX_SIDE": "700", "MAX_MINUTES": "7", "REPLY_SECONDS": "77", "WHISPER_MODEL": "base"}.items():
        monkeypatch.setenv(f"REEL_LENS_{name}", value)
    assert make_greeting.greeting() == json.loads(greeting.FILE.read_text(encoding="utf-8")), RUN
