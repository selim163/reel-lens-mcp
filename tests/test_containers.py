"""Media are opened only in formats that hold their data themselves (frames.CONTAINERS).

FFmpeg picks a format by the content of a file and its name, and some formats name further files that
FFmpeg then opens: an HLS playlist, a DASH manifest, a concat list. Each test here builds such a file next
to a canary clip, first checks that FFmpeg without the list would read it in that format, and then that
neither PyAV (watch_file, frames_at, the analysis of a download) nor the ffmpeg and ffprobe that yt-dlp
runs on a download does.
"""

import ast
import functools
import http.server
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import anyio
import av
import numpy as np
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import make_video
from reel_lens import download as dl
from reel_lens import frames, limits
from reel_lens import server as srv
from reel_lens.config import Settings

UNSUPPORTED = "not in a video or audio format reel-lens opens"


def hls_playlist(segment: str) -> str:
    return f"#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:2\n#EXTINF:1,\n{segment}\n#EXT-X-ENDLIST\n"


def concat_list(name: str) -> str:
    return f"ffconcat version 1.0\nfile {name}\n"


def dash_manifest(base_url: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" '
        'profiles="urn:mpeg:dash:profile:isoff-on-demand:2011" type="static" mediaPresentationDuration="PT1S" '
        'minBufferTime="PT1S"><Period><AdaptationSet mimeType="audio/mp4"><Representation id="a" bandwidth="64000">'
        f"<BaseURL>{base_url}</BaseURL></Representation></AdaptationSet></Period></MPD>\n"
    )


@pytest.fixture(scope="module")
def canary_dir(tmp_path_factory) -> Path:
    """A folder with clips that only a file naming them would reach."""
    folder = tmp_path_factory.mktemp("canary")
    make_video(folder / "seg.ts", seconds=1.0)
    make_video(folder / "seg.mp4", seconds=1.0)
    return folder


def plain_format(path: str) -> str | None:
    """The format PyAV reads the file in without the list, after it decoded a frame (None: it can't)."""
    try:
        with av.open(path) as container:
            next(container.decode(container.streams[0]))
            return container.format.name
    except (av.FFmpegError, StopIteration):
        return None


# --- PyAV: watch_file, frames_at and the analysis of a download ---


def _write(path: Path, muxer: str, video: str | None, audio: str | None, size=(64, 64)) -> Path:
    if any(codec and codec not in av.codecs_available for codec in (video, audio)):
        pytest.skip(f"this PyAV build cannot write {video or audio}")
    with av.open(str(path), "w", format=muxer) as out:
        vstream = astream = None
        if video:
            vstream = out.add_stream(video, rate=25)  # MPEG-1 knows only the usual frame rates
            vstream.width, vstream.height = size
            vstream.pix_fmt = "yuv420p"
        if audio:
            astream = out.add_stream(audio, rate=48000 if audio == "ac3" else 16000)
            astream.layout = "mono"
        if vstream:
            for i in range(5):
                picture = av.VideoFrame.from_ndarray(np.full((size[1], size[0], 3), i * 40, np.uint8), format="rgb24")
                for packet in vstream.encode(picture.reformat(format="yuv420p")):
                    out.mux(packet)
            for packet in vstream.encode():
                out.mux(packet)
        if astream:
            fmt = astream.codec_context.format
            samples = astream.codec_context.frame_size or 1024
            dtype = {"s16": np.int16, "s32": np.int32, "flt": np.float32}[fmt.name.rstrip("p")]
            for i in range(5):
                frame = av.AudioFrame.from_ndarray(np.zeros((1, samples), dtype), format=fmt.name, layout="mono")
                frame.sample_rate, frame.pts = astream.rate, i * samples
                for packet in astream.encode(frame):
                    out.mux(packet)
            for packet in astream.encode():
                out.mux(packet)
    return path


CONTAINER_CASES = [  # file name, muxer, video, audio, the demuxer that reads it back
    ("clip.mp4", "mp4", "mpeg4", "aac", "mov"),
    ("clip.mov", "mov", "mpeg4", "aac", "mov"),
    ("clip.3gp", "3gp", "mpeg4", "aac", "mov"),
    ("sound.m4a", "ipod", None, "aac", "mov"),
    ("clip.mkv", "matroska", "mpeg4", "aac", "matroska"),
    ("clip.avi", "avi", "mpeg4", "pcm_s16le", "avi"),
    ("clip.ts", "mpegts", "mpeg2video", "mp2", "mpegts"),
    ("clip.mpg", "mpeg", "mpeg1video", "mp2", "mpeg"),
    ("clip.flv", "flv", "flv", "aac", "flv"),
    ("clip.nut", "nut", "mpeg4", "aac", "nut"),
    ("sound.wav", "wav", None, "pcm_s16le", "wav"),
    ("sound.flac", "flac", None, "flac", "flac"),
    ("sound.aac", "adts", None, "aac", "aac"),
    ("sound.ac3", "ac3", None, "ac3", "ac3"),
    ("sound.caf", "caf", None, "pcm_s16le", "caf"),
    ("sound.w64", "w64", None, "pcm_s16le", "w64"),
    # A file whose content is not what its name says is read by its content, as before.
    ("ts-named.mp4", "mpegts", "mpeg2video", "mp2", "mpegts"),
    ("flv-named.mp4", "flv", "flv", "aac", "flv"),
]


@pytest.mark.parametrize(("name", "muxer", "video", "audio", "demuxer"), CONTAINER_CASES)
def test_common_containers_still_open(tmp_path, name, muxer, video, audio, demuxer):
    path = _write(tmp_path / name, muxer, video, audio)
    with frames.open_media(path) as container:
        assert demuxer in container.format.name.split(",")
    info = frames.probe(path)
    assert (info.has_video, info.has_audio) == (video is not None, audio is not None)
    if video:
        assert len(frames.extract_frames(path, [0.1], 64)) == 1


def test_the_test_clips_open_in_the_listed_formats(clip):
    with frames.open_media(clip) as container:
        assert container.format.name.startswith("mov")
    for name in frames.CONTAINERS:  # each one a demuxer: av.formats_available also has muxer names
        assert av.ContainerFormat(name, "r").is_input, name


def _file_name(folder: Path, name: str, text: str) -> Path:
    path = folder / name
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


@pytest.mark.parametrize(
    ("name", "make", "expected"),
    [
        ("list.m3u", lambda: hls_playlist("seg.ts"), "hls"),
        ("list.m3u8", lambda: hls_playlist("seg.ts"), "hls"),
        ("list.mp4", lambda: concat_list("seg.mp4"), "concat"),
    ],
)
def test_files_that_name_other_files_are_refused(canary_dir, name, make, expected):
    path = _file_name(canary_dir, name, make())
    assert plain_format(str(path)) == expected  # FFmpeg without the list reads the canary through it
    for opener in (frames.open_media, frames.probe):
        with pytest.raises(frames.UnsupportedFormat, match=UNSUPPORTED):
            opener(path)


def test_a_playlist_named_with_a_fragment_is_refused(canary_dir):
    # On Windows the drive letter makes FFmpeg read C:\...\list.m3u8#.mp4 as an address, and the part
    # after # does not count; file: does the same on every system.
    path = _file_name(canary_dir, "list.m3u8#.mp4", hls_playlist("seg.ts"))
    assert plain_format("file:" + str(path)) == "hls"
    with pytest.raises(frames.UnsupportedFormat, match=UNSUPPORTED):
        frames.open_media("file:" + str(path))


@pytest.mark.parametrize("prefix", ["concat:", "subfile,,start,0,end,0,,:", "data:,"])
def test_protocol_prefixes_are_refused(clip, prefix):
    name = prefix if prefix == "data:," else f"{prefix}{clip}"
    with pytest.raises(frames.UnsupportedFormat, match=UNSUPPORTED):
        frames.open_media(name)


def test_images_are_not_opened_as_video(tmp_path):
    from PIL import Image

    path = tmp_path / "still.png"
    Image.new("RGB", (32, 32), "red").save(path)
    assert plain_format(str(path)) is not None
    with pytest.raises(frames.UnsupportedFormat, match=UNSUPPORTED):
        frames.open_media(path)


def call(name, arguments):
    return anyio.run(srv.server.call_tool, name, arguments)


@pytest.mark.parametrize("tool", ["watch_file", "frames_at"])
def test_a_list_named_like_a_video_is_refused_by_the_file_tools(canary_dir, cache_env, tool):
    path = _file_name(canary_dir, f"{tool}.mp4", concat_list("seg.mp4"))
    assert plain_format(str(path)) == "concat"
    if tool == "frames_at":
        arguments = {"path": str(path), "seconds": [0.2]}
    else:
        arguments = {"path": str(path), "transcribe": False}
    with pytest.raises(ToolError, match=f"{UNSUPPORTED}.*Files that only point to further files"):
        call(tool, arguments)


def test_every_media_open_goes_through_open_media():
    """av.open is called in one place only, so no new code opens media without the list."""
    calls = []
    for source in Path(frames.__file__).parent.glob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        functions = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)]
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and ast.unparse(node.func) == "av.open":
                inside = [f.name for f in functions if f.lineno <= node.lineno <= (f.end_lineno or 0)]
                calls.append((source.name, inside[-1] if inside else None))
    assert calls == [("frames.py", "open_media")]


# --- the ffmpeg and ffprobe yt-dlp runs on a download ---


def _programs() -> list[tuple[str, str]]:
    found = [("ffmpeg", dl.find_ffmpeg())]
    import imageio_ffmpeg

    found.append(("ffmpeg", imageio_ffmpeg.get_ffmpeg_exe()))
    probe = shutil.which("ffprobe")
    if probe:
        found.append(("ffprobe", probe))
    unique = []
    for kind, program in found:
        if program and (kind, program) not in unique:
            unique.append((kind, program))
    return unique


PROGRAMS = _programs()


def program_format(kind: str, program: str, path: Path) -> str | None:
    """The format the program reads the file in without the list (None: it can't read it)."""
    source = "file:" + str(path)
    if kind == "ffprobe":
        command = [program, "-v", "error", "-show_entries", "format=format_name", "-of", "csv=p=0", source]
        run = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        return run.stdout.strip() or None if run.returncode == 0 else None
    command = [program, "-hide_banner", "-nostdin", "-i", source, "-t", "0", "-c", "copy", "-f", "null", "-"]
    run = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    found = re.search(r"Input #0, (.+?), from '", run.stderr)
    return found.group(1) if found and run.returncode == 0 else None


def has_demuxer(program: str, name: str) -> bool:
    run = subprocess.run([program, "-hide_banner", "-demuxers"], capture_output=True, text=True, timeout=60)
    return re.search(rf"^\s*D\S*\s+{re.escape(name)}\s", run.stdout, re.M) is not None


@pytest.mark.parametrize(("kind", "program"), PROGRAMS, ids=[f"{k}-{Path(p).name}" for k, p in PROGRAMS])
def test_the_part_check_lets_media_through_and_stops_lists(canary_dir, tmp_path, kind, program, capsys):
    assert dl.check_part([(kind, program)], canary_dir / "seg.mp4") is None
    assert dl.check_part([(kind, program)], canary_dir / "seg.ts") is None
    cases = [
        (_file_name(canary_dir, "part.m3u", hls_playlist("seg.ts")), "hls"),
        (_file_name(canary_dir, "part-concat.mp4", concat_list("seg.mp4")), "concat"),
        # yt-dlp passes file:<path>, and then the part after # does not count for the name.
        (_file_name(canary_dir, "part.m3u8#.mp4", hls_playlist("seg.ts")), "hls"),
    ]
    manifest = _file_name(canary_dir, "part-dash.m4a", dash_manifest("seg.mp4"))
    if has_demuxer(program, "dash"):  # FFmpeg built with libxml2: a system ffmpeg, imageio-ffmpeg's
        cases.append((manifest, "dash"))
    for path, expected in cases:
        assert program_format(kind, program, path) == expected
        assert dl.check_part([(kind, program)], path) == dl.UNSUPPORTED_DOWNLOAD
    if not has_demuxer(program, "dash"):
        assert program_format(kind, program, manifest) is None
        assert dl.check_part([(kind, program)], manifest) is None

    # A file the program cannot read at all is left to the later steps, which report it as before.
    junk = tmp_path / "junk.mp4"
    junk.write_bytes(b"\x00" * 2048)
    assert dl.check_part([(kind, program)], junk) is None
    assert "could not read junk.mp4" in capsys.readouterr().err


def stand_in(monkeypatch, code):
    """Let Python run code(command) in the place of every program that is started."""

    class Program(limits.Program):
        def __init__(self, command, **options):
            super().__init__([sys.executable, "-c", code(command)], **options)

    monkeypatch.setattr(limits, "Program", Program)


def test_the_part_check_stops_when_ffmpeg_does_not_answer(clip, monkeypatch):
    stand_in(monkeypatch, lambda command: "import time; time.sleep(600)")
    monkeypatch.setattr(dl, "PART_CHECK_TIMEOUT_S", 0.5)
    assert "ffmpeg took longer than 0.5 s" in dl.check_part([("ffmpeg", "ffmpeg")], clip)


@pytest.mark.parametrize("refusing", [None, 0, 1])
def test_the_part_check_asks_every_program(clip, monkeypatch, refusing):
    # yt-dlp's ffmpeg and ffprobe may come from different builds, so each one must accept the file itself.
    programs = [("ffmpeg", "ffmpeg-of-one-build"), ("ffprobe", "ffprobe-of-another")]
    asked = []

    def code(command):
        asked.append(command)
        if refusing is not None and command[0] == programs[refusing][1]:
            return "import sys; sys.exit(\"Format not on whitelist 'mov,...'\")"
        return "print('mov,mp4,m4a,3gp,3g2,mj2')"

    stand_in(monkeypatch, code)
    expected = None if refusing is None else dl.UNSUPPORTED_DOWNLOAD
    assert dl.check_part(programs, clip) == expected
    last = len(programs) if refusing is None else refusing + 1
    assert [command[0] for command in asked] == [program for _, program in programs[:last]]
    for command in asked:
        start = command.index("-format_whitelist")
        assert command[start : start + 4] == dl.READ_ONLY_CONTAINERS
        assert command[-1 if "ffprobe" in command[0] else command.index("-i") + 1] == f"file:{clip}"


def test_the_part_check_leaves_a_missing_program_to_yt_dlp(clip, tmp_path, capsys):
    assert dl.check_part([("ffmpeg", str(tmp_path / "no-ffmpeg"))], clip) is None
    assert "could not start ffmpeg" in capsys.readouterr().err


def test_the_part_check_uses_the_programs_yt_dlp_uses(tmp_path):
    yt_dlp = dl.import_yt_dlp()
    with yt_dlp.YoutubeDL(dl.build_options(Settings(cache_dir=tmp_path), tmp_path)) as ydl:
        programs = dl.part_check_programs(ydl)
    assert programs[0][0] == "ffmpeg"
    assert Path(programs[0][1]).samefile(dl.find_ffmpeg())
    probe = Path(dl.find_ffmpeg()).with_name("ffprobe" + Path(dl.find_ffmpeg()).suffix)
    assert (("ffprobe", str(probe)) in programs) == probe.is_file()


def test_every_ffmpeg_postprocessor_of_yt_dlp_reads_only_the_listed_formats(tmp_path):
    """yt-dlp runs these on downloads with reel-lens's options; each gets the list before its inputs."""
    dl.import_yt_dlp()
    core = sys.modules["yt_dlp.YoutubeDL"]
    used = {
        cls.pp_key().lower()
        for name, cls in vars(core).items()
        # FFmpegVideoConvertorPP only runs for --remux-video and --recode-video, which reel-lens never sets.
        if name.startswith("FFmpeg") and name.endswith("PP") and name != "FFmpegVideoConvertorPP"
    }
    assert used == set(dl.FFMPEG_POSTPROCESSORS)
    args = dl.build_options(Settings(cache_dir=tmp_path, max_filesize_mb=2), tmp_path)["postprocessor_args"]
    stops = {f"{key}+ffmpeg_o": ["-fs", str(2 * 1024 * 1024 + 1)] for key in used}
    assert args == {f"{key}+ffmpeg_i": dl.READ_ONLY_CONTAINERS for key in used} | stops


# --- downloads end to end, on 127.0.0.1 ---


@pytest.fixture
def serve(monkeypatch, request):
    """serve(folder) -> base URL of a server on 127.0.0.1 for the folder."""

    def start(root: Path) -> str:
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
            monkeypatch.delenv(name, raising=False)

        class Handler(http.server.SimpleHTTPRequestHandler):
            extensions_map = {
                **http.server.SimpleHTTPRequestHandler.extensions_map,
                ".mpd": "application/dash+xml",
                ".m4a": "audio/mp4",
            }

            def log_message(self, *args):
                pass

        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(root)))
        threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        request.addfinalizer(httpd.shutdown)
        return f"http://127.0.0.1:{httpd.server_address[1]}"

    return start


def _videos(cache: Path) -> list[str]:
    folder = cache / "videos"
    return sorted(p.name for p in folder.iterdir() if not p.name.endswith(".lock")) if folder.is_dir() else []


@pytest.fixture
def playlist_link(canary_dir, monkeypatch, request):
    """A link whose file is a list of other files."""
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    body = hls_playlist(str(canary_dir / "seg.ts")).encode()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_HEAD(self):
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Disposition", 'attachment; filename="clip.m3u"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()

        def do_GET(self):
            self.do_HEAD()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    request.addfinalizer(httpd.shutdown)
    return f"http://127.0.0.1:{httpd.server_address[1]}/clip"


def test_a_playlist_behind_a_video_link_is_not_kept(playlist_link, tmp_path):
    settings = Settings(cache_dir=tmp_path / "cache")
    with pytest.raises(dl.DownloadError) as err:
        dl.download(playlist_link, settings)
    assert str(err.value) == dl.UNSUPPORTED_DOWNLOAD
    assert _videos(settings.cache_dir) == []


def test_watch_video_refuses_a_playlist_behind_a_video_link(playlist_link, cache_env):
    with pytest.raises(ToolError, match="The link gave a file that is not in a video or audio format"):
        call("watch_video", {"url": playlist_link, "transcribe": False, "frames": 2})
    assert _videos(cache_env) == []


def test_the_analysis_refuses_the_playlist_without_the_part_check(playlist_link, cache_env, monkeypatch):
    monkeypatch.setattr(dl, "check_part", lambda programs, path: None)
    with pytest.raises(ToolError, match=f"{UNSUPPORTED}.*Files that only point to further files"):
        call("watch_video", {"url": playlist_link, "transcribe": False, "frames": 2})


@pytest.fixture
def manifest_site(canary_dir, tmp_path, serve):
    """A DASH manifest with a video and a sound track, and the sound track is a list of other files."""
    root = tmp_path / "site"
    root.mkdir()
    make_video(root / "v.mp4", seconds=1.0, with_audio=False)
    (root / "a.m4a").write_text(dash_manifest(str(canary_dir / "seg.mp4").replace("\\", "/")), encoding="utf-8")
    (root / "m.mpd").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" '
        'profiles="urn:mpeg:dash:profile:isoff-on-demand:2011" type="static" mediaPresentationDuration="PT1S" '
        'minBufferTime="PT1S"><Period>'
        '<AdaptationSet mimeType="video/mp4" contentType="video"><Representation id="v" bandwidth="200000" '
        'codecs="mp4v.20.9" width="320" height="180"><BaseURL>v.mp4</BaseURL></Representation></AdaptationSet>'
        '<AdaptationSet mimeType="audio/mp4" contentType="audio"><Representation id="a" bandwidth="64000" '
        'codecs="mp4a.40.2" audioSamplingRate="16000"><BaseURL>a.m4a</BaseURL></Representation></AdaptationSet>'
        "</Period></MPD>\n",
        encoding="utf-8",
    )
    if not has_demuxer(dl.find_ffmpeg(), "dash"):
        pytest.skip("this ffmpeg reads no DASH manifests, so there is nothing for it to follow")
    return f"{serve(root)}/m.mpd"


def test_a_sound_track_that_names_other_files_is_not_merged(manifest_site, tmp_path):
    settings = Settings(cache_dir=tmp_path / "cache")
    with pytest.raises(dl.DownloadError) as err:
        dl.download(manifest_site, settings)
    assert str(err.value) == dl.UNSUPPORTED_DOWNLOAD
    assert _videos(settings.cache_dir) == []


def test_the_merge_reads_only_the_listed_formats_without_the_part_check(manifest_site, tmp_path, monkeypatch):
    monkeypatch.setattr(dl, "check_part", lambda programs, path: None)
    settings = Settings(cache_dir=tmp_path / "cache")
    with pytest.raises(dl.DownloadError):
        dl.download(manifest_site, settings)
    assert _videos(settings.cache_dir) == []


def test_watch_video_refuses_a_picture_above_the_limit(serve, tmp_path, cache_env):
    header = b"GIF89a" + (9000).to_bytes(2, "little") + (8000).to_bytes(2, "little") + b"\xf0\0\0" + bytes(6)
    picture = b",\0\0\0\0\x01\0\x01\0\0\x02\x02\x44\x01\0"
    (tmp_path / "large.mp4").write_bytes(header + picture + b";")
    with pytest.raises(ToolError, match="too large for reel-lens: 9000 x 8000 pixels"):
        call("watch_video", {"url": serve(tmp_path) + "/large.mp4", "transcribe": False, "frames": 2})
    assert _videos(cache_env) == []
