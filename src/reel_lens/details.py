"""What a site says about a video besides its title and caption: chapters, music, place, the moment the link points
to, and which video of a post with several this is.

Chapters, music and place are written by strangers: report.py shows them inside the fenced block only, with limits.
Hashtags need no field of their own, they stand in the caption. YouTube's `tags` are left out on purpose: hidden
search words, which mostly repeat the title and also name what is not in the video.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any
from urllib.parse import parse_qsl, urlparse

from .log import log
from .photos import Photo, as_video_link
from .times import seconds_from


@dataclass(frozen=True)
class Chapter:
    start: float
    title: str


@dataclass(frozen=True)
class Position:
    """Which video of a post or list with several this is."""

    number: int
    videos: int | None  # how many there are, None when the site does not say
    others: int = 0  # what is in the post besides videos and photos
    of_lists: bool = False  # a list of lists, as a channel with its tabs: this is the first video of the first one
    photos: int = 0  # the post's photos, which have the numbers after its videos


@dataclass(frozen=True)
class Details:
    chapters: list[Chapter] = field(default_factory=list)
    music: str | None = None
    place: str | None = None
    start: float | None = None  # the moment the link points to
    link: str | None = None  # a link to EXAMPLE_S of the video, for the reader to make others like it
    position: Position | None = None


LISTS = ("playlist", "multi_video")  # yt-dlp's names for an answer that holds several
# yt-dlp names a chapter without a title itself.
UNTITLED = re.compile(r"<Untitled Chapter \d+>")
# The names links give the moment to start at. X and TikTok use some of them for other things (t=<random letters>),
# so only what reads as a time counts.
START_NAMES = ("t", "start", "time_continue")
# How a site writes a link to 1:30 of a video, for the sites that document it, by yt-dlp's name for the site. The id is
# the only part that comes from outside, and it has to match in full.
EXAMPLE_S = 90
MOMENT_LINKS = {
    "Youtube": (r"([\w-]{11})", "https://youtu.be/{}?t=90"),
    "Vimeo": (r"(\d{1,20})", "https://vimeo.com/{}#t=1m30s"),
    "TwitchVod": (r"v?(\d{1,20})", "https://www.twitch.tv/videos/{}?t=0h1m30s"),
    "Dailymotion": (r"(x[a-z0-9]{1,20})", "https://www.dailymotion.com/video/{}?start=90"),
}
# An unlisted Vimeo video opens only with the second part of its link, which the id does not hold.
UNLISTED = re.compile(r"/\d+/[0-9a-f]{6,}|[?&]h=")


def details(info: dict[str, Any], url: str, position: Position | None = None) -> Details:
    """What yt-dlp's `info` of the video behind `url` says. Never raises: a report without them is a good report."""
    read: dict[str, Any] = {}
    for name, find in (
        ("chapters", _chapters),
        ("music", _music),
        ("place", lambda info: _text(info.get("location"))),
        ("start", lambda info: _start(info, url)),
        ("link", lambda info: _moment_link(info, url)),
    ):
        try:
            read[name] = find(info)
        except (AttributeError, TypeError, ValueError, OverflowError) as exc:
            log(f"the site's {name} is not readable: {exc!r}")
    return Details(**{name: value for name, value in read.items() if value is not None}, position=position)


def _text(value: Any) -> str | None:
    return (value.strip() or None) if isinstance(value, str) else None


def _chapters(info: dict[str, Any]) -> list[Chapter]:
    found = []
    for entry in info.get("chapters") or []:
        title, start = _text(entry.get("title")), float(entry.get("start_time") or 0)
        if title and not UNTITLED.fullmatch(title) and 0 <= start < math.inf:
            found.append(Chapter(start, title))
    return sorted(found, key=lambda chapter: chapter.start) if len(found) > 1 else []


def _music(info: dict[str, Any]) -> str | None:
    """Song, artist and album. Not the uploader's own sound, which says nothing new: every TikTok without music has
    one, called "original sound" in the uploader's language."""
    title, album = _text(info.get("track")), _text(info.get("album"))
    if not title:
        return None
    names = [name for name in map(_text, info.get("artists") or [info.get("artist")]) if name]
    uploader = {str(info.get(key)).casefold() for key in ("uploader", "channel", "uploader_id") if info.get(key)}
    if names and not album and all(name.casefold() in uploader for name in names):
        return None
    song = f"{title} – {', '.join(dict.fromkeys(names))}" if names else title
    return f"{song} (album: {album})" if album and album.casefold() != title.casefold() else song


def _start(info: dict[str, Any], url: str) -> float | None:
    if info.get("section_start") or info.get("section_end"):
        return None  # a clip: only that part was downloaded, and it starts at 0
    start = info.get("start_time")
    if start is None:
        parsed = urlparse(url)
        named = dict(parse_qsl(parsed.query) + parse_qsl(parsed.fragment))
        said = (seconds_from(named[name]) for name in START_NAMES if name in named)
        start = next((moment for moment in said if moment is not None), None)
    return float(start) if start and 0 < start < (info.get("duration") or math.inf) else None


def _moment_link(info: dict[str, Any], url: str) -> str | None:
    pattern, link = MOMENT_LINKS.get(info.get("extractor_key") or "", ("", ""))
    found = re.fullmatch(pattern, str(info.get("id")), re.ASCII) if link else None
    if found is None or (link.startswith("https://vimeo") and UNLISTED.search(url)):
        return None
    return link.format(found[1])


@dataclass
class Post:
    """A post with photos, as `complete` sees it pass by in yt-dlp. Empty for any other link."""

    photos: list[Photo] = field(default_factory=list)
    info: dict[str, Any] = field(default_factory=dict)  # as yt-dlp describes it
    videos: int = 0  # how many it has besides the photos
    in_a_list: bool = False  # the link leads to a list of posts, a profile for example, and this is one of them

    def keep(self, key: str, find: Callable[[dict[str, Any]], list[Photo]], raw: Any, info: dict[str, Any]) -> None:
        """All of it or nothing: with a wrong number of videos, photos would come in place of a video asked for."""
        self.photos = []
        entries = info.get("entries") or []
        if not isinstance(entries, list):
            raise TypeError(f"the post's entries are a {type(entries).__name__}")
        known = {"extractor_key": key, **info, "http_headers": dict(info.get("http_headers") or {})}
        self.photos, self.info, self.videos = find(raw), known, sum(not _no_video(entry) for entry in entries)


class Lists:
    """Sees the lists yt-dlp finds behind a link (a post with several videos, a playlist) before it picks from them.

    A post on Instagram can hold photos too, which yt-dlp lists as videos without a stream: with one of them in the
    first place the whole link failed, although a video came after it. They are left out here and counted.
    A short link leads to a photo post in a form yt-dlp does not know, so that link is changed here.
    """

    def __init__(self, ydl: Any, post: Post | None = None):
        self.others = 0
        self._post = post or Post()
        self._process = ydl.process_ie_result
        ydl.process_ie_result = self.process

    def process(self, *args: Any, **kwargs: Any) -> Any:
        """yt-dlp's process_ie_result, which every video passes. Its arguments go on as they came: yt-dlp gives the first
        one by position today, and by its name (then this looks at nothing) or in another form tomorrow."""
        try:
            result, *others = args
            if result.get("_type") == "url":
                args = ({**result, "url": as_video_link(result.get("url"))}, *others)
            elif result.get("_type") in LISTS:
                if not self._post.photos:  # a post that is a list itself has passed `complete` before
                    self._post.in_a_list = True
                if isinstance(result.get("entries"), list):
                    videos = [entry for entry in result["entries"] if not _no_video(entry)]
                    if len(videos) < len(result["entries"]):
                        self.others = len(result["entries"]) - len(videos)
                        args = ({**result, "entries": videos, "playlist_count": len(videos)}, *others)
        except Exception as exc:
            log(f"the list of videos is not readable: {exc!r}")
        return self._process(*args, **kwargs)


def _no_video(entry: Any) -> bool:
    """A finished entry without a stream. One that yt-dlp still has to look up (`url`) can be a video."""
    return isinstance(entry, dict) and entry.get("_type", "video") == "video" and not (
        entry.get("formats") or entry.get("url")
    )


def complete(ydl: Any, url: str, post: Post | None = None) -> None:
    """Make yt-dlp keep what TikTok and Instagram send with a post and it drops: place and music, which go into its
    info of the video, and the photos, which go into `post`.

    It hooks into a method of these two extractors that is not part of yt-dlp's interface, and yt-dlp changes often.
    So everything here fails open: when a method or a field is gone, the video comes without them, as before.
    """
    host = (urlparse(url).hostname or "").lower()
    post = post or Post()
    for site, key, method, read, photos in (
        ("tiktok", "TikTok", "_parse_aweme_video_web", _from_tiktok, _tiktok_photos),
        ("instagram", "Instagram", "_extract_product", _from_instagram, _instagram_photos),
    ):
        if site not in host:
            continue
        try:
            extractor = ydl.get_info_extractor(key)
            setattr(extractor, method, _with_more(getattr(extractor, method), read, partial(post.keep, key, photos)))
        except Exception as exc:
            log(f"no place and music from {key}: {exc!r}")


def _with_more(
    original: Callable[..., Any],
    read: Callable[[dict[str, Any]], dict[str, Any]],
    keep: Callable[[Any, dict[str, Any]], None],
) -> Callable[..., Any]:
    def extended(*args: Any, **kwargs: Any) -> Any:
        def given() -> Any:
            return args[0][0] if isinstance(args[0], list) else args[0]

        result = original(*args, **kwargs)
        try:
            more = {key: value for key, value in read(given()).items() if value}
            entries = result.get("entries")  # only a list: what yields them one by one can be read once, by yt-dlp
            for entry in (result, *(entries if isinstance(entries, list) else [])):
                for key, value in more.items():
                    if not entry.get(key):
                        entry[key] = value
        except Exception as exc:
            log(f"no place and music for this video: {exc!r}")
        try:
            keep(given(), result)
        except Exception as exc:
            log(f"no photos from this post: {exc!r}")
        return result

    return extended


def _dig(data: Any, *path: str) -> Any:
    for key in path:
        data = data.get(key) if isinstance(data, dict) else None
    return data


def _joined(*parts: str | None) -> str:
    return ", ".join(dict.fromkeys(part for part in parts if part))


def _from_tiktok(video: dict[str, Any]) -> dict[str, Any]:
    """The place a TikTok is tagged with (`poi`): a sight or a shop with its address, or only a city or country."""
    name, address, *area = (_text(_dig(video, "poi", key)) for key in ("name", "address", "city", "province", "country"))
    return {"location": _joined(name, address) if address else _joined(name, *area)}


def _from_instagram(post: dict[str, Any]) -> dict[str, Any]:
    where = _joined(*(_text(_dig(post, "location", key)) for key in ("name", "address", "city")))
    more: dict[str, Any] = {"location": where}
    for holder in ("clips_metadata", "music_metadata"):  # a reel's and a post's
        song = _dig(post, holder, "music_info", "music_asset_info")
        own = _dig(post, holder, "original_sound_info")
        track = _text(_dig(song, "title")) or _text(_dig(own, "original_audio_title"))
        if track:
            artist = _text(_dig(song, "display_artist")) or _text(_dig(own, "ig_artist", "username"))
            return {**more, "track": track, "artists": [artist] if artist else None}
    return more


def _photo(*links: Any) -> Photo:
    given = [link for link in links if isinstance(link, str)]
    return Photo(tuple("https:" + link if link.startswith("//") else link for link in given))


def _tiktok_photos(video: dict[str, Any]) -> list[Photo]:
    return [_photo(*(_dig(image, "imageURL", "urlList") or [])) for image in _dig(video, "imagePost", "images") or []]


def _instagram_photos(post: dict[str, Any]) -> list[Photo]:
    """What Instagram gives a picture for and no video. A video's picture is its cover, so an item that calls itself a
    video (`media_type` 2) is no photo, also when its stream is missing."""
    found = []
    for item in post.get("carousel_media") or [post]:
        sizes = _dig(item, "image_versions2", "candidates")
        if sizes and not (item.get("video_versions") or item.get("video_dash_manifest") or item.get("media_type") == 2):
            found.append(_photo(*(_dig(size, "url") for size in sizes)))
    return found
