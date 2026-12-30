"""uv.lock must be installable on every Python the project supports.

uv locks one version per Python range. If that version has no source distribution and no wheel
for the oldest Python of its range, `uv sync` fails there (onnxruntime 1.24.3 claims Python 3.10
support but only ships wheels for 3.11 and newer). CI installs with pip and wouldn't notice.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest
from packaging import tags
from packaging.markers import Marker
from packaging.utils import parse_wheel_filename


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


def manylinux(arch: str) -> list[str]:
    """Wheel platforms for a Linux with glibc 2.28, the oldest the documentation names."""
    legacy = {"x86_64": ["manylinux2014", "manylinux2010", "manylinux1"], "aarch64": ["manylinux2014"]}[arch]
    return [f"manylinux_2_{n}_{arch}" for n in range(28, 4, -1)] + [f"{name}_{arch}" for name in legacy]


# Each kind of computer the documentation supports, at the oldest OS release it names: its markers
# and the wheel platforms it takes.
COMPUTERS = {
    "Linux x86-64": ("linux", "Linux", "x86_64", manylinux("x86_64")),
    "Linux ARM64": ("linux", "Linux", "aarch64", manylinux("aarch64")),
    "Windows x64": ("win32", "Windows", "AMD64", ["win_amd64"]),
    "Windows ARM64": ("win32", "Windows", "ARM64", ["win_arm64"]),
    "macOS 14 Apple silicon": ("darwin", "Darwin", "arm64", list(tags.mac_platforms((14, 0), "arm64"))),
    "macOS 13 Intel": ("darwin", "Darwin", "x86_64", list(tags.mac_platforms((13, 0), "x86_64"))),
}
# What `uv sync --locked` can't install there (no wheel and no source), and what it builds from
# source, which needs compilers most people lack. Measured 2026-12-15 against
# `uv sync --frozen --dry-run --python-platform ...` (uv 0.13.13), which agreed on every line.
# Only these may appear; a gap that closes passes, a new one fails.
CANNOT_INSTALL = {
    # ctranslate2 4.9.3 has win_arm64 wheels; the lock takes it after Dependabot's 7 days
    **{("Windows ARM64", minor): {"ctranslate2"} for minor in (11, 12, 13, 14)},
    ("macOS 13 Intel", 14): {"onnxruntime"},  # no onnxruntime has Intel Mac wheels for 3.14
}
BUILDS = {
    **{("macOS 13 Intel", minor): {"cryptography"} for minor in (11, 12, 13, 14)},  # no Intel Mac wheels since 49.0.0
    ("Windows ARM64", 11): {"pyyaml"},
}


def install_plan(lock: dict, computer: str, minor: int) -> tuple[set[str], set[str]]:
    """The packages `uv sync --locked --extra dev` installs from the lock on that computer and Python
    that have no wheel for it: (without a source distribution, with one)."""
    sys_platform, system, machine, platforms = COMPUTERS[computer]
    env = {
        "sys_platform": sys_platform, "platform_system": system, "platform_machine": machine,
        "os_name": "nt" if sys_platform == "win32" else "posix", "python_version": f"3.{minor}",
        "python_full_version": f"3.{minor}.0", "implementation_name": "cpython",
        "platform_python_implementation": "CPython", "implementation_version": f"3.{minor}.0",
        "platform_release": "", "platform_version": "", "extra": "",
    }
    supported = set(tags.cpython_tags((3, minor), platforms=platforms))
    supported |= set(tags.compatible_tags((3, minor), f"cp3{minor}", platforms))

    def applies(marker: str | None) -> bool:
        return not marker or Marker(marker).evaluate(env)

    versions: dict[str, list[dict]] = {}
    for pkg in lock["package"]:
        versions.setdefault(pkg["name"], []).append(pkg)
    (project,) = versions["reel-lens-mcp"]
    todo = project.get("dependencies", []) + [dep for extra in project["optional-dependencies"].values() for dep in extra]
    seen, missing, built = set(), set(), set()
    while todo:
        dep = todo.pop()
        if not applies(dep.get("marker")):
            continue
        candidates = [p for p in versions[dep["name"]] if dep.get("version", p["version"]) == p["version"]]
        if len(candidates) > 1:
            candidates = [p for p in candidates if any(applies(m) for m in p.get("resolution-markers", [None]))]
        (pkg,) = candidates
        extras = tuple(dep.get("extra", []))
        if (pkg["name"], pkg["version"], extras) in seen:
            continue
        seen.add((pkg["name"], pkg["version"], extras))
        todo += pkg.get("dependencies", [])
        for extra in extras:
            todo += pkg["optional-dependencies"][extra]
        wheels = [parse_wheel_filename(w["url"].rsplit("/", 1)[1])[3] for w in pkg.get("wheels", [])]
        if not any(tagset & supported for tagset in wheels):
            (built if "sdist" in pkg else missing).add(pkg["name"])
    return missing, built


@pytest.mark.parametrize("minor", [11, 12, 13, 14], ids=lambda minor: f"3.{minor}")
@pytest.mark.parametrize("computer", list(COMPUTERS))
def test_the_lock_installs_on_every_supported_computer(computer, minor):
    """Contributors run `uv sync`, which installs exactly uv.lock, while CI resolves afresh and never
    installs it. With one onnxruntime for all computers, `uv sync` failed on every Intel Mac until
    pyproject.toml asked uv for a version with Intel Mac wheels (`required-environments`)."""
    missing, built = install_plan(LOCK, computer, minor)
    assert missing <= CANNOT_INSTALL.get((computer, minor), set()), (
        f"uv.lock can't be installed on {computer} with Python 3.{minor}: {sorted(missing)} has no wheel "
        "and no source there; add the computer to [tool.uv] required-environments and run `uv lock`"
    )
    assert built <= BUILDS.get((computer, minor), set()), (
        f"uv sync builds {sorted(built)} from source on {computer} with Python 3.{minor}"
    )


def wheel(name: str, tag: str) -> dict:
    return {"url": f"https://files.example/{name.replace('-', '_')}-1-{tag}.whl"}


def test_the_install_plan_follows_markers_forks_and_extras():
    """A made-up lock: a version per platform, a dependency of a dependency, one only through an
    extra, one only on Windows, a dev tool, and packages with and without a source distribution."""
    lock = {"package": [
        {"name": "reel-lens-mcp", "version": "0", "source": {"editable": "."}, "dependencies": [
            {"name": "plain"},
            {"name": "forked", "version": "1", "marker": "sys_platform == 'darwin'"},
            {"name": "forked", "version": "2", "marker": "sys_platform != 'darwin'"},
            {"name": "with-extra", "extra": ["more"]},
            {"name": "windows-only", "marker": "sys_platform == 'win32'"},
        ], "optional-dependencies": {"dev": [{"name": "tool"}]}},
        {"name": "plain", "version": "1", "wheels": [wheel("plain", "py3-none-any")], "dependencies": [{"name": "deep"}]},
        {"name": "deep", "version": "1", "wheels": [wheel("deep", "py3-none-macosx_11_0_arm64")]},
        {"name": "forked", "version": "1", "wheels": [wheel("forked", "cp313-cp313-macosx_14_0_arm64")], "sdist": {}},
        {"name": "forked", "version": "2", "wheels": [wheel("forked", "cp313-cp313-manylinux_2_28_x86_64")]},
        {"name": "with-extra", "version": "1", "wheels": [wheel("with-extra", "py3-none-any")],
         "optional-dependencies": {"more": [{"name": "extra-only"}]}},
        {"name": "extra-only", "version": "1", "wheels": [wheel("extra-only", "cp311-abi3-manylinux_2_17_x86_64")]},
        {"name": "windows-only", "version": "1", "sdist": {}},
        {"name": "tool", "version": "1", "wheels": [wheel("tool", "py3-none-win_amd64")]},
    ]}
    assert install_plan(lock, "Linux x86-64", 13) == ({"deep", "tool"}, set())
    assert install_plan(lock, "macOS 13 Intel", 13) == ({"deep", "extra-only", "tool"}, {"forked"})
    assert install_plan(lock, "macOS 14 Apple silicon", 13) == ({"extra-only", "tool"}, set())
    assert install_plan(lock, "Windows x64", 12) == ({"deep", "forked", "extra-only"}, {"windows-only"})
    assert install_plan(lock, "Linux x86-64", 11) == ({"deep", "forked", "tool"}, set())  # cp313 is no 3.11 wheel
