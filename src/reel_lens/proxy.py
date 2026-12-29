"""Whether this computer's proxy settings hold addresses, and what to say when they don't.

A / # ? or \\ in a proxy's password ends the address there, so a part of the password stands where the host and
the port belong. Python, yt-dlp and requests quote that part in their errors, and those end up in the answer,
in the log and in the tracebacks the MCP SDK writes to it. So where a request failed and unreadable_proxy() is
true, PROXY_UNREADABLE takes the error's place, raised `from None`. No list of characters can be complete, so
the answer to the AI does not rest on it: with any proxy set, download._download_into never passes on the words
of a failed connection.

The check runs after a failure, never before a request: urllib, which fetches the Whisper models, gets along
with a / in the password, and a wrong HTTP_PROXY does no harm to a video that comes over HTTPS.
"""

from __future__ import annotations

import re
import urllib.parse
import urllib.request

PROXY_UNREADABLE = (
    "A proxy setting of this computer (HTTPS_PROXY, HTTP_PROXY, ALL_PROXY or the system settings) holds no valid "
    "address. It has to look like http://host:port or http://user:password@host:port, with special characters in "
    "the user name and the password written as codes: %2F for /, %23 for #, %3F for ?, %5C for \\, %40 for @. Correct "
    "it, then restart the app that starts reel-lens."
)

_ADDRESS = re.compile(
    r"(?:(?:https?|socks4a?|socks5h?)://)?"  # without one, http is meant
    r"(?:[^/?#\\\[\]]*@)?"
    r"(?:\[[0-9a-f:.]+(?:%[\w.]+)?\]|[\w.-]+)"  # an IPv6 address in brackets, or a host
    r"(?::(?P<port>[0-9]{1,5}))?"
    r"(?:[/?#][^@]*)?",  # an @ here belongs to a user name or password that ended too early
    re.IGNORECASE,
)


def _readable(address: str) -> bool:
    match = _ADDRESS.fullmatch(address)
    if match is None or int(match["port"] or 0) > 65535:
        return False
    try:
        urllib.parse.urlsplit(address if "://" in address else f"//{address}")
    except ValueError:  # quotes an address with a character that Unicode counts as a / # ? @ or :
        return False
    return True


def _settings() -> list[str]:
    """The proxy settings yt-dlp and urllib go by."""
    proxies = urllib.request.getproxies()
    return [proxies[name] for name in ("http", "https", "all") if name in proxies]


def proxy_is_set() -> bool:
    return bool(_settings())


def unreadable_proxy() -> bool:
    """Whether one of the proxy settings holds no valid address."""
    return not all(_readable(address) for address in _settings())
