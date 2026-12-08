"""Set the time zone for the next steps of a CI job.

    python scripts/ci_timezone.py Europe/Berlin

Linux and macOS read the TZ variable, so this appends TZ=<zone> to $GITHUB_ENV, which GitHub
Actions passes to every later step of the job. Windows' C runtime ignores IANA names in TZ (it
reads only forms like "CET-1CEST", with US daylight saving rules), so on Windows the runner's
system time zone is changed with tzutil instead. Then a new Python checks the UTC offset it sees,
so a setting that didn't take fails here, not as tests that quietly ran in UTC: it must be the
zone's offset right now where this Python knows the zone (Linux, macOS), otherwise (Windows has no
time zone database) at least not UTC's, and Windows must report the zone ID that was set.
"""

from __future__ import annotations

import os
import platform
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# IANA name -> Windows time zone ID (`tzutil /l` lists them)
WINDOWS = {"UTC": "UTC", "Europe/Berlin": "W. Europe Standard Time", "Asia/Tokyo": "Tokyo Standard Time"}


def fail(message: str) -> None:
    sys.exit(f"ci_timezone: {message}")


def apply(zone: str, system: str, run: Callable[[list[str]], object] | None) -> dict[str, str]:
    """Set the zone; returns the variables later steps get."""
    if system == "Windows":
        if zone not in WINDOWS:
            fail(f"{zone} has no Windows name in WINDOWS")
        run(["tzutil", "/s", WINDOWS[zone]])
        return {}
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as env_file:
        env_file.write(f"TZ={zone}\n")
    return {"TZ": zone}


def check_env(variables: dict[str, str], system: str, environ: dict[str, str]) -> dict[str, str]:
    """The environment of the Python that checks the offset, as later steps will have it.

    On Windows a TZ variable would win over the system time zone that tzutil just set."""
    env = {**environ, **variables}
    if system == "Windows":
        env.pop("TZ", None)
    return env


def expected_offset(zone: str) -> int | None:
    """The zone's UTC offset now, or None where this Python has no time zone database."""
    try:
        offset = datetime.now(ZoneInfo(zone)).utcoffset()
    except (ZoneInfoNotFoundError, ValueError):
        return None
    return int(offset.total_seconds())


def windows_zone() -> str:
    """The time zone ID Windows reports now."""
    return subprocess.run(["tzutil", "/g"], capture_output=True, text=True, check=True).stdout.strip()


def offset_seconds(env: dict[str, str]) -> int:
    """The UTC offset a new Python process sees with this environment."""
    result = subprocess.run(
        [sys.executable, "-c", "import time; print(time.localtime().tm_gmtoff)"],
        env=env, capture_output=True, text=True, check=True,
    )
    return int(result.stdout)


def shown(offset: int) -> str:
    sign = "+" if offset >= 0 else "-"
    hours, minutes = divmod(abs(offset) // 60, 60)
    return f"{sign}{hours:02d}{minutes:02d}"


def check(zone: str, offset: int, expected: int | None = None) -> None:
    if zone == "UTC" and offset != 0:
        fail(f"asked for UTC, a new Python sees {shown(offset)}: not UTC")
    if zone != "UTC" and offset == 0:
        fail(f"asked for {zone}, a new Python still sees UTC")
    if expected is not None and offset != expected:
        fail(f"asked for {zone} ({shown(expected)} now), a new Python sees {shown(offset)}")


def main() -> None:
    if len(sys.argv) != 2:
        fail("usage: python scripts/ci_timezone.py <IANA time zone, such as Europe/Berlin>")
    zone = sys.argv[1]
    system = platform.system()
    variables = apply(zone, system, lambda args: subprocess.run(args, check=True))
    if system == "Windows" and (now := windows_zone()) != WINDOWS[zone]:
        fail(f"asked for {zone} ({WINDOWS[zone]}), Windows reports {now}")
    offset = offset_seconds(check_env(variables, system, dict(os.environ)))
    check(zone, offset, expected_offset(zone))
    print(f"ci_timezone: {zone}, a new Python sees UTC offset {shown(offset)}", file=sys.stderr)


if __name__ == "__main__":
    main()
