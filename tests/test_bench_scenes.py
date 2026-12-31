"""scripts/bench_scenes.py: the benchmark of how well the still frames show what happens.

The benchmark is only useful if it measures what the model receives, checks its own clips and
notices when the frame choice gets worse. These tests run its quick profile once on self-made
clips (recording every clip check and every clip's pictures on the way), measure again on the
same clips with the real choice, a broken one and one that delivers every frame, and check the
comparison with a baseline on its own.
"""

import importlib.util
import json
from pathlib import Path

import pytest
from conftest import quick as in_time

from reel_lens import frames as real_frames

ROOT = Path(__file__).resolve().parents[1]
SCAN_SECONDS = real_frames.SCAN_SECONDS  # as the server has it
_spec = importlib.util.spec_from_file_location("bench_scenes", ROOT / "scripts" / "bench_scenes.py")
bench = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bench)

BRIEF = {"flash1", "flash2", "flash5", "flash15", "colour_flash5"}
STATES = {"colour_change": 2, "luma_change": 2, "soft_change": 2, "dialog_line": 3, "drift": 2, "large": 3}
COST = {"noise", "pointer", "pointer_large", "fade"}
CASES = BRIEF | set(STATES) | COST | {"pan"}


@pytest.fixture(scope="module", autouse=True)
def in_this_process():
    """reader.py starts a process for each of these three, which would take half of the time here. That it
    gives the same is checked once, by test_the_reading_process_gives_the_same_frames.

    The scan has a minute here: past its 3 s on a slow computer, or on one that stands still, the benchmark
    rightly says that nothing can be compared. test_the_scan_of_the_largest_clip_is_done_in_time has the 3 s."""
    from reel_lens import frames, reader, server

    replaced = [(module, name, getattr(module, name)) for module, name in (
        (reader, "probe"), (server, "pick_scenes"), (reader, "extract_frames")
    )]
    with pytest.MonkeyPatch.context() as patch:
        for module, name, _ in replaced:
            patch.setattr(module, name, getattr(frames, name))
        patch.setattr(frames, "SCAN_SECONDS", 60.0)
        yield replaced


@pytest.fixture(scope="module")
def quick(tmp_path_factory):
    """One quick run with the real frame choice. Returns the clip folder, the result file, the
    result, every clip check as {clip: [(seconds, look)]} and every clip's frame maker."""
    folder = tmp_path_factory.mktemp("bench")
    checks, makers = {}, {}
    real_check, real_write = bench.check_clip, bench.write_clip

    def check(path, name, moments, settings):
        checks[name] = list(moments)
        return real_check(path, name, moments, settings)

    def write(path, profile, frames, make):
        makers[path.stem] = (profile, frames, make)
        return real_write(path, profile, frames, make)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(bench, "check_clip", check)
        patch.setattr(bench, "write_clip", write)
        path = folder / "quick.json"
        assert bench.main(["--profile", "quick", "--clips", str(folder / "clips"), "--json", str(path)]) == 0
    return folder / "clips", path, json.loads(path.read_text(encoding="utf-8")), checks, makers


def test_a_run_reports_every_case_with_its_direction(quick):
    _, _, result, _, _ = quick
    assert result["benchmark"] == "scenes" and result["profile"] == "quick"
    assert set(result["cases"]) == CASES
    assert (result["clips_made"], result["clips_reused"]) == (len(CASES), 0)
    for name, case in result["cases"].items():
        assert case["better"] == ("lower" if case["kind"] in ("cost", "coverage") else "higher"), name
        assert case["frames"] >= 1 and case["select_ms"] >= 0, name
        assert case["clips"] and all(len(digest) == 64 for digest in case["clips"].values()), name
        assert case["timeouts"] == 0, name
        # every quick clip is scanned in time, so scene selection chooses in all of them
        assert case["by_scene"] == case.get("trials", 1), name
    for name in BRIEF:
        case = result["cases"][name]
        assert case["kind"] == "brief" and case["trials"] == 1
        assert case["score"] == case["shown"] / case["trials"]
        assert case["extra"] == max(0, case["frames"] - 1 - case["shown"])  # the picture, and the event if shown
    for name, states in STATES.items():
        case = result["cases"][name]
        assert case["kind"] == "states" and case["states"] == states
        assert case["score"] == case["shown"] / case["states"]
        assert case["extra"] == max(0, case["frames"] - max(1, case["shown"]))
    for name in COST:
        assert result["cases"][name]["score"] == result["cases"][name]["frames"]
    assert 0 < result["cases"]["pan"]["score"] <= 1
    environment = result["environment"]
    assert environment["encoder"] in ("libx264", "mpeg4")
    assert environment["frame_max_side"] >= 256
    assert len(result["script"]) == 64


def test_every_clip_is_checked_inside_and_outside_its_events(quick):
    """A frame inside each event shows it and one outside shows the red box; every state of a
    states case and the picture of a cost case is checked. Only the pan has nothing to check."""
    _, _, result, checks, _ = quick
    for name in BRIEF:
        colour = bench.BRIEF[name][0]
        looks = [look for _, look in checks[f"{name}-0"]]
        assert looks == [[(bench.BOX, colour)], [(bench.BOX, "red")]], name
    for name, states in STATES.items():
        looks = [str(look) for _, look in checks[name]]
        assert len(looks) == len(set(looks)) == states, name
    for name in COST:
        assert [look for _, look in checks[name]] == [[(bench.BOX, "red")]], name
    assert set(checks) == {clip for case in result["cases"].values() for clip in case["clips"]} - {"pan"}


def test_clip_pictures_change_as_each_case_says(quick):
    import numpy as np

    makers = quick[4]

    def frame(name, i):
        _, frames, make = makers[name]
        picture = make(i if i >= 0 else frames + i)
        return picture.to_ndarray(format="rgb24") if hasattr(picture, "to_ndarray") else picture

    a, b = frame("noise", 0).astype(int), frame("noise", 1).astype(int)
    assert 4 < np.std(a - b) < 8  # two draws of noise with a standard deviation of 4
    assert np.array_equal(frame("pan", 1)[:, :-2], frame("pan", 0)[:, 2:])
    for name in bench.POINTERS:
        moved = np.any(frame(name, 0) != frame(name, 30), axis=2)
        assert 0 < moved.mean() < 0.005, name
        left = [np.flatnonzero(frame(name, i).max(axis=2).min(axis=0) == 0)[0] for i in (0, 30, -1)]
        assert left[0] < left[1] < left[2], name  # the pointer (black) moves to the right
        black = (frame(name, 0).max(axis=2) == 0).sum()
        assert black == np.prod(bench.pointer_size(name, makers[name][0])), name
    full = bench.PROFILES["full"]
    assert bench.pointer_size("pointer", full) == (4, 6)  # 12 by 18 at 1080p
    assert bench.pointer_size("pointer_large", full) == (7, 11)
    assert bench.pointer_size("pointer", makers["pointer"][0]) < bench.pointer_size("pointer_large", makers["pointer"][0])
    assert frame("fade", 0).max() == 0
    assert np.array_equal(frame("fade", -1), bench.picture(makers["fade"][0]))
    box = bench.region_slice(frame("drift", 0).shape, bench.BOX)
    assert tuple(frame("drift", 0)[box][0, 0]) == bench.COLOURS["red"]
    assert tuple(frame("drift", -1)[box][0, 0]) == bench.COLOURS["green"]
    red, green = np.array(bench.COLOURS["red"]), np.array(bench.COLOURS["green"])
    middle = makers["drift"][1] // 2
    assert np.array_equal(frame("drift", middle)[box][0, 0], np.rint(red + (green - red) * middle / (makers["drift"][1] - 1)))


def test_only_the_large_clip_is_scanned_without_the_frames_no_other_needs(quick):
    """`frames._scan_with` leaves them out above FULL_SCAN_PIXELS and from SKIP_MIN_RATE on. The
    middle state of the 1080p clip lasts one second, from a keyframe to the next one."""
    from reel_lens.frames import FULL_SCAN_PIXELS, SKIP_MIN_RATE

    makers = quick[4]
    assert {
        name for name, (profile, frames, _) in makers.items()
        if frames * profile["width"] * profile["height"] > FULL_SCAN_PIXELS and profile["fps"] >= SKIP_MIN_RATE
    } == {"large"}
    profile, frames, make = makers["large"]
    assert (profile["width"], profile["height"], profile["fps"], frames) == (1920, 1080, 30, 21 * 30)
    box = bench.region_slice((1080, 1920, 3), bench.BOX)

    def colour(i):  # the frames are YUV already, so their colours are near the palette's, not equal
        return bench.nearest(tuple(map(float, make(i).to_ndarray(format="rgb24")[box].reshape(-1, 3).mean(axis=0))))

    assert [colour(i) for i in (0, 359, 360, 389, 390, frames - 1)] == ["red", "red", "white", "white", "dark", "dark"]


def test_a_large_clip_that_would_be_scanned_in_full_stops_the_run(monkeypatch, tmp_path):
    """If the clip got too small, the case would measure the same way as the others."""
    from reel_lens.config import Settings

    monkeypatch.setitem(bench.LARGE_CLIP, "seconds", 20)  # exactly FULL_SCAN_PIXELS, not over it
    clips = bench.Clips(tmp_path, "quick", 7)
    with pytest.raises(bench.InvalidClip, match="too small"):
        bench.large_case("large", bench.PROFILES["quick"], 7, clips, Settings.from_env())
    assert not list(tmp_path.iterdir())  # stopped before it made the clip


def test_each_state_is_told_apart_from_the_others(quick):
    """A frame taken in one state of a states case shows that state's look and no other one,
    so a frame of the old dialog text never counts for the new one."""
    from reel_lens.config import Settings

    clips, _, _, checks, _ = quick
    settings = Settings.from_env()
    for name in STATES:
        moments = checks[name]
        for seconds, own in moments:
            (frame,) = bench.deliver(clips / f"{name}.mp4", [seconds], settings)
            assert [bench.shows(frame.jpeg, look) for _, look in moments] == [look == own for _, look in moments], name


def test_the_same_code_on_the_same_clips_is_no_regression_of_itself(quick, capsys):
    clips, path, result, _, _ = quick
    again = path.with_name("again.json")
    assert bench.main(["--profile", "quick", "--clips", str(clips), "--baseline", str(path), "--json", str(again)]) == 0
    out = capsys.readouterr().out
    assert f"clips made 0, reused {len(CASES)}" in out
    assert "no case got worse" in out
    for name in CASES:
        assert name in out
    second = json.loads(again.read_text(encoding="utf-8"))
    assert {n: c["score"] for n, c in second["cases"].items()} == {n: c["score"] for n, c in result["cases"].items()}


def test_the_reading_process_gives_the_same_frames(quick, in_this_process, monkeypatch):
    """Every video is read in a process of its own, for watch_file and for the benchmark."""
    from reel_lens import reader
    from reel_lens.config import Settings

    path, settings = quick[0] / "dialog_line.mp4", Settings.from_env()
    duration, frames, *how = bench.select(path, settings)
    asked, ask = [], reader._ask
    monkeypatch.setattr(reader, "_ask", lambda file, job, *rest: asked.append(job) or ask(file, job, *rest))
    for module, name, function in in_this_process:
        monkeypatch.setattr(module, name, function)
    its_duration, its_frames, *its_how = bench.select(path, settings)
    assert asked == ["probe", "pick_scenes", "extract_frames"]
    assert (its_duration, [f.jpeg for f in its_frames], its_how[0]) == (duration, [f.jpeg for f in frames], how[0])
    assert len(frames) == 3 and how[0]


def test_a_worse_frame_choice_is_flagged(quick, monkeypatch, capsys):
    """Only the opening moment, as a broken scene selection might return: the later states of the
    change cases and of the dialog, and the rest of the pan, are missing, so the comparison must
    fail. The cost cases then use fewer frames, which is better and must not count against it."""
    clips, path, _, _, _ = quick
    monkeypatch.setattr(bench, "choose_times", lambda media, duration, settings: ([0.0], True))
    sabotaged = path.with_name("sabotaged.json")
    assert bench.main(["--profile", "quick", "--clips", str(clips), "--baseline", str(path), "--json", str(sabotaged)]) == 1
    out = capsys.readouterr().out
    worse = {line.split()[0] for line in out.splitlines() if line.rstrip().endswith("WORSE")}
    assert {"luma_change", "soft_change", "dialog_line", "large", "pan"} <= worse
    assert not worse & COST
    # Every brief event starts two seconds or more into its clip, so the opening frame shows none.
    cases = json.loads(sabotaged.read_text(encoding="utf-8"))["cases"]
    assert all(cases[name]["shown"] == 0 for name in BRIEF)


EXTRA_MOMENT = 1.37


def test_one_frame_that_shows_nothing_new_counts_against_every_case(quick, monkeypatch, capsys):
    """A change that adds one frame to every clip, 1.37 s in, where no brief event is (they start two
    seconds in at the earliest). Where it shows nothing new, the case must get worse even though no
    hit is lost. Where it shows a state the baseline missed, that is a hit: the case is worse only if
    another frame is now not needed (the trade the docstring of bench_scenes.py describes). The moment
    lies on no grid the selection uses (quarter seconds, keyframes, 4 to 12 evenly spaced slices of these
    lengths), so it is never a frame that was chosen already; with PyAV 14.1 the pointer clip's choice
    included 1.0 s, and a frame added there counted as nothing new."""
    clips, path, result, _, _ = quick
    real = bench.choose_times

    def one_more(media, duration, settings):
        times, by_scene = real(media, duration, settings)
        return sorted([*times, EXTRA_MOMENT]), by_scene

    monkeypatch.setattr(bench, "choose_times", one_more)
    more = path.with_name("one-more.json")
    assert bench.main(["--profile", "quick", "--clips", str(clips), "--baseline", str(path), "--json", str(more)]) == 1
    out = capsys.readouterr().out
    worse = {line.split()[0] for line in out.splitlines() if line.rstrip().endswith("WORSE")}
    cases = json.loads(more.read_text(encoding="utf-8"))["cases"]
    # Here frames and hits differ (the drift has two frames and shows one end), so the rules are tested.
    for name in BRIEF:  # one clip each in the quick profile
        assert cases[name]["extra"] == max(0, cases[name]["frames"] - 1 - cases[name]["shown"]), name
    for name in STATES:
        assert cases[name]["extra"] == max(0, cases[name]["frames"] - max(1, cases[name]["shown"])), name
    assert (cases["drift"]["frames"], cases["drift"]["shown"], cases["drift"]["extra"]) == (2, 1, 1)
    more_extra = {name for name in BRIEF | set(STATES) if cases[name]["extra"] > result["cases"][name]["extra"]}
    more_frames = {name for name in COST if cases[name]["frames"] > result["cases"][name]["frames"]}
    assert more_frames == COST, "the added moment fell on a frame that was chosen already"
    assert worse == more_extra | COST
    same_hits = {name for name in BRIEF | set(STATES) if cases[name]["shown"] == result["cases"][name]["shown"]}
    assert BRIEF <= same_hits <= more_extra


def test_every_frame_shows_every_event_but_counts_as_extra_frames(quick, monkeypatch, capsys):
    """The other end of the scale: with one moment per frame, every event and state is in the
    images, so the scores reach their best values. But that is far more frames than states, as a
    detector that fires on every change would deliver, so the comparison must still fail."""
    clips, path, _, _, _ = quick

    def every_frame(media, duration, settings):
        fps = bench.PROFILES["quick"]["fps"]
        # In the 1080p clip every eighth frame: four a second still hit its one-second
        # state, and 630 large images would take most of this test's time.
        step = 8 if Path(media).stem == "large" else 1
        return [(i + 0.5) / fps for i in range(0, int(duration * fps), step)], True

    monkeypatch.setattr(bench, "choose_times", every_frame)
    everything = path.with_name("every-frame.json")
    assert bench.main(["--profile", "quick", "--clips", str(clips), "--baseline", str(path), "--json", str(everything)]) == 1
    out = capsys.readouterr().out
    worse = {line.split()[0] for line in out.splitlines() if line.rstrip().endswith("WORSE")}
    assert BRIEF | set(STATES) | COST <= worse
    assert "extra frames" in out
    cases = json.loads(everything.read_text(encoding="utf-8"))["cases"]
    for name in BRIEF | set(STATES):
        assert cases[name]["score"] == 1, name
        allowed = 2 if name in BRIEF else STATES[name]  # the picture and the event, or one per state
        assert cases[name]["extra"] == cases[name]["frames"] - allowed > 50, name
    assert cases["pan"]["score"] < 0.01


def test_a_clip_that_does_not_show_its_event_stops_the_run(monkeypatch, tmp_path):
    """If the generator no longer draws the event, the benchmark must stop instead of reporting
    every event as missed."""
    real = bench.picture
    monkeypatch.setattr(bench, "picture", lambda profile, box="red": real(profile, "red"))
    with pytest.raises(bench.InvalidClip, match="flash1"):
        bench.run("quick", seed=7, folder=tmp_path)
    assert bench.main(["--profile", "quick"]) == 2


def test_images_are_as_large_as_watch_file_sends_them(monkeypatch, tmp_path):
    import reel_lens.reader
    from reel_lens.config import Settings

    calls = []
    monkeypatch.setattr(reel_lens.reader, "extract_frames", lambda path, times, max_side: calls.append(max_side) or [])
    monkeypatch.setenv("REEL_LENS_FRAME_MAX_SIDE", "300")
    bench.deliver(tmp_path / "clip.mp4", [1.0], Settings.from_env())
    assert calls == [300]


def test_clips_are_reused_only_while_their_file_is_unchanged(tmp_path):
    profile = {**bench.PROFILES["quick"], "fps": 10}
    image = bench.picture(profile)

    def get(seed=7):
        clips = bench.Clips(tmp_path, "quick", seed)
        path, digest = clips.get("still", profile, 3, lambda i: image)
        clips.save()
        return clips, path, digest

    clips, path, digest = get()
    assert (clips.made, clips.reused) == (1, 0) and digest == bench.sha256(path)
    clips, _, again = get()
    assert (clips.made, clips.reused) == (0, 1) and again == digest
    path.write_bytes(path.read_bytes() + b"\0")
    clips, _, again = get()
    assert (clips.made, clips.reused) == (1, 0) and bench.sha256(path) == again
    clips, _, _ = get(seed=8)
    assert (clips.made, clips.reused) == (1, 0)


@pytest.mark.parametrize("change", ["script", "profile", "seed", "encoder"])
def test_clips_of_another_script_profile_seed_or_encoder_are_not_reused(tmp_path, monkeypatch, change):
    profile = {**bench.PROFILES["quick"], "fps": 10}
    image = bench.picture(profile)
    clips = bench.Clips(tmp_path, "quick", 7)
    clips.get("still", profile, 3, lambda i: image)
    clips.save()
    assert bench.Clips(tmp_path, "quick", 7).known == clips.known
    if change == "script":
        monkeypatch.setattr(bench, "script", lambda: "2" * 64)
    if change == "encoder":
        monkeypatch.setattr(bench, "encoder", lambda: "another")
    other = bench.Clips(tmp_path, "full" if change == "profile" else "quick", 8 if change == "seed" else 7)
    assert other.known == {}


def test_links_in_the_clip_folder_are_replaced_not_written_through(tmp_path):
    """A clip folder in a shared place may hold links someone else made; the target stays as it was."""
    profile = {**bench.PROFILES["quick"], "fps": 10}
    image = bench.picture(profile)
    target = tmp_path / "target"
    target.write_bytes(b"someone else's file")
    folder = tmp_path / "clips"
    folder.mkdir()
    try:
        (folder / "still.mp4").symlink_to(target)
        (folder / "manifest.json").symlink_to(target)
    except OSError:  # Windows without the right to make links
        pytest.skip("this computer does not let the tests make links")
    clips = bench.Clips(folder, "quick", 7)
    path, digest = clips.get("still", profile, 3, lambda i: image)
    clips.save()
    assert target.read_bytes() == b"someone else's file"
    assert not path.is_symlink() and bench.sha256(path) == digest
    assert not clips.manifest.is_symlink() and json.loads(clips.manifest.read_text(encoding="utf-8"))["clips"] == {"still": digest}


def test_the_pan_has_its_own_size_and_length(tmp_path):
    """The pan is smaller than the other clips of its profile, so its scan stays far from SCAN_SECONDS."""
    import av

    from reel_lens.config import Settings

    profile = {**bench.PROFILES["quick"], "pan": (64, 48, 3)}
    clips = bench.Clips(tmp_path, "quick", 7)
    case = bench.pan_case("pan", profile, 7, clips, Settings.from_env())
    with av.open(str(tmp_path / "pan.mp4")) as container:
        stream = container.streams.video[0]
        assert (stream.codec_context.width, stream.codec_context.height, stream.frames) == (64, 48, 3 * profile["fps"])
    assert case["timeouts"] == 0 and case["by_scene"] == 1
    width, height, seconds = bench.PROFILES["full"]["pan"]
    assert width * height < bench.PROFILES["full"]["width"] * bench.PROFILES["full"]["height"] and seconds < 60


def test_event_positions_follow_the_seed_and_stay_off_the_edges():
    fps, total, length = 30, 600, 5
    starts = [bench.event_start(7, "flash5", trial, total, fps, length) for trial in range(50)]
    assert starts == [bench.event_start(7, "flash5", trial, total, fps, length) for trial in range(50)]
    assert starts != [bench.event_start(8, "flash5", trial, total, fps, length) for trial in range(50)]
    assert all(2 * fps <= s and s + length <= total - 2 * fps for s in starts)
    assert len(set(starts)) > 10


def _result(**scores):
    cases = {
        name: {"kind": "x", "better": better, "score": score, "frames": 1, "by_scene": 1, "clips": {name: "0" * 64}}
        for name, (better, score) in scores.items()
    }
    environment = {"encoder": "libx264", "pyav": "19.0.2", "libavcodec": "63.1.102", "frame_max_side": 1024}
    return {"benchmark": "scenes", "format": bench.FORMAT, "profile": "quick", "seed": 7, "script": "1" * 64,
            "environment": environment, "cases": cases}


def test_the_comparison_follows_each_case_direction():
    base = _result(a=("higher", 0.5), b=("lower", 0.42), c=("higher", 1.0))
    assert bench.compare(base, base) == {}
    slower = _result(a=("higher", 0.5), b=("lower", 0.42), c=("higher", 1.0))
    for case in slower["cases"].values():
        case["select_ms"], case["frames"] = 10_000, 9
    assert bench.compare(base, slower) == {}
    better = _result(a=("higher", 1.0), b=("lower", 0.2), c=("higher", 1.0))
    assert bench.compare(base, better) == {}
    worse = _result(a=("higher", 1 / 3), b=("lower", 0.5), c=("higher", 1.0))
    assert set(bench.compare(base, worse)) == {"a", "b"}
    slightly = _result(a=("higher", 0.4999), b=("lower", 0.4201), c=("higher", 1.0))
    assert set(bench.compare(base, slightly)) == {"a", "b"}
    missing = _result(a=("higher", 0.5), b=("lower", 0.42))
    assert set(bench.compare(base, missing)) == {"c"}


def test_more_frames_than_states_count_against_a_case():
    """Hits bought with false alarms: the same score with more extra frames is worse, fewer extra
    frames or a better score with the same extra frames is not."""
    base = _result(a=("higher", 0.5), b=("higher", 0.5))
    base["cases"]["a"]["extra"] = base["cases"]["b"]["extra"] = 1
    more = _result(a=("higher", 0.5), b=("higher", 1.0))
    more["cases"]["a"]["extra"], more["cases"]["b"]["extra"] = 1.1667, 3
    assert set(bench.compare(base, more)) == {"a", "b"}
    fewer = _result(a=("higher", 0.5), b=("higher", 1.0))
    fewer["cases"]["a"]["extra"], fewer["cases"]["b"]["extra"] = 0, 1
    assert bench.compare(base, fewer) == {}
    gone = _result(a=("higher", 0.5), b=("higher", 0.5))
    gone["cases"]["b"]["extra"] = 1
    assert set(bench.compare(base, gone)) == {"a"}


def test_results_from_other_clips_or_settings_are_not_compared():
    base = _result(a=("higher", 0.5))
    for key, value in (("benchmark", "frames"), ("profile", "full"), ("seed", 8), ("format", bench.FORMAT + 1),
                       ("script", "2" * 64)):
        other = _result(a=("higher", 0.5))
        other[key] = value
        with pytest.raises(bench.NotComparable, match=key):
            bench.compare(base, other)
    for key, value in (("encoder", "mpeg4"), ("pyav", "14.1.0"), ("libavcodec", "61.3.100"), ("frame_max_side", 512)):
        other = _result(a=("higher", 0.5))
        other["environment"][key] = value
        with pytest.raises(bench.NotComparable, match=key):
            bench.compare(base, other)
    other = _result(a=("higher", 0.5))
    other["cases"]["a"]["clips"] = {"a": "f" * 64}
    with pytest.raises(bench.NotComparable, match="clips of a"):
        bench.compare(base, other)
    other = _result(a=("higher", 0.5))
    other["cases"]["a"]["by_scene"] = 0
    with pytest.raises(bench.NotComparable, match="different number of clips in a"):
        bench.compare(base, other)
    for slow in (0, 1):  # a scan that ran out of time, in either result
        results = [_result(a=("higher", 0.5)), _result(a=("higher", 0.5))]
        results[slow]["cases"]["a"]["timeouts"] = 1
        with pytest.raises(bench.NotComparable, match="run out of time in a"):
            bench.compare(*results)


def test_the_scan_of_the_largest_clip_is_done_in_time(quick, machine):
    """Under the 3 s it has. The others are a tenth of its size."""
    import av

    from reel_lens.config import Settings

    clip = quick[0] / "large.mp4"

    def decoded():
        with av.open(str(clip)) as file:
            file.streams.video[0].codec_context.thread_type = "AUTO"
            assert sum(1 for _ in file.decode(video=0)) == 630

    *_, by_scene, _, _ = in_time(machine, lambda: bench.select(clip, Settings.from_env()), SCAN_SECONDS, SCAN_SECONDS - 0.6, decoded)
    assert by_scene


def test_a_scan_that_runs_out_of_time_stops_the_comparison(quick, monkeypatch, capsys):
    """On a busy or slow computer the scan can pass SCAN_SECONDS. Then only the keyframes of the rest are
    looked at, and brief events between them are lost: such a run is no comparison."""
    import reel_lens.frames as frames

    clips, path, _, _, _ = quick
    monkeypatch.setattr(frames, "SCAN_SECONDS", 0.0)
    slow = path.with_name("slow.json")
    assert bench.main(["--profile", "quick", "--clips", str(clips), "--baseline", str(path), "--json", str(slow)]) == 2
    captured = capsys.readouterr()
    assert "can have run out of time" in captured.err
    assert "warning: the scene scan can have run out of time" in captured.out
    cases = json.loads(slow.read_text(encoding="utf-8"))["cases"]
    assert all(case["timeouts"] == case.get("trials", 1) for case in cases.values())


def test_a_selection_that_falls_back_without_running_out_of_time_stops_the_comparison(quick, monkeypatch, capsys):
    from reel_lens.frames import auto_frame_count, sample_times

    clips, path, _, _, _ = quick
    monkeypatch.setattr(bench, "choose_times", lambda media, duration, settings: (sample_times(duration, auto_frame_count(duration)), False))
    assert bench.main(["--profile", "quick", "--clips", str(clips), "--baseline", str(path)]) == 2
    captured = capsys.readouterr()
    assert "scene selection was used in a different number of clips" in captured.err
    assert "run out of time" not in captured.err + captured.out


@pytest.mark.parametrize("content", [None, "{not json", '{"cases": {}}', "[]"])
def test_a_baseline_that_can_not_be_read_is_no_regression(tmp_path, content, capsys):
    """Exit 1 means "a case got worse"; a missing or broken baseline is exit 2, before any clip."""
    path = tmp_path / "base.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    assert bench.main(["--profile", "quick", "--baseline", str(path), "--clips", str(tmp_path / "clips")]) == 2
    assert "can't be read" in capsys.readouterr().err
    assert not (tmp_path / "clips").exists()


def test_moments_are_chosen_as_watch_file_chooses_them(monkeypatch, tmp_path):
    """The benchmark measures the server's own choice: scene selection on, the default count."""
    from reel_lens import server
    from reel_lens.config import Settings
    from reel_lens.frames import auto_frame_count

    calls = []

    def record(path, duration, count, scenes, settings, listening):
        calls.append((path, duration, count, scenes, listening))
        return [1.0], "picked where the picture changes"

    monkeypatch.setattr(server, "_frame_times", record)
    settings = Settings.from_env()
    clip = tmp_path / "clip.mp4"
    assert bench.choose_times(clip, 60.0, settings) == ([1.0], True)
    assert calls == [(clip, 60.0, auto_frame_count(60.0), True, False)]
    monkeypatch.setattr(server, "_frame_times", lambda *args: ([2.0], None))
    assert bench.choose_times(clip, 60.0, settings) == ([2.0], False)
