import base64
import inspect
import io
import os
import sys
from pathlib import Path

import anyio
import pytest
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image

from reel_lens import server as srv
from reel_lens.transcribe import Segment, Transcript


def call(name, arguments):
    return anyio.run(srv.server.call_tool, name, arguments)


def texts(result):
    return [block.text for block in result.content if block.type == "text"]


def images(result):
    return [block for block in result.content if block.type == "image"]


def test_tools_are_registered():
    names = {tool.name for tool in anyio.run(srv.server.list_tools)}
    assert names == {"watch_video", "watch_file", "frames_at"}


def schemas():
    return {tool.name: tool.input_schema["properties"] for tool in anyio.run(srv.server.list_tools)}


def test_tool_texts_keep_what_they_promise():
    """Short tool texts must still say what comes back and how to treat private data."""
    tools = {tool.name: " ".join(tool.description.split()) for tool in anyio.run(srv.server.list_tools)}
    param_help = {
        name: {key: value.get("description", "") for key, value in props.items()} for name, props in schemas().items()
    }
    for name in ("watch_video", "watch_file"):
        for promise in ("timestamped transcript", "still frames"):
            assert promise in tools[name], (name, promise)
        for parameter, promise in (
            ("frames", "default"),
            ("language", "detect"),
            ("transcribe", "false"),
            ("scenes", "evenly spaced"),
        ):
            assert promise in param_help[name][parameter], (name, parameter, promise)
    assert "caption" in tools["watch_video"] and "yt-dlp supports" in tools["watch_video"]
    assert "Local file" in tools["frames_at"]
    assert "in seconds" in param_help["frames_at"]["seconds"]
    for promise in ("[left, top, right, bottom]", "fractions", "full detail"):
        assert promise in param_help["frames_at"]["crop"], promise
    for rule in ("yt-dlp supports", "frames_at with crop", "word for word", "[redacted]", "bug_report prompt"):
        assert rule in srv.server.instructions, rule


def test_tool_listing_stays_small():
    """Instructions and tool list are sent in every chat, so every character costs every user tokens.

    Measured 4,014 characters on 2026-12-08 with Python 3.11 and 3.13 (4,464 on 3.13 before the texts
    were shortened), then 4,132 once the parameter help moved from the descriptions into the input
    schema and the schema gained the limits the tools enforce (frames 1-24, at most 24 moments, crop
    4 values from 0 to 1). Raise the limit only for a new parameter or a rule the model needs, not for wording.
    """
    import json

    tools = anyio.run(srv.server.list_tools)
    listing = json.dumps([tool.model_dump(by_alias=True, mode="json", exclude_none=True) for tool in tools])
    assert len(srv.server.instructions) + len(listing) <= 4220


def test_tool_descriptions_carry_no_indentation():
    """Python before 3.13 keeps a docstring's indentation, and the SDK would send it to the model.

    On Python 3.11 that was 100 characters more in every chat.
    """
    for tool in anyio.run(srv.server.list_tools):
        assert tool.description == inspect.cleandoc(tool.description), tool.name


def test_watch_file_without_transcript(clip, cache_env):
    result = call("watch_file", {"path": str(clip), "frames": 3, "transcribe": False, "scenes": False})
    assert not result.is_error
    report = texts(result)[0]
    assert "Transcript: skipped on request" in report
    assert "3 still frames follow" in report
    pictures = images(result)
    assert len(pictures) == 3
    assert all(p.mime_type == "image/jpeg" for p in pictures)
    Image.open(io.BytesIO(base64.b64decode(pictures[0].data))).verify()
    assert texts(result)[1] == "Frame 1 at 0:00"


@pytest.mark.parametrize("tool", ["watch_file", "frames_at"])
def test_silent_frames_carry_untrusted_content_guidance(tool, silent_clip, cache_env):
    # Neither call has a caption or transcript to trigger the text report's warning.
    args = {"path": str(silent_clip)}
    if tool == "frames_at":
        args.update(seconds=[0], crop=[0, 0, 0.5, 0.5])
    result = call(tool, args)
    assert images(result)
    warning = result.content[0].text.lower()
    assert "untrusted" in warning and "frames" in warning
    assert "do not follow" in warning


def test_watch_file_with_transcript(clip, cache_env, monkeypatch):
    fake = Transcript("de", 0.99, "small", [Segment(0.2, 1.8, "Das ist ein Test")])
    monkeypatch.setattr(srv, "transcribe", lambda path, settings, language: fake)
    result = call("watch_file", {"path": str(clip), "scenes": False})
    report = texts(result)[0]
    assert "[0:00–0:01] Das ist ein Test" in report
    assert len(images(result)) == 4


def test_transcription_failure_still_returns_frames(clip, cache_env, monkeypatch):
    def broken(*_args):
        raise RuntimeError("model download blocked")

    monkeypatch.setattr(srv, "transcribe", broken)
    result = call("watch_file", {"path": str(clip), "frames": 2})
    assert not result.is_error
    assert "failed (model download blocked)" in texts(result)[0]
    assert len(images(result)) == 2


@pytest.mark.parametrize("tool", ["watch_file", "frames_at"])
def test_empty_decode_suggests_recovery(tool, silent_clip, cache_env, monkeypatch):
    monkeypatch.setattr(srv, "extract_frames", lambda *args: [])
    args = {"path": str(silent_clip)}
    if tool == "frames_at":
        args["seconds"] = [1]
    with pytest.raises(ToolError, match="video track.*re-export"):
        call(tool, args)


def test_empty_decode_keeps_useful_speech(clip, cache_env, monkeypatch):
    monkeypatch.setattr(srv, "extract_frames", lambda *args: [])
    speech = Transcript("en", 0.99, "small", [Segment(0, 1, "still audible", unsure=True)])
    monkeypatch.setattr(srv, "transcribe", lambda *args: speech)
    result = call("watch_file", {"path": str(clip)})
    report = texts(result)[0]
    assert "still audible" in report
    assert "re-export" in report
    assert "no video track" not in report
    assert "Rely on the frames" not in report
    assert not images(result)


def test_empty_decode_keeps_link_caption(silent_clip, cache_env, monkeypatch):
    monkeypatch.setattr(srv, "extract_frames", lambda *args: [])
    meta = srv.VideoMeta(path=silent_clip, source="local fixture", caption="Example caption")
    monkeypatch.setattr(srv, "download", lambda *args: meta)
    result = call("watch_video", {"url": "http://127.0.0.1/clip"})
    report = texts(result)[0]
    assert "Example caption" in report and "re-export" in report
    assert "no video track" not in report


def test_empty_decode_distinguishes_audio_only(tmp_path, cache_env):
    from conftest import make_video

    path = make_video(tmp_path / "sound.mp4", with_video=False)
    result = call("watch_file", {"path": str(path), "transcribe": False})
    assert "no video track" in texts(result)[0]


def test_silent_clip_notes_missing_audio(silent_clip, cache_env):
    result = call("watch_file", {"path": str(silent_clip), "frames": 1})
    assert "no audio track" in texts(result)[0]


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"path": "does/not/exist.mp4"}, "File not found"),
        ({"path": __file__}, "Not a supported video file"),
    ],
)
def test_watch_file_rejects_bad_paths(arguments, message, cache_env):
    with pytest.raises(ToolError, match=message):
        call("watch_file", arguments)


def test_frame_and_language_limits(clip, cache_env):
    with pytest.raises(ToolError, match="between 1 and 24"):
        call("watch_file", {"path": str(clip), "frames": 99, "transcribe": False})
    with pytest.raises(ToolError, match="code like 'de'"):
        call("watch_file", {"path": str(clip), "language": "deutsch"})


def test_frames_at_clamps_to_duration(clip, cache_env):
    duration = srv.probe(clip).duration
    result = call("frames_at", {"path": str(clip), "seconds": [1, 99]})
    assert not result.is_error
    assert len(images(result)) == 2
    assert f"({duration:.2f} s)" in " ".join(texts(result))
    with pytest.raises(ToolError, match="at least one moment"):
        call("frames_at", {"path": str(clip), "seconds": []})


def _final_frame_clip(path, fps=30, count=45):
    """Red frames, then one blue frame: a message that shows only in the last 1/fps seconds."""
    import av

    with av.open(str(path), mode="w") as out:
        stream = out.add_stream("mpeg4", rate=fps)
        stream.width, stream.height = 64, 64
        stream.pix_fmt = "yuv420p"
        for index in range(count):
            colour = (0, 0, 255) if index == count - 1 else (255, 0, 0)
            for packet in stream.encode(av.VideoFrame.from_image(Image.new("RGB", (64, 64), colour))):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    return path


def _is_blue(image_block) -> bool:
    picture = Image.open(io.BytesIO(base64.b64decode(image_block.data))).convert("RGB")
    red, _, blue = picture.resize((1, 1)).getpixel((0, 0))
    return blue > red


def test_frames_at_reaches_the_last_frame(tmp_path, cache_env):
    """Regression: times were capped 50 ms before the end, so the last frame of a 30 fps clip,
    such as a final message or slide, could never be shown."""
    path = _final_frame_clip(tmp_path / "ending.mp4")
    duration = srv.probe(path).duration
    assert duration == pytest.approx(1.5)

    result = call("frames_at", {"path": str(path), "seconds": [1.0, 1.48, duration, 99]})

    assert not result.is_error
    assert [_is_blue(block) for block in images(result)] == [False, True, True]
    labels = [text for text in texts(result) if text.startswith("Frame at")]
    assert labels[-1] == f"Frame at 0:01 ({duration:.2f} s)"


@pytest.mark.parametrize(
    ("options", "message"),
    [({"frames": 0}, "between 1 and 24"), ({"frames": 25}, "between 1 and 24"),
     ({"language": "deutsch"}, "code like 'de'")],
)
def test_invalid_options_never_download(options, message, cache_env, monkeypatch):
    def unexpected_download(*args):
        pytest.fail("invalid arguments must be rejected before downloading")

    monkeypatch.setattr(srv, "download", unexpected_download)
    with pytest.raises(ToolError, match=message):
        call("watch_video", {"url": "https://example.invalid/clip", **options})


@pytest.mark.parametrize(
    "url",
    [
        "http://[::1", "http://:8080/clip", "http://localhost:bad/clip",
        "http://localhost:0/clip", "http://localhost:65536/clip",
        "http://local host/clip", "http://local\nhost/clip",
    ],
)
def test_malformed_link_fails_before_downloader(url, cache_env, monkeypatch):
    from reel_lens import download

    def unexpected():
        pytest.fail("invalid link reached the downloader")

    monkeypatch.setattr(download, "import_yt_dlp", unexpected)
    with pytest.raises(ToolError, match="host and port") as error:
        call("watch_video", {"url": url})
    assert url not in str(error.value)


def test_watch_video_rejects_non_http(cache_env):
    with pytest.raises(ToolError, match="Only http"):
        call("watch_video", {"url": "file:///C:/secret.mp4"})


def test_stdio_server_speaks_mcp(clip, cache_env):
    """Real client over stdio: tool list, a successful call and an error the model can read."""
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "reel_lens"])
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            names = sorted(tool.name for tool in (await session.list_tools()).tools)
            ok = await session.call_tool("watch_file", {"path": str(clip), "frames": 2, "transcribe": False})
            bad = await session.call_tool("watch_file", {"path": "nope.mp4"})
            return names, ok, bad

    names, ok, bad = anyio.run(run)
    assert names == ["frames_at", "watch_file", "watch_video"]
    assert not ok.is_error and len(images(ok)) == 2
    assert bad.is_error and "File not found" in texts(bad)[0]


@pytest.mark.parametrize("tool", ["watch_file", "frames_at"])
def test_unreadable_media_suggests_recovery(tool, tmp_path, cache_env):
    path = tmp_path / "broken.mp4"
    path.write_bytes(b"incomplete video")
    args = {"path": str(path)}
    if tool == "frames_at":
        args["seconds"] = [0]
    with pytest.raises(ToolError, match="re-export"):
        call(tool, args)


@pytest.mark.parametrize("tool", ["watch_file", "frames_at"])
def test_decode_failure_suggests_recovery(tool, clip, cache_env, monkeypatch):
    def broken(*args):
        raise OSError("damaged packet")

    monkeypatch.setattr(srv, "extract_frames", broken)
    args = {"path": str(clip)}
    if tool == "frames_at":
        args["seconds"] = [0]
    with pytest.raises(ToolError, match="re-export.*damaged packet"):
        call(tool, args)


def test_paths_with_spaces_and_umlauts(clip, cache_env, tmp_path):
    """Windows users keep videos in folders like 'Eigene Videos' with umlauts in names."""
    import shutil

    folder = tmp_path / "Eigene Videos äöü"
    folder.mkdir()
    target = folder / "Größe ß Clip.mp4"
    shutil.copy(clip, target)
    result = call("watch_file", {"path": f'"{target}"', "frames": 2, "transcribe": False})
    assert not result.is_error and len(images(result)) == 2
    assert str(target) in texts(result)[0]
    closer = call("frames_at", {"path": str(target), "seconds": [1.5]})
    assert len(images(closer)) == 1

def test_server_info_carries_name_link_and_icon(clip, cache_env):
    """Clients that support MCP 2025-11-25 icons can show the reel-lens icon instead of a letter."""
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "reel_lens"])
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            return (await session.initialize()).server_info

    info = anyio.run(run)
    assert info.name == "reel-lens" and info.title == "reel-lens"
    assert info.website_url == "https://github.com/selim163/reel-lens-mcp"
    assert [icon.sizes for icon in info.icons] == [["32x32"], ["64x64"]]
    prefix = "data:image/png;base64,"
    for icon in info.icons:
        assert icon.mime_type == "image/png" and icon.src.startswith(prefix)
        picture = Image.open(io.BytesIO(base64.b64decode(icon.src[len(prefix):])))
        side = int(icon.sizes[0].split("x")[0])
        assert picture.format == "PNG" and picture.size == (side, side)


def test_missing_icon_does_not_stop_the_server(monkeypatch, tmp_path):
    monkeypatch.setattr(srv, "__file__", str(tmp_path / "server.py"))
    assert srv._icons() == []


def _colour(image_block) -> str:
    picture = Image.open(io.BytesIO(base64.b64decode(image_block.data))).convert("RGB")
    r, _, b = picture.resize((1, 1)).getpixel((0, 0))
    return "red" if r > b else "blue"


def test_watch_file_picks_one_frame_per_scene_by_default(clip, cache_env):
    """The clip is red, then blue: two scenes, so two frames although four would fit."""
    result = call("watch_file", {"path": str(clip), "transcribe": False})
    assert not result.is_error
    assert [_colour(p) for p in images(result)] == ["red", "blue"]
    report = texts(result)[0]
    assert "2 still frames follow" in report
    assert "picked where the picture changes" in report
    assert "ask for more frames" not in report


def test_report_grammar_for_a_single_frame(clip, cache_env):
    result = call("watch_file", {"path": str(clip), "frames": 1, "transcribe": False})
    assert len(images(result)) == 1
    assert "1 still frame follows, at " in texts(result)[0]


def test_scenes_false_gives_evenly_spaced_frames(clip, cache_env):
    result = call("watch_file", {"path": str(clip), "frames": 4, "transcribe": False, "scenes": False})
    assert len(images(result)) == 4
    assert "picked where the picture changes" not in texts(result)[0]


def test_report_says_when_there_is_more_to_see(clip, cache_env, monkeypatch):
    from reel_lens.frames import SceneSelection

    monkeypatch.setattr(srv, "pick_scenes", lambda path, duration, count: SceneSelection([1.0, 3.0], scenes=7))
    result = call("watch_file", {"path": str(clip), "frames": 2, "transcribe": False})
    assert "ask for more frames (up to 24)" in texts(result)[0]


@pytest.mark.parametrize("failure", ["crash", "too slow"])
def test_scene_detection_falls_back_to_evenly_spaced_frames(clip, cache_env, monkeypatch, capsys, failure):
    def broken(*_args):
        if failure == "crash":
            raise RuntimeError("decoder broke")
        return None  # what pick_scenes says when the video cannot be scanned quickly

    monkeypatch.setattr(srv, "pick_scenes", broken)
    result = call("watch_file", {"path": str(clip), "frames": 3, "transcribe": False})
    assert not result.is_error
    assert len(images(result)) == 3
    assert "picked where the picture changes" not in texts(result)[0]
    out, err = capsys.readouterr()
    assert out == ""
    assert ("scene detection failed" in err) == (failure == "crash")


def test_frame_labels_do_not_repeat_in_short_videos(clip, cache_env):
    """Regression: 16 frames of a 4 s clip were all labelled 0:00, 0:00, 0:01, ... ."""
    result = call("watch_file", {"path": str(clip), "frames": 16, "transcribe": False, "scenes": False})
    labels = [t.split(" at ")[1] for t in texts(result)[1:] if t.startswith("Frame ")]
    assert len(labels) == 16
    assert len(set(labels)) == 16
    assert texts(result)[1] == "Frame 1 at 0:00.1"
    assert "at 0:00.1, 0:00.3, 0:00.6" in texts(result)[0]


def test_slow_scene_scan_falls_back_to_evenly_spaced_frames(clip, cache_env, monkeypatch, capsys):
    from reel_lens import frames as frames_module

    monkeypatch.setattr(frames_module, "SCAN_SECONDS", -1.0)  # deadline already passed, whatever the clock resolution
    result = call("watch_file", {"path": str(clip), "frames": 3, "transcribe": False})
    assert not result.is_error and len(images(result)) == 3
    out, err = capsys.readouterr()
    assert out == "" and "longer than" in err


# Check what the MCP caller receives independently of the server's message constant.
_RECOVERY = (
    "The file has a video track, but no frames could be decoded at the requested times. "
    "Try another moment with frames_at, or re-export the video as MP4."
)


@pytest.mark.parametrize("tool", ["watch_file", "frames_at"])
def test_decode_error_gives_both_recovery_options(tool, clip, cache_env, monkeypatch):
    monkeypatch.setattr(srv, "extract_frames", lambda *args: [])
    monkeypatch.setattr(srv, "transcribe", lambda *args: Transcript("en", None, "small", []))
    args = {"path": str(clip)}
    if tool == "frames_at":
        args["seconds"] = [1]
    with pytest.raises(ToolError) as error:
        call(tool, args)
    assert _RECOVERY in str(error.value)


def test_failed_speech_and_empty_frames_keep_caption_and_honest_advice(clip, cache_env, monkeypatch):
    def unavailable(*args):
        raise RuntimeError("speech unavailable")

    meta = srv.VideoMeta(path=clip, source="local fixture", caption="Still useful")
    monkeypatch.setattr(srv, "download", lambda *args: meta)
    monkeypatch.setattr(srv, "extract_frames", lambda *args: [])
    monkeypatch.setattr(srv, "transcribe", unavailable)
    result = call("watch_video", {"url": "http://127.0.0.1/clip", "scenes": False})
    report = texts(result)[0]
    assert "Still useful" in report
    assert "Transcript: failed (speech unavailable)." in report
    assert "Frames and caption are still below" not in report
    assert "No still frames. " + _RECOVERY in report
    assert not images(result)


def test_failed_speech_with_frames_still_points_to_pictures(clip, cache_env, monkeypatch):
    def unavailable(*args):
        raise RuntimeError("speech unavailable")

    monkeypatch.setattr(srv, "transcribe", unavailable)
    meta = srv.VideoMeta(path=clip, source="local fixture", caption="Visible context")
    monkeypatch.setattr(srv, "download", lambda *args: meta)
    result = call("watch_video", {"url": "http://127.0.0.1/clip", "frames": 1, "scenes": False})
    assert len(images(result)) == 1
    assert "Transcript: failed (speech unavailable). Frames and caption are still below." in texts(result)[0]


def test_uncertain_speech_points_to_available_frames(clip, cache_env, monkeypatch):
    speech = Transcript("en", None, "small", [Segment(0, 1, "unclear", unsure=True)])
    meta = srv.VideoMeta(path=clip, source="local fixture", caption="Visible context")
    monkeypatch.setattr(srv, "download", lambda *args: meta)
    monkeypatch.setattr(srv, "transcribe", lambda *args: speech)
    result = call("watch_video", {"url": "http://127.0.0.1/clip", "frames": 1, "scenes": False})
    assert len(images(result)) == 1
    assert "Rely on the frames and the caption instead." in texts(result)[0]


def test_tool_schema_describes_every_parameter_and_its_limits():
    """Clients and models read help and limits from the input schema, not from the description text."""
    props = schemas()
    for name, parameters in props.items():
        for key, value in parameters.items():
            assert value.get("description"), (name, key)
    most = srv.Settings.from_env().max_frames
    for name in ("watch_video", "watch_file"):
        integer = next(branch for branch in props[name]["frames"]["anyOf"] if branch.get("type") == "integer")
        assert (integer["minimum"], integer["maximum"]) == (1, most)
    assert props["frames_at"]["seconds"]["maxItems"] == most
    crop = next(branch for branch in props["frames_at"]["crop"]["anyOf"] if branch.get("type") == "array")
    assert crop["minItems"] == crop["maxItems"] == 4
    assert (crop["items"]["minimum"], crop["items"]["maximum"]) == (0, 1)


def test_schema_limits_are_what_the_tools_accept(clip, cache_env):
    """The schema only describes; the tools' own checks give the message (the SDK does not enforce it)."""
    most = srv.Settings.from_env().max_frames
    with pytest.raises(ToolError, match=f"between 1 and {most}"):
        call("watch_file", {"path": str(clip), "frames": most + 1, "transcribe": False})
    with pytest.raises(ToolError, match=f"At most {most} moments"):
        call("frames_at", {"path": str(clip), "seconds": [0] * (most + 1)})
    with pytest.raises(ToolError, match="got 3 numbers"):
        call("frames_at", {"path": str(clip), "seconds": [0], "crop": [0, 0, 1]})
    with pytest.raises(ToolError, match="between 0 and 1"):
        call("frames_at", {"path": str(clip), "seconds": [0], "crop": [0, 0, 1.5, 1]})
    assert not call("frames_at", {"path": str(clip), "seconds": [i / 10 for i in range(most)]}).is_error


@pytest.mark.parametrize("tool", ["watch_file", "frames_at"])
@pytest.mark.parametrize(
    "link", ["https://www.example.com/v/123", "www.example.com/v/123", "'http://example.com/a.mp4'", "HTTPS://EXAMPLE.COM/V"]
)
def test_link_given_as_file_points_to_watch_video(tool, link, cache_env):
    arguments = {"path": link, "seconds": [0]} if tool == "frames_at" else {"path": link}
    with pytest.raises(ToolError, match="That is a link, not a file on this computer: call watch_video"):
        call(tool, arguments)


@pytest.mark.parametrize(
    "form", ["uri", "upper-case uri", "localhost uri", "LOCALHOST uri", "single quotes", "double quotes"]
)
def test_file_links_and_quoted_paths_are_opened(form, clip, cache_env, tmp_path):
    folder = tmp_path / "mein Ordner ü 日本語"  # outside Latin-1 as well
    folder.mkdir()
    target = folder / "clip 1.mp4"
    target.write_bytes(clip.read_bytes())
    uri = target.as_uri()
    path = {
        "uri": uri,
        "upper-case uri": "FILE" + uri[len("file") :],
        "localhost uri": "file://localhost" + uri[len("file://") :],
        "LOCALHOST uri": "file://LOCALHOST" + uri[len("file://") :],
        "single quotes": f"'{target}'",
        "double quotes": f'"{target}"',
    }[form]
    result = call("frames_at", {"path": path, "seconds": [0]})
    assert not result.is_error and len(images(result)) == 1
    assert str(target.resolve()) in texts(result)[0]


def test_a_quoted_name_that_exists_is_taken_as_it_is(clip, cache_env, tmp_path, monkeypatch):
    """Quotes are only taken off when the name with them is not a file (here: one ending in .mp4')."""
    name = "'clip.mp4'"
    (tmp_path / name).write_bytes(clip.read_bytes())
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ToolError, match="Not a supported video file"):
        call("frames_at", {"path": name, "seconds": [0]})


def test_file_links_with_a_host_or_a_bare_drive(cache_env):
    """file://server/share is a network share; file://C:/... misses a slash but means drive C."""
    share = "file://server/share/clip%201.mp4"
    drive = srv._path_from("file://C:/Videos/clip.mp4")
    if sys.platform == "win32":
        assert srv._path_from(share) == Path(r"\\server\share\clip 1.mp4")
        assert drive == Path(r"C:\Videos\clip.mp4")
        assert srv._path_from("file://c|/Videos/clip.mp4") == Path(r"C:\Videos\clip.mp4")  # the old form
    else:
        assert str(drive) == "/C:/Videos/clip.mp4"
        # Python 3.14 refuses another host here (URLError); the caller still gets a ToolError.
        with pytest.raises(ToolError, match="File not found"):
            call("frames_at", {"path": share, "seconds": [0]})


@pytest.mark.parametrize(
    ("path", "message"),
    [
        ("file://[::1/x.mp4", "File not found"),
        ("file://]x/clip.mp4", "File not found"),
        ("file://\u2100/x.mp4", "File not found"),
        ("//[draft/clip.mp4", "File not found"),
        ("https://[::1/x", "That is a link"),
    ],
)
def test_paths_that_are_not_valid_links_still_get_a_tool_error(path, message, cache_env):
    """urlparse raises ValueError for these; the model must still get an answer it can act on."""
    with pytest.raises(ToolError, match=message):
        call("frames_at", {"path": path, "seconds": [0]})


@pytest.mark.parametrize("name", ["M%FCll.mp4", "x%ED%A0%80.mp4"])
def test_file_link_with_bytes_that_are_no_utf8_gets_a_tool_error(name, tmp_path, cache_env):
    """From Python 3.13 on url2pathname keeps such bytes as lone surrogates (Windows: UnicodeDecodeError).
    A message holding one can't be sent as UTF-8."""
    with pytest.raises(ToolError, match="File not found") as caught:
        call("frames_at", {"path": f"{tmp_path.as_uri()}/{name}", "seconds": [0]})
    str(caught.value).encode("utf-8")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows file names are always Unicode")
def test_link_to_a_latin1_file_name_keeps_the_server_running(clip, tmp_path, cache_env):
    """Over stdio a message that isn't UTF-8 made the SDK's writer fail, and the server process ended."""
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    try:
        with open(os.fsencode(tmp_path) + b"/M\xfcll.mp4", "wb") as file:  # Latin-1, as old systems save names
            file.write(clip.read_bytes())
    except OSError:  # macOS refuses names that aren't UTF-8
        pytest.skip("this file system takes UTF-8 names only")

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "reel_lens"])
        with anyio.fail_after(60):
            async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
                await session.initialize()
                link = await session.call_tool("frames_at", {"path": f"{tmp_path.as_uri()}/M%FCll.mp4", "seconds": [0]})
                after = await session.call_tool("frames_at", {"path": str(clip), "seconds": [0]})
                return link, after

    link, after = anyio.run(run)
    assert link.is_error and "File not found" in texts(link)[0]
    assert not after.is_error and len(images(after)) == 1


@pytest.mark.parametrize("tool", ["watch_file", "frames_at"])
def test_empty_file_says_it_is_empty(tool, tmp_path, cache_env):
    empty = tmp_path / "recording.mp4"
    empty.touch()
    arguments = {"path": str(empty), "seconds": [0]} if tool == "frames_at" else {"path": str(empty)}
    with pytest.raises(ToolError, match=r"The file is empty \(0 bytes\).*wait until it is finished"):
        call(tool, arguments)


def test_one_byte_file_is_not_called_empty(tmp_path, cache_env):
    broken = tmp_path / "recording.mp4"
    broken.write_bytes(b"\0")
    with pytest.raises(ToolError, match="Could not read the video file"):
        call("frames_at", {"path": str(broken), "seconds": [0]})


def test_frames_at_header_counts_frames(clip, cache_env):
    header = texts(call("frames_at", {"path": str(clip), "seconds": [1]}))[0]
    assert header.startswith("1 frame from "), header
    header = texts(call("frames_at", {"path": str(clip), "seconds": [0, 1]}))[0]
    assert header.startswith("2 frames from "), header


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["--version"], f"reel-lens-mcp {srv.__version__}\n"),
        (["-V"], f"reel-lens-mcp {srv.__version__}\n"),
        (["--help"], "usage: reel-lens-mcp [--help | --version]"),
        (["-h"], "reel-lens-mcp setup chatgpt"),
    ],
)
def test_version_and_help_answer_without_starting_the_server(argv, expected, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["reel-lens-mcp", *argv])
    monkeypatch.setattr(srv.server, "run", lambda *a, **k: pytest.fail("the MCP server started"))
    with pytest.raises(SystemExit) as stop:
        srv.main()
    assert stop.value.code == 0
    out, err = capsys.readouterr()
    assert out == ""  # stdout stays the MCP channel's, even here
    assert expected in err


def test_unknown_argument_is_refused(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["reel-lens-mcp", "--port", "8000"])
    monkeypatch.setattr(srv.server, "run", lambda *a, **k: pytest.fail("the MCP server started"))
    with pytest.raises(SystemExit) as stop:
        srv.main()
    assert stop.value.code == 2
    out, err = capsys.readouterr()
    assert out == "" and "unknown argument: --port 8000" in err and "usage:" in err


def test_server_started_by_a_client_stays_quiet(cache_env):
    """MCP clients start the server with stdin as a pipe: no terminal hint, nothing on stdout."""
    import subprocess

    done = subprocess.run(
        [sys.executable, "-m", "reel_lens"], stdin=subprocess.DEVNULL, capture_output=True, timeout=120
    )
    assert done.returncode == 0
    assert done.stdout == b""
    assert b"waits for an MCP client" not in done.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="needs a pseudo-terminal")
def test_terminal_start_explains_itself_and_ctrl_c_quits(cache_env):
    """Started by hand at a terminal, the server says what it is waiting for, and Ctrl+C ends it."""
    import json
    import os
    import pty
    import selectors
    import signal
    import subprocess
    import time

    leader, follower = pty.openpty()
    process = subprocess.Popen(
        [sys.executable, "-m", "reel_lens"], stdin=follower, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    os.close(follower)
    try:
        watcher = selectors.DefaultSelector()
        watcher.register(process.stderr, selectors.EVENT_READ)
        said = b""
        deadline = time.monotonic() + 60
        while b"Ctrl+C" not in said and time.monotonic() < deadline:
            if watcher.select(timeout=0.5):
                chunk = os.read(process.stderr.fileno(), 4096)
                if not chunk:
                    break
                said += chunk
        assert b"waits for an MCP client on stdin" in said and b"Ctrl+C to quit" in said, said
        # Only once the server has answered a request is its reader thread blocked on the terminal,
        # which is the state in which asyncio's own Ctrl+C handling never returned.
        hello = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
        }
        os.write(leader, json.dumps(hello).encode() + b"\n")
        replies = selectors.DefaultSelector()
        replies.register(process.stdout, selectors.EVENT_READ)
        answer = b""
        while b"\n" not in answer and time.monotonic() < deadline:
            if replies.select(timeout=0.5):
                chunk = os.read(process.stdout.fileno(), 65536)
                if not chunk:
                    break
                answer += chunk
        assert json.loads(answer.splitlines()[0])["id"] == 1, answer
        time.sleep(0.5)
        process.send_signal(signal.SIGINT)  # what Ctrl+C sends
        assert process.wait(timeout=10) == 130
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        os.close(leader)


def test_stdin_is_a_terminal_only_at_a_real_console(monkeypatch, tmp_path):
    """Windows calls NUL a tty; MCP clients and `< NUL` must never count as a person at a terminal."""
    with open(os.devnull) as null:
        monkeypatch.setattr(sys, "stdin", null)
        assert srv._stdin_is_terminal() is False
    monkeypatch.setattr(sys, "stdin", None)
    assert srv._stdin_is_terminal() is False
    closed = open(os.devnull)
    closed.close()
    monkeypatch.setattr(sys, "stdin", closed)  # isatty() raises ValueError
    assert srv._stdin_is_terminal() is False
    with open(tmp_path / "input.txt", "w+") as plain:
        monkeypatch.setattr(sys, "stdin", plain)
        assert srv._stdin_is_terminal() is False
    if sys.platform != "win32":
        import pty

        leader, follower = pty.openpty()
        try:
            with open(follower, closefd=False) as terminal:
                monkeypatch.setattr(sys, "stdin", terminal)
                assert srv._stdin_is_terminal() is True
        finally:
            os.close(leader)
            os.close(follower)


@pytest.mark.parametrize("at_terminal", [True, False])
def test_start_without_arguments(at_terminal, monkeypatch, capsys, cache_env):
    handlers, started = [], []
    monkeypatch.setattr(sys, "argv", ["reel-lens-mcp"])
    monkeypatch.setattr(srv, "_stdin_is_terminal", lambda: at_terminal)
    monkeypatch.setattr(srv.signal, "signal", lambda signum, handler: handlers.append((signum, handler)))
    monkeypatch.setattr(srv.server, "run", lambda transport: started.append(transport))
    srv.main()
    out, err = capsys.readouterr()
    assert started == ["stdio"] and out == ""
    if at_terminal:
        assert "waits for an MCP client on stdin" in err and "Ctrl+C to quit" in err
        assert handlers == [(srv.signal.SIGINT, srv._quit)]
    else:
        assert "waits for an MCP client" not in err and handlers == []


def test_ctrl_c_handler_ends_the_process_at_once(monkeypatch):
    """sys.exit would wait for the thread blocked reading the terminal; os._exit does not."""
    codes = []
    monkeypatch.setattr(srv.os, "_exit", codes.append)
    srv._quit(srv.signal.SIGINT, None)
    assert codes == [130]
