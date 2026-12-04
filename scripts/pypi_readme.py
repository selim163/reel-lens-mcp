"""Make README.md work as the PyPI project page.

PyPI shows README.md as the project description, but it cannot follow links that are relative
to the repository (the banner, the language bar, LICENSE, CONTRIBUTING.md). The release workflow
runs this script on its own checkout right before building, so the page on PyPI points to the
files of the released tag on GitHub. The README in the repository stays unchanged.

    python scripts/pypi_readme.py README.md --ref v0.1.0
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

REPO = "https://github.com/selim163/reel-lens-mcp"
RAW = "https://raw.githubusercontent.com/selim163/reel-lens-mcp"
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp")
LINK = re.compile(r"\]\(([^)\s]+)\)")
ABSOLUTE = ("http://", "https://", "mailto:")


def absolute(target: str, ref: str, page: str) -> str:
    """GitHub URL of a link target relative to the repository root."""
    if target.startswith(ABSOLUTE):
        return target
    file, hash_, anchor = target.partition("#")
    file = file.removeprefix("./") or page
    if file.lower().endswith(IMAGE_SUFFIXES):
        return f"{RAW}/{ref}/{file}"
    return f"{REPO}/blob/{ref}/{file}{hash_}{anchor}"


def rewrite(text: str, ref: str, page: str = "README.md") -> str:
    return LINK.sub(lambda m: f"]({absolute(m.group(1), ref, page)})", text)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("readme", type=Path)
    parser.add_argument("--ref", required=True, help="tag or commit the links should point to")
    args = parser.parse_args()
    text = args.readme.read_text(encoding="utf-8")
    args.readme.write_text(rewrite(text, args.ref, args.readme.name), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
