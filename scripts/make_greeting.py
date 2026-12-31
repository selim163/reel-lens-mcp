"""Ask the server what it says about itself and write that to src/reel_lens/greeting.json.

    uv run --extra dev python scripts/make_greeting.py

Run it after a change to a tool, its description, the prompt or the server's instructions. reel-lens answers an AI app
with this file while its parts are still being downloaded (src/reel_lens/greeting.py). tests/test_greeting.py fails while
the file is out of date.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

FILE = Path(__file__).resolve().parents[1] / "src" / "reel_lens" / "greeting.json"
SERVE = "from reel_lens.server import main; main()"
LISTS = ("tools/list", "prompts/list", "resources/list", "resources/templates/list")
CLIENT = {"name": "make_greeting", "version": "0"}
META = "io.modelcontextprotocol/"


def ask(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The server's answers to these messages, in one conversation."""
    server = subprocess.Popen([sys.executable, "-P", "-c", SERVE], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    answers = []
    try:
        for message in messages:
            server.stdin.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
            server.stdin.flush()
            if "id" in message:
                answers.append(json.loads(server.stdout.readline()))
        server.stdin.close()
        server.wait(60)
    finally:
        server.kill()
        server.wait()
        server.stdout.close()
    return answers


def plain(answer: Any) -> Any:
    """Without the titles pydantic makes of the names of arguments ("max_frames": "Max Frames"): MCP packages up to 2.3
    send them, newer ones don't, and they say nothing new."""
    if isinstance(answer, list):
        return [plain(value) for value in answer]
    if not isinstance(answer, dict):
        return answer
    made = "type" in answer or "anyOf" in answer  # a schema; the title of a tool or of the server is ours
    return {name: plain(value) for name, value in answer.items() if not (made and name == "title" and isinstance(value, str))}


def older(version: str, methods: tuple[str, ...] = LISTS) -> list[dict[str, Any]]:
    """What the server answers an app that opens with `initialize`: to that, and to `methods`."""
    hello = {"protocolVersion": version, "capabilities": {}, "clientInfo": CLIENT}
    rest = [{"id": number, "method": method} for number, method in enumerate(methods, 1)]
    return ask([{"id": 0, "method": "initialize", "params": hello}, {"method": "notifications/initialized"}, *rest])


def modern(version: str, methods: tuple[str, ...] = LISTS) -> list[dict[str, Any]]:
    """The same for an app that names the version in every request."""
    meta = {f"{META}protocolVersion": version, f"{META}clientInfo": CLIENT, f"{META}clientCapabilities": {}}
    methods = ("server/discover", *methods)
    return ask([{"id": n, "method": method, "params": {"_meta": meta}} for n, method in enumerate(methods)])


def greeting() -> dict[str, Any]:
    from mcp_types.version import HANDSHAKE_PROTOCOL_VERSIONS, MODERN_PROTOCOL_VERSIONS

    hello, *lists = [answer["result"] for answer in older(HANDSHAKE_PROTOCOL_VERSIONS[-1])]
    found = modern(MODERN_PROTOCOL_VERSIONS[-1], ())[0]["result"]
    named = {"supportedVersions", "capabilities", "instructions", "_meta"}
    return {
        "versions": list(HANDSHAKE_PROTOCOL_VERSIONS),
        "capabilities": hello["capabilities"],
        "modernVersions": list(MODERN_PROTOCOL_VERSIONS),
        "modernCapabilities": found["capabilities"],
        "modernResult": {name: value for name, value in found.items() if name not in named},
        "serverInfo": {name: value for name, value in hello["serverInfo"].items() if name not in ("version", "icons")},
        "instructions": hello["instructions"],
        "lists": plain(dict(zip(LISTS, lists, strict=True))),
    }


def main() -> None:
    text = json.dumps(greeting(), indent=1, ensure_ascii=False) + "\n"
    FILE.write_text(text, encoding="utf-8", newline="\n")
    print(f"make_greeting: wrote {FILE.name}, {len(text)} characters", file=sys.stderr)


if __name__ == "__main__":
    main()
