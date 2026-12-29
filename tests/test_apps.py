"""Answers and waits stay within what the AI apps take (apps.py)."""

import asyncio
import functools
import io

import pytest

from reel_lens import apps
from reel_lens.frames import Frame, MediaInfo
from reel_lens.report import TRANSCRIPT_LIMIT, render
from reel_lens.transcribe import Segment, Transcript


@functools.cache
def _noise(kilobytes: int, size) -> bytes:
    """The JPEG of a picture of noise with about `kilobytes`."""
    import numpy as np
    from PIL import Image

    low, high, best = 0.0, 90.0, b""
    noise = np.random.default_rng(0).standard_normal((size[1], size[0], 3), dtype=np.float32)
    for _ in range(9):
        spread = (low + high) / 2
        out = io.BytesIO()
        Image.fromarray(np.clip(128 + noise * spread, 0, 255).astype("uint8")).save(out, format="JPEG", quality=82)
        best = out.getvalue()
        low, high = (spread, high) if len(best) < kilobytes * 1000 else (low, spread)
    return best


def _picture(kilobytes: int, seconds: float = 0.0, size=(1024, 576)) -> Frame:
    return Frame(seconds, _noise(kilobytes, size), *size)


def _total(pictures, text="") -> int:
    return sum(apps.sent_size(p.jpeg) for p in pictures) + len(text.encode())


def test_an_answer_as_the_app_gets_it_stays_under_one_megabyte(tmp_path, cache_env):
    """Regression: Claude Desktop refuses a result over 1,048,576 bytes as a whole. Six sharp pictures made 1.7 MB."""
    import av
    import numpy as np
    from mcp import Client
    from PIL import Image

    from reel_lens.server import server

    path, random = tmp_path / "busy.mp4", np.random.default_rng(1)
    with av.open(str(path), "w") as out:
        track = out.add_stream("mpeg4", rate=2)
        track.width, track.height, track.pix_fmt, track.bit_rate = 1280, 720, "yuv420p", 80_000_000
        for _ in range(12):
            rough = random.integers(0, 256, (240, 427, 3), dtype=np.uint8)
            scene = av.VideoFrame.from_image(Image.fromarray(rough).resize((1280, 720), Image.Resampling.BICUBIC))
            for _ in range(4):
                out.mux(track.encode(scene))
        out.mux(track.encode())

    async def answers():
        async with Client(server) as client:
            whole = await client.call_tool("watch_file", {"path": str(path), "transcribe": False, "frames": 12})
            some = await client.call_tool("frames_at", {"path": str(path), "seconds": [2 * i + 1 for i in range(12)]})
            one = await client.call_tool("frames_at", {"path": str(path), "seconds": [3]})
            return whole, some, one

    whole, some, one = asyncio.run(answers())
    for answer in (whole, some):
        assert not answer.is_error and sum(block.type == "image" for block in answer.content) >= 10
        assert len(answer.model_dump_json(by_alias=True).encode()) < 1_048_576
    alone = next(block.data for block in one.content if block.type == "image")
    assert len(alone) > max(len(block.data) for block in some.content if block.type == "image")


def test_pictures_that_fit_stay_as_they_are():
    pictures = [_picture(40, n) for n in range(12)]
    assert apps.fit_pictures(pictures, "text") is pictures


def test_only_large_pictures_are_compressed():
    small, large = [_picture(20, n) for n in range(6)], [_picture(200, n) for n in range(6, 12)]
    text = "ü" * 50_000
    fitting = apps.fit_pictures([*small, *large], text)
    assert fitting[:6] == small
    assert all(len(now.jpeg) < len(before.jpeg) for now, before in zip(fitting[6:], large, strict=True))
    assert [p.seconds for p in fitting] == list(range(12))
    assert apps.ANSWER_BYTES * 0.6 < _total(fitting, text) <= apps.ANSWER_BYTES
    # The small ones leave room, and it is used: more than a twelfth each.
    assert max(apps.sent_size(p.jpeg) for p in fitting[6:]) > apps.ANSWER_BYTES / 12


def test_pages_of_small_text_lose_no_more_size_than_they_must():
    """Regression: from 0.7 the next step was 0.55, so twelve pages of text came with 563 pixels where 666 fit."""
    scales = [scale for _, scale in apps.STEPS]
    assert scales == sorted(scales, reverse=True)
    assert all(later >= 0.8 * scale for scale, later in zip(scales, scales[1:]) if later >= 0.55)


def test_quality_goes_before_size():
    pictures = [_picture(110, n) for n in range(9)]
    fitting = apps.fit_pictures(pictures, "")
    assert _total(fitting) <= apps.ANSWER_BYTES
    assert {(p.width, p.height) for p in fitting} == {(1024, 576)}


@pytest.mark.parametrize("side", [1024, 2048])
def test_the_most_pictures_fit_even_when_all_are_noise(side):
    pictures = [_picture(500, n, size=(side, side)) for n in range(4)] * 6
    fitting = apps.fit_pictures(pictures, "x" * 60_000)
    assert len(fitting) == 24 and _total(fitting) <= apps.ANSWER_BYTES - 60_000
    assert all(p.width < side for p in fitting)


def test_pictures_compressed_for_a_similar_text_are_not_compressed_again(monkeypatch):
    """A call does it while it waits for the text."""
    from PIL import Image

    pictures = [_picture(kilobytes, n) for n, kilobytes in enumerate([110, 120, 130, 20, 200, 60, 110, 120])]
    texts = "x" * 3000, "x" * 90_000
    expected = [apps.fit_pictures(pictures, text) for text in texts]
    made: apps.Made = {}
    apps.fit_pictures(pictures, " " * 4000, made=made)
    assert apps.fit_pictures(pictures, texts[1], made=made) == expected[1], "a longer text leaves less room"
    monkeypatch.setattr(Image, "open", lambda *_args, **_kwargs: pytest.fail("compressed again"))
    assert apps.fit_pictures(pictures, texts[0], made=made) == expected[0]
    assert expected[0] != expected[1] and expected[0] != pictures


def test_the_limit_is_below_what_claude_desktop_refuses():
    """With 24 labels and the message around it, 40 KB stay free."""
    assert apps.ANSWER_BYTES + 24 * 200 + 40_000 < 1_048_576


@pytest.mark.parametrize(
    "sizes,room,share",
    [([10, 100, 100], 110, 50), ([10, 20, 300], 330, 300), ([90, 90, 90], 90, 30), ([10, 20, 30], 1000, 30), ([], 5, 0)],
)
def test_small_pictures_leave_their_room_to_the_large_ones(sizes, room, share):
    assert apps._share(sizes, room) == share


@pytest.mark.parametrize("large", [False, True])
def test_the_report_says_when_pictures_are_smaller(large):
    from reel_lens.server import _fitting

    pictures = [_picture(500 if large else 30, n, size=(1024, 1024)) for n in range(5 if large else 12)]
    _, text = _fitting(pictures, "text", "claude-ai")
    assert ("smaller than usual" in text and "frames_at" in text) is large


@pytest.mark.parametrize("app,sharp", [("claude-code", True), ("Claude Code", True), ("claude-ai", False), ("", False)])
def test_an_app_that_takes_more_gets_sharp_pictures(app, sharp):
    """A page full of small text has 250 KB, and twelve of them would be too small to read in one megabyte."""
    pictures = [_picture(250, n) for n in range(5)]
    assert (apps.fit_pictures(pictures, "", apps.answer_bytes(app)) is pictures) is sharp


def test_the_server_knows_which_app_is_asking(tmp_path, cache_env, monkeypatch):
    from conftest import make_video
    from mcp import Client
    from mcp.types import Implementation

    from reel_lens import server

    path, asked = make_video(tmp_path / "a.mp4", seconds=2, with_audio=False), []
    monkeypatch.setattr(server, "answer_bytes", lambda app: asked.append(app) or apps.ANSWER_BYTES)

    async def ask():
        async with Client(server.server, client_info=Implementation(name="claude-code", version="2")) as client:
            for tool, more in (("watch_file", {"transcribe": False}), ("frames_at", {"seconds": [1]})):
                assert not (await client.call_tool(tool, {"path": str(path), **more})).is_error
            for tool in (await client.list_tools()).tools:
                assert "ctx" not in tool.input_schema["properties"]

    asyncio.run(ask())
    assert asked == ["claude-code", "claude-code"]
    assert server.watch_file(str(path), transcribe=False) and asked[-1] == ""


def _talk(letter: str, lines: int = 900) -> Transcript:
    return Transcript("en", None, "small", [Segment(4.0 * n, 4.0 * n + 3, letter * 60) for n in range(lines)])


@pytest.mark.parametrize("letter", ["a", "ж", "語"])
def test_words_and_pictures_together_stay_within_claude_codes_tokens(letter):
    pictures = [Frame(float(n), b"", 1024, 576) for n in range(12)]
    talk = _talk(letter)
    text = render(source="x", media=MediaInfo(3600, True, True), frames=pictures, transcript=talk)
    assert apps.text_tokens(text) + apps.picture_tokens(pictures) <= apps.ANSWER_TOKENS
    assert "cut to leave room for the pictures" in text and "transcript_from=" in text
    assert apps.text_tokens(text) > apps.ANSWER_TOKENS / 2.5, "most of the room is used"


def test_words_alone_use_the_whole_answer():
    text = render(source="x", media=MediaInfo(3600, True, True), frames=[], transcript=_talk("語", 700), no_frames_wanted=True)
    assert "cut" not in text and text.count("語") == 700 * 60


def test_many_large_pictures_leave_some_words():
    pictures = [Frame(float(n), b"", 1024, 1024) for n in range(24)]
    text = render(source="x", media=MediaInfo(3600, True, True), frames=pictures, transcript=_talk("a"))
    assert 60 * 50 < text.count("a") < 60 * 200


def test_one_endless_line_does_not_stop_the_reading():
    """Cut before its first line, an answer would name the same moment again and again."""
    words = Transcript("ja", None, "small", [Segment(0, 9, "語" * 20_000), Segment(9, 12, "語")])
    pictures = [Frame(float(n), b"", 1024, 1024) for n in range(24)]
    text = render(source="x", media=MediaInfo(12, True, True), frames=pictures, transcript=words)
    assert "transcript_from=9" in text


def test_long_answers_without_pictures_stay_in_claude_codes_conversation():
    """Claude Code puts a result over 50,000 characters into a file unless the tool names a higher limit."""
    from mcp import Client

    from reel_lens.server import server

    async def tools():
        async with Client(server) as client:
            return (await client.list_tools()).tools

    limits = {tool.name: (tool.meta or {}).get("anthropic/maxResultSizeChars") for tool in asyncio.run(tools())}
    assert limits == {"watch_video": 100_000, "watch_file": 100_000, "frames_at": None}
    assert TRANSCRIPT_LIMIT + 10_000 < limits["watch_file"] <= 500_000


@pytest.mark.parametrize("app,set_by_user,seconds", [
    ("claude-code", None, 110), ("claude-ai", None, 120), ("codex-mcp-client", None, 25), ("", None, 25),
    ("claude-code", 40, 40), ("codex-mcp-client", 600, 600),
])
def test_only_a_call_for_more_text_waits_longer(tmp_path, monkeypatch, app, set_by_user, seconds):
    """Three hours of talk were a hundred calls of 25 s. An app that is not known to wait gets no longer call."""
    from types import SimpleNamespace

    from conftest import make_video

    from reel_lens import server

    monkeypatch.setenv("REEL_LENS_CACHE", str(tmp_path / "cache"))
    monkeypatch.delenv("REEL_LENS_REPLY_SECONDS", raising=False)
    if set_by_user:
        monkeypatch.setenv("REEL_LENS_REPLY_SECONDS", str(set_by_user))
    waits = []
    monkeypatch.setattr(server.time, "monotonic", lambda: 1000.0)
    monkeypatch.setattr(server, "_analyse", lambda *_args, until, **_kwargs: waits.append(until - 1000) or [])
    ctx = SimpleNamespace(session=SimpleNamespace(client_params=SimpleNamespace(client_info=SimpleNamespace(name=app))))
    path = str(make_video(tmp_path / "a.mp4", seconds=0.5))
    server.watch_file(path, ctx=ctx)
    server.watch_file(path, transcript_from=3, ctx=ctx)
    assert waits == [set_by_user or 25, seconds]


def test_the_wait_for_a_long_video_is_named():
    from reel_lens.background import Unfinished

    def note(part, duration):
        return render(source="x", media=MediaInfo(duration, True, True), frames=[], unfinished=part)

    before = note(Unfinished(), 3 * 3600)
    assert "it takes about 15 to 45 min without a graphics card: tell the user" in before
    assert "graphics card" not in note(Unfinished(), 600)

    text = Transcript("en", 0.9, "small", [Segment(0, 1200, "words")])
    running = note(Unfinished(text, reached=1200, listening_s=240), 3 * 3600)
    assert "(about 35 min more); tell the user how long it takes." in running
    several = note(Unfinished(text, reached=1200, ahead=1200, listening_s=240), 3 * 3600)
    assert "(about 17 min more)" in several, "what other runs have heard of later parts counts"
    nearly = note(Unfinished(text, reached=1200, ahead=305, listening_s=240), 1500)
    assert "(about 30 s more)" in nearly, "the sound is a little longer than the video says"
    beyond = note(Unfinished(text, reached=1200, ahead=1200, listening_s=240), 1500)
    assert "(about 30 s more)" in beyond, "or much longer"
    short = note(Unfinished(text, reached=1200, listening_s=240), 1500)
    assert "(about 90 s more)." in short and "tell the user" not in short


def test_videos_of_up_to_four_hours_are_taken(monkeypatch):
    from reel_lens.config import Settings

    monkeypatch.delenv("REEL_LENS_MAX_MINUTES", raising=False)
    assert Settings.from_env().max_duration_s == 4 * 3600 == Settings.max_duration_s
