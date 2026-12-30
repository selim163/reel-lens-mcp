"""Which Python versions reel-lens's dependencies install on, per platform, and whether that changed.

    python scripts/check_python_support.py

uv resolves the parts of reel-lens (the extra `full` in pyproject.toml) for every Python in VERSIONS and every platform in
PLATFORMS (`uv pip compile --python-platform ... --python-version ...`), so it only reads package
indexes and installs nothing. Several dependencies ship only wheels (onnxruntime, ctranslate2), so
a Python version works on a platform only once they publish wheels for it. Others ship a source
package too, and uv builds it when the newest release has no wheel for the platform; that needs a
compiler and the package's own build tools, which most users don't have. So every cell is one of:

- "yes": installs from wheels only.
- "builds av, ...": resolves, but uv would build these packages from source (they resolve to
  another version with `--only-binary :all:`, or not at all).
- "no": does not resolve.

The result is compared with SUPPORT, and any difference fails the run:

- A newer Python now installs somewhere: a dependency published new wheels. If it installs at least
  as well as reel_lens.PYTHON on every platform, consider raising PYTHON, the extension's
  requires-python, server.json and the docs (after the fresh-install CI job passed with it).
- A Python installs worse somewhere: a dependency dropped wheels. If that hits PYTHON, new
  installations on that platform fail or need build tools.

Then update SUPPORT. .github/workflows/python-support.yml runs this every week and on pull requests
that change the dependencies. Needs uv on PATH and internet.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSIONS = ["3.11", "3.12", "3.13", "3.14", "3.15", "3.16"]
# name: (uv's --python-platform, oldest macOS it assumes)
PLATFORMS: dict[str, tuple[str, str | None]] = {
    "Linux x86_64": ("x86_64-manylinux_2_28", None),
    "Linux ARM64": ("aarch64-manylinux_2_28", None),
    "Windows x64": ("x86_64-pc-windows-msvc", None),
    "Windows ARM64": ("aarch64-pc-windows-msvc", None),
    "macOS 14+ Apple silicon": ("aarch64-apple-darwin", "14.0"),
    "macOS 13 Apple silicon": ("aarch64-apple-darwin", "13.0"),
    "macOS Intel": ("x86_64-apple-darwin", "13.0"),
}
YES, NO = "yes", "no"
Table = dict[str, dict[str, str]]  # Python version -> platform -> cell


def builds(*packages: str) -> str:
    return "builds " + (", ".join(sorted(packages)) or "from source")


def _row(**others: str) -> dict[str, str]:
    return {**dict.fromkeys(PLATFORMS, YES), **others}


# Measured 2026-12-14 with uv 0.13.13. macOS 13 on Apple silicon: PyAV's arm64 wheels need macOS 14
# since 16.0, so uv builds the newest PyAV from source (needs FFmpeg's libraries and pkg-config);
# none from the floor 17.1 on has wheels there, so wheels alone don't resolve (measured 2026-12-22).
# Intel Macs: cryptography (mcp -> pyjwt[crypto]) removed x86_64 macOS in 49.0.0 and ships no such
# wheels, so uv builds it (needs Rust and OpenSSL). Windows ARM64: ctranslate2 has win_arm64 wheels
# since 4.9.3 (2026-12-12; before, nothing resolved there), but for 3.11 PyYAML, which it needs
# (4.9.2 already did), has no win_arm64 wheels, so wheels alone don't resolve. 3.14 on macOS 13 and Intel Macs:
# onnxruntime's macOS wheels need macOS 14 and Apple silicon since 1.24. 3.15: onnxruntime has no
# cp315 wheels.
_UP_TO_3_13 = _row(**{"macOS 13 Apple silicon": builds(), "macOS Intel": builds("cryptography")})
SUPPORT: Table = {
    "3.11": {**_UP_TO_3_13, "Windows ARM64": builds()},
    "3.12": _UP_TO_3_13,
    "3.13": _UP_TO_3_13,
    "3.14": _row(**{"macOS 13 Apple silicon": NO, "macOS Intel": NO}),
    "3.15": dict.fromkeys(PLATFORMS, NO),
    "3.16": dict.fromkeys(PLATFORMS, NO),
}


def rank(cell: str) -> int:
    return {YES: 2, NO: 0}.get(cell, 1)


def _compile(version: str, platform: str, *extra: str) -> dict[str, str] | None:
    """The pinned versions uv resolves, or None if there is no solution."""
    target, macos = PLATFORMS[platform]
    env = dict(os.environ)
    if macos:
        env["MACOSX_DEPLOYMENT_TARGET"] = macos
    result = subprocess.run(
        ["uv", "pip", "compile", "pyproject.toml", "--extra", "full", "--no-config", "--quiet", "--no-header",
         "--no-annotate", "--python-platform", target, "--python-version", version, *extra],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=300,
    )
    if result.returncode != 0:
        if "No solution found" not in result.stderr:
            sys.exit(f"check_python_support: uv failed for {version} on {platform}:\n{result.stderr}")
        return None
    pins = (line.strip().split("==", 1) for line in result.stdout.splitlines() if "==" in line)
    return {name: pinned for name, pinned in pins}


def status(version: str, platform: str) -> str:
    pins = _compile(version, platform)
    if pins is None:
        return NO
    wheels = _compile(version, platform, "--only-binary", ":all:")
    if wheels is None:
        return builds()
    built = [name for name, pinned in pins.items() if wheels.get(name) != pinned]
    return builds(*built) if built else YES


def measure() -> Table:
    jobs = [(v, p) for v in VERSIONS for p in PLATFORMS]
    with ThreadPoolExecutor(max_workers=8) as pool:
        cells = list(pool.map(lambda job: status(*job), jobs))
    measured: Table = {v: {} for v in VERSIONS}
    for (version, platform), cell in zip(jobs, cells, strict=True):
        measured[version][platform] = cell
    return measured


def table(measured: Table, pinned: str) -> str:
    rows = ["| Python | " + " | ".join(PLATFORMS) + " |", "|---" * (len(PLATFORMS) + 1) + "|"]
    for version in VERSIONS:
        name = f"**{version}** (pinned)" if version == pinned else version
        rows.append(f"| {name} | " + " | ".join(measured[version][p] for p in PLATFORMS) + " |")
    return "\n".join(rows)


def differences(measured: Table, pinned: str) -> list[str]:
    notes = []
    for version in VERSIONS:
        changed = [p for p in PLATFORMS if measured[version][p] != SUPPORT[version][p]]
        for platform in changed:
            old, new = SUPPORT[version][platform], measured[version][platform]
            worse = rank(new) < rank(old)
            what = "; new installations there fail or need build tools" if worse and version == pinned else ""
            notes.append(f"Python {version} on {platform}: {new} (was {old}){what}.")
        newer = tuple(map(int, version.split("."))) > tuple(map(int, pinned.split(".")))
        if changed and newer and all(rank(measured[version][p]) >= rank(measured[pinned][p]) for p in PLATFORMS):
            notes.append(
                f"Python {version} now installs as well as {pinned} everywhere: consider raising reel_lens.PYTHON."
            )
    return notes


def pinned_python() -> str:
    text = (ROOT / "src" / "reel_lens" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'^PYTHON = "([^"]+)"$', text, re.M).group(1)


def main() -> None:
    pinned = pinned_python()
    measured = measure()
    report = table(measured, pinned)
    notes = differences(measured, pinned)
    summary = report + "\n\n" + ("\n".join(f"- {n}" for n in notes) or "- Same as SUPPORT.") + "\n"
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write("## Python support\n\n" + summary)
    if notes:
        sys.exit("check_python_support: the dependencies changed, see above; then update SUPPORT.")


if __name__ == "__main__":
    main()
