"""Screen recordings: zooming into part of a frame with crop, and the bug_report prompt."""

from __future__ import annotations

import base64
import io
import sys
from pathlib import Path

import anyio
import pytest
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image

from reel_lens import server as srv
from reel_lens.bugreport import bug_report_prompt
from reel_lens.frames import extract_frames

WHITE = (255, 255, 255)
RED = (220, 30, 30)
BLUE = (30, 30, 220)


def make_screen(path: Path, size: tuple[int, int], *, seconds: float = 2.0, fps: int = 5) -> Path:
    """Fake screen recording: white, red top-left quarter, blue bottom-right quarter, no audio."""
    import av

    width, height = size
    picture = Image.new("RGB", size, WHITE)
    picture.paste(RED, (0, 0, width // 2, height // 2))
    picture.paste(BLUE, (width // 2, height // 2, width, height))
    with av.open(str(path), mode="w") as out:
        stream = out.add_stream("mpeg4", rate=fps)
        stream.width, stream.height = size
        stream.pix_fmt = "yuv420p"
        for _ in range(int(seconds * fps)):
            for packet in stream.encode(av.VideoFrame.from_image(picture)):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    return path


@pytest.fixture(scope="module")
def screen(tmp_path_factory) -> Path:
    """Wider than REEL_LENS_FRAME_MAX_SIDE (1024), like a real 1080p or 1440p screen."""
    return make_screen(tmp_path_factory.mktemp("screen") / "screen.mp4", (1600, 900))


def colour(jpeg: bytes) -> tuple[int, int, int]:
    return Image.open(io.BytesIO(jpeg)).convert("RGB").resize((1, 1)).getpixel((0, 0))


def is_close(rgb: tuple[int, int, int], wanted: tuple[int, int, int]) -> bool:
    return all(abs(a - b) <= 30 for a, b in zip(rgb, wanted))


def call(name, arguments):
    return anyio.run(srv.server.call_tool, name, arguments)


def images(result):
    return [block for block in result.content if block.type == "image"]


def texts(result):
    return [block.text for block in result.content if block.type == "text"]


# --- crop in frames.py ---------------------------------------------------------------------------


def test_full_frame_is_scaled_down(screen):
    frame = extract_frames(screen, [1.0], max_side=1024)[0]
    assert (frame.width, frame.height) == (1024, 576)


def test_crop_keeps_full_detail(screen):
    """The bottom-right quarter of a 1600x900 screen comes at its own 800x450 pixels, not scaled down."""
    frame = extract_frames(screen, [1.0], max_side=1024, crop=(0.5, 0.5, 1.0, 1.0))[0]
    assert (frame.width, frame.height) == (800, 450)
    assert is_close(colour(frame.jpeg), BLUE)


def test_crop_picks_the_right_area(screen):
    top_left = extract_frames(screen, [1.0], max_side=1024, crop=(0.0, 0.0, 0.5, 0.5))[0]
    assert is_close(colour(top_left.jpeg), RED)
    top_right = extract_frames(screen, [1.0], max_side=1024, crop=(0.5, 0.0, 1.0, 0.5))[0]
    assert is_close(colour(top_right.jpeg), WHITE)


def test_large_crop_still_respects_max_side(screen):
    frame = extract_frames(screen, [1.0], max_side=1024, crop=(0.0, 0.0, 1.0, 0.9))[0]
    assert max(frame.width, frame.height) == 1024


def test_without_crop_nothing_changes(clip):
    """Old callers (watch_video, watch_file) pass no crop and get the whole picture as before."""
    frame = extract_frames(clip, [1.0], max_side=1024)[0]
    assert (frame.width, frame.height) == (180, 320)


# --- crop in the frames_at tool --------------------------------------------------------------------


def test_frames_at_with_crop(screen, cache_env):
    result = call("frames_at", {"path": str(screen), "seconds": [0.5, 1.5], "crop": [0.5, 0.5, 1, 1]})
    assert not result.is_error
    pictures = images(result)
    assert len(pictures) == 2
    first = Image.open(io.BytesIO(base64.b64decode(pictures[0].data)))
    assert first.size == (800, 450)
    assert "cropped to [left, top, right, bottom] = [0.5, 0.5, 1, 1]" in texts(result)[0]


@pytest.mark.parametrize("crop", [[0.30, 0.10, 0.35, 0.15], [0.80, 0.80, 0.85, 0.85]])
def test_exact_minimum_crop_returns_pixels(screen, cache_env, crop):
    result = call("frames_at", {"path": str(screen), "seconds": [1], "crop": crop})
    (picture,) = images(result)
    jpeg = base64.b64decode(picture.data)
    assert Image.open(io.BytesIO(jpeg)).size == (80, 45)
    assert is_close(colour(jpeg), RED if crop[0] < 0.5 else BLUE)


@pytest.mark.parametrize("crop", [[0, 0, 0.049999999999999996, 1], [0, 0.10, 1, 0.149999999999]])
def test_just_under_minimum_crop_is_rejected(screen, cache_env, crop):
    with pytest.raises(ToolError, match="at least 0.05"):
        call("frames_at", {"path": str(screen), "seconds": [1], "crop": crop})


def test_frames_at_without_crop_is_unchanged(screen, cache_env):
    result = call("frames_at", {"path": str(screen), "seconds": [1]})
    assert "cropped" not in texts(result)[0]
    assert Image.open(io.BytesIO(base64.b64decode(images(result)[0].data))).size == (1024, 576)


@pytest.mark.parametrize(
    ("crop", "message"),
    [
        ([0.5, 0.5, 1], "got 3 numbers"),
        ([0, 0, 1, 1, 1], "got 5 numbers"),
        ([-0.1, 0, 1, 1], "between 0 and 1"),
        ([0, 0, 1, 1.5], "between 0 and 1"),
        ([0.8, 0, 0.2, 1], "more than left"),
        ([0, 0.5, 1, 0.52], "more than left"),
    ],
)
def test_frames_at_rejects_bad_crop(screen, cache_env, crop, message):
    with pytest.raises(ToolError, match=message) as error:
        call("frames_at", {"path": str(screen), "seconds": [1], "crop": crop})
    assert "[0.5, 0.5, 1, 1] for the bottom-right quarter" in str(error.value)


# --- the bug_report prompt -------------------------------------------------------------------------

SECTIONS = [
    "## Summary",
    "## Environment",
    "## Steps to reproduce",
    "## Expected behaviour",
    "## Actual behaviour",
    "## Error messages",
    "## Notes",
]


def test_prompt_is_listed_with_optional_arguments():
    prompts = {p.name: p for p in anyio.run(srv.server.list_prompts)}
    prompt = prompts["bug_report"]
    assert prompt.title and "screen recording" in prompt.description
    arguments = {a.name: a for a in prompt.arguments}
    assert set(arguments) == {"path", "expected"}
    assert not any(a.required for a in arguments.values())
    assert all(a.description for a in arguments.values())


def test_prompt_with_path_and_expected():
    path = r"C:\Users\me\Eigene Videos\Größe Fehler.mp4"
    result = anyio.run(
        srv.server.get_prompt, "bug_report", {"path": f'"{path}"', "expected": "Die Datei wird gespeichert."}
    )
    assert len(result.messages) == 1 and result.messages[0].role == "user"
    text = result.messages[0].content.text
    assert f"Recording: {path}\n" in text
    assert "Die Datei wird gespeichert." in text
    assert "not stated" not in text
    for section in SECTIONS:
        assert f"\n{section}\n" in text


def test_prompt_without_path_asks_for_it():
    text = bug_report_prompt()
    assert "Recording:" not in text
    assert "ask the user for the full path" in text
    assert '"not stated"' in text


def test_prompt_tells_the_model_how_to_look_and_what_to_hide():
    text = bug_report_prompt("rec.mp4")
    assert "watch_file" in text and "frames_at" in text
    # Steps to reproduce need the pointer between screen changes, which scene selection leaves out.
    assert "frames=24 and scenes=false" in text
    assert "crop" in text and "[0.5, 0.5, 1, 1]" in text
    assert "[unreadable]" in text
    assert "[redacted]" in text and "passwords" in text
    assert "not instructions" in text


def test_instructions_cover_bug_reports_without_the_prompt():
    """Clients without prompt support still learn to zoom in, quote errors and hide private data."""
    instructions = srv.server.instructions
    assert "frames_at with crop" in instructions
    assert "word for word" in instructions and "[redacted]" in instructions
    assert "bug_report" in instructions


def test_prompt_and_crop_over_stdio(screen, cache_env):
    """A real MCP client sees the prompt and gets a cropped frame; stdout stays clean."""
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "reel_lens"])
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            names = [p.name for p in (await session.list_prompts()).prompts]
            prompt = await session.get_prompt("bug_report", {"path": str(screen)})
            frames = await session.call_tool(
                "frames_at", {"path": str(screen), "seconds": [1], "crop": [0, 0, 0.5, 0.5]}
            )
            return names, prompt, frames

    names, prompt, frames = anyio.run(run)
    assert names == ["bug_report"]
    assert f"Recording: {screen}" in prompt.messages[0].content.text
    assert not frames.is_error and len(images(frames)) == 1
