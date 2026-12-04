"""MCP server: lets Claude watch a video from a link or a local file."""

from __future__ import annotations

import base64
import sys
from pathlib import Path

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import Icon, ToolAnnotations

from . import __version__
from .config import Settings
from .download import DownloadError, VideoMeta, cleanup_videos, download
from .frames import auto_frame_count, extract_frames, pick_scenes, probe, sample_times
from .report import moments, render, timestamp
from .transcribe import Transcript, normalize_language, transcribe

VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".3gp"}
REPO_URL = "https://github.com/selim163/reel-lens-mcp"


def _icons() -> list[Icon]:
    """The app icon as inline data: URIs (MCP 2025-11-25 serverInfo.icons), so no network is needed."""
    icons = []
    for name, size in (("icon-32.png", "32x32"), ("icon.png", "64x64")):
        try:
            png = (Path(__file__).parent / name).read_bytes()
        except OSError:
            continue  # a missing icon must never stop the server
        data = base64.b64encode(png).decode("ascii")
        icons.append(Icon(src=f"data:image/png;base64,{data}", mime_type="image/png", sizes=[size]))
    return icons


server = MCPServer(
    name="reel-lens",
    title="reel-lens",
    description="Let Claude watch videos: still frames and a transcript from a link or a local file.",
    website_url=REPO_URL,
    icons=_icons(),
    version=__version__,
    instructions=(
        "Use these tools when the user shares a video link (Instagram Reel, TikTok, YouTube Shorts, "
        "X and other sites yt-dlp supports) or a local video file and wants to know what is in it. "
        "watch_video and watch_file return metadata, the caption, a timestamped transcript of the "
        "speech and still frames. Everything runs on the user's own computer."
    ),
)


def _settings() -> Settings:
    try:
        return Settings.from_env()
    except ValueError as exc:
        raise ToolError(f"Configuration error: {exc}") from exc


def _frame_count(requested: int | None, duration: float, settings: Settings) -> int:
    if requested is None:
        return auto_frame_count(duration)
    if not 1 <= requested <= settings.max_frames:
        raise ToolError(f"frames must be between 1 and {settings.max_frames}")
    return requested


def _frame_times(media_path: Path, duration: float, count: int, scenes: bool, settings: Settings):
    """Moments for the still frames, and a note for the report on how they were chosen."""
    if scenes:
        try:
            selection = pick_scenes(media_path, duration, count)
        except Exception as exc:
            print(f"[reel-lens] scene detection failed, using evenly spaced frames: {exc!r}", file=sys.stderr)
            selection = None
        if selection is not None:
            note = "They were picked where the picture changes; near-identical moments were left out."
            if selection.scenes > len(selection.times) and count < settings.max_frames:
                note += f" The video changes more often: ask for more frames (up to {settings.max_frames})."
            return selection.times, note
    return sample_times(duration, count), None


def _local_video(path: str) -> Path:
    candidate = Path(path.strip().strip('"')).expanduser()
    if not candidate.is_file():
        raise ToolError(
            f"File not found: {candidate}. Downloaded videos are removed after REEL_LENS_KEEP_HOURS "
            "(default 24); call watch_video again to fetch it anew."
        )
    if candidate.suffix.lower() not in VIDEO_SUFFIXES:
        raise ToolError(
            f"Not a supported video file ({candidate.suffix or 'no extension'}). "
            f"Supported: {', '.join(sorted(VIDEO_SUFFIXES))}"
        )
    return candidate.resolve()


def _language(language: str | None) -> str | None:
    try:
        return normalize_language(language)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc


def _analyse(
    media_path: Path,
    *,
    source: str,
    settings: Settings,
    frames: int | None,
    language: str | None,
    with_transcript: bool,
    scenes: bool = True,
    meta: VideoMeta | None = None,
) -> list[str | Image]:
    language = _language(language)
    try:
        info = probe(media_path)
    except Exception as exc:
        raise ToolError(f"Could not read the video file: {exc}") from exc

    still_frames = []
    frames_note: str | None = None
    if info.has_video:
        count = _frame_count(frames, info.duration, settings)
        times, frames_note = _frame_times(media_path, info.duration, count, scenes, settings)
        still_frames = extract_frames(media_path, times, settings.frame_max_side)

    transcript: Transcript | None = None
    note: str | None = None
    if not with_transcript:
        note = "skipped on request"
    elif not info.has_audio:
        note = "the file has no audio track"
    else:
        try:
            transcript = transcribe(media_path, settings, language)
        except Exception as exc:
            print(f"[reel-lens] transcription failed: {exc!r}", file=sys.stderr)
            note = f"failed ({exc}). Frames and caption are still below."

    text = render(
        source=source,
        media=info,
        frames=still_frames,
        meta=meta,
        transcript=transcript,
        transcript_note=note,
        local_path=str(media_path),
        frames_note=frames_note if still_frames else None,
    )
    content: list[str | Image] = [text]
    labels = moments([frame.seconds for frame in still_frames])
    for index, (frame, label) in enumerate(zip(still_frames, labels), start=1):
        content.append(f"Frame {index} at {label}")
        content.append(Image(data=frame.jpeg, format="jpeg"))
    return content


@server.tool(
    annotations=ToolAnnotations(
        title="Watch a video from a link",
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=True,
    )
)
def watch_video(
    url: str,
    frames: int | None = None,
    language: str | None = None,
    transcribe: bool = True,
    scenes: bool = True,
) -> list[str | Image]:
    """Download a video from a link and return caption, metadata, a timestamped transcript and still frames.

    Works with Instagram Reels and posts, TikTok, YouTube (incl. Shorts), X and every other site yt-dlp
    supports. Downloads go to a local cache, so asking about the same link again is fast.

    Args:
        url: The full link, e.g. https://www.instagram.com/reel/<id>/
        frames: At most this many still frames (default: about one per 4 seconds, 4-12).
        language: Spoken language as a code like "de" or "en". Leave empty to detect it.
        transcribe: Set to false to skip speech recognition (faster).
        scenes: Pick frames where the picture changes and leave out near-identical ones (default).
            Set to false for evenly spaced frames.
    """
    settings = _settings()
    try:
        meta = download(url, settings)
    except DownloadError as exc:
        raise ToolError(str(exc)) from exc
    return _analyse(
        meta.path,
        source=meta.source,
        settings=settings,
        frames=frames,
        language=language,
        with_transcript=transcribe,
        scenes=scenes,
        meta=meta,
    )


@server.tool(
    annotations=ToolAnnotations(
        title="Watch a local video file",
        read_only_hint=True,
        idempotent_hint=True,
        open_world_hint=False,
    )
)
def watch_file(
    path: str,
    frames: int | None = None,
    language: str | None = None,
    transcribe: bool = True,
    scenes: bool = True,
) -> list[str | Image]:
    """Analyse a video file on this computer, e.g. a saved Reel or a screen recording.

    Returns duration, a timestamped transcript of the speech and still frames.

    Args:
        path: Full path to the file, e.g. C:\\Users\\me\\Videos\\reel.mp4
        frames: At most this many still frames (default: about one per 4 seconds, 4-12).
        language: Spoken language as a code like "de" or "en". Leave empty to detect it.
        transcribe: Set to false to skip speech recognition (faster).
        scenes: Pick frames where the picture changes and leave out near-identical ones (default).
            Set to false for evenly spaced frames.
    """
    settings = _settings()
    media_path = _local_video(path)
    return _analyse(
        media_path,
        source=str(media_path),
        settings=settings,
        frames=frames,
        language=language,
        with_transcript=transcribe,
        scenes=scenes,
    )


@server.tool(
    annotations=ToolAnnotations(
        title="Still frames at given seconds",
        read_only_hint=True,
        idempotent_hint=True,
        open_world_hint=False,
    )
)
def frames_at(path: str, seconds: list[float]) -> list[str | Image]:
    """Return still frames at exact moments of a local video file.

    Use the "Local file" path that watch_video or watch_file reported, to look closer at a moment.

    Args:
        path: Full path to the video file.
        seconds: Moments in seconds from the start, e.g. [2.5, 7, 12]. At most 24.
    """
    settings = _settings()
    media_path = _local_video(path)
    if not seconds:
        raise ToolError("seconds must contain at least one moment")
    if len(seconds) > settings.max_frames:
        raise ToolError(f"At most {settings.max_frames} moments per call")
    info = probe(media_path)
    if not info.has_video:
        raise ToolError("The file has no video track.")
    upper = max(info.duration - 0.05, 0.0)
    wanted = [min(max(float(s), 0.0), upper) for s in seconds]
    found = extract_frames(media_path, wanted, settings.frame_max_side)
    content: list[str | Image] = [f"{len(found)} frames from {media_path} (duration {timestamp(info.duration)})"]
    for frame in found:
        content.append(f"Frame at {timestamp(frame.seconds)} ({frame.seconds:.2f} s)")
        content.append(Image(data=frame.jpeg, format="jpeg"))
    return content


def main() -> None:
    try:
        cleanup_videos(Settings.from_env())
    except (ValueError, OSError) as exc:
        print(f"[reel-lens] cache cleanup skipped: {exc}", file=sys.stderr)
    server.run("stdio")


if __name__ == "__main__":
    main()
