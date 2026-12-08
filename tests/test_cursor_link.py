"""The Install in Cursor button installs exactly the entry that docs/clients.md documents for Cursor."""

from __future__ import annotations

import base64
import json
import re
import urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CLIENTS = ROOT / "docs" / "clients.md"
READMES = [ROOT / "README.md", *sorted(ROOT.glob("README.*.md"))]
CURSOR_LINK = re.compile(r"https://cursor\.com/[^\s)\"'<>]*")
BADGE = "https://cursor.com/deeplink/mcp-install-dark.svg"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def cursor_entry() -> dict:
    section = read(CLIENTS).split("\n## Cursor\n", 1)[1].split("\n## ", 1)[0]
    (block,) = re.findall(r"^```json\n(.*?)^```", section, re.M | re.S)
    return json.loads(block)["mcpServers"]["reel-lens"]


def install_links(text: str) -> list[str]:
    return [link for link in CURSOR_LINK.findall(text) if "/install-mcp" in link]


def test_cursor_install_link_carries_the_documented_entry():
    (link,) = install_links(read(CLIENTS))
    parts = urllib.parse.urlsplit(link)
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "cursor.com", "/en/install-mcp")
    query = urllib.parse.parse_qs(parts.query, strict_parsing=True)
    assert sorted(query) == ["config", "name"]
    assert query["name"] == ["reel-lens"]
    (config,) = query["config"]
    assert json.loads(base64.b64decode(config, validate=True)) == cursor_entry()


@pytest.mark.parametrize("path", READMES, ids=[p.name for p in READMES])
def test_every_readme_has_the_same_cursor_button_once(path):
    text = read(path)
    (clients_link,) = install_links(read(CLIENTS))
    assert install_links(text) == [clients_link]
    buttons = [
        (alt, target)
        for alt, badge, target in re.findall(r"^\[!\[([^\]\n]+)\]\(([^)\s]+)\)\]\(([^)\s]+)\)$", text, re.M)
        if badge == BADGE
    ]
    assert len(buttons) == 1, "one button line: [![alt](badge)](link)"
    ((alt, target),) = buttons
    assert alt.strip() and target == clients_link
    assert not re.search(r"\]\((?:cursor|vscode|vscode-insiders):", text), "GitHub drops these links"
