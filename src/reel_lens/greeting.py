"""What the server says about itself, for as long as its parts are still being downloaded (launch.py).

An AI app asks three things before anyone uses reel-lens: who are you, which tools do you have, which prompts. Claude Code
gives up on a server that hasn't answered the first after 30 s, Claude Desktop after 60. The MCP package that answers them
is one of the parts, so greeting.json holds what the server of this version says; scripts/make_greeting.py asks it and
writes the file, and tests/test_greeting.py fails when the two differ.

Standard library only.
"""

from __future__ import annotations

import base64
import json
from functools import cached_property
from pathlib import Path
from typing import Any

from . import __version__

FILE = Path(__file__).with_name("greeting.json")
ICONS = (("icon-32.png", "32x32"), ("icon.png", "64x64"))
META = "io.modelcontextprotocol/"  # what every request of the protocol from 2026-07-28 on carries begins with this
UNSUPPORTED_VERSION = -32022


def icons() -> list[dict[str, Any]]:
    """The app icon as inline data: URIs (MCP 2025-11-25 serverInfo.icons), so no network is needed."""
    found = []
    for name, size in ICONS:
        try:
            png = Path(__file__).with_name(name).read_bytes()
        except OSError:
            continue  # a missing icon must never stop the server
        data = base64.b64encode(png).decode("ascii")
        found.append({"src": f"data:image/png;base64,{data}", "mimeType": "image/png", "sizes": [size]})
    return found


def params_of(message: dict[str, Any]) -> dict[str, Any]:
    params = message.get("params")
    return params if isinstance(params, dict) else {}


def modern_version(message: dict[str, Any]) -> object:
    """The protocol version a request names for itself, as they all do since 2026-07-28. None for an older app, which
    settles it once, with `initialize`."""
    meta = params_of(message).get("_meta")
    return meta.get(f"{META}protocolVersion") if isinstance(meta, dict) else None


class Greeting:
    """Answers for one app."""

    def __init__(self) -> None:
        self.settled = False  # whether an older app has said `initialize`

    @cached_property
    def known(self) -> dict[str, Any]:
        return json.loads(FILE.read_text(encoding="utf-8"))

    @cached_property
    def server_info(self) -> dict[str, Any]:
        return {**self.known["serverInfo"], "version": __version__, "icons": icons()}

    def answer(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """The answer to a request, as {"result": ...} or {"error": ...}. None for all that only the server can answer."""
        method, version = message.get("method"), modern_version(message)
        if "id" not in message or not isinstance(method, str):
            return None
        if version is not None:
            return self._modern(message, method, version)
        if method == "initialize":
            return self._initialize(params_of(message).get("protocolVersion"))
        if not self.settled:
            return None
        if method == "ping":
            return {"result": {}}
        return self._list(message, method)

    def _initialize(self, wanted: object) -> dict[str, Any] | None:
        if not isinstance(wanted, str):
            return None
        versions = self.known["versions"]
        self.settled = True
        return {
            "result": {
                "protocolVersion": wanted if wanted in versions else versions[-1],
                "capabilities": self.known["capabilities"],
                "instructions": self.known["instructions"],
                "serverInfo": self.server_info,
            }
        }

    def _modern(self, message: dict[str, Any], method: str, version: object) -> dict[str, Any] | None:
        versions = self.known["modernVersions"]
        if version not in versions:
            data = {"supported": versions, "requested": version}
            return {"error": {"code": UNSUPPORTED_VERSION, "message": "Unsupported protocol version", "data": data}}
        if method == "server/discover":
            found: dict[str, Any] | None = {
                "result": {
                    "supportedVersions": versions,
                    "capabilities": self.known["modernCapabilities"],
                    "instructions": self.known["instructions"],
                }
            }
        else:
            found = self._list(message, method)
        if found is not None:
            found["result"] = {**found["result"], **self.known["modernResult"], "_meta": {f"{META}serverInfo": self.server_info}}
        return found

    def _list(self, message: dict[str, Any], method: str) -> dict[str, Any] | None:
        if any(value is not None for name, value in params_of(message).items() if name != "_meta"):
            return None  # a further page, or whatever else an app may ask for
        result = self.known["lists"].get(method)
        return None if result is None else {"result": result}
