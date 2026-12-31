"""Check the built packages in dist/ before they go to PyPI.

Run it with the Python of a fresh virtual environment in which the wheel is installed:

    python scripts/check_dist.py dist [--tag v0.1.0]

It checks that wheel and sdist carry the version from server.json (and the tag, if given), that
the PyPI page text has the mcp-name line the MCP Registry looks for and no links PyPI can't
follow, and that the installed `reel-lens-mcp` command answers over MCP stdio with its tools. The
wheel alone needs no other package: the command answers without its parts and gets them with the pip
that installed the wheel. So the script then waits for the first answer of a tool. Needs internet.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import threading
import zipfile
from email import message_from_bytes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\]\(([^)\s]+)\)")
TOOLS = ["frames_at", "watch_file", "watch_video"]
START_TIMEOUT_S = 900
SETTING_UP = "make the same call again"  # what reel_lens.launch says to a call while the parts are not there


def fail(message: str) -> None:
    sys.exit(f"check_dist: {message}")


def check_files(dist: Path, version: str) -> Path:
    wheels = sorted(dist.glob("*.whl"))
    sdists = sorted(dist.glob("*.tar.gz"))
    if [w.name for w in wheels] != [f"reel_lens_mcp-{version}-py3-none-any.whl"]:
        fail(f"expected one wheel for {version}, found {[w.name for w in wheels]}")
    if [s.name for s in sdists] != [f"reel_lens_mcp-{version}.tar.gz"]:
        fail(f"expected one sdist for {version}, found {[s.name for s in sdists]}")
    return wheels[0]


def check_metadata(wheel: Path, server: dict) -> None:
    with zipfile.ZipFile(wheel) as zf:
        meta_name = next(n for n in zf.namelist() if n.endswith(".dist-info/METADATA"))
        meta = message_from_bytes(zf.read(meta_name))
    if meta["Name"] != server["packages"][0]["identifier"] or meta["Version"] != server["version"]:
        fail(f"wheel is {meta['Name']} {meta['Version']}, server.json says otherwise")
    description = meta.get_payload()
    if not re.search(rf"mcp-name: {re.escape(server['name'])}(\s|-->|<|$)", description):
        fail(f"the PyPI description lacks 'mcp-name: {server['name']}' (needed by the MCP Registry)")
    relative = [t for t in LINK.findall(description) if not t.startswith(("http://", "https://"))]
    if relative:
        fail(f"links PyPI can't follow (run scripts/pypi_readme.py first): {relative}")


def check_server_starts() -> None:
    """Without an MCP package, which this environment has only once the command has fetched its parts."""
    command = shutil.which("reel-lens-mcp", path=str(Path(sys.executable).parent))
    if not command:
        fail("the reel-lens-mcp command is not installed next to this Python")
    server = subprocess.Popen([command], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    timer = threading.Timer(START_TIMEOUT_S, server.kill)
    timer.start()
    count = 0

    def ask(method: str, **params: object) -> dict:
        nonlocal count
        count += 1
        message = {"jsonrpc": "2.0", "id": count, "method": method, "params": params}
        server.stdin.write(json.dumps(message).encode() + b"\n")
        server.stdin.flush()
        for line in server.stdout:
            answer = json.loads(line)
            if answer.get("id") == count:
                return answer.get("result") or fail(f"{method} was refused: {answer}")
        fail(f"the server ended before it answered {method}")

    try:
        ask("initialize", protocolVersion="2025-11-25", capabilities={}, clientInfo={"name": "check_dist", "version": "0"})
        server.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        names = sorted(tool["name"] for tool in ask("tools/list")["tools"])
        if names != TOOLS:
            fail(f"installed server lists {names}, expected {TOOLS}")
        text = SETTING_UP
        while SETTING_UP in text:
            text = str(ask("tools/call", name="watch_file", arguments={"path": "missing.mp4"}))
        if "missing.mp4" not in text:
            fail(f"a tool answers {text[:500]}")
    finally:
        timer.cancel()
        server.kill()
        server.wait()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dist", type=Path)
    parser.add_argument("--tag", help="release tag, must be v<version>")
    args = parser.parse_args()

    server = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    version = server["version"]
    if args.tag is not None and args.tag != f"v{version}":
        fail(f"tag {args.tag} does not match version {version} in server.json and pyproject.toml")
    wheel = check_files(args.dist, version)
    check_metadata(wheel, server)
    check_server_starts()
    print(f"check_dist: {wheel.name} OK, server answers with {', '.join(TOOLS)}", file=sys.stderr)


if __name__ == "__main__":
    main()
