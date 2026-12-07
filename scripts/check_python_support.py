"""Which Python versions reel-lens's dependencies install on, per platform, and whether that changed.

    python scripts/check_python_support.py

uv resolves the dependencies in pyproject.toml for every Python in VERSIONS and every platform in
PLATFORMS (`uv pip compile --python-platform ... --python-version ...`), so it only reads package
indexes and installs nothing. Several dependencies ship only wheels (onnxruntime, ctranslate2), so
a Python version works on a platform only once they publish wheels for it.

The result is compared with SUPPORT, and any difference fails the run:

- A newer Python now resolves somewhere: a dependency published new wheels. If it resolves on every
  platform where reel_lens.PYTHON does, consider raising PYTHON, the extension's requires-python,
  server.json and the docs (after the fresh-install CI job passed with it).
- A Python no longer resolves somewhere: a dependency dropped wheels. If that hits PYTHON, new
  installations on that platform fail.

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
_EVERYWHERE_BUT_WINDOWS_ARM = frozenset(PLATFORMS) - {"Windows ARM64"}
# Measured 2026-12-07. Windows ARM64: ctranslate2 has no win_arm64 wheels. 3.14 on macOS 13 and on
# Intel Macs: onnxruntime has no such wheels (its macOS wheels need macOS 14 and Apple silicon
# since 1.24). 3.15: onnxruntime has no cp315 wheels.
SUPPORT: dict[str, frozenset[str]] = {
    "3.11": _EVERYWHERE_BUT_WINDOWS_ARM,
    "3.12": _EVERYWHERE_BUT_WINDOWS_ARM,
    "3.13": _EVERYWHERE_BUT_WINDOWS_ARM,
    "3.14": frozenset({"Linux x86_64", "Linux ARM64", "Windows x64", "macOS 14+ Apple silicon"}),
    "3.15": frozenset(),
    "3.16": frozenset(),
}


def resolves(version: str, platform: str) -> bool:
    target, macos = PLATFORMS[platform]
    env = dict(os.environ)
    if macos:
        env["MACOSX_DEPLOYMENT_TARGET"] = macos
    result = subprocess.run(
        ["uv", "pip", "compile", "pyproject.toml", "--no-config", "--quiet", "--no-header",
         "--python-platform", target, "--python-version", version],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=300,
    )
    if result.returncode != 0 and "No solution found" not in result.stderr:
        sys.exit(f"check_python_support: uv failed for {version} on {platform}:\n{result.stderr}")
    return result.returncode == 0


def measure() -> dict[str, frozenset[str]]:
    jobs = [(v, p) for v in VERSIONS for p in PLATFORMS]
    with ThreadPoolExecutor(max_workers=8) as pool:
        ok = list(pool.map(lambda job: resolves(*job), jobs))
    return {v: frozenset(p for (vv, p), good in zip(jobs, ok, strict=True) if vv == v and good) for v in VERSIONS}


def table(measured: dict[str, frozenset[str]], pinned: str) -> str:
    rows = ["| Python | " + " | ".join(PLATFORMS) + " |", "|---" * (len(PLATFORMS) + 1) + "|"]
    for version in VERSIONS:
        name = f"**{version}** (pinned)" if version == pinned else version
        cells = ["yes" if p in measured[version] else "no" for p in PLATFORMS]
        rows.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(rows)


def differences(measured: dict[str, frozenset[str]], pinned: str) -> list[str]:
    notes = []
    for version in VERSIONS:
        gained = sorted(measured[version] - SUPPORT[version])
        lost = sorted(SUPPORT[version] - measured[version])
        if gained:
            notes.append(f"Python {version} now installs on {', '.join(gained)} (new wheels).")
        if lost:
            what = "new installations there fail" if version == pinned else "it did before"
            notes.append(f"Python {version} no longer installs on {', '.join(lost)}; {what}.")
        newer = tuple(map(int, version.split("."))) > tuple(map(int, pinned.split(".")))
        if gained and newer and measured[version] >= measured[pinned]:
            notes.append(
                f"Python {version} now installs everywhere {pinned} does: consider raising reel_lens.PYTHON."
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
