"""`reel-lens-mcp --clear-cache`: what it deletes, and what it must leave alone (cache.py)."""

import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path

import pytest

from reel_lens import cache, parts
from reel_lens import download as dl
from reel_lens import server as srv
from reel_lens.config import Settings
from reel_lens.locks import file_lock
from reel_lens.models import SOUND_MODEL, model_dir
from reel_lens.transcribe import Segment, Transcript, cache_path

DAY = 24 * 3600
TRANSCRIPT = json.dumps(asdict(Transcript("en", 0.9, "small", [Segment(0.0, 1.0, "what was said")])))


def downloaded(video: Path) -> None:
    """A video with its proof in the lock file, as a download leaves it."""
    video.write_bytes(b"x")
    video.with_name(f"{video.name}.lock").write_bytes(dl._proof(video, video.stat()))


def fill(root: Path) -> Path:
    """Put one of everything reel-lens keeps into the cache folder root."""
    for name in (
        "transcripts/timeline2-0123456789abcdef-small-auto.json",
        "transcripts/0123456789abcdef-small-de.json",  # as versions up to 0.4.0 called it
        "transcripts/tmpk1ll_ed0/transcript.json",  # a server killed while it saved one, up to 0.5.2
        "transcripts/.reel-lens-k1ll_ed0/transcript.json",  # and later
        "locks/timeline2-0123456789abcdef-small-auto.json.lock",
        "models/Systran--faster-whisper-small/model.bin",
    ):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(TRANSCRIPT if name.endswith(".json") else "" if name.endswith(".lock") else "x")
    (root / "transcripts/.reel-lens-k1ll_ed0/transcript.json").write_text(TRANSCRIPT[:40])
    (root / "videos").mkdir()
    downloaded(root / "videos" / "Youtube-abc.mp4")
    killed = dl.new_work_folder(root / "videos")
    (killed / "Youtube-def.mp4.part").write_bytes(b"x")
    then = time.time() - DAY
    os.utime(killed, (then, then))
    return root


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A cache folder in a home folder of its own."""
    home = tmp_path / "home-of-someone"
    root = home / ".cache" / "reel-lens"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("REEL_LENS_CACHE", str(root))
    return fill(root)


def parts_folder(root: Path) -> Path:
    return root / parts.FOLDER / parts.KEPT


def files(root: Path) -> list[str]:
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file())


MODEL = "models/Systran--faster-whisper-small/model.bin"


def test_the_command_empties_the_cache_and_keeps_the_models(folder, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["reel-lens-mcp", "--clear-cache"])
    monkeypatch.setattr(srv.server, "run", lambda *a, **k: pytest.fail("the MCP server started"))
    with pytest.raises(SystemExit) as stop:
        srv.main()
    assert stop.value.code == 0
    assert files(folder) == [MODEL]
    out, err = capsys.readouterr()
    assert out == ""  # stdout stays the MCP channel's, even here
    assert "Deleted 1 video and 4 transcripts" in err
    assert "home-of-someone" not in err and os.path.join("~", ".cache", "reel-lens") in err
    assert "The Whisper models stay" in err and "delete Systran--faster-whisper-small in " in err
    assert "nothing proves" not in err


def test_the_sound_model_stays_too(folder, capsys):
    name = model_dir(folder / "models", SOUND_MODEL).name
    (folder / "models" / name).mkdir()
    assert cache.main([]) == 0
    err = capsys.readouterr().err
    assert "The Whisper models and the one that recognises sounds stay" in err and f"{name}" in err


def test_the_packages_of_reel_lens_stay_and_are_named_with_their_size(folder, capsys):
    """Where uv has no cache of its own, 644 MB are in this folder, and the command runs from there."""
    assert cache.main([]) == 0
    assert "packages" not in capsys.readouterr().err
    kept = parts_folder(folder) / "archive"
    kept.mkdir(parents=True)
    (kept / "av.so").write_bytes(b"x" * 3 * 1024**2)
    os.link(kept / "av.so", kept / "the same.so")
    assert cache.main([]) == 0
    err = capsys.readouterr().err
    assert f"The packages reel-lens runs with stay too, 3 MB in {os.path.join('~', '.cache', 'reel-lens', 'setup', 'uv')}" in err
    assert (kept / "av.so").exists()


def test_a_real_transcript_has_the_name_the_command_looks_for(clip, tmp_path):
    for model in ("small", "someone/their-model"):
        path = cache_path(Settings(cache_dir=tmp_path, whisper_model=model), clip, "de")
        assert cache.TRANSCRIPT_NAME.fullmatch(path.name)


def test_files_of_the_user_stay(tmp_path):
    """The cache folder may be one with files of the user's in it (download.own_files)."""
    root = fill(tmp_path / "shared")
    own = ["transcripts/interview.json", "transcripts/tmp/notes.txt", "videos/Wedding 2019.mp4", "Letter.txt"]
    for name in own:
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).write_bytes(b"x")
    result = cache.clear(Settings(cache_dir=root))
    assert files(root) == sorted([*own, MODEL])
    assert (result.videos, result.transcripts, result.kept) == (1, 4, 0)


def test_a_folder_full_of_the_users_files_loses_none(folder, capsys):
    """REEL_LENS_CACHE can name a folder that was in use before, with folders of our names in it."""
    own = {
        "locks": ["front-door.pdf", "keys.txt", "empty.txt", "yarn.lock", "sub/a.txt"],
        "transcripts": [
            "interview.json",
            "interview-1/transcript.json",
            "Anna 2026-12-01/transcript.json",
            "tmp_notes/transcript.json",
            "tmpnotes_01/transcript.json",
            "tmpnotes_02/transcript.json",
            "tmpnotes_02/audio.wav",
            ".reel-lens-notes_01/transcript.json",
            ".reel-lens-notes_01/audio.wav",
            "0123456789abcdef-thumb.json",
        ],
        "videos": ["holiday.mp4", "holiday.mp4.lock", "Cargo.lock", "sub/film.mp4", ".download-notes/readme.txt"],
        "models": ["my-model/weights.bin"],
    }
    names = [f"{part}/{name}" for part, inside in own.items() for name in inside]
    names.append("locks/timeline2-0123456789abcdef-small-de.json.lock")  # the name of ours, but not empty
    names.append("locks/timeline2-0123456789abcdef-small-en.json")  # empty, but no lock file by its name
    for name in names:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("" if name.endswith(("empty.txt", "yarn.lock", "-en.json")) else '{"text": "mine"}')

    assert cache.main([]) == 0
    assert files(folder) == sorted([*names, MODEL])
    err = capsys.readouterr().err
    assert "Deleted 1 video and 4 transcripts" in err
    assert "Not deleted, because nothing proves that reel-lens made them" in err
    for part in ("locks", "transcripts", "videos"):
        assert os.path.join("~", ".cache", "reel-lens", part) in err
    for name in ("front-door.pdf", "interview-1", "Anna 2026-12-01", "holiday.mp4"):
        assert name in err, name
    assert "my-model" not in err, "the advice on the models names only those reel-lens downloads"


def test_a_long_list_of_other_files_is_cut(folder, capsys):
    for number in range(30):
        (folder / "videos" / f"film {number:02}.mp4").write_bytes(b"x")
    assert cache.main([]) == 0
    err = capsys.readouterr().err
    assert "film 09.mp4, and 20 more" in err and "film 10.mp4" not in err


def test_a_link_is_never_followed(folder, tmp_path):
    """Also with the name of a transcript or of its lock file."""
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "transcript.json").write_text(TRANSCRIPT)
    empty = tmp_path / "empty"
    empty.touch()
    links = {
        "transcripts/tmplink_ed1": mine,
        "transcripts/timeline2-fedcba9876543210-small-de.json": mine / "transcript.json",
        "locks/timeline2-fedcba9876543210-small-de.json.lock": empty,
    }
    try:
        for name, target in links.items():
            (folder / name).symlink_to(target, target_is_directory=target.is_dir())
    except OSError as exc:
        pytest.skip(str(exc))
    assert cache.clear(Settings(cache_dir=folder)).kept == 0, "a link is not even tried"
    assert empty.exists() and [path.name for path in mine.iterdir()] == ["transcript.json"]
    assert all((folder / name).is_symlink() for name in links)


def test_videos_of_earlier_versions_are_named(folder, capsys):
    """They have no proof, so the person decides."""
    old = folder / "videos" / "Youtube-old.mp4"
    old.write_bytes(b"x")
    old.with_name("Youtube-old.mp4.lock").touch()
    assert cache.main([]) == 0
    assert old.exists()
    err = capsys.readouterr().err
    assert "versions before 0.5.2" in err and f"{os.path.join('reel-lens', 'videos')}: Youtube-old.mp4\n" in err


def test_a_running_download_is_left_alone(folder, capsys):
    videos = folder / "videos"
    work = dl.new_work_folder(videos)
    (work / "Youtube-ghi.mp4.part").write_bytes(b"x")
    lock = videos / "Youtube-ghi.mp4.lock"
    lock.write_bytes(dl._proof(videos / "Youtube-ghi.mp4"))
    with file_lock(lock, 1, "a test"):
        assert cache.main([]) == 0
        running = [work / dl.WORK_PROOF, work / "Youtube-ghi.mp4.part", lock]
        assert files(folder) == [MODEL, *(path.relative_to(folder).as_posix() for path in running)]
    assert "1 download still running" in capsys.readouterr().err
    assert cache.clear(Settings(cache_dir=folder), now=time.time() + DAY).running == 0
    assert files(folder) == [MODEL]


def test_a_file_that_can_not_be_deleted_is_named(folder, monkeypatch, capsys):
    """On Windows a video an app has open. Its lock file stays with it: it marks the video as a download."""
    unlink = Path.unlink

    def in_use(path, *args, **kwargs):
        if path.name == "Youtube-abc.mp4":
            raise PermissionError(13, "The process cannot access the file", str(path))
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", in_use)
    assert cache.main([]) == 1
    assert files(folder) == [MODEL, "videos/Youtube-abc.mp4", "videos/Youtube-abc.mp4.lock"]
    err = capsys.readouterr().err
    assert "1 file could not be deleted" in err and "Deleted 0 videos and 4 transcripts" in err
    assert "home-of-someone" not in err


def test_an_empty_or_missing_cache_and_a_wrong_argument(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("REEL_LENS_CACHE", str(tmp_path / "missing"))
    assert cache.main([]) == 0
    assert "Deleted 0 videos and 0 transcripts, 0.0 MB" in capsys.readouterr().err
    assert not (tmp_path / "missing").exists()
    assert cache.main(["--all"]) == 2
    assert "usage: reel-lens-mcp --clear-cache" in capsys.readouterr().err
    assert srv._command_line(["--help"]) == 0
    assert "--clear-cache" in capsys.readouterr().err


def test_a_file_that_took_a_download_s_place_just_now_stays(folder, monkeypatch):
    video, find = folder / "videos" / "Youtube-abc.mp4", dl.own_files

    def replaced_right_after(settings):
        found = find(settings)
        video.write_bytes(b"holiday")
        return found

    monkeypatch.setattr(cache, "own_files", replaced_right_after)
    result = cache.clear(Settings(cache_dir=folder))
    assert video.read_bytes() == b"holiday"
    assert result.videos == 0 and result.unproven == [video]
