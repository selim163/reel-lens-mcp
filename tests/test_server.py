import base64
import inspect
import io
import sys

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


def test_tool_texts_keep_what_they_promise():
    """Short tool texts must still say what comes back and how to treat private data."""
    tools = {tool.name: " ".join(tool.description.split()) for tool in anyio.run(srv.server.list_tools)}
    for name in ("watch_video", "watch_file"):
        for promise in ("timestamped transcript", "still frames", "frames:", "language:", "transcribe:", "scenes:"):
            assert promise in tools[name], (name, promise)
    assert "caption" in tools["watch_video"] and "yt-dlp supports" in tools["watch_video"]
    for promise in ("seconds:", "At most 24", "crop:", "full detail", "Local file"):
        assert promise in tools["frames_at"], promise
    for rule in ("yt-dlp supports", "frames_at with crop", "word for word", "[redacted]", "bug_report prompt"):
        assert rule in srv.server.instructions, rule


def test_tool_listing_stays_small():
    """Instructions and tool list are sent in every chat, so every character costs every user tokens.

    Measured 4,014 characters on 2026-12-08 with Python 3.11 and 3.13 (4,464 on 3.13 before the texts
    were shortened). Raise the limit only for a new parameter or a rule the model needs, not for wording.
    """
    import json

    tools = anyio.run(srv.server.list_tools)
    listing = json.dumps([tool.model_dump(by_alias=True, mode="json", exclude_none=True) for tool in tools])
    assert len(srv.server.instructions) + len(listing) <= 4100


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
