"""What a call may bring: moments as the answers name them, one moment without a list, and arguments that aren't there.

The SDK dropped an argument a tool doesn't have without a word, and answered one it could not read with a text about
pydantic. The AI then took the whole video for the part it had asked for, or gave up."""

import anyio
import pytest
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, ImageContent, TextContent
from pydantic import ValidationError
from test_server import call, images, schemas, texts

from reel_lens import server as srv
from reel_lens.arguments import Server


@pytest.fixture(autouse=True)
def _cache(cache_env):
    """A cache of its own for every test."""


def shown(result) -> list[float]:
    """The moments of the frames, from labels such as "Frame at 0:01 (1.50 s)"."""
    return [float(text.partition("(")[2].removesuffix(" s)")) for text in texts(result)[1:]]


@pytest.mark.parametrize(
    "seconds, moments",
    [
        ([1.5, 3], [1.5, 3]),
        (["0:01.5", "0:03"], [1.5, 3]),
        (["1.5", "3s", 0], [0, 1.5, 3]),
        ("0:01, 0:03", [1, 3]),
        ("[0:01; 0:03]", [1, 3]),
        ('["0:01", 3]', [1, 3]),  # a list sent as a text, which the SDK reads
        (3, [3]), (1.5, [1.5]), ("0:03", [3]), ("1.5", [1.5]), ("1e0", [1]),
    ],
)
def test_moments_as_the_answers_name_them(clip, seconds, moments):
    assert shown(call("frames_at", {"path": str(clip), "seconds": seconds})) == moments


def test_the_rest_of_a_transcript_from_a_time_on_the_clock(clip, monkeypatch):
    asked = []
    monkeypatch.setattr(srv, "_analyse", lambda *args, **options: asked.append(options["transcript_from"]) or ["text"])
    for given in ("1:02.5", 62.5, "62.5", None):
        call("watch_file", {"path": str(clip), "transcript_from": given})
    assert asked == [62.5, 62.5, 62.5, None]


@pytest.mark.parametrize(
    "seconds, said",
    [
        (["abc"], 'seconds, item 1: give seconds, e.g. 63.5, or a time such as 1:03.5; got "abc".'),
        ([1, "0:75"], 'seconds, item 2: give seconds, e.g. 63.5, or a time such as 1:03.5; got "0:75".'),
        ("0:01-0:03", 'seconds, item 1: give seconds, e.g. 63.5, or a time such as 1:03.5; got "0:01-0:03".'),
        ([None], "seconds, item 1: Input should be a valid number; got null."),
        ({"from": 1}, 'seconds: Input should be a valid list; got {"from": 1}.'),
        ("", "seconds must contain at least one moment"), ([], "seconds must contain at least one moment"),
        (["nan"], "Every moment must be a finite number of seconds"),
    ],
)
def test_what_is_no_moment_is_named(clip, seconds, said):
    with pytest.raises(ToolError) as refused:
        call("frames_at", {"path": str(clip), "seconds": seconds})
    assert said in str(refused.value)
    assert "pydantic" not in str(refused.value) and "input_type" not in str(refused.value)


def test_the_schema_asks_for_numbers_as_before():
    """Some apps check a call against it. It also costs tokens in every chat."""
    assert schemas()["frames_at"]["seconds"]["items"] == {"type": "number"}
    assert schemas()["watch_file"]["transcript_from"]["anyOf"] == [{"type": "number", "minimum": 0}, {"type": "null"}]


# --- arguments that aren't there ---


def test_an_argument_the_tool_does_not_have_is_named(clip):
    arguments = {"path": str(clip), "transcribe": False, "frames": 1}
    one = call("watch_file", {**arguments, "start": 60})
    assert texts(one)[0].startswith(
        'Note: watch_file has no argument "start" and ignored it. '
        "It takes path, frames, language, transcribe, scenes, transcript_from.\nSource: "
    )
    assert len(images(one)) == 1
    two = texts(call("watch_file", {**arguments, "start": 60, "end": 70}))[0]
    assert 'has no arguments "start", "end" and ignored them.' in two
    assert "Note:" not in texts(call("watch_file", arguments))[0]


def test_the_names_are_limited_and_plain(clip):
    names = {f'x{number}\n"\x1b\ud83d' + "y" * 500: 1 for number in range(9)}
    note = texts(call("watch_file", {"path": str(clip), "transcribe": False, "frames": 1, **names}))[0].partition("\nSource: ")[0]
    assert note.replace("…", "").isascii() and note.isprintable() and "and 4 more and ignored them" in note and len(note) < 600


def test_a_call_that_can_not_be_read_names_every_reason(clip):
    with pytest.raises(ToolError) as refused:
        call("watch_file", {"file": str(clip), "frames": "ten", "transcribe": "x" * 500})
    said = str(refused.value)
    assert said.startswith("watch_file could not be called: path is missing. frames: Input should be a valid integer")
    assert 'got "ten".' in said and 'watch_file has no argument "file".' in said and "It takes path, frames" in said
    assert len(said) < 700 and "pydantic" not in said
    assert isinstance(refused.value.__cause__, ValidationError), "so the SDK logs the names only, never the values"


def test_other_errors_stay_as_they_are(clip):
    with pytest.raises(ToolError, match="File not found"):
        call("watch_file", {"path": str(clip) + "x.mp4", "start": 1})
    with pytest.raises(ToolError, match="Unknown tool: nope"):
        call("nope", {"start": 1})


def test_an_app_gets_the_same_over_the_protocol(clip):
    from mcp import Client

    async def ask():
        async with Client(srv.server) as app:
            given = {"path": str(clip), "transcribe": False, "frames": 1, "end": 9}
            return await app.call_tool("watch_file", given), await app.call_tool("frames_at", {"path": str(clip), "seconds": "x"})

    watched, looked = anyio.run(ask)
    assert not watched.is_error and watched.content[0].text.startswith('Note: watch_file has no argument "end"')
    assert looked.is_error and looked.content[0].text.startswith("frames_at could not be called: seconds, item 1: give seconds")


def test_an_answer_without_text_gets_the_note_too():
    server = Server("test")

    @server.tool()
    def picture() -> CallToolResult:
        return CallToolResult(content=[ImageContent(type="image", data="", mime_type="image/png")])

    @server.tool()
    def nothing() -> CallToolResult:
        return CallToolResult(content=[])

    for name, blocks in (("picture", 2), ("nothing", 1)):
        content = anyio.run(server.call_tool, name, {"x": 1}).content
        assert len(content) == blocks and isinstance(content[0], TextContent)
        assert content[0].text == f'Note: {name} has no argument "x" and ignored it. It takes no arguments.'
