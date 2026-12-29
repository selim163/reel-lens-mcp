"""What the AI apps take: how large an answer may be and how long a call may last. Read and measured in December 2026:

- Claude Desktop refuses a tool's result over 1 MB as a whole ("result exceeds maximum length of 1048576", "Tool result
  is too large. Maximum size is 1MB"). Pictures travel as Base64, a third larger than the JPEG, and six sharp ones of
  1024 pixels made 1.7 MB. Then not one word or picture arrived.
- Claude Code takes 25,000 tokens in a result with pictures, and names no limit in bytes for a server on the same
  computer (code.claude.com/docs/en/mcp).
- A call may last 240 s in Claude Desktop (claude.com/docs/connectors/building; 180 s were measured before) and 28 hours
  in Claude Code. Other apps stop waiting after 30 or 60 s and tell no server (docs/clients.md).
"""

from __future__ import annotations

import io
import math
from dataclasses import replace

from .config import REPLY_SECONDS, Settings
from .frames import Frame
from .sheets import Sheet

ANSWER_BYTES = 1_000_000  # the rest of the 1,048,576 is for the message around the text and the pictures
# Where the app is known to take more, a page full of small text stays sharp. Any other app gets the lower limit: a wrong
# guess there costs sharpness, here the whole answer.
MORE_BYTES = {"claude-code": 12_000_000}
# How long a call that only waits for more of the transcript may take. The user has the pictures and the first words by
# then, and every call less saves tokens: three hours of talk take about 40 minutes on a computer without a graphics card,
# which is a hundred calls of 25 s, but about twenty of two minutes. Claude Code moves a call that takes longer than two
# minutes to the background.
WAIT_SECONDS = {"claude-code": 110, "claude-ai": 120}
ANSWER_TOKENS = 25_000
# Claude counts one token per started 28x28 pixels and scales a picture down before it costs more than this: from Claude
# 4.7 on, older models already from 1568 on (platform.claude.com/docs/en/build-with-claude/vision, read 2026-12-23).
PICTURE_TOKENS = 4784
PATCH = 28
# What to do to a picture that is too large, mildest first: JPEG quality, then size. Small text stays readable longer at
# a lower quality than in fewer pixels.
STEPS = [(74, 1.0), (66, 1.0), (58, 1.0), (50, 1.0), (50, 0.85), (50, 0.7), (50, 0.65), (45, 0.55), (40, 0.4), (35, 0.25)]
Made = dict[tuple[bytes, tuple[int, float]], tuple[bytes, int, int]]  # by picture and step: the smaller one and its size


def sent_size(data: bytes) -> int:
    """The length of `data` in Base64."""
    return (len(data) + 2) // 3 * 4


def _known(app: str) -> str:
    return app.strip().lower().replace(" ", "-")


def answer_bytes(app: str) -> int:
    """How large an answer may be for the app that calls itself `app`."""
    return MORE_BYTES.get(_known(app), ANSWER_BYTES)


def call_seconds(app: str, settings: Settings) -> int:
    """How long a call for more of the transcript may wait: longer than others where the app is known to allow it, unless
    the user has set a time."""
    if settings.reply_seconds != REPLY_SECONDS:
        return settings.reply_seconds
    return WAIT_SECONDS.get(_known(app), REPLY_SECONDS)


def text_tokens(text: str) -> int:
    """About how many tokens a text takes, rather too many: English has 4 letters per token, Chinese or Hindi about
    one letter of three bytes."""
    return len(text.encode("utf-8", "replace")) // 3


def picture_tokens(pictures: list[Frame | Sheet]) -> int:
    return sum(
        min(math.ceil(picture.width / PATCH) * math.ceil(picture.height / PATCH), PICTURE_TOKENS) for picture in pictures
    )


def _share(sizes: list[int], room: int) -> int:
    """The most each picture may take so that all fit: what small ones leave free goes to the large ones."""
    for done, size in enumerate(sorted(sizes)):
        share = room // (len(sizes) - done)
        if size > share:
            return share
        room -= size
    return max(sizes, default=0)


def _smaller(picture: Frame | Sheet, most: int, made: Made) -> Frame | Sheet:
    """The picture in at most `most` bytes of Base64, or as small as it gets."""
    from PIL import Image

    whole = None
    smaller = picture
    for quality, scale in STEPS:
        step = picture.jpeg, (quality, scale)
        if step not in made:
            if whole is None:
                with Image.open(io.BytesIO(picture.jpeg), formats=("JPEG",)) as opened:
                    whole = opened.convert("RGB")
            image = whole
            if scale < 1:
                size = max(1, round(whole.width * scale)), max(1, round(whole.height * scale))
                image = whole.resize(size, Image.Resampling.LANCZOS)
            out = io.BytesIO()
            image.save(out, format="JPEG", quality=quality, optimize=True)
            made[step] = out.getvalue(), image.width, image.height
        jpeg, width, height = made[step]
        smaller = replace(picture, jpeg=jpeg, width=width, height=height)
        if sent_size(jpeg) <= most:
            break
    return smaller


def fit_pictures(
    pictures: list[Frame | Sheet], text: str, most: int = ANSWER_BYTES, made: Made | None = None
) -> list[Frame | Sheet]:
    """The pictures, compressed more where they would not fit into an answer of `most` bytes together with `text`.

    `made` keeps what was compressed. For twelve frames that takes 0.2 s, so a call does it with a text of about the
    same length while it waits for the real one. Then nearly everything is there already."""
    made = {} if made is None else made
    sizes = [sent_size(picture.jpeg) for picture in pictures]
    # 100: a picture's label and what JSON puts around both.
    room = most - len(text.encode("utf-8", "replace")) - 100 * len(pictures)
    if sum(sizes) <= room:
        return pictures
    share = _share(sizes, room)
    return [_smaller(p, share, made) if size > share else p for p, size in zip(pictures, sizes, strict=True)]
