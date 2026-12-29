"""How large the pages and lists of a site may be.

REEL_LENS_MAX_FILESIZE_MB is for the files of a video. What yt-dlp reads in one go (pages, playlists, keys, also the
text of an error) has limits of its own here. They keep a page without an end from being loaded until the memory of the
process that downloads (loader.py) is full; how much yt-dlp makes of a page in memory only that process can limit.

Unless the user sets more, the longest video reel-lens takes has 240 minutes. In pieces of 2 seconds, each with an
address of 2,000 characters, its playlist has 15 MB.
"""

from __future__ import annotations

from typing import Any

PAGE_BYTES = 32 * 1024 * 1024  # unpacked
PAGES_BYTES = 4 * PAGE_BYTES  # all pages of one link together
BLOCK_BYTES = 64 * 1024
TOO_LARGE = (
    f"The site sent a page or a list of video pieces far larger than a video needs (more than {PAGE_BYTES >> 20} MB, or "
    f"{PAGES_BYTES >> 20} MB together), so reel-lens stopped. Save the video yourself and use watch_file."
)


def refuse() -> None:
    import yt_dlp.utils

    error = yt_dlp.utils.DownloadCancelled(TOO_LARGE)  # the one exception yt-dlp never takes for a site's fault
    error.too_large = True
    raise error


def is_refusal(exc: BaseException) -> bool:
    return bool(getattr(exc, "too_large", False))


def limited(response: Any, ydl: Any) -> Any:
    """Let response.read() stop at PAGE_BYTES, and at PAGES_BYTES for all of a YoutubeDL; download.py makes one for each
    link. Reads of a given size are left alone: those are downloads, which Budget looks after."""
    read = getattr(response, "read", None)
    if read is None:
        return response

    def read_all(amt: int | None = None) -> bytes:
        if amt is not None and amt >= 0:
            return read(amt)
        data = bytearray()
        while block := read(BLOCK_BYTES):
            data += block
            ydl.reel_lens_read = getattr(ydl, "reel_lens_read", 0) + len(block)
            if len(data) > PAGE_BYTES or ydl.reel_lens_read > PAGES_BYTES:
                refuse()
        return bytes(data)

    response.read = read_all
    return response
