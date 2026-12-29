"""The README translations keep the structure, commands and links of the English README.

English (README.md) is the reference. A translation may word things differently, but it must have
the same sections and tables, byte-identical commands and config snippets, working links, a
language bar that reaches every other README, and a note that the English version wins.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ENGLISH = ROOT / "README.md"
TRANSLATIONS = sorted(ROOT.glob("README.*.md"))
ALL = [ENGLISH, *TRANSLATIONS]
REQUIRED = {
    "ar", "bn", "de", "es", "fil", "fr", "hi", "id", "it", "ja",
    "ko", "nl", "pl", "pt-BR", "ru", "tr", "ur", "vi", "zh-CN",
}
EXACT_EXAMPLES = {
    f"README.{lang}.md" for lang in ("bn", "fil", "id", "it", "nl", "pl", "tr", "ur", "vi")
}
FENCE = re.compile(r"^```(\w*)\n(.*?)^```", re.M | re.S)
LINK = re.compile(r"\]\(([^)\s]+)\)")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def prose(text: str) -> str:
    return FENCE.sub("", text)


def sections(text: str) -> list[str]:
    return [line for line in prose(text).splitlines() if line.startswith("## ")]


def code(text: str) -> list[tuple[str, str]]:
    """Older translations also localize the example dialogue and diagram."""
    return [(lang, body) for lang, body in FENCE.findall(text) if lang != "text"]


def table_shape(text: str) -> list[int]:
    return [line.count("|") for line in prose(text).splitlines() if line.startswith("|")]


def slug(heading: str) -> str:
    """GitHub's heading anchor: lower case, letters/marks/digits/_/-/space kept, spaces to dashes."""
    text = heading.lstrip("#").strip().lower()
    kept = "".join(
        ch for ch in text if ch in "-_ " or unicodedata.category(ch)[0] in "LMN"
    )
    return kept.replace(" ", "-")


def anchors(text: str) -> set[str]:
    body = prose(text)
    headings = {slug(line) for line in body.splitlines() if line.startswith("#")}
    # Translated headings can also expose the original English fragment on GitHub.
    aliases = re.findall(r'^<a name="([\w-]+)"></a>\n\n(?=## )', body, re.M)
    return headings | set(aliases)


def names(paths):
    return [p.name for p in paths]


def test_translations_exist():
    assert len(ALL) == 20, names(ALL)
    assert {f"README.{lang}.md" for lang in REQUIRED} <= set(names(TRANSLATIONS))


@pytest.mark.parametrize("lang", ["ur", "ar"])
def test_rtl_paragraphs_start_right_to_left(lang):
    # GitHub uses dir="auto". The first strong character sets the direction,
    # even when the paragraph starts with a product name in bold.
    body = prose(read(ROOT / f"README.{lang}.md"))
    wrong = []
    for block in body.split("\n\n"):
        if block.startswith(("|", "![", "🌐")):
            continue
        # GitHub sets direction on the whole tight list, not on each item.
        visible = LINK.sub("]", block)
        directions = [unicodedata.bidirectional(c) for c in visible]
        if directions.count("AL") <= directions.count("L"):
            continue
        first = next(d for d in directions if d in {"L", "R", "AL"})
        if first == "L":
            wrong.append(block[:45])
    assert not wrong, f"Start RTL text with a right-to-left character after Markdown markers: {wrong}"


@pytest.mark.parametrize("path", ALL, ids=names(ALL))
def test_demo_has_alt_text(path):
    descriptions = re.findall(r"^!\[([^\]\n]*)\]\(docs/demo\.gif\)$", prose(read(path)), re.M)
    assert len(descriptions) == 1 and descriptions[0].strip()


@pytest.mark.parametrize("path", ALL, ids=names(ALL))
def test_csv_demo_has_a_caption_in_the_tools_section(path):
    # The heading is translated, but the tool signature is shared by every README.
    sections = re.split(r"^## ", prose(read(path)), flags=re.M)
    (tools,) = [section for section in sections if "`frames_at(path, seconds?, crop?, between?)`" in section]
    assert re.search(r"\]\(docs/demo\.gif\)\n\n\*\S[^\n]+\*$", tools, re.M)


@pytest.mark.parametrize("path", ALL, ids=names(ALL))
def test_language_bar_itself_lists_each_other_readme_once(path):
    (bar,) = [line for line in read(path).splitlines() if line.startswith("🌐")]
    assert sorted(LINK.findall(bar)) == sorted(p.name for p in ALL if p != path)
    assert len(re.findall(r"\*\*[^*]+\*\*", bar)) == 1

    # Turn the highlighted language back into a link to compare labels and order.
    def linked_bar(line, page):
        return re.sub(r"\*\*([^*]+)\*\*", rf"[\1]({page.name})", line)

    (reference,) = [line for line in read(ENGLISH).splitlines() if line.startswith("🌐")]
    assert linked_bar(bar, path) == linked_bar(reference, ENGLISH)


@pytest.mark.parametrize("filename", sorted(EXACT_EXAMPLES))
def test_preserved_examples_badges_and_targets(filename):
    def content(text):
        # Only the language selector and the English precedence note have extra links.
        return "\n".join(
            line for line in prose(text).splitlines()
            if not line.startswith("🌐") and not (line.startswith(">") and "(README.md)" in line)
        )

    original, translation = read(ENGLISH), read(ROOT / filename)
    assert FENCE.findall(translation) == FENCE.findall(original)
    expected, actual = content(original), content(translation)
    assert LINK.findall(actual) == LINK.findall(expected)
    for pattern in (
        r"`[^`\n]+`",  # inline commands, tool signatures, variables and paths
        r"C:\\[^\s]*?\.mp4",  # example paths in prompts
        r"^\[?!\[.*(?:img\.shields\.io/|badge\.svg).*",  # complete badge lines
        r"^(?:#{1,2} |- |\|)",  # section, list and table order
    ):
        assert re.findall(pattern, actual, re.M) == re.findall(pattern, expected, re.M)


@pytest.mark.parametrize("path", TRANSLATIONS, ids=names(TRANSLATIONS))
def test_same_sections_as_english(path):
    assert len(sections(read(path))) == len(sections(read(ENGLISH)))


@pytest.mark.parametrize("path", TRANSLATIONS, ids=names(TRANSLATIONS))
def test_commands_and_config_are_identical(path):
    assert code(read(path)) == code(read(ENGLISH))


@pytest.mark.parametrize("path", TRANSLATIONS, ids=names(TRANSLATIONS))
def test_tables_have_the_same_shape(path):
    assert table_shape(read(path)) == table_shape(read(ENGLISH))


@pytest.mark.parametrize("path", TRANSLATIONS, ids=names(TRANSLATIONS))
def test_translation_says_the_english_version_wins(path):
    notes = [line for line in read(path).splitlines() if line.startswith(">") and "(README.md)" in line]
    assert notes, "add a '> …(README.md)' note near the top"


@pytest.mark.parametrize("path", ALL, ids=names(ALL))
def test_language_bar_reaches_every_other_readme(path):
    links = set(LINK.findall(read(path)))
    missing = {p.name for p in ALL if p != path} - links
    assert not missing


@pytest.mark.parametrize("path", ALL, ids=names(ALL))
def test_prompt_examples_are_reachable(path):
    assert "docs/examples.md" in LINK.findall(prose(read(path)))


@pytest.mark.parametrize("path", ALL, ids=names(ALL))
def test_local_links_and_anchors_resolve(path):
    for target in LINK.findall(read(path)):
        if target.startswith(("http://", "https://")):
            continue
        file, _, anchor = target.partition("#")
        doc = ROOT / file if file else path
        assert doc.is_file(), f"{path.name}: {target} does not exist"
        if anchor:
            assert anchor in anchors(read(doc)), f"{path.name}: anchor {target} not found"


@pytest.mark.parametrize("path", ALL, ids=names(ALL))
def test_extension_limits_sit_next_to_the_extension(path):
    """The extension locks one version of each package for every computer, the newest, so it can't
    take the older onnxruntime Intel Macs need or the x64 Python for Windows on ARM (uv sync
    --dry-run --python-platform, uv 0.13.13). Both places that offer it say so and link the list."""
    lines = [line for line in prose(read(path)).splitlines() if "reel-lens.mcpb)" in line]
    assert len(lines) == 2, path.name
    for line in lines:
        assert "docs/clients.md#which-computers-work" in LINK.findall(line), (path.name, line[:60])


def test_extension_manifest_names_its_limits():
    """Claude Desktop shows the long description before it installs the extension."""
    manifest = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
    text = manifest["long_description"]
    for words in ("Windows on ARM", "Intel Macs", "macOS 14", "docs/clients.md#which-computers-work"):
        assert words in text, words


def test_slug_matches_github():
    assert slug("## Troubleshooting") == "troubleshooting"
    assert slug("## Wenn etwas nicht klappt") == "wenn-etwas-nicht-klappt"
    assert slug("## How fast is it?") == "how-fast-is-it"
    assert slug("## समस्या समाधान") == "समस्या-समाधान"
