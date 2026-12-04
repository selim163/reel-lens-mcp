"""uv.lock must be installable on every Python the project supports.

uv locks one version per Python range. If that version has no source distribution and no wheel
for the oldest Python of its range, `uv sync` fails there (onnxruntime 1.24.3 claims Python 3.10
support but only ships wheels for 3.11 and newer). CI installs with pip and wouldn't notice.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

tomllib = pytest.importorskip("tomllib")  # Python 3.11+; the lockfile is the same on every Python

ROOT = Path(__file__).resolve().parents[1]
LOCK = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
BOUND = re.compile(r"python_(?:full_)?version\s*(>=|==)\s*'3\.(\d+)")
GLOBAL_MIN = int(re.search(r">=\s*3\.(\d+)", LOCK["requires-python"]).group(1))


def lowest_minor(marker: str | None) -> int:
    """Oldest Python 3 minor version a marker allows (only lower bounds matter here)."""
    if not marker:
        return GLOBAL_MIN
    lows = []
    for part in marker.split(" or "):
        bounds = [int(minor) for _, minor in BOUND.findall(part)]
        lows.append(max(bounds) if bounds else GLOBAL_MIN)
    return min(lows)


def edges():
    for pkg in LOCK["package"]:
        groups = [pkg.get("dependencies", [])]
        groups += pkg.get("optional-dependencies", {}).values()
        groups += pkg.get("dev-dependencies", {}).values()
        for group in groups:
            yield from group


def oldest_python(pkg: dict) -> int:
    if "resolution-markers" in pkg:
        return min(lowest_minor(m) for m in pkg["resolution-markers"])
    incoming = [
        lowest_minor(dep.get("marker"))
        for dep in edges()
        if dep["name"] == pkg["name"] and dep.get("version", pkg["version"]) == pkg["version"]
    ]
    return min(incoming, default=GLOBAL_MIN)


def runs_on(wheel_url: str, minor: int) -> bool:
    python_tags, abi_tag = wheel_url.rsplit("/", 1)[1][: -len(".whl")].split("-")[-3:-1]
    for tag in python_tags.split("."):
        if tag in ("py3", "py2", "py2.py3") or tag == f"py3{minor}":
            return True
        version = re.fullmatch(r"cp3(\d+)", tag)
        if version and (int(version.group(1)) == minor or (abi_tag == "abi3" and int(version.group(1)) <= minor)):
            return True
    return False


WHEEL_ONLY = [
    pkg for pkg in LOCK["package"] if "sdist" not in pkg and pkg.get("wheels") and "registry" in pkg["source"]
]


def test_lock_has_wheel_only_packages_to_check():
    assert any(p["name"] == "onnxruntime" for p in WHEEL_ONLY)


@pytest.mark.parametrize("pkg", WHEEL_ONLY, ids=[f"{p['name']}-{p['version']}" for p in WHEEL_ONLY])
def test_every_locked_wheel_runs_on_the_oldest_python_of_its_range(pkg):
    minor = oldest_python(pkg)
    assert any(runs_on(w["url"], minor) for w in pkg["wheels"]), (
        f"{pkg['name']} {pkg['version']} has no wheel for Python 3.{minor}; "
        "constrain it in [tool.uv] constraint-dependencies and run `uv lock`"
    )
