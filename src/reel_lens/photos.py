"""The photos of a TikTok or Instagram post.

yt-dlp loads videos only and leaves photos out, but it has read them with the page: details.complete() keeps their
addresses (TikTok's `imagePost`, Instagram's items without a video). Only the pictures themselves are fetched here, from
the addresses the site gave with the public page, through the same reader as a video's preview images. They are not kept.
"""

from __future__ import annotations

import io
import ipaddress
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .addresses import LOCAL_NAMES
from .apps import picture_tokens
from .extras import Read, site_picture
from .frames import Frame
from .log import log

PHOTO_BYTES = 10 * 1024 * 1024  # of one photo; the sites' own are under 1 MB
PHOTOS = 12  # in one answer unless the call asks for more, as many as frames of a video
PHOTO_TOKENS = 20_000  # of all photos in one answer: Claude Code takes 25,000 with the text (apps.py)
ATTEMPTS = 3  # addresses tried for one photo
# A single photo comes larger than one of many: 1080x1920 as 864x1536 instead of 576x1024, for small text.
ALONE = 1.5
# TikTok's link to a photo post. yt-dlp knows only the form of a video's, under which TikTok gives the same post.
PHOTO_LINK = re.compile(r"https?://(?:www\.|m\.)?tiktok\.com/(@[\w.-]*|share)/photo/(\d+)", re.IGNORECASE | re.ASCII)


@dataclass(frozen=True)
class Photo:
    links: tuple[str, ...]  # the same photo at several addresses, best first


@dataclass(frozen=True)
class Photos:
    """The photos of a post, and from which one on a call wants them."""

    all: list[Photo]
    first: int = 1
    videos: int = 0  # the post's videos come first in its numbers: photo 1 is number videos + 1
    in_a_list: bool = False  # the link leads to a list of posts, so its numbers count those
    headers: dict[str, str] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class Loaded:
    pictures: list[Frame]
    numbers: list[int]  # which photo of the post each picture is, from 1 on
    lost: list[int]  # photos that could not be loaded
    rest: int | None = None  # the first photo this answer leaves out
    why: str = ""  # what went wrong with the last one lost: "HTTP 403", or the error's name


def as_video_link(url: str) -> str:
    """`url`, or for TikTok's link to a photo post the form yt-dlp knows."""
    found = PHOTO_LINK.match(url)
    return f"https://www.tiktok.com/{found[1]}/video/{found[2]}" if found else url


def public_address(url: str) -> bool:
    """Whether a photo may be read from there: over HTTPS from a named server on the internet.

    addresses.py keeps the computer's own network out for every request. Photos have the stricter rule: the sites
    name nothing else, and what they name is loaded without the user having asked for that address.
    """
    try:
        parts = urlsplit(url)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        return False
    if parts.scheme != "https" or port not in (None, 443) or parts.username is not None:
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:  # a name; one that ends in a number is an address in another spelling, such as 127.1 or 0x7f.1
        return bool(re.fullmatch(r"(?:[\w-]+\.)+[a-z][a-z0-9-]*", host)) and not LOCAL_NAMES.fullmatch(host)


def load(photos: Photos, read: Read, count: int, max_side: int, most_bytes: int) -> Loaded:
    """At most `count` photos from photos.first on, scaled down to `max_side` like frames.

    What does not arrive is named, not hidden. It ends early when the time is up (`read` raises TimeoutError) or the
    answer is full.
    """
    pictures: list[Frame] = []
    numbers: list[int] = []
    lost: list[int] = []
    why = ""
    left, end = most_bytes, photos.first + count
    side = round(max_side * ALONE) if min(end, len(photos.all) + 1) - photos.first == 1 else max_side
    for number, photo in enumerate(photos.all[photos.first - 1 :], start=photos.first):
        if number == end:
            return Loaded(pictures, numbers, lost, number, why)
        picture = None
        for link in photo.links[:ATTEMPTS]:
            try:
                data = read(link, photos.headers, min(PHOTO_BYTES, left))
                left -= len(data)
                picture = _picture(data, side)
                break
            except TimeoutError as exc:
                log(f"photos from number {number} on left out: {exc}")
                return Loaded(pictures, numbers, lost, number, why)
            except Exception as exc:  # whatever a site sends, the other photos stay
                log(f"photo {number} not usable: {exc!r}")
                why = f"HTTP {exc.status}" if hasattr(exc, "status") else type(exc).__name__
        if picture is None:
            lost.append(number)
        elif picture_tokens([*pictures, picture]) > PHOTO_TOKENS:
            return Loaded(pictures, numbers, lost, number, why)
        else:
            pictures.append(picture)
            numbers.append(number)
    return Loaded(pictures, numbers, lost, None, why)


def _picture(data: bytes, side: int) -> Frame:
    image = site_picture(data)
    image.thumbnail((side, side))  # never enlarges
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return Frame(0.0, out.getvalue(), *image.size)
