"""Benchmark: how well do the still frames show what happens in a video, and at what cost?

Makes self-made clips whose events are known, chooses the moments exactly as `watch_file` does
(scene selection with its fallback, the default number of frames) and then looks at the JPEG
images the model would receive: an event counts as shown only when one of them shows it.

- brief events: flashes of 1, 2, 5 and 15 frames, a 5-frame colour flash of equal brightness
- states that must all be shown: a colour change of equal brightness, a darker box, a slightly
  darker box, a dialog box whose first line gets shorter (0.35 % of the picture), a slow drift
  from red to green, and three states in a 21 s 1080p clip, in which scene selection leaves out the
  frames no other frame needs (the middle state lasts a second, between the moments evenly spaced
  frames would take)
- cost, fewer frames are better: sensor noise, a moving mouse pointer of two sizes, a fade in
  from black
- coverage: a continuous pan, scored by its longest stretch without a frame

A brief event or a state case may only use the frames that show something: one for the picture
and one for the event if it is shown, or one per state shown (at least one). Frames beyond that
are counted as extra (shown as "+N"), and more extra frames than in the baseline count as worse,
so a change cannot buy hits with false alarms. That also makes a trade, one more hit for one more
frame than it needs, count as worse: exit 1 then means a person has to weigh the two.

Before scoring, every clip is checked: a frame taken inside each event or state must show it,
one taken outside must show the background, or the run stops (exit 2) instead of reporting
misses. Not covered yet: the part of a video that is looked at by its keyframes only because the
time for the scan ran out, a cut back to the same shot, that the opening frame stays when there are
more scenes than frames, real recordings.

    uv run python scripts/bench_scenes.py --clips clips --json base.json      # on the base
    uv run python scripts/bench_scenes.py --clips clips --baseline base.json  # on the change

Each case has a score and a direction (higher or lower is better); `--baseline` exits 1 when a
score got worse. A baseline only counts from the same clips and the same environment (encoder,
PyAV, libavcodec, frame size): the encoder can write other bytes for the same pictures, even on
one computer under load, so `--clips` keeps the clips and the next run reuses them. A clip folder
holds the clips of one profile and seed; a run with another one writes them anew. Links in the
folder are replaced by files, never written through. Exit 2 also when scene selection was used in
a different number of clips than in the baseline (the scores would compare two methods), or when
its scan can have run out of time anywhere (SCAN_SECONDS; it then looks at the keyframes of the rest
only, so the frames depend on how busy the computer is). Frame counts are shown next to the
baseline's; selection times are this computer's wall-clock times and are never compared. Runs
offline and needs no Whisper model.
The full profile took 130 s on four CPU cores when it made its clips and 38 s when it reused them; `--profile quick` makes smaller and fewer clips for a quick look and the tests (the
large clip is 1080p in both).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

FORMAT = 4  # the layout of the result

# picture size, frames per second, length of a long clip (brief events) and of a short one
# (seconds), clips per brief event, and the pan's picture size and length. The pan is smaller and
# shorter than the long clips, so that decoding it stays far from SCAN_SECONDS (3 s), past which
# scene selection looks at the keyframes only: its texture changes everywhere and decodes slowly.
# At 640 by 360 and 60 s the scan's decoding took 1.0 s on four idle cores (the whole selection
# 1.9 s, under load 2.8 s); at 320 by 180 and 30 s it takes 0.17 s.
PROFILES = {
    "full": {"width": 640, "height": 360, "fps": 30, "long": 60, "short": 12, "trials": 6, "pan": (320, 180, 30)},
    "quick": {"width": 160, "height": 96, "fps": 30, "long": 20, "short": 8, "trials": 1, "pan": (160, 96, 20)},
}

# Each region's mean colour in a delivered JPEG counts as the nearest of these colours.
COLOURS = {
    "grey": (128, 128, 128),
    "red": (200, 60, 60),  # the same brightness as green: BT.601 luma about 102
    "green": (60, 131, 60),
    "soft red": (165, 45, 45),  # luma about 81, 21 levels darker than red
    "dark": (40, 40, 40),
    "white": (250, 250, 250),
}
# Regions as fractions of the picture: left, top, right, bottom.
BOX = (0.25, 0.3, 0.75, 0.85)
DIALOG = (0.344, 0.389, 0.656, 0.611)
DIALOG_BLANK = (0.36, 0.57, 0.64, 0.6)  # part of the dialog without text
LINES = [(0.367, 0.43 + 0.05 * row, end, 0.46 + 0.05 * row) for row, end in enumerate((0.633, 0.57, 0.508))]
SHORTER = 0.516  # where the first line ends after the change
CHANGED = (SHORTER + 0.01, 0.43, 0.623, 0.46)  # the part of the first line that turns white

# name: colour of the box during the flash, frames the flash lasts
BRIEF = {
    "flash1": ("white", 1),
    "flash2": ("white", 2),
    "flash5": ("white", 5),
    "flash15": ("white", 15),
    "colour_flash5": ("green", 5),
}
# name: colour of the box in the second half (the first half is red)
CHANGES = {"colour_change": "green", "luma_change": "dark", "soft_change": "soft red"}


class InvalidClip(Exception):
    """A generated clip does not show what it should; its results would mean nothing."""


class NotComparable(Exception):
    """Two results come from different clips or settings and can't be compared case by case."""


# --- pictures and clips -----------------------------------------------------------------------


def region_slice(shape, region):
    height, width = shape[:2]
    left, top, right, bottom = region
    return slice(int(height * top), int(height * bottom)), slice(int(width * left), int(width * right))


def picture(profile: dict, box: str = "red"):
    """Grey picture with a dark bar (so no frame is blank) and the event box in colour `box`."""
    import numpy as np

    image = np.full((profile["height"], profile["width"], 3), COLOURS["grey"], np.uint8)
    image[region_slice(image.shape, (0.06, 0.08, 0.6, 0.2))] = 30
    image[region_slice(image.shape, BOX)] = COLOURS[box]
    return image


def dialog(profile: dict, first_line_end: float):
    """The picture with a white dialog box and three dark lines of text."""
    image = picture(profile)
    image[region_slice(image.shape, DIALOG)] = COLOURS["white"]
    for row, (left, top, end, bottom) in enumerate(LINES):
        image[region_slice(image.shape, (left, top, first_line_end if row == 0 else end, bottom))] = COLOURS["dark"]
    return image


def encoder() -> str:
    import av

    return "libx264" if "libx264" in av.codecs_available else "mpeg4"


def video_frame(image):
    """A frame ready for the encoder. Clips that repeat a few pictures convert each of them once,
    which halves the time to write a clip."""
    import av

    return av.VideoFrame.from_ndarray(image, format="rgb24").reformat(format="yuv420p")


def write_clip(path: Path, profile: dict, frames: int, make) -> None:
    """`make(i)` gives frame i, as a picture (numpy array) or as a frame from video_frame()."""
    from fractions import Fraction

    import av

    name = encoder()
    rate = Fraction(1, profile["fps"])
    with av.open(str(path), "w") as out:
        stream = out.add_stream(name, rate=profile["fps"])
        context = stream.codec_context
        context.width, context.height, context.pix_fmt = profile["width"], profile["height"], "yuv420p"
        context.options = {"g": str(profile["fps"]), **({"preset": "veryfast"} if name == "libx264" else {})}
        if name != "libx264":
            stream.bit_rate = 8_000_000
        for i in range(frames):
            frame = make(i)
            if not isinstance(frame, av.VideoFrame):
                frame = video_frame(frame)
            frame.pts, frame.time_base = i, rate
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def script() -> str:
    """SHA-256 of this file: another version of the benchmark makes other clips and scores."""
    return sha256(Path(__file__))


class Clips:
    """The folder of clips. A clip whose file still has the SHA-256 recorded for the same version
    of this script, profile, seed and encoder is used again instead of being written anew."""

    def __init__(self, folder: Path, profile_name: str, seed: int):
        self.folder = folder
        self.key = {"format": FORMAT, "script": script(), "profile": profile_name, "seed": seed, "encoder": encoder()}
        self.manifest = folder / "manifest.json"
        self.known: dict[str, str] = {}
        try:
            saved = json.loads(self.manifest.read_text(encoding="utf-8"))
            if {k: saved.get(k) for k in self.key} == self.key:
                self.known = dict(saved["clips"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.made = self.reused = 0

    def get(self, name: str, profile: dict, frames: int, make) -> tuple[Path, str]:
        path = self.folder / f"{name}.mp4"
        if name in self.known and path.is_file() and sha256(path) == self.known[name]:
            self.reused += 1
        else:
            if path.is_symlink():  # write a file of our own, never through a link someone left here
                path.unlink()
            write_clip(path, profile, frames, make)
            self.known[name] = sha256(path)
            self.made += 1
        return path, self.known[name]

    def save(self) -> None:
        if self.manifest.is_symlink():
            self.manifest.unlink()
        self.manifest.write_text(json.dumps({**self.key, "clips": self.known}, indent=2) + "\n", encoding="utf-8")


def event_start(seed: int, case: str, trial: int, total: int, fps: int, length: int) -> int:
    """First frame of an event, the same for the same seed, at least two seconds from either end."""
    rng = random.Random(f"{seed}/{case}/{trial}")
    return rng.randrange(2 * fps, total - 2 * fps - length + 1)


# --- what the model would see -----------------------------------------------------------------


def region_colour(jpeg: bytes, region) -> tuple[float, float, float]:
    """Mean colour of a region, leaving out a margin of a tenth that scaling and JPEG blur."""
    import numpy as np
    from PIL import Image

    rgb = np.asarray(Image.open(io.BytesIO(jpeg)).convert("RGB"), dtype=np.float32)
    left, top, right, bottom = region
    mx, my = (right - left) * 0.1, (bottom - top) * 0.1
    mean = rgb[region_slice(rgb.shape, (left + mx, top + my, right - mx, bottom - my))].reshape(-1, 3).mean(axis=0)
    return float(mean[0]), float(mean[1]), float(mean[2])


def nearest(colour: tuple[float, float, float]) -> str:
    return min(COLOURS, key=lambda name: sum((a - b) ** 2 for a, b in zip(colour, COLOURS[name])))


def shows(jpeg: bytes, look: list[tuple[tuple, str]]) -> bool:
    """A look is a list of (region, colour name); the image shows it when every region has it."""
    return all(nearest(region_colour(jpeg, region)) == colour for region, colour in look)


def deliver(path: Path, times: list[float], settings) -> list:
    """The frames watch_file would send for these moments (seconds and JPEG)."""
    from reel_lens.reader import extract_frames

    return extract_frames(path, times, settings.frame_max_side)


def check_clip(path: Path, name: str, moments: list[tuple[float, list]], settings) -> None:
    """Each (seconds, look) must show that look, or the clip is not what the case assumes."""
    for seconds, look in moments:
        got = deliver(path, [seconds], settings)
        if len(got) != 1 or not shows(got[0].jpeg, look):
            seen = {str(region): nearest(region_colour(got[0].jpeg, region)) for region, _ in look} if got else None
            raise InvalidClip(f"{name}: the frame at {seconds:.3f} s should show {look}, it shows {seen}")


def choose_times(path: Path, duration: float, settings) -> tuple[list[float], bool]:
    """The moments watch_file would send, and whether scene selection chose them."""
    from reel_lens.frames import auto_frame_count
    from reel_lens.server import _frame_times

    times, note = _frame_times(path, duration, auto_frame_count(duration), True, settings, False)
    return times, note is not None


def select(path: Path, settings) -> tuple[float, list, bool, float, bool]:
    """Duration, the delivered frames, whether scene selection chose them, selection time in ms,
    and whether its scan can have run out of time. The selection doesn't say so itself when the
    keyframes it then looks at are a second apart, as in these clips, but it took at least that long."""
    from reel_lens.frames import SCAN_SECONDS
    from reel_lens.reader import probe

    duration = probe(path).duration
    started = time.perf_counter()
    times, by_scene = choose_times(path, duration, settings)
    elapsed = (time.perf_counter() - started) * 1000
    timed_out = elapsed >= SCAN_SECONDS * 1000
    return duration, deliver(path, times, settings), by_scene, elapsed, timed_out


# --- cases ------------------------------------------------------------------------------------


def run_brief(name: str, profile: dict, seed: int, clips: Clips, settings) -> dict:
    colour, length = BRIEF[name]
    fps = profile["fps"]
    total = profile["long"] * fps
    normal, event = video_frame(picture(profile)), video_frame(picture(profile, colour))
    shown, frames, extra, by_scene, timeouts, select_ms, hashes = 0, [], [], 0, 0, [], {}
    for trial in range(profile["trials"]):
        start = event_start(seed, name, trial, total, fps, length)
        clip = f"{name}-{trial}"
        path, hashes[clip] = clips.get(clip, profile, total, lambda i: event if start <= i < start + length else normal)
        inside, outside = (start + length / 2) / fps, (start - fps / 2) / fps
        check_clip(path, clip, [(inside, [(BOX, colour)]), (outside, [(BOX, "red")])], settings)
        _, delivered, scenes, ms, timed_out = select(path, settings)
        hit = any(shows(frame.jpeg, [(BOX, colour)]) for frame in delivered)
        shown += hit
        frames.append(len(delivered))
        extra.append(max(0, len(delivered) - 1 - hit))  # the picture, and the event if it is shown
        by_scene += scenes
        timeouts += timed_out
        select_ms.append(ms)
    return {
        "kind": "brief", "better": "higher", "score": shown / profile["trials"], "shown": shown,
        "trials": profile["trials"], "frames": statistics.fmean(frames),
        "extra": statistics.fmean(extra), "by_scene": by_scene, "timeouts": timeouts,
        "select_ms": round(statistics.median(select_ms), 1), "clips": hashes,
    }


def run_states(name: str, profile: dict, clips: Clips, settings, total: int, make, states: list) -> dict:
    """`states` is a list of (seconds where the clip shows it, look); each must be delivered."""
    path, digest = clips.get(name, profile, total, make)
    check_clip(path, name, states, settings)
    _, delivered, scenes, ms, timed_out = select(path, settings)
    shown = sum(any(shows(frame.jpeg, look) for frame in delivered) for _, look in states)
    return {
        "kind": "states", "better": "higher", "score": shown / len(states), "shown": shown,
        "states": len(states), "frames": len(delivered), "extra": max(0, len(delivered) - max(1, shown)),
        "by_scene": int(scenes), "timeouts": int(timed_out), "select_ms": round(ms, 1),
        "clips": {name: digest},
    }


def change_case(name: str, profile: dict, seed: int, clips: Clips, settings) -> dict:
    second = CHANGES[name]
    total = profile["short"] * profile["fps"]
    first, then = video_frame(picture(profile)), video_frame(picture(profile, second))
    seconds = profile["short"]
    states = [(seconds / 4, [(BOX, "red")]), (seconds * 3 / 4, [(BOX, second)])]
    return run_states(name, profile, clips, settings, total, lambda i: first if i < total // 2 else then, states)


def dialog_case(name: str, profile: dict, seed: int, clips: Clips, settings) -> dict:
    """A screen recording: a dialog appears, then its first line gets shorter."""
    total = profile["short"] * profile["fps"]
    screen = video_frame(picture(profile))
    before, after = video_frame(dialog(profile, LINES[0][2])), video_frame(dialog(profile, SHORTER))
    third = total // 3
    seconds = profile["short"]
    states = [
        (seconds / 6, [(DIALOG_BLANK, "red")]),
        (seconds / 2, [(DIALOG_BLANK, "white"), (CHANGED, "dark")]),
        (seconds * 5 / 6, [(DIALOG_BLANK, "white"), (CHANGED, "white")]),
    ]
    return run_states(name, profile, clips, settings, total,
                      lambda i: screen if i < third else before if i < 2 * third else after, states)


def drift_case(name: str, profile: dict, seed: int, clips: Clips, settings) -> dict:
    """The box drifts from red to green at equal brightness: start and end must both be shown."""
    import numpy as np

    total = profile["short"] * profile["fps"]
    red, green = np.array(COLOURS["red"], np.float32), np.array(COLOURS["green"], np.float32)

    def make(i):
        image = picture(profile)
        image[region_slice(image.shape, BOX)] = np.rint(red + (green - red) * i / (total - 1)).astype(np.uint8)
        return image

    seconds = profile["short"]
    states = [(seconds * 0.02, [(BOX, "red")]), (seconds * 0.98, [(BOX, "green")])]
    return run_states(name, profile, clips, settings, total, make, states)


def run_cost(name: str, profile: dict, clips: Clips, settings, total: int, make, checks: list) -> dict:
    """Nothing new happens after the opening, so fewer frames are better."""
    path, digest = clips.get(name, profile, total, make)
    check_clip(path, name, checks, settings)
    _, delivered, scenes, ms, timed_out = select(path, settings)
    return {
        "kind": "cost", "better": "lower", "score": len(delivered), "frames": len(delivered),
        "by_scene": int(scenes), "timeouts": int(timed_out), "select_ms": round(ms, 1), "clips": {name: digest},
    }


def noise_case(name: str, profile: dict, seed: int, clips: Clips, settings) -> dict:
    import numpy as np

    rng = np.random.default_rng(seed)
    base = picture(profile).astype(np.int16)
    total = profile["short"] * profile["fps"]
    return run_cost(name, profile, clips, settings, total,
                    lambda i: np.clip(base + rng.normal(0, 4, base.shape), 0, 255).astype(np.uint8),
                    [(profile["short"] / 2, [(BOX, "red")])])


# Size of the pointer as a share of the picture's width and height, and the smallest size in pixels.
POINTERS = {
    # 12 by 18 pixels at 1080p, an arrow at 100 % display scaling (4 by 6 at 640 by 360): between
    # two samples 0.04 % of the thumbnail changes, within the 0.02-0.05 % that CLAUDE.md gives for
    # a mouse pointer in self-made screen recordings
    "pointer": ((0.00625, 0.0167), (1, 2)),
    # 21 by 33 pixels at 1080p, about 175 % display scaling (7 by 11 at 640 by 360): 0.10 %, just
    # above NEAR_DUPLICATE
    "pointer_large": ((0.011, 0.03), (2, 3)),
}


def pointer_size(name: str, profile: dict) -> tuple[int, int]:
    (wide, high), (least_wide, least_high) = POINTERS[name]
    return max(least_wide, round(profile["width"] * wide)), max(least_high, round(profile["height"] * high))


def pointer_case(name: str, profile: dict, seed: int, clips: Clips, settings) -> dict:
    """A small dark pointer crosses the picture, as a mouse pointer in a screen recording does."""
    total = profile["short"] * profile["fps"]
    width, height = profile["width"], profile["height"]
    size = pointer_size(name, profile)

    def make(i):
        image = picture(profile)
        x, y = int(width * 0.05 + (width * 0.85) * i / total), int(height * 0.22)
        image[y : y + size[1], x : x + size[0]] = 0
        return image

    return run_cost(name, profile, clips, settings, total, make, [(profile["short"] / 2, [(BOX, "red")])])


def fade_case(name: str, profile: dict, seed: int, clips: Clips, settings) -> dict:
    """Black for 0.3 s, a fade in over a second, then the picture."""
    import numpy as np

    fps = profile["fps"]
    total = profile["short"] * fps
    full = picture(profile).astype(np.float32)

    def make(i):
        k = min(1.0, max(0.0, (i - 0.3 * fps) / fps))
        return np.rint(full * k).astype(np.uint8)

    return run_cost(name, profile, clips, settings, total, make, [(profile["short"] / 2, [(BOX, "red")])])


LARGE_CLIP = {"width": 1920, "height": 1080, "seconds": 21}  # 5 % over FULL_SCAN_PIXELS at 30 fps
LARGE_STATES = [(0.0, "red"), (12.0, "white"), (13.0, "dark")]  # (start in seconds, box colour)


def large_case(name: str, profile: dict, seed: int, clips: Clips, settings) -> dict:
    """Three states in a clip large and long enough that scene selection leaves out the frames no
    other frame needs. The middle state lasts one second, from one keyframe to the next: a scan with
    wider steps loses it, and so do evenly spaced frames (5 in 21 s, at 2.1, 6.3, 10.5, 14.7 and
    18.9 s), which a selection that falls back to them delivers."""
    from reel_lens.frames import FULL_SCAN_PIXELS

    large = {**profile, "width": LARGE_CLIP["width"], "height": LARGE_CLIP["height"]}
    total = LARGE_CLIP["seconds"] * large["fps"]
    if total * large["width"] * large["height"] <= FULL_SCAN_PIXELS:
        raise InvalidClip(f"{name}: the clip is too small, scene selection would look at every frame")
    looks = {colour: video_frame(picture(large, colour)) for _, colour in LARGE_STATES}
    starts = [start for start, _ in LARGE_STATES]
    ends = [*starts[1:], LARGE_CLIP["seconds"]]

    def make(i):
        return looks[next(colour for (_, colour), end in zip(LARGE_STATES, ends) if i / large["fps"] < end)]

    states = [((start + end) / 2, [(BOX, colour)]) for (start, colour), end in zip(LARGE_STATES, ends)]
    return run_states(name, large, clips, settings, total, make, states)


def pan_case(name: str, profile: dict, seed: int, clips: Clips, settings) -> dict:
    """A camera pan over texture: every moment differs, so the frames should cover all of it.
    The score is the longest stretch without a delivered frame, as a share of the clip."""
    import numpy as np

    rng = np.random.default_rng(seed)
    width, height, seconds = profile["pan"]
    small = {**profile, "width": width, "height": height}
    total = seconds * profile["fps"]
    texture = rng.integers(0, 256, (height, width + 2 * total, 3), dtype=np.uint8)
    path, digest = clips.get(name, small, total, lambda i: np.ascontiguousarray(texture[:, 2 * i : 2 * i + width]))
    duration, delivered, scenes, ms, timed_out = select(path, settings)
    edges = [0.0, *sorted(frame.seconds for frame in delivered), duration]
    gap = max(b - a for a, b in zip(edges, edges[1:])) / duration
    return {
        "kind": "coverage", "better": "lower", "score": round(gap, 4), "frames": len(delivered),
        "by_scene": int(scenes), "timeouts": int(timed_out), "select_ms": round(ms, 1), "clips": {name: digest},
    }


CASES = {
    **{name: (lambda name: lambda *a: run_brief(name, *a))(name) for name in BRIEF},
    **{name: (lambda name: lambda *a: change_case(name, *a))(name) for name in CHANGES},
    "dialog_line": lambda *a: dialog_case("dialog_line", *a),
    "drift": lambda *a: drift_case("drift", *a),
    "large": lambda *a: large_case("large", *a),
    "noise": lambda *a: noise_case("noise", *a),
    **{name: (lambda name: lambda *a: pointer_case(name, *a))(name) for name in POINTERS},
    "fade": lambda *a: fade_case("fade", *a),
    "pan": lambda *a: pan_case("pan", *a),
}


def run(profile_name: str, seed: int, folder: Path | None = None) -> dict:
    import av
    import numpy

    import reel_lens
    import reel_lens.server  # noqa: F401  imported here, so that the first selection time leaves it out
    from reel_lens.config import Settings

    profile = PROFILES[profile_name]
    settings = Settings.from_env()
    with tempfile.TemporaryDirectory(prefix="reel-lens-bench-") as scratch:
        where = Path(folder or scratch)
        where.mkdir(parents=True, exist_ok=True)
        clips = Clips(where, profile_name, seed)
        cases = {name: case(profile, seed, clips, settings) for name, case in CASES.items()}
        clips.save()
    return {
        "benchmark": "scenes",
        "format": FORMAT,
        "profile": profile_name,
        "seed": seed,
        "script": script(),
        "environment": {
            "reel_lens": reel_lens.__version__,
            "pyav": av.__version__,
            "libavcodec": ".".join(str(v) for v in av.library_versions["libavcodec"]),
            "numpy": numpy.__version__,
            "python": platform.python_version(),
            "system": f"{platform.system()} {platform.machine()}",
            "cpus": os.cpu_count(),
            "encoder": encoder(),
            "frame_max_side": settings.frame_max_side,
        },
        "clips_made": clips.made,
        "clips_reused": clips.reused,
        "cases": cases,
    }


# --- comparison and output --------------------------------------------------------------------

SAME = ("benchmark", "format", "script", "profile", "seed")
SAME_ENVIRONMENT = ("encoder", "pyav", "libavcodec", "frame_max_side")


def compare(baseline: dict, result: dict) -> dict[str, str]:
    """Cases that got worse than in the baseline, with the reason. Times are not compared."""
    for key in SAME:
        if baseline.get(key) != result.get(key):
            raise NotComparable(f"{key} differs: baseline {baseline.get(key)!r}, now {result.get(key)!r}")
    for key in SAME_ENVIRONMENT:
        old, new = baseline["environment"].get(key), result["environment"].get(key)
        if old != new:
            raise NotComparable(f"{key} differs: baseline {old!r}, now {new!r}")
    other_clips = sorted(
        name for name, old in baseline["cases"].items()
        if name in result["cases"] and old.get("clips") != result["cases"][name].get("clips")
    )
    if other_clips:
        raise NotComparable(
            f"the clips of {', '.join(other_clips)} differ from the baseline's; measure both with the same --clips folder"
        )
    slow = sorted({name for run in (baseline, result) for name, case in run["cases"].items() if case.get("timeouts")})
    if slow:
        raise NotComparable(
            f"the scene scan can have run out of time in {', '.join(slow)} and looked at a part by its keyframes only; "
            "that depends on how busy this computer is: run both again when it is idle"
        )
    fell_back = sorted(
        name for name, old in baseline["cases"].items()
        if name in result["cases"] and old.get("by_scene") != result["cases"][name].get("by_scene")
    )
    if fell_back:
        raise NotComparable(
            f"scene selection was used in a different number of clips in {', '.join(fell_back)} than in the "
            "baseline, so the scores compare two methods; look at the frames of those cases yourself"
        )
    worse = {}
    for name, old in baseline["cases"].items():
        new = result["cases"].get(name)
        if new is None:
            worse[name] = "missing from this run"
            continue
        if old["better"] == "higher":
            got_worse = new["score"] < old["score"] - 1e-9
        else:
            got_worse = new["score"] > old["score"] + 1e-9
        if got_worse:
            worse[name] = f"score {new['score']:g}, baseline {old['score']:g} ({old['better']} is better)"
        elif "extra" in old and new.get("extra", float("inf")) > old["extra"] + 1e-9:
            worse[name] = f"{new.get('extra', '?')} extra frames, baseline {old['extra']:g}"
    return worse


def describe(case: dict) -> str:
    extra = f", +{case['extra']:.3g}" if case.get("extra") else ""
    if case["kind"] == "brief":
        return f"shown {case['shown']}/{case['trials']}{extra}"
    if case["kind"] == "states":
        return f"states {case['shown']}/{case['states']}{extra}"
    if case["kind"] == "cost":
        return f"{case['frames']} frames"
    return f"longest gap {case['score']:.0%}"


def table(result: dict, baseline: dict | None, worse: dict[str, str]) -> str:
    env = result["environment"]
    lines = [
        f"scene benchmark, profile {result['profile']}, seed {result['seed']}: reel-lens {env['reel_lens']}, "
        f"PyAV {env['pyav']}, {env['encoder']}, {env['system']}, {env['cpus']} CPUs; "
        f"clips made {result['clips_made']}, reused {result['clips_reused']}",
        f"{'case':15} {'result':18} {'frames':>6} {'by scene':>8} {'select ms':>9}"
        + (f"  {'baseline':18} {'frames':>6}" if baseline else ""),
    ]
    for name, case in result["cases"].items():
        row = f"{name:15} {describe(case):18} {case['frames']:>6.3g} {case['by_scene']:>8} {case['select_ms']:>9.1f}"
        if baseline:
            old = baseline["cases"].get(name)
            row += f"  {describe(old):18} {old['frames']:>6.3g}" if old else f"  {'-':18} {'-':>6}"
            row += "  WORSE" if name in worse else ""
        lines.append(row)
    if baseline:
        for name in worse:
            if name not in result["cases"]:
                lines.append(f"{name:15} {'-':18}  WORSE")
        old_frames = sum(c["frames"] for c in baseline["cases"].values())
        new_frames = sum(c["frames"] for c in result["cases"].values())
        lines.append(f"frames in all cases: {new_frames:g}, baseline {old_frames:g}")
        lines.append(f"{len(worse)} case(s) got worse" if worse else "no case got worse than the baseline")
    slow = [name for name, case in result["cases"].items() if case.get("timeouts")]
    if slow:
        lines.append(f"warning: the scene scan can have run out of time in {', '.join(slow)}; no baseline can be compared with this run")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--profile", choices=sorted(PROFILES), default="full")
    parser.add_argument("--seed", type=int, default=7, help="places the brief events and the noise (default 7)")
    parser.add_argument("--json", type=Path, help="write the result to this file")
    parser.add_argument("--baseline", type=Path, help="a result to compare with; exit 1 if a case got worse")
    parser.add_argument("--clips", type=Path, help="keep the clips in this folder and reuse them in the next run")
    args = parser.parse_args(argv)

    try:
        baseline = None
        if args.baseline:
            try:
                baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
                if not isinstance(baseline.get("environment"), dict) or not isinstance(baseline.get("cases"), dict):
                    raise ValueError("no environment or cases")
            except (OSError, ValueError, AttributeError) as exc:
                raise NotComparable(f"the baseline {args.baseline.name} can't be read: {exc}") from exc
        result = run(args.profile, args.seed, args.clips)
    except (InvalidClip, NotComparable) as exc:
        print(f"bench_scenes: {exc}", file=sys.stderr)
        return 2
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    try:
        worse = compare(baseline, result) if baseline else {}
    except NotComparable as exc:
        print(table(result, None, {}))
        print(f"bench_scenes: {exc}", file=sys.stderr)
        return 2
    print(table(result, baseline, worse))
    for name, reason in worse.items():
        print(f"  {name}: {reason}")
    return 1 if worse else 0


if __name__ == "__main__":
    sys.exit(main())
