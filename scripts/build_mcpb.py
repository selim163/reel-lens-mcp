"""Pack the Claude Desktop extension: extension/ plus icon and license into one .mcpb file.

    python scripts/build_mcpb.py dist-mcpb/reel-lens.mcpb

A .mcpb file is a zip archive with manifest.json at the top (MCPB manifest 0.4, server type
"uv"). The bundle carries no code of reel-lens itself: extension/pyproject.toml pins the PyPI
release, and uv installs it and its dependencies on the first start. The archive is
reproducible: same files, same order, fixed timestamps and no compression, so the same sources
give the same bytes with every zlib (Python 3.14 on Windows uses zlib-ng, whose deflate output
differs). Compression would save little: the icon is a PNG, the rest is a few kilobytes.
scripts/check_mcpb.py checks the result and starts it the way Claude Desktop does.
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Path inside the bundle -> source in the repository. Nothing else goes into the archive.
BUNDLE_FILES = {
    "manifest.json": "extension/manifest.json",
    "pyproject.toml": "extension/pyproject.toml",
    "server/main.py": "extension/server/main.py",
    "icon.png": "docs/icon.png",
    "LICENSE": "LICENSE",
}
# 1980-01-01, the earliest time a zip archive can store: no build time ends up in the file.
ZIP_TIME = (1980, 1, 1, 0, 0, 0)


def build(out: Path, root: Path = ROOT) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as zf:
        for name in sorted(BUNDLE_FILES):
            info = zipfile.ZipInfo(name, date_time=ZIP_TIME)
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = 0o644 << 16
            info.create_system = 3  # Unix, so the permission bits above are read everywhere
            zf.writestr(info, (root / BUNDLE_FILES[name]).read_bytes())
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path, help="the .mcpb file to write")
    args = parser.parse_args()
    if args.out.suffix != ".mcpb":
        sys.exit("build_mcpb: the output file must end in .mcpb")
    path = build(args.out)
    print(f"build_mcpb: wrote {path} ({path.stat().st_size} bytes)", file=sys.stderr)


if __name__ == "__main__":
    main()
