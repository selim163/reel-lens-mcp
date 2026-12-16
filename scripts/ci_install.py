"""Install reel-lens with its dev tools into the Python that runs this script, for a CI job.

    python scripts/ci_install.py [--lowest | --yt-dlp-nightly] [--may-build PACKAGE] [--expect-platform PLATFORM]
        [--keep-built DIR]

Runs `uv pip install --python <this Python> --editable .[dev]`, so uv resolves afresh for this
platform, as `uvx` and the Claude Desktop extension do for users, not from uv.lock:

- by default the newest versions pyproject.toml allows;
- with --lowest the oldest version of every direct dependency (`--resolution lowest-direct`), the
  method behind the dependency floors in pyproject.toml, so a floor that is too low fails here;
- with --yt-dlp-nightly the newest versions plus the newest yt-dlp on PyPI, usually a nightly build
  (sites change daily, and yt-dlp fixes land there first). It asks PyPI which one that is.

A package built from source fails the job: runners have compilers that most users lack, so a build
would hide a missing wheel. uv resolves as it does for users, so the check reads uv's output for
builds (only the project itself may be built). --may-build allows exactly the named packages, for
platforms without wheels for them (Intel Macs: cryptography). uv's --no-build is not used: with it
uv quietly picks other versions that have wheels (with --lowest on Python 3.13, numpy 2.1.0 instead
of the floor 1.24.0), so the job would test what users don't get. `uv pip install` ignores
UV_NO_BUILD, so the job's value of it is dropped, as is UV_PYTHON (--python names the interpreter).
--expect-platform fails before installing unless this Python runs on that platform, as
sysconfig.get_platform() names it: on a Windows on ARM runner an x64 Python would run under
emulation and take the x64 wheels, so the job would not test ARM64 (win-arm64). --keep-built DIR
gives uv DIR as its cache and afterwards leaves only the wheels uv built from source in it (`uv cache
prune --ci`), for actions/cache: Intel Macs built cryptography in every job, about 160 s each,
although the same version on the same runner image gives the same wheel. When uv built something,
`built=<names>` goes to $GITHUB_OUTPUT, so the job saves the folder only then. The fresh-install job
keeps no such cache: there a new user's first install builds as before. Prints the Python, its
platform and the versions of the main dependencies to stderr. Needs uv on PATH and internet.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import subprocess
import sys
import sysconfig
import urllib.request
from pathlib import Path

from check_fresh_install import built_packages  # scripts/ is on sys.path when this script runs

ROOT = Path(__file__).resolve().parents[1]
PYPI_YT_DLP = "https://pypi.org/pypi/yt-dlp/json"
REPORTED = [
    "reel-lens-mcp", "yt-dlp", "yt-dlp-ejs", "av", "mcp", "faster-whisper", "ctranslate2",
    "onnxruntime", "numpy", "pillow", "cryptography", "pytest", "coverage",
]


def fail(message: str) -> None:
    sys.exit(f"ci_install: {message}")


def command(python: str, lowest: bool = False, extra: list[str] | None = None) -> list[str]:
    args = ["uv", "pip", "install", "--python", python, "--editable", ".[dev]"]
    if lowest:
        args += ["--resolution", "lowest-direct"]
    return [*args, *(extra or [])]


def install_env(cache: Path | None = None) -> dict[str, str]:
    """The job's environment without variables that would change what uv resolves, with `cache`
    as uv's cache when given."""
    hidden = ("UV_NO_BUILD", "UV_PYTHON")
    env = {k: v for k, v in os.environ.items() if k not in hidden}
    if cache is not None:
        env["UV_CACHE_DIR"] = str(cache)
    return env


def keep_built(env: dict[str, str], built: list[str]) -> None:
    """Leave only the wheels uv built from source in its cache, and tell the job what it built."""
    result = subprocess.run(
        ["uv", "cache", "prune", "--ci"], env=env, cwd=ROOT, check=False,
        stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
    )
    sys.stderr.write(result.stderr)
    if result.returncode != 0:
        fail(f"uv cache prune failed (exit {result.returncode}, its message above)")
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as file:
            file.write(f"built={','.join(built)}\n")


def unexpected_builds(uv_output: str, may_build: list[str]) -> list[str]:
    """Packages uv built from source that nobody allowed (the project itself never counts)."""
    return sorted(set(built_packages(uv_output)) - set(may_build))


def newest_release(releases: dict[str, list[dict]]) -> str:
    """The version uploaded last, from PyPI's JSON `releases`, without yanked ones.

    By upload time, not by number: yt-dlp's nightly 2026.12.6.3813.dev0 sorts above the stable
    2026.12.6 that came out an hour later (PEP 440 compares the release numbers first)."""
    uploads = {
        version: max(f["upload_time_iso_8601"] for f in files)
        for version, files in releases.items()
        if files and not all(f.get("yanked") for f in files)
    }
    if not uploads:
        fail("PyPI lists no yt-dlp release")
    return max(uploads, key=uploads.__getitem__)


def nightly_requirement() -> str:
    with urllib.request.urlopen(PYPI_YT_DLP, timeout=60) as response:
        version = newest_release(json.load(response)["releases"])
    return f"yt-dlp[default]=={version}"


def same_version(a: str, b: str) -> bool:
    """Equal by PEP 440: yt-dlp's metadata says 2026.12.07.232651dev where PyPI lists
    2026.12.7.232651.dev0. packaging comes with pytest, which the dev extra installs."""
    from packaging.version import Version

    return Version(a) == Version(b)


def python_platform() -> str:
    """The platform this Python was built for (win-arm64, win-amd64, linux-x86_64, ...)."""
    return sysconfig.get_platform()


def installed(name: str) -> str:
    return importlib.metadata.version(name)


def versions(names: list[str]) -> list[str]:
    lines = []
    for name in names:
        try:
            lines.append(f"{name} {installed(name)}")
        except importlib.metadata.PackageNotFoundError:
            lines.append(f"{name} (not installed)")
    return lines


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--lowest", action="store_true", help="oldest allowed versions of direct dependencies")
    mode.add_argument("--yt-dlp-nightly", action="store_true", help="newest yt-dlp on PyPI, nightly builds included")
    parser.add_argument(
        "--may-build", action="append", default=[], metavar="PACKAGE",
        help="allow uv to build this package from source (repeatable); by default nothing is built",
    )
    parser.add_argument(
        "--expect-platform", metavar="PLATFORM",
        help="fail unless this Python runs on this platform (sysconfig.get_platform(), such as win-arm64)",
    )
    parser.add_argument(
        "--keep-built", type=Path, metavar="DIR",
        help="use DIR as uv's cache and leave only the wheels uv built from source in it",
    )
    args = parser.parse_args(argv)

    platform = python_platform()
    print(f"ci_install: Python {sys.version.split()[0]} on {platform}", file=sys.stderr)
    if args.expect_platform and platform != args.expect_platform:
        fail(f"Python runs on {platform}, expected {args.expect_platform}")
    extra = [nightly_requirement()] if args.yt_dlp_nightly else []
    args_uv = command(sys.executable, lowest=args.lowest, extra=extra)
    print(f"ci_install: {' '.join(args_uv)}", file=sys.stderr)
    env = install_env(args.keep_built)
    result = subprocess.run(
        args_uv, env=env, cwd=ROOT, check=False,
        stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
    )
    sys.stderr.write(result.stderr)
    if result.returncode != 0:
        fail(f"uv failed (exit {result.returncode}, its message above)")
    if unexpected := unexpected_builds(result.stderr, args.may_build):
        fail(f"uv built {unexpected} from source, which users without a compiler can't do")
    built = built_packages(result.stderr)
    print(f"ci_install: built from source: {', '.join(built) or 'nothing'}", file=sys.stderr)
    if args.keep_built:
        keep_built(env, built)
    for line in versions(REPORTED):
        print(f"ci_install: {line}", file=sys.stderr)
    if extra and not same_version(installed("yt-dlp"), extra[0].split("==")[1]):
        fail(f"asked for {extra[0]}, got {versions(['yt-dlp'])[0]}")


if __name__ == "__main__":
    main()
