"""Benchmark: how well do the still frames show what happens in a video?

Makes self-made clips whose events are known (flashes of 1 to 15 frames, colour changes of
equal brightness, a change in brightness, sensor noise, a pan), chooses the moments exactly as
`watch_file` does (scene selection with its fallback, the default number of frames) and then
looks at the JPEG images the model would receive: an event counts as shown only when one of them
shows it. Before that, every clip is checked: a frame taken inside each event must show it and
one taken outside must not, or the run stops (exit 2) instead of reporting misses.

    uv run python scripts/bench_scenes.py                         # table
    uv run python scripts/bench_scenes.py --json new.json         # and the result as JSON
    uv run python scripts/bench_scenes.py --baseline main.json    # exit 1 if a case got worse

Each case has a score and a direction (higher or lower is better). The comparison with a
baseline looks at the scores only; selection times are wall-clock times of this computer and
are reported, never compared. Runs offline and needs no Whisper model. The full profile took
77 s on four CPU cores; `--profile quick` makes smaller and fewer clips (3 s) for a quick look
and for the tests.
"""

from __future__ import annotations

import argparse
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

FORMAT = 1

# width and height of the clips, frames per second, length of a clip with a brief event, clips
# per brief event, length of every other clip (seconds)
PROFILES = {
    "full": {"width": 640, "height": 360, "fps": 30, "brief_seconds": 60, "trials": 6, "seconds": 12},
    "quick": {"width": 160, "height": 96, "fps": 30, "brief_seconds": 20, "trials": 1, "seconds": 8},
}

GREY = (128, 128, 128)
RED = (200, 60, 60)  # the same brightness as GREEN: BT.601 luma about 102
GREEN = (60, 131, 60)
DARK = (40, 40, 40)
WHITE = (250, 250, 250)
COLOURS = {"red": RED, "green": GREEN, "dark": DARK, "white": WHITE}
BOX = (0.25, 0.3, 0.75, 0.85)  # where events happen: left, top, right, bottom as fractions
TOLERANCE = 35  # largest difference per channel between the box's mean colour and the colour

# name: colour of the box during the event, frames the event lasts
BRIEF = {
    "flash1": ("white", 1),
    "flash2": ("white", 2),
    "flash5": ("white", 5),
    "flash15": ("white", 15),
    "colour_flash5": ("green", 5),
}
# name: colour of the box in the second half (the first half is red)
STATES = {"colour_change": "green", "luma_change": "dark"}


class InvalidClip(Exception):
    """A generated clip does not show what it should; its results would mean nothing."""


class NotComparable(Exception):
    """Two results come from different settings and can't be compared case by case."""


# --- clips ------------------------------------------------------------------------------------


def encoder() -> str:
    import av

    return "libx264" if "libx264" in av.codecs_available else "mpeg4"


def picture(profile: dict, box: tuple[int, int, int]):
    """Grey picture with a dark bar (so no frame is blank) and the event box in `box`."""
    import numpy as np

    width, height = profile["width"], profile["height"]
    image = np.full((height, width, 3), GREY, np.uint8)
    image[int(height * 0.08) : int(height * 0.2), int(width * 0.06) : int(width * 0.6)] = 30
    left, top, right, bottom = BOX
    image[int(height * top) : int(height * bottom), int(width * left) : int(width * right)] = box
    return image


def video_frame(image):
    """A frame ready for the encoder. Clips that repeat two pictures convert each of them once,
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
        stream.width, stream.height, stream.pix_fmt = profile["width"], profile["height"], "yuv420p"
        stream.options = {"g": str(profile["fps"]), **({"preset": "veryfast"} if name == "libx264" else {})}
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


def event_start(seed: int, case: str, trial: int, total: int, fps: int, length: int) -> int:
    """First frame of an event, the same for the same seed, at least two seconds from either end."""
    rng = random.Random(f"{seed}/{case}/{trial}")
    return rng.randrange(2 * fps, total - 2 * fps - length + 1)


# --- what the model would see -----------------------------------------------------------------


def box_colour(jpeg: bytes) -> tuple[float, float, float]:
    """Mean colour inside the event box, leaving out a margin that scaling and JPEG blur."""
    import numpy as np
    from PIL import Image

    rgb = np.asarray(Image.open(io.BytesIO(jpeg)).convert("RGB"), dtype=np.float32)
    height, width = rgb.shape[:2]
    left, top, right, bottom = BOX
    mx, my = (right - left) * 0.1, (bottom - top) * 0.1
    region = rgb[int(height * (top + my)) : int(height * (bottom - my)), int(width * (left + mx)) : int(width * (right - mx))]
    mean = region.reshape(-1, 3).mean(axis=0)
    return float(mean[0]), float(mean[1]), float(mean[2])


def shows(jpeg: bytes, colour: str) -> bool:
    return max(abs(a - b) for a, b in zip(box_colour(jpeg), COLOURS[colour])) < TOLERANCE


def images(path: Path, times: list[float], settings) -> list[bytes]:
    from reel_lens.frames import extract_frames

    return [frame.jpeg for frame in extract_frames(path, times, settings.frame_max_side)]


def check_clip(path: Path, name: str, moments: list[tuple[float, str]], settings) -> None:
    """Each (seconds, colour) must show that colour, or the clip is not what the case assumes."""
    for seconds, colour in moments:
        got = images(path, [seconds], settings)
        if len(got) != 1 or not shows(got[0], colour):
            seen = box_colour(got[0]) if got else None
            raise InvalidClip(f"{name}: the frame at {seconds:.3f} s should show {colour}, the box is {seen}")


def choose_times(path: Path, duration: float, settings) -> tuple[list[float], bool]:
    """The moments watch_file would send, and whether scene selection chose them."""
    from reel_lens.frames import auto_frame_count
    from reel_lens.server import _frame_times

    times, note = _frame_times(path, duration, auto_frame_count(duration), True, settings)
    return times, note is not None


def select(path: Path, settings) -> tuple[float, list[float], bool, float]:
    from reel_lens.frames import probe

    duration = probe(path).duration
    started = time.perf_counter()
    times, by_scene = choose_times(path, duration, settings)
    return duration, times, by_scene, (time.perf_counter() - started) * 1000


# --- cases ------------------------------------------------------------------------------------


def run_brief(name: str, profile: dict, seed: int, folder: Path, settings) -> dict:
    colour, length = BRIEF[name]
    fps = profile["fps"]
    total = profile["brief_seconds"] * fps
    normal, event = video_frame(picture(profile, RED)), video_frame(picture(profile, COLOURS[colour]))
    shown, frames, by_scene, select_ms = 0, [], 0, []
    for trial in range(profile["trials"]):
        start = event_start(seed, name, trial, total, fps, length)
        path = folder / f"{name}-{trial}.mp4"
        write_clip(path, profile, total, lambda i: event if start <= i < start + length else normal)
        check_clip(path, f"{name}-{trial}", [((start + length / 2) / fps, colour), ((start - fps / 2) / fps, "red")], settings)
        _, times, scenes, ms = select(path, settings)
        shown += any(shows(jpeg, colour) for jpeg in images(path, times, settings))
        frames.append(len(times))
        by_scene += scenes
        select_ms.append(ms)
    return {
        "kind": "brief",
        "better": "higher",
        "score": shown / profile["trials"],
        "shown": shown,
        "trials": profile["trials"],
        "frames": statistics.fmean(frames),
        "by_scene": by_scene,
        "select_ms": round(statistics.median(select_ms), 1),
    }


def run_states(name: str, profile: dict, seed: int, folder: Path, settings) -> dict:
    second = STATES[name]
    total = profile["seconds"] * profile["fps"]
    first, then = video_frame(picture(profile, RED)), video_frame(picture(profile, COLOURS[second]))
    path = folder / f"{name}.mp4"
    write_clip(path, profile, total, lambda i: first if i < total // 2 else then)
    states = ["red", second]
    seconds = profile["seconds"]
    check_clip(path, name, [(seconds / 4, "red"), (seconds * 3 / 4, second)], settings)
    _, times, scenes, ms = select(path, settings)
    delivered = images(path, times, settings)
    shown = sum(any(shows(jpeg, state) for jpeg in delivered) for state in states)
    return {
        "kind": "states",
        "better": "higher",
        "score": shown / len(states),
        "shown": shown,
        "states": len(states),
        "frames": len(times),
        "by_scene": int(scenes),
        "select_ms": round(ms, 1),
    }


def run_noise(name: str, profile: dict, seed: int, folder: Path, settings) -> dict:
    """A still picture with sensor noise: nothing happens, so fewer frames are better."""
    import numpy as np

    rng = np.random.default_rng(seed)
    base = picture(profile, RED).astype(np.int16)
    path = folder / f"{name}.mp4"
    write_clip(path, profile, profile["seconds"] * profile["fps"],
               lambda i: np.clip(base + rng.normal(0, 4, base.shape), 0, 255).astype(np.uint8))
    check_clip(path, name, [(profile["seconds"] / 2, "red")], settings)
    _, times, scenes, ms = select(path, settings)
    return {
        "kind": "static",
        "better": "lower",
        "score": len(times),
        "frames": len(times),
        "by_scene": int(scenes),
        "select_ms": round(ms, 1),
    }


def run_pan(name: str, profile: dict, seed: int, folder: Path, settings) -> dict:
    """A camera pan over texture: every moment differs, so the frames should cover all of it.
    The score is the longest stretch without a frame, as a share of the clip."""
    import numpy as np

    rng = np.random.default_rng(seed)
    total = profile["seconds"] * profile["fps"]
    width, height = profile["width"], profile["height"]
    texture = rng.integers(0, 256, (height, width + 2 * total, 3), dtype=np.uint8)
    path = folder / f"{name}.mp4"
    write_clip(path, profile, total, lambda i: np.ascontiguousarray(texture[:, 2 * i : 2 * i + width]))
    duration, times, scenes, ms = select(path, settings)
    edges = [0.0, *sorted(times), duration]
    gap = max(b - a for a, b in zip(edges, edges[1:])) / duration
    return {
        "kind": "coverage",
        "better": "lower",
        "score": round(gap, 4),
        "frames": len(times),
        "by_scene": int(scenes),
        "select_ms": round(ms, 1),
    }


def run(profile_name: str, seed: int, folder: Path | None = None) -> dict:
    import av
    import numpy

    import reel_lens
    from reel_lens.config import Settings

    import reel_lens.server  # noqa: F401  imported here, so that the first selection time leaves it out

    profile = PROFILES[profile_name]
    settings = Settings.from_env()
    with tempfile.TemporaryDirectory(prefix="reel-lens-bench-") as scratch:
        where = Path(folder or scratch)
        where.mkdir(parents=True, exist_ok=True)
        cases = {}
        for name in BRIEF:
            cases[name] = run_brief(name, profile, seed, where, settings)
        for name in STATES:
            cases[name] = run_states(name, profile, seed, where, settings)
        cases["noise"] = run_noise("noise", profile, seed, where, settings)
        cases["pan"] = run_pan("pan", profile, seed, where, settings)
    return {
        "benchmark": "scenes",
        "format": FORMAT,
        "profile": profile_name,
        "seed": seed,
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
        "cases": cases,
    }


# --- comparison and output --------------------------------------------------------------------


def compare(baseline: dict, result: dict) -> dict[str, str]:
    """Cases that got worse than in the baseline, with the reason. Times are not compared."""
    for key in ("benchmark", "format", "profile", "seed"):
        if baseline.get(key) != result.get(key):
            raise NotComparable(f"{key} differs: baseline {baseline.get(key)!r}, now {result.get(key)!r}")
    old_encoder, new_encoder = baseline["environment"].get("encoder"), result["environment"].get("encoder")
    if old_encoder != new_encoder:
        raise NotComparable(f"encoder differs: baseline {old_encoder!r}, now {new_encoder!r}")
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
    return worse


def describe(case: dict) -> str:
    if case["kind"] == "brief":
        return f"shown {case['shown']}/{case['trials']}"
    if case["kind"] == "states":
        return f"states {case['shown']}/{case['states']}"
    if case["kind"] == "static":
        return f"{case['frames']} frames"
    return f"longest gap {case['score']:.0%}"


def table(result: dict, baseline: dict | None, worse: dict[str, str]) -> str:
    env = result["environment"]
    lines = [
        f"scene benchmark, profile {result['profile']}, seed {result['seed']}: reel-lens {env['reel_lens']}, "
        f"PyAV {env['pyav']}, {env['encoder']}, {env['system']}, {env['cpus']} CPUs",
        f"{'case':15} {'result':18} {'frames':>6} {'by scene':>8} {'select ms':>9}" + ("  baseline" if baseline else ""),
    ]
    for name, case in result["cases"].items():
        row = f"{name:15} {describe(case):18} {case['frames']:>6g} {case['by_scene']:>8} {case['select_ms']:>9.1f}"
        if baseline:
            old = baseline["cases"].get(name)
            row += f"  {describe(old) if old else '-':18}" + ("  WORSE" if name in worse else "")
        lines.append(row)
    for name in worse:
        if name not in result["cases"]:
            lines.append(f"{name:15} {'-':18}  WORSE")
    if baseline:
        lines.append(f"{len(worse)} case(s) got worse" if worse else "no case got worse than the baseline")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--profile", choices=sorted(PROFILES), default="full")
    parser.add_argument("--seed", type=int, default=7, help="places the brief events (default 7)")
    parser.add_argument("--json", type=Path, help="write the result to this file")
    parser.add_argument("--baseline", type=Path, help="a result to compare with; exit 1 if a case got worse")
    parser.add_argument("--keep", type=Path, help="keep the clips in this folder instead of a temporary one")
    args = parser.parse_args(argv)

    baseline = json.loads(args.baseline.read_text(encoding="utf-8")) if args.baseline else None
    try:
        result = run(args.profile, args.seed, args.keep)
        worse = compare(baseline, result) if baseline else {}
    except (InvalidClip, NotComparable) as exc:
        print(f"bench_scenes: {exc}", file=sys.stderr)
        return 2
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(table(result, baseline, worse))
    for name, reason in worse.items():
        print(f"  {name}: {reason}")
    return 1 if worse else 0


if __name__ == "__main__":
    sys.exit(main())
