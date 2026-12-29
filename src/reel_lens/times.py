"""Read a moment the way people, links and AI models write one: 90, "90s", "1:30", "1h2m3s"."""

from __future__ import annotations

import re

# 0:03, 1:02:03, 0:03.5. Only the first part may be over 59.
CLOCK = re.compile(r"(?:([0-9]{1,4}):)?([0-9]{1,5}):([0-5]?[0-9](?:[.,][0-9]{1,9})?)")
# 90, 2.5, 90s, 5m, 1h2m3s, 1 min 30 s
UNITS = re.compile(
    r"(?:([0-9]{1,4}) ?h(?:ours?)? ?)?(?:([0-9]{1,5}) ?m(?:in|inutes?)? ?)?(?:([0-9]{1,9}(?:\.[0-9]{1,9})?) ?(?:s|sec|seconds?)?)?"
)


def seconds_from(text: str) -> float | None:
    """The moment `text` names, in seconds, or None when it names none."""
    text = text.strip().lower()
    found = CLOCK.fullmatch(text) or (UNITS.fullmatch(text) if text else None)
    if found is None:
        return None
    hours, minutes, seconds = found.groups()
    if hours and found.re is CLOCK and int(minutes) > 59:
        return None
    return int(hours or 0) * 3600 + int(minutes or 0) * 60 + float((seconds or "0").replace(",", "."))
