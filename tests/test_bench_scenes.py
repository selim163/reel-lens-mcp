"""scripts/bench_scenes.py: the benchmark of how well the still frames show what happens.

The benchmark is only useful if it measures what the model receives and notices when that gets
worse. These tests run its quick profile on self-made clips, check its own clip check, and check
that the comparison with a baseline flags a worse frame choice and nothing else.
"""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("bench_scenes", ROOT / "scripts" / "bench_scenes.py")
bench = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bench)

CASES = {"flash1", "flash2", "flash5", "flash15", "colour_flash5", "colour_change", "luma_change", "noise", "pan"}


@pytest.fixture(scope="module")
def quick(tmp_path_factory):
    """One quick run with the real frame choice, kept as JSON for the comparison tests."""
    path = tmp_path_factory.mktemp("bench") / "quick.json"
    assert bench.main(["--profile", "quick", "--json", str(path)]) == 0
    return path, json.loads(path.read_text(encoding="utf-8"))


def test_a_run_reports_every_case_with_its_direction(quick):
    _, result = quick
    assert result["benchmark"] == "scenes"
    assert result["profile"] == "quick"
    assert set(result["cases"]) == CASES
    for name, case in result["cases"].items():
        assert case["better"] in ("higher", "lower"), name
        assert case["frames"] >= 1, name
        assert case["select_ms"] >= 0, name
    for name in ("flash1", "flash2", "flash5", "flash15", "colour_flash5"):
        case = result["cases"][name]
        assert case["kind"] == "brief" and case["trials"] == 1
        assert 0 <= case["shown"] <= case["trials"]
        assert case["score"] == case["shown"] / case["trials"]
    for name in ("colour_change", "luma_change"):
        case = result["cases"][name]
        assert case["kind"] == "states" and case["states"] == 2
        assert case["score"] == case["shown"] / case["states"]
    assert result["cases"]["noise"]["score"] == result["cases"]["noise"]["frames"]
    assert 0 < result["cases"]["pan"]["score"] <= 1
    environment = result["environment"]
    assert environment["encoder"] in ("libx264", "mpeg4")
    assert environment["frame_max_side"] >= 256


def test_the_same_code_is_no_regression_of_itself(quick, capsys):
    path, _ = quick
    assert bench.main(["--profile", "quick", "--baseline", str(path)]) == 0
    out = capsys.readouterr().out
    assert "no case got worse" in out
    for name in CASES:
        assert name in out


def test_a_worse_frame_choice_is_flagged(quick, monkeypatch, capsys):
    """Only the first moment, as a broken scene selection might return: the darker second half of
    a clip and the rest of a pan are missing, so the comparison must fail. The noise clip then
    uses fewer frames, which is better and must not count against it."""
    path, _ = quick
    monkeypatch.setattr(bench, "choose_times", lambda media, duration, settings: ([0.0], True))
    sabotaged = path.with_name("sabotaged.json")
    assert bench.main(["--profile", "quick", "--baseline", str(path), "--json", str(sabotaged)]) == 1
    out = capsys.readouterr().out
    assert "WORSE" in out
    worse = {line.split()[0] for line in out.splitlines() if line.rstrip().endswith("WORSE")}
    assert {"luma_change", "pan"} <= worse
    assert "noise" not in worse
    # Every brief event starts two seconds or more into its clip, so the opening frame shows none.
    cases = json.loads(sabotaged.read_text(encoding="utf-8"))["cases"]
    assert all(case["shown"] == 0 for case in cases.values() if case["kind"] == "brief")


def test_every_event_counts_as_shown_when_every_frame_is_delivered(monkeypatch, tmp_path):
    """The other end of the scale: with one moment per frame, every event and state is in the
    images, so the scores must reach their best values."""

    def every_frame(media, duration, settings):
        fps = bench.PROFILES["quick"]["fps"]
        return [(i + 0.5) / fps for i in range(int(duration * fps))], True

    monkeypatch.setattr(bench, "choose_times", every_frame)
    # Shorter clips: the scale does not depend on their length, and this keeps the test fast.
    monkeypatch.setitem(bench.PROFILES, "quick", {**bench.PROFILES["quick"], "brief_seconds": 6, "seconds": 6})
    result = bench.run("quick", seed=7, folder=tmp_path)
    for name, case in result["cases"].items():
        if case["kind"] in ("brief", "states"):
            assert case["score"] == 1, name
    assert result["cases"]["pan"]["score"] < 0.01


def test_a_clip_that_does_not_show_its_event_stops_the_run(monkeypatch, tmp_path):
    """The clip check decodes a frame inside and outside every event. If the generator no longer
    draws the event, the benchmark must stop instead of reporting every event as missed."""
    real = bench.picture
    monkeypatch.setattr(bench, "picture", lambda profile, box: real(profile, bench.RED))
    with pytest.raises(bench.InvalidClip, match="flash1"):
        bench.run("quick", seed=7, folder=tmp_path)
    assert bench.main(["--profile", "quick"]) == 2


def test_event_positions_follow_the_seed_and_stay_off_the_edges():
    fps, total, length = 30, 600, 5
    starts = [bench.event_start(7, "flash5", trial, total, fps, length) for trial in range(50)]
    assert starts == [bench.event_start(7, "flash5", trial, total, fps, length) for trial in range(50)]
    assert starts != [bench.event_start(8, "flash5", trial, total, fps, length) for trial in range(50)]
    assert all(2 * fps <= s and s + length <= total - 2 * fps for s in starts)
    assert len(set(starts)) > 10


def test_the_comparison_follows_each_case_direction():
    def result(**scores):
        cases = {
            name: {"kind": "x", "better": better, "score": score}
            for name, (better, score) in scores.items()
        }
        return {"benchmark": "scenes", "format": bench.FORMAT, "profile": "quick", "seed": 7,
                "environment": {"encoder": "libx264"}, "cases": cases}

    base = result(a=("higher", 0.5), b=("lower", 4), c=("higher", 1.0))
    assert bench.compare(base, base) == {}
    same_but_slower = result(a=("higher", 0.5), b=("lower", 4), c=("higher", 1.0))
    for case in same_but_slower["cases"].values():
        case["select_ms"] = 10_000
    assert bench.compare(base, same_but_slower) == {}
    better = result(a=("higher", 1.0), b=("lower", 2), c=("higher", 1.0))
    assert bench.compare(base, better) == {}
    worse = result(a=("higher", 1 / 3), b=("lower", 5), c=("higher", 1.0))
    assert set(bench.compare(base, worse)) == {"a", "b"}
    missing = result(a=("higher", 0.5), b=("lower", 4))
    assert set(bench.compare(base, missing)) == {"c"}
    for key, value in (("profile", "full"), ("seed", 8), ("format", bench.FORMAT + 1)):
        other = result(a=("higher", 0.5), b=("lower", 4), c=("higher", 1.0))
        other[key] = value
        with pytest.raises(bench.NotComparable, match=key):
            bench.compare(base, other)
    other = result(a=("higher", 0.5), b=("lower", 4), c=("higher", 1.0))
    other["environment"]["encoder"] = "mpeg4"
    with pytest.raises(bench.NotComparable, match="encoder"):
        bench.compare(base, other)


def test_moments_are_chosen_as_watch_file_chooses_them(monkeypatch, tmp_path):
    """The benchmark measures the server's own choice: scene selection on, the default count."""
    from reel_lens import server
    from reel_lens.config import Settings
    from reel_lens.frames import auto_frame_count

    calls = []

    def record(path, duration, count, scenes, settings):
        calls.append((path, duration, count, scenes))
        return [1.0], "picked where the picture changes"

    monkeypatch.setattr(server, "_frame_times", record)
    settings = Settings.from_env()
    clip = tmp_path / "clip.mp4"
    assert bench.choose_times(clip, 60.0, settings) == ([1.0], True)
    assert calls == [(clip, 60.0, auto_frame_count(60.0), True)]
    monkeypatch.setattr(server, "_frame_times", lambda *args: ([2.0], None))
    assert bench.choose_times(clip, 60.0, settings) == ([2.0], False)
